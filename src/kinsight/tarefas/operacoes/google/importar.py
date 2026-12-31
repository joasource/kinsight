"""Retorno do Google: operação importar_google."""

from __future__ import annotations

import json
import os
import sqlite3
import zipfile
from pathlib import Path

from kinsight.api.respostas.operacoes import google as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit, now_iso
from kinsight.ingest.apple import sha256_manifesto
from kinsight.ingest.google import acesso, entregas, varrer
from kinsight.ingest.google.nomes import GRUPOS
from kinsight.tarefas.base import Contexto, Operacao
from kinsight.tarefas.base import registrar as registrar_operacao
from kinsight.tarefas.operacoes.apple import _medir_vazao
from kinsight.tarefas.operacoes.google.comum import (
    _VAZAO_GMAIL,
    _VAZAO_MAXIMA,
    Cadastro,
    ParamsGoogle,
    _a_ler,
    _cadastrar,
    _do_retorno,
    _escolhidos,
    _registrar_retorno,
    _tipo_contagem,
    retornos_indicios,
)
from kinsight.tarefas.operacoes.google.leitura import _ler_dados, _passada, _recusados
from kinsight.tarefas.operacoes.importacao import _cruzar_fontes


@registrar_operacao
class ImportarGoogle(Operacao):
    nome = "importar_google"
    titulo = "Importar retorno do Google"
    descricao = (
        "Cadastra o retorno telemático do Google como fonte do caso, uma por conta: confere o SHA-256 de cada zip e "
        "o SHA-512 dos zips internos com o PDF do Google e prepara o acesso sem extrair. Lê os dados cadastrais "
        "(conta, aparelhos, acessos), a agenda, o Gmail, o Drive, os backups de celular, a Minha Atividade e o Google "
        "Fotos."
    )
    Params = ParamsGoogle
    Previa = resp.PreviaGoogle
    Resultado = resp.ResultadoGoogle
    tem_previa = True

    def rotulo(self, p: ParamsGoogle) -> str:
        return f"Importar retorno do Google ({Path(p.pasta).name})"

    def validar(self, p: ParamsGoogle, conn: sqlite3.Connection) -> None:
        if not os.access(p.pasta, os.R_OK | os.X_OK):
            raise ValueError(f"Sem permissão para ler a pasta {p.pasta}.")
        inv = varrer(p.pasta, p.contas)
        if not inv.contas and not any(c.interno for c in inv.consultas):
            raise ValueError(
                f"Nenhum zip do retorno do Google em {p.pasta} (nome esperado: <protocolo>-<AAAAMMDD>-<N>.zip, com "
                "os zips das contas dentro, na pasta ou numa subpasta por ofício)."
            )
        conhecidas = {x for c in inv.contas.values() for x in (c.chave, c.email)}
        faltam = [c for c in p.contas if c not in conhecidas]
        if faltam:
            raise ValueError(f"Conta sem nada nesta pasta: {', '.join(faltam)}")

    def prever(self, p: ParamsGoogle, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        inv = varrer(p.pasta, p.contas)
        com = {i.externo for c in inv.contas.values() for i in c.internos}
        # o ofício só de IMEI não tem conta: os zips dele contam do mesmo jeito
        com |= {e.nome for g in inv.entregas if g.registrar for e in g.externos}
        externos = [e for e in inv.externos if e.nome in com]
        ler = _a_ler(conn, None, inv, p)
        a_ler = sum(e.tamanho for e in ler)
        maior = max(ler, key=lambda e: e.tamanho, default=None)
        vazao = _medir_vazao(maior.caminho) if maior else None
        vazao = min(vazao, _VAZAO_MAXIMA) if vazao else None
        nomes = {e.nome for e in ler}
        internos = [i for c in inv.contas.values() for i in c.internos]
        descomprimido = sum(i.tamanho for i in internos if i.externo in nomes and i.grupo in p.lidos())
        contas = []
        for chave, c in inv.contas.items():
            achadas = []
            for particao in entregas.particoes(inv, c):
                f, regra = entregas.resolver(conn, particao)
                d = particao.data
                achadas.append(
                    {
                        "protocolo": particao.protocolo,
                        "data": f"{d[:4]}-{d[4:6]}-{d[6:8]}" if d else None,
                        "fonte": f["id"] if f else None,
                        "situacao": "nova" if not f else "identica" if regra == "identica" else "continua",
                        "outra": not f and bool(entregas.fontes_da_conta(conn, chave)),
                    }
                )
            contas.append(
                {
                    "chave": chave,
                    "email": c.email,
                    "gaia": c.gaia,
                    "android_ids": c.android_ids,
                    "produtos": c.por_produto(),
                    "arquivos": len(c.internos),
                    "tamanho": sum(i.tamanho for i in c.internos),
                    "fonte_existente": next((a["fonte"] for a in achadas if a["fonte"]), None),
                    "entregas": achadas,
                }
            )
        emails = [i for i in internos if i.dados.produto == "Mail" and i.dados.recurso == "Messages" and not i.vazio]
        tam_emails = sum(i.tamanho for i in emails)
        gmail = {
            "contas": len({i.dados.email for i in emails}),
            "tamanho": tam_emails,
            "segundos": round(tam_emails / _VAZAO_GMAIL),
        }
        produtos = {}
        for chave, produto in (("drive", "Drive"), ("backup", "DriveMobileBackups"), ("atividade", "MyActivity")):
            achados = [i for i in internos if i.dados.produto == produto and not i.vazio]
            produtos[chave] = (
                {"contas": len({i.dados.email for i in achados}), "tamanho": sum(i.tamanho for i in achados)}
                if achados
                else None
            )
        retornos = [
            {
                "rotulo": g.rotulo,
                "ref_interna": g.ref,
                "data_carta": g.carta.data if g.carta else None,
                "autos": g.carta.autos if g.carta else None,
                "carta": os.path.basename(g.pdf) if g.pdf else None,
                "anexo": os.path.basename(g.anexo) if g.anexo else None,
                "hashes": len(g.hashes.hashes) if g.hashes else 0,
                "arquivos": len(g.internos),
                "sem_hash": len(g.sem_hash),
                "nao_entregues": g.nao_entregues,
                "consultas": _tipo_contagem([c for c in inv.consultas if c.entrega == g.rotulo]),
            }
            for g in inv.entregas
            if g.registrar
        ]
        return {
            **produtos,
            "gmail": gmail if emails else None,
            "pasta": inv.pasta,
            "valido": bool(contas) or any(c.interno for c in inv.consultas),
            "retornos": retornos,
            "indicios": retornos_indicios(inv, conn),
            "contas": contas,
            "externos": len(externos),
            "tamanho": sum(e.tamanho for e in externos),
            "grupos": [
                {
                    "grupo": g,
                    "rotulo": rotulo,
                    "escolha": getattr(p, g),
                    "arquivos": sum(i.grupo == g for i in internos),
                    "tamanho": sum(i.comprimido for i in internos if i.grupo == g),
                }
                for g, rotulo in GRUPOS.items()
            ],
            "estimativa_zips": len(ler),
            "pdf": {
                "nome": os.path.basename(inv.pdf),
                "total": inv.hashes.total,
                "sem_hash": len(inv.sem_hash),
                "nao_entregues": inv.nao_entregues,
            }
            if inv.pdf and inv.hashes
            else None,
            "ignorados": inv.ignorados,
            "avisos": inv.avisos,
            "estimativa": {
                "bytes_a_ler": a_ler,
                "vazao_bps": vazao,
                "segundos": round(a_ler / vazao) if vazao else None,
                "espaco_extra_bytes": descomprimido // acesso.PASSO * acesso.JANELA,
            },
        }

    def parcial(self, resultado: dict) -> str | None:
        n = len(resultado["divergentes"]) + len(resultado["ilegiveis"]) + len(_recusados(resultado["fontes"]))
        return f"{n} arquivos divergentes ou ilegíveis: veja o registro da tarefa." if n else None

    def executar(self, ctx: Contexto, p: ParamsGoogle) -> dict:
        conn = ctx.conn
        ctx.etapa("Listando os zips e lendo o PDF de hashes")
        inv = varrer(p.pasta, p.contas)
        if not inv.contas and not any(c.interno for c in inv.consultas):
            raise ValueError("Nenhum zip do retorno do Google na pasta.")
        divergentes: list[str] = []
        ilegiveis = [f"{e.nome}: {e.erro}" for e in inv.externos if e.erro]
        ilegiveis += [x for e in inv.externos for x in e.ruins]
        cadastro = Cadastro()
        for c in inv.contas.values():
            _cadastrar(ctx, p, inv, c, cadastro, divergentes)
        fontes = cadastro.fontes
        retornos = {g.rotulo: _registrar_retorno(ctx, inv, g, cadastro) for g in inv.entregas if g.registrar}
        conn.commit()

        ler = _a_ler(conn, ctx.caso.pasta, inv, p)
        total = sum(e.tamanho for e in ler)
        ctx.etapa("Calculando os hashes e preparando o acesso", total)
        lido = lidos = 0
        for e in ler:
            donos = {nome: cadastro.ids[(e.nome, chave)] for nome, chave in _escolhidos(inv, e, p.lidos()).items()}
            do_retorno = _do_retorno(inv, e, p.lidos())
            g = inv.entrega_de(e.nome)
            retorno_id = retornos.get(g.rotulo) if g else None
            arq_retorno = (
                {
                    x["nome"]: x
                    for x in conn.execute("SELECT * FROM retorno_arquivos WHERE retorno_id = ?", (retorno_id,))
                }
                if retorno_id
                else {}
            )
            # o SHA-256 do externo vale para toda conta que tem algo nele, escolhido ou não
            todas = sorted({fonte for (externo, _chave), fonte in cadastro.ids.items() if externo == e.nome})
            marcas = ",".join("?" * len(todas))
            cad = conn.execute(
                f"SELECT * FROM fonte_arquivos WHERE zip_nome = ? AND fonte_id IN ({marcas})",
                (e.nome, *todas),
            ).fetchall()
            if any(r["tamanho"] != e.tamanho for r in cad):
                continue  # já registrado como divergente no cadastro
            if (x := arq_retorno.get(e.nome)) and x["tamanho"] != e.tamanho:
                divergentes.append(f"{e.nome}: tamanho {e.tamanho} ≠ cadastrado {x['tamanho']}")
                continue
            try:
                sha, indices, ruins = _passada(ctx, e, set(donos) | do_retorno, lido, total)
            except (OSError, zipfile.BadZipFile, acesso.FluxoCorrompido) as erro:
                ilegiveis.append(f"{e.nome}: {erro}")
                lido += e.tamanho
                continue
            lido += e.tamanho
            lidos += 1
            outro = conn.execute(
                "SELECT sha256 FROM fonte_arquivos WHERE zip_nome = ? AND tamanho = ? AND sha256 <> ? "
                "AND contentor_pai_id IS NULL",
                (e.nome, e.tamanho, sha),
            ).fetchone()
            if outro:
                divergentes.append(f"{e.nome}: SHA-256 {sha[:12]}… ≠ cadastrado {outro[0][:12]}…")
                continue
            ilegiveis += [f"{n} (em {e.nome}): {m}" for n, m in sorted(ruins.items())]
            for r in cad:
                conn.execute("UPDATE fonte_arquivos SET sha256 = ? WHERE id = ?", (sha, r["id"]))
            if x := arq_retorno.get(e.nome):
                conn.execute("UPDATE retorno_arquivos SET sha256 = ? WHERE id = ?", (sha, x["id"]))
            for nome in sorted(do_retorno):
                ix, x = indices.get(nome), arq_retorno.get(nome)
                if not ix or not x:
                    continue
                if x["sha512"] and x["sha512"] != ix.sha512:
                    divergentes.append(f"{nome} ({g.rotulo}): SHA-512 mudou desde o cadastro")
                    continue
                conn.execute(
                    "UPDATE retorno_arquivos SET sha256 = ?, sha512 = ? WHERE id = ?", (ix.sha256, ix.sha512, x["id"])
                )
                if nome not in donos and (not x["sha512_google"] or x["sha512_google"] == ix.sha512):
                    acesso.gravar_indice(acesso.caminho_indice(ctx.caso.pasta, ix.sha512), ix)
            for nome, ix in sorted(indices.items()):
                if nome not in donos:
                    continue
                r = conn.execute(
                    "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (donos[nome], nome)
                ).fetchone()
                if r["sha512"] and r["sha512"] != ix.sha512:
                    divergentes.append(f"{nome}: SHA-512 mudou desde o cadastro")
                    continue
                # o nome se repete entre entregas: o hash só entra na linha do próprio zip externo, ou se o conteúdo
                # é o mesmo que ela já registra
                pai = conn.execute(
                    "SELECT zip_nome FROM fonte_arquivos WHERE id = ?", (r["contentor_pai_id"],)
                ).fetchone()
                if pai and pai[0] != e.nome and ix.sha512 not in (r["sha512"], r["sha512_google"]):
                    divergentes.append(f"{nome} (em {e.nome}): difere do cadastrado de {pai[0]}; este NÃO foi lido")
                    continue
                conn.execute(
                    "UPDATE fonte_arquivos SET sha256 = ?, sha512 = ? WHERE id = ?", (ix.sha256, ix.sha512, r["id"])
                )
                if r["sha512_google"] and r["sha512_google"] != ix.sha512:
                    continue  # divergente do PDF: sem índice, nada se lê dele (listado no fim)
                if nome.lower().endswith(".zip"):
                    acesso.gravar_indice(acesso.caminho_indice(ctx.caso.pasta, ix.sha512), ix)
            conn.commit()  # um zip pronto não se perde se a tarefa for cancelada: rodar de novo continua daí

        # os do ofício registrado entram com o nome dele, no resumo dos retornos
        ausentes = [n for g in inv.entregas if not g.registrar for n in g.nao_entregues]
        presentes = {e.nome for e in inv.externos} | {i.nome for e in inv.externos for i in e.internos}
        resultado = []
        for f in fontes:
            linhas = conn.execute(
                "SELECT * FROM fonte_arquivos WHERE fonte_id = ? ORDER BY zip_nome", (f["fonte_id"],)
            ).fetchall()
            externas = [r for r in linhas if r["contentor_pai_id"] is None]
            internas = [r for r in linhas if r["contentor_pai_id"] is not None and r["categoria"] != "mbox"]
            ausentes += [
                f"{r['zip_nome']} ({f['email']})"
                for r in linhas
                if r["zip_nome"] not in presentes and r["categoria"] != "mbox"
            ]
            div = [
                f"{r['zip_nome']}: SHA-512 diferente do PDF do Google"
                for r in internas
                if r["sha512"] and r["sha512_google"] and r["sha512"] != r["sha512_google"]
            ]
            divergentes += div
            internos_fonte = cadastro.internos[f["fonte_id"]]
            depois = {i.nome for i in internos_fonte if i.grupo not in p.lidos()}
            adiados = sum(r["zip_nome"] in depois and not r["sha512"] for r in internas)
            querem = {i.externo for i in internos_fonte if i.grupo in p.lidos()}
            conferidos = [(r["zip_nome"], r["sha256"]) for r in externas if r["sha256"]]
            completo = all(r["sha256"] or r["zip_nome"] not in querem for r in externas)
            manifesto = sha256_manifesto(conferidos) if conferidos and completo else None
            rotulo = conn.execute("SELECT rotulo FROM fontes WHERE id = ?", (f["fonte_id"],)).fetchone()[0]
            conn.execute(
                "UPDATE fontes SET sha256 = ?, tamanho = ?, atualizado_em = ? WHERE id = ?",
                (manifesto, sum(r["tamanho"] or 0 for r in externas), now_iso(), f["fonte_id"]),
            )
            r = f | {
                "rotulo": rotulo,
                "arquivos": len(internas),
                "conferidos": sum(bool(x["sha512"]) for x in internas),
                "com_hash_google": sum(bool(x["sha512"]) and x["sha512"] == x["sha512_google"] for x in internas),
                "adiados": adiados,
                "sha256": manifesto,
            }
            resultado.append(r)
            audit(
                conn,
                ctx.usuario,
                "importar_google",
                str(f["fonte_id"]),
                json.dumps(
                    {k: r[k] for k in ("email", "arquivos", "conferidos", "com_hash_google", "sha256")}
                    | {"divergentes": div},
                    ensure_ascii=False,
                ),
            )
            ctx.log(
                f"{f['email']}: fonte #{f['fonte_id']}, {r['arquivos']} arquivos · {r['conferidos']} conferidos, "
                f"{r['com_hash_google']} iguais ao PDF do Google" + (f", {adiados} para depois" if adiados else "")
            )
        resumo_retornos = []
        for g in inv.entregas:
            if g.rotulo not in retornos:
                continue
            rid = retornos[g.rotulo]
            internas = conn.execute(
                "SELECT * FROM retorno_arquivos WHERE retorno_id = ? AND contentor_pai_id IS NOT NULL ORDER BY nome",
                (rid,),
            ).fetchall()
            div = [
                f"{x['nome']} ({g.rotulo}): SHA-512 diferente da carta do Google"
                for x in internas
                if x["sha512"]
                and x["sha512_google"]
                and x["sha512"] != x["sha512_google"]
                and not x["fonte_arquivo_id"]  # o da conta já é listado pela fonte
            ]
            divergentes += div
            ausentes += [f"{n} ({g.rotulo})" for n in g.nao_entregues]
            item = {
                "retorno_id": rid,
                "ref_interna": g.ref,
                "rotulo": conn.execute("SELECT rotulo FROM retornos_google WHERE id = ?", (rid,)).fetchone()[0],
                "arquivos": len(internas),
                "conferidos": sum(bool(x["sha512"]) for x in internas),
                "com_hash_google": sum(bool(x["sha512"]) and x["sha512"] == x["sha512_google"] for x in internas),
                "consultas": _tipo_contagem([c for c in inv.consultas if c.entrega == g.rotulo]),
            }
            resumo_retornos.append(item)
            audit(
                conn,
                ctx.usuario,
                "importar_retorno_google",
                str(rid),
                json.dumps(
                    {k: item[k] for k in ("ref_interna", "arquivos", "conferidos", "com_hash_google", "consultas")}
                    | {"divergentes": div},
                    ensure_ascii=False,
                ),
            )
            ctx.log(
                f"{item['rotulo']}: {item['arquivos']} arquivos · {item['conferidos']} conferidos, "
                f"{item['com_hash_google']} iguais à carta do Google"
            )
        conn.commit()
        for r in resultado:
            r["dados"] = _ler_dados(ctx, r["fonte_id"], calcular_hashes=p.calcular_hashes)
        if any(r["dados"]["itens"] for r in resultado):
            _cruzar_fontes(ctx)
        divergentes = sorted(set(divergentes))
        for d in divergentes:
            ctx.log(f"Divergente (nada é lido dele): {d}", "aviso")
        for x in sorted(set(ausentes)):
            ctx.log(f"Ausente da pasta: {x}", "aviso")
        for x in ilegiveis:
            ctx.log(f"Ilegível: {x}", "aviso")
        for x in inv.avisos:
            ctx.log(x, "aviso")
        return {
            "fontes": resultado,
            "retornos": resumo_retornos,
            "divergentes": divergentes,
            "ausentes": sorted(set(ausentes)),
            "sem_hash": inv.sem_hash,
            "ilegiveis": ilegiveis,
            "externos_lidos": lidos,
            "bytes_lidos": lido,
            "avisos": inv.avisos,
        }
