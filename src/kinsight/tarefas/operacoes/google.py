"""Retorno telemático do Google: cadastro das duas camadas de zip, SHA-256/SHA-512 e índice de acesso.

Uma fonte por conta Google. Os zips ficam onde estão; cada externo é lido **uma vez**, e a mesma passada dá o SHA-256
dele, o SHA-256 e o SHA-512 de cada zip interno (conferido com o PDF do Google) e o índice que depois abre um arquivo
no meio sem descomprimir o resto. Os itens (e-mail, fotos, Drive…) vêm nas etapas seguintes."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import zipfile
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator

from kinsight.api.respostas.operacoes import google as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit, now_iso
from kinsight.ingest.apple import sha256_manifesto
from kinsight.ingest.google import ContaGoogle, Externo, Inventario, acesso, varrer
from kinsight.ingest.google.backup import ler_backup
from kinsight.ingest.google.dados import ler_dados
from kinsight.ingest.google.drive import ler_drive
from kinsight.ingest.google.fotos import ler_fotos
from kinsight.ingest.google.gmail import ler_gmail
from kinsight.ingest.google.minha_atividade import ler_atividade
from kinsight.ingest.google.nomes import CADASTRO, GRUPOS
from kinsight.tarefas.base import Contexto, Operacao
from kinsight.tarefas.base import registrar as registrar_operacao
from kinsight.tarefas.operacoes.apple import _medir_vazao
from kinsight.tarefas.operacoes.comum import Diretorio, _caminho
from kinsight.tarefas.operacoes.importacao import _cruzar_fontes
from kinsight.versao import VERSAO_COMPLETA

_BLOCO = 1024 * 1024
# ordem de grandeza: cerca de um minuto por mbox de 2 GB (o parser domina), que vem num zip interno de ~1 GB
_VAZAO_GMAIL = 17_000_000
_VAZAO_MAXIMA = 75_000_000  # a passada descomprime e calcula três hashes: não passa disto num disco rápido


class ParamsGoogle(BaseModel):
    pasta: Diretorio = Field(
        title="Pasta do retorno do Google",
        description="Pasta com os zips (<protocolo>-<data>-<N>.zip) e o PDF 'Valores de Hash'. Precisa estar visível "
        "para o servidor (no Docker, montada no contêiner).",
    )
    contas: list[str] = Field(
        default_factory=list,
        title="Contas",
        description="E-mails ou IDs de conta a importar. Vazio: todas as que houver na pasta.",
    )
    rotulo: str | None = Field(
        default=None, max_length=120, title="Rótulo", description='Prefixo do rótulo de cada fonte (ex.: "Quebra 1").'
    )
    fotos: Literal["agora", "depois"] = Field(
        default="agora",
        title="Fotos",
        description="Google Fotos. Depois: os arquivos ficam só cadastrados; rode a importação de novo para completar.",
    )
    backup: Literal["agora", "depois"] = Field(
        default="agora",
        title="Backup",
        description="Backups de celular no Drive (inclui as mídias do WhatsApp).",
    )
    demais: Literal["agora", "depois"] = Field(
        default="agora",
        title="Demais dados",
        description="E-mail, Drive, Minha Atividade, agenda, dados da conta e aparelhos.",
    )
    reconferir: bool = Field(
        default=False,
        title="Reconferir os hashes",
        description="Relê os zips já conferidos e compara. Divergência não sobrescreve nada.",
    )

    def agora(self) -> set[str]:
        return {g for g in GRUPOS if getattr(self, g) == "agora"}

    def lidos(self) -> set[str]:
        """O que esta importação lê: o escolhido mais os dados cadastrais, que entram sempre."""
        return self.agora() | {CADASTRO}

    @model_validator(mode="after")
    def _algum(self) -> ParamsGoogle:
        if not self.agora():
            raise ValueError("Marque ao menos um: Fotos, Backup ou Demais dados.")
        return self

    @field_validator("pasta")
    @classmethod
    def _pasta(cls, v: str) -> str:
        try:
            return _caminho(v, diretorio=True)
        except ValueError as e:
            raise ValueError(f"{e}. Se o servidor roda em contêiner, a pasta precisa estar montada nele.") from e

    @field_validator("contas")
    @classmethod
    def _contas(cls, v: list[str]) -> list[str]:
        return sorted({c.strip().lower() for c in v if c and c.strip()})


def _fonte_da_conta(conn: sqlite3.Connection, chave: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM fontes WHERE tipo = 'google_telematico' AND json_extract(parametros, '$.chave') = ? ORDER BY id",
        (chave,),
    ).fetchone()


def _escolhidos(inv: Inventario, e: Externo, agora: set[str]) -> dict[str, str]:
    """Zips internos do externo que a escolha manda ler: nome → chave da conta."""
    return {
        i.nome: c.chave for c in inv.contas.values() for i in c.internos if i.externo == e.nome and i.grupo in agora
    }


def _feito(conn: sqlite3.Connection, caso_pasta: Path | None, inv: Inventario, e: Externo, agora: set[str]) -> bool:
    """O que foi escolhido deste externo já foi lido, para todas as contas (retomada)."""
    por_conta: dict[str, list[str]] = {}
    for nome, chave in _escolhidos(inv, e, agora).items():
        por_conta.setdefault(chave, []).append(nome)
    for chave, nomes in por_conta.items():
        f = _fonte_da_conta(conn, chave)
        if not f:
            return False
        linhas = {r["zip_nome"]: r for r in conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ?", (f["id"],))}
        ext = linhas.get(e.nome)
        if not ext or not ext["sha256"] or ext["tamanho"] != e.tamanho:
            return False
        for n in nomes:
            r = linhas.get(n)
            if not r or not r["sha512"]:
                return False
            bate = not r["sha512_google"] or r["sha512"] == r["sha512_google"]
            com_indice = caso_pasta and bate and n.lower().endswith(".zip")
            if com_indice and not acesso.caminho_indice(caso_pasta, r["sha512"]).is_file():
                return False
    return True


def _a_ler(conn: sqlite3.Connection, caso_pasta: Path | None, inv: Inventario, p: ParamsGoogle) -> list[Externo]:
    agora = p.lidos()
    return [
        e
        for e in inv.externos
        if _escolhidos(inv, e, agora) and (p.reconferir or not _feito(conn, caso_pasta, inv, e, agora))
    ]


def _upsert(conn: sqlite3.Connection, fonte_id: int, nome: str, caminho: str, **campos) -> sqlite3.Row:
    """Linha de ``fonte_arquivos``: cadastra uma vez. Hash já gravado não é tocado; o caminho só muda se o antigo
    deixou de existir."""
    r = conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (fonte_id, nome)).fetchone()
    if not r:
        cols = {"fonte_id": fonte_id, "zip_nome": nome, "zip_caminho": caminho} | campos
        conn.execute(
            f"INSERT INTO fonte_arquivos({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())
        )
    else:
        if r["zip_caminho"] != caminho and not os.path.isfile(r["zip_caminho"]):
            conn.execute("UPDATE fonte_arquivos SET zip_caminho = ? WHERE id = ?", (caminho, r["id"]))
        if campos.get("sha512_google") and not r["sha512_google"]:
            conn.execute("UPDATE fonte_arquivos SET sha512_google = ? WHERE id = ?", (campos["sha512_google"], r["id"]))
    return conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (fonte_id, nome)).fetchone()


def _cadastrar(ctx: Contexto, p: ParamsGoogle, inv: Inventario, conta: ContaGoogle, divergentes: list[str]) -> dict:
    conn = ctx.conn
    f = _fonte_da_conta(conn, conta.chave)
    externos = {e.nome: e for e in inv.externos}
    protocolos = sorted({externos[i.externo].protocolo for i in conta.internos})
    antes = json.loads(f["parametros"] or "{}") if f else {}
    pdf = None
    if inv.pdf and inv.hashes:
        with open(inv.pdf, "rb") as arq:
            sha_pdf = hashlib.file_digest(arq, "sha256").hexdigest()
        pdf = {"nome": os.path.basename(inv.pdf), "sha256": sha_pdf, "hashes": inv.hashes.total}
    parametros = antes | {
        "chave": conta.chave,
        "email": conta.email,
        "gaia": conta.gaia,
        "android_ids": conta.android_ids,
        "protocolo": ", ".join(protocolos),
        "pdf_hashes": pdf or antes.get("pdf_hashes"),
        "timezone": ctx.config.timezone,
        "versao": VERSAO_COMPLETA,
    }
    rotulo = (f"{p.rotulo.strip()} — " if p.rotulo and p.rotulo.strip() else "") + f"Google — {conta.email}"
    if len({c.chave for c in inv.contas.values() if c.email == conta.email}) > 1:
        rotulo += f" (ID {conta.gaia})"
    texto = json.dumps(parametros, ensure_ascii=False)
    if f:
        fonte_id = f["id"]
        conn.execute(
            "UPDATE fontes SET parametros = ?, rotulo = coalesce(?, rotulo), atualizado_em = ? WHERE id = ?",
            (texto, rotulo if p.rotulo else None, now_iso(), fonte_id),
        )
    else:
        fonte_id = conn.execute(
            "INSERT INTO fontes(tipo, rotulo, caminho, tamanho, parametros, importado_em, importado_por) "
            "VALUES ('google_telematico',?,?,?,?,?,?)",
            (rotulo, inv.pasta, 0, texto, now_iso(), ctx.usuario),
        ).lastrowid
    for nome in sorted({i.externo for i in conta.internos}):
        e = externos[nome]
        r = _upsert(
            conn, fonte_id, nome, e.caminho,
            tamanho=e.tamanho, categoria=e.categoria, alvo=e.protocolo, parte=e.numero,
        )  # fmt: skip
        if r["tamanho"] != e.tamanho:
            divergentes.append(f"{nome}: tamanho {e.tamanho} ≠ cadastrado {r['tamanho']}")
            continue
        for i in (i for i in conta.internos if i.externo == nome):
            _upsert(
                conn, fonte_id, i.nome, e.caminho,
                tamanho=i.tamanho, categoria=i.dados.produto, alvo=i.dados.codigo, parte=i.dados.parte,
                contentor_pai_id=r["id"], sha512_google=i.sha512_google,
            )  # fmt: skip
    return {"fonte_id": fonte_id, "chave": conta.chave, "email": conta.email, "gaia": conta.gaia, "criada": f is None}


def _passada(ctx: Contexto, e: Externo, membros: set[str], antes: int, total: int):
    """Lê o externo inteiro uma vez: SHA-256 dele e, dos ``membros`` pedidos, o índice com SHA-256 e SHA-512."""
    with zipfile.ZipFile(e.caminho) as z:
        infos = [i for i in z.infolist() if i.filename in membros]
    indices: dict[str, acesso.Indice] = {}
    ruins: dict[str, str] = {}
    sha = hashlib.sha256()
    lido = 0

    def ler(f, n: int, indexador=None):
        nonlocal lido
        if n < 0:  # membros sobrepostos no diretório central: read() negativo leria o resto do zip
            raise OSError(f"{e.nome}: membros sobrepostos no zip")
        while n:
            d = f.read(min(_BLOCO, n))
            if not d:
                raise OSError(f"{e.nome}: acabou antes do esperado")
            sha.update(d)
            n -= len(d)
            lido += len(d)  # antes do indexador: se ele recusar o fluxo, o pedaço já saiu do arquivo
            if indexador:
                indexador.alimentar(d)
            ctx.progresso(antes + lido, total)

    with open(e.caminho, "rb") as f, open(e.caminho, "rb") as cabecalhos:
        trechos = sorted((acesso.deslocamento_dado(cabecalhos, i.header_offset), i.filename, i) for i in infos)
        for inicio, nome, info in trechos:
            ler(f, inicio - lido)
            if info.compress_type != zipfile.ZIP_DEFLATED:
                ruins[nome] = "membro não está em deflate (formato não previsto)"
                continue
            ix = acesso.Indexador()
            try:
                ler(f, info.compress_size, ix)
                indices[nome] = ix.concluir(info.file_size, info.CRC)
            except acesso.FluxoCorrompido as erro:
                ruins[nome] = str(erro)
                ler(f, inicio + info.compress_size - lido)
        ler(f, e.tamanho - lido)
    return sha.hexdigest(), indices, ruins


def _ler_dados(
    ctx: Contexto,
    fonte_id: int,
    *,
    gmail: bool = True,
    drive: bool = True,
    backup: bool = True,
    atividade: bool = True,
    fotos: bool = True,
) -> dict:
    """Conta, aparelhos, acessos, agenda, e-mails, Drive, backups de celular, Minha Atividade e Google Fotos de uma
    fonte, com auditoria."""
    ctx.etapa(f"Lendo os dados da fonte #{fonte_id}", 1)
    r = ler_dados(
        ctx.conn,
        fonte_id,
        tz=ZoneInfo(ctx.config.timezone),
        gap_min=ctx.config.sessao_gap_minutos,
        progresso=lambda n, total, nome: ctx.progresso(n, total),
        log=ctx.log,
    ).como_dict()
    if gmail:
        ctx.etapa(f"Lendo o Gmail da fonte #{fonte_id}")
        g = ler_gmail(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["gmail"] = g
        r["itens"] = g["itens"] or r["itens"]
        r["avisos"] += g["avisos"]
        if g["mboxes"]:
            ctx.log(
                f"Fonte #{fonte_id}: Gmail com {g['emails']} e-mails, {g['anexos']} anexos, {g['repetidos']} "
                f"repetidos na entrega e {g['acoes']} ações com IP"
            )
    if drive:
        ctx.etapa(f"Lendo o Drive da fonte #{fonte_id}")
        d = ler_drive(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["drive"] = d
        r["itens"] = d["itens"] or r["itens"]
        r["avisos"] += d["avisos"]
        if d["internos"]:
            ctx.log(
                f"Fonte #{fonte_id}: Drive com {d['arquivos']} arquivos, {d['versoes']} versões anteriores e "
                f"{d['acoes']} ações com IP"
            )
    if backup:
        ctx.etapa(f"Lendo os backups de celular da fonte #{fonte_id}")
        b = ler_backup(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["backup"] = b
        r["itens"] = b["itens"] or r["itens"]
        r["avisos"] += b["avisos"]
        if b["acertados"]:
            ctx.log(f"Fonte #{fonte_id}: {b['acertados']} mídias do WhatsApp com direção e data pela pasta")
        if b["internos"]:
            ctx.log(
                f"Fonte #{fonte_id}: backups com {b['midias']} mídias do WhatsApp, {b['repetidos']} repetidas, "
                f"{b['avulsos']} arquivos avulsos e {b['apps']} aplicativos (só a lista)"
            )
    if atividade:
        ctx.etapa(f"Lendo a Minha Atividade da fonte #{fonte_id}")
        m = ler_atividade(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["atividade"] = m
        r["itens"] = m["itens"] or r["itens"]
        r["avisos"] += m["avisos"]
        if m["internos"]:
            ctx.log(
                f"Fonte #{fonte_id}: Minha Atividade com {m['atividades']} atividades, {m['avisos_google']} avisos "
                f"(só contados), {m['exclusoes']} ações de apagar e {m['apagadas']} atividades apagadas"
            )
    if fotos:
        ctx.etapa(f"Lendo o Google Fotos da fonte #{fonte_id}")
        f = ler_fotos(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["fotos"] = f
        r["itens"] = f["itens"] or r["itens"]
        r["avisos"] += f["avisos"]
        if f["internos"]:
            ctx.log(
                f"Fonte #{fonte_id}: Google Fotos com {f['midias']} mídias novas, {f['videos_live']} vídeos de Live "
                f"Photo ligados, {f['excluidas']} excluídas e {f['sem_ficha']} sem ficha"
            )
    audit(ctx.conn, ctx.usuario, "ler_dados_google", str(fonte_id), json.dumps(r, ensure_ascii=False))
    ctx.conn.commit()
    for a in r["avisos"]:
        ctx.log(a, "aviso")
    ctx.log(f"Fonte #{fonte_id}: {r['aparelhos']} aparelhos, {r['acessos']} acessos, {r['eventos']} eventos da agenda")
    return r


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
        if not inv.contas:
            raise ValueError(
                f"Nenhum zip do retorno do Google em {p.pasta} (nome esperado: <protocolo>-<AAAAMMDD>-<N>.zip, com "
                "os zips das contas dentro)."
            )
        conhecidas = {x for c in inv.contas.values() for x in (c.chave, c.email)}
        faltam = [c for c in p.contas if c not in conhecidas]
        if faltam:
            raise ValueError(f"Conta sem nada nesta pasta: {', '.join(faltam)}")

    def prever(self, p: ParamsGoogle, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        inv = varrer(p.pasta, p.contas)
        com = {i.externo for c in inv.contas.values() for i in c.internos}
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
            f = _fonte_da_conta(conn, chave)
            contas.append(
                {
                    "chave": chave,
                    "email": c.email,
                    "gaia": c.gaia,
                    "android_ids": c.android_ids,
                    "produtos": c.por_produto(),
                    "arquivos": len(c.internos),
                    "tamanho": sum(i.tamanho for i in c.internos),
                    "fonte_existente": f["id"] if f else None,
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
        return {
            **produtos,
            "gmail": gmail if emails else None,
            "pasta": inv.pasta,
            "valido": bool(contas),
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
        n = len(resultado["divergentes"]) + len(resultado["ilegiveis"])
        return f"{n} arquivos divergentes ou ilegíveis: veja o registro da tarefa." if n else None

    def executar(self, ctx: Contexto, p: ParamsGoogle) -> dict:
        conn = ctx.conn
        ctx.etapa("Listando os zips e lendo o PDF de hashes")
        inv = varrer(p.pasta, p.contas)
        if not inv.contas:
            raise ValueError("Nenhum zip do retorno do Google na pasta.")
        divergentes: list[str] = []
        ilegiveis = [f"{e.nome}: {e.erro}" for e in inv.externos if e.erro]
        fontes = [_cadastrar(ctx, p, inv, c, divergentes) for c in inv.contas.values()]
        conn.commit()
        ids = {f["chave"]: f["fonte_id"] for f in fontes}

        ler = _a_ler(conn, ctx.caso.pasta, inv, p)
        total = sum(e.tamanho for e in ler)
        ctx.etapa("Calculando os hashes e preparando o acesso", total)
        lido = lidos = 0
        for e in ler:
            donos = {nome: ids[chave] for nome, chave in _escolhidos(inv, e, p.lidos()).items()}
            # o SHA-256 do externo vale para toda conta que tem algo nele, escolhido ou não
            todas = sorted({ids[c.chave] for c in inv.contas.values() if any(i.externo == e.nome for i in c.internos)})
            marcas = ",".join("?" * len(todas))
            cad = conn.execute(
                f"SELECT * FROM fonte_arquivos WHERE zip_nome = ? AND fonte_id IN ({marcas})",
                (e.nome, *todas),
            ).fetchall()
            if any(r["tamanho"] != e.tamanho for r in cad):
                continue  # já registrado como divergente no cadastro
            try:
                sha, indices, ruins = _passada(ctx, e, set(donos), lido, total)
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
            for nome, ix in sorted(indices.items()):
                r = conn.execute(
                    "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (donos[nome], nome)
                ).fetchone()
                if r["sha512"] and r["sha512"] != ix.sha512:
                    divergentes.append(f"{nome}: SHA-512 mudou desde o cadastro")
                    continue
                conn.execute(
                    "UPDATE fonte_arquivos SET sha256 = ?, sha512 = ? WHERE id = ?", (ix.sha256, ix.sha512, r["id"])
                )
                if r["sha512_google"] and r["sha512_google"] != ix.sha512:
                    continue  # divergente do PDF: sem índice, nada se lê dele (listado no fim)
                if nome.lower().endswith(".zip"):
                    acesso.gravar_indice(acesso.caminho_indice(ctx.caso.pasta, ix.sha512), ix)
            conn.commit()  # um zip pronto não se perde se a tarefa for cancelada: rodar de novo continua daí

        ausentes = list(inv.nao_entregues)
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
            conta = inv.contas[f["chave"]]
            depois = {i.nome for i in conta.internos if i.grupo not in p.lidos()}
            adiados = sum(r["zip_nome"] in depois and not r["sha512"] for r in internas)
            querem = {i.externo for i in conta.internos if i.grupo in p.lidos()}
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
        conn.commit()
        for r in resultado:
            r["dados"] = _ler_dados(ctx, r["fonte_id"])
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
            "divergentes": divergentes,
            "ausentes": sorted(set(ausentes)),
            "sem_hash": inv.sem_hash,
            "ilegiveis": ilegiveis,
            "externos_lidos": lidos,
            "bytes_lidos": lido,
            "avisos": inv.avisos,
        }


class ParamsDadosGoogle(BaseModel):
    fonte_id: int | None = Field(default=None, title="Fonte", description="Vazio: todas as fontes do Google do caso.")
    gmail: bool = Field(default=True, title="Gmail", description="Ler também os e-mails (os já lidos são pulados).")
    drive: bool = Field(default=True, title="Drive", description="Ler também o Drive (os zips já lidos são pulados).")
    backup: bool = Field(
        default=True,
        title="Backups de celular",
        description="Ler também os backups de celular (os zips já lidos são pulados).",
    )
    atividade: bool = Field(
        default=True,
        title="Minha Atividade",
        description="Ler também a Minha Atividade e as marcas de exclusão (os zips já lidos são pulados).",
    )
    fotos: bool = Field(
        default=True, title="Google Fotos", description="Ler também o Google Fotos (os zips já lidos são pulados)."
    )


@registrar_operacao
class LerDadosGoogle(Operacao):
    nome = "ler_dados_google"
    titulo = "Ler os dados do retorno do Google"
    descricao = (
        "Lê conta, aparelhos, acessos (com IP), agenda, Gmail, Drive, backups, Minha Atividade e Google Fotos das "
        "fontes do Google já importadas, sem recalcular o retorno inteiro. Refazer atualiza, sem duplicar; o que já "
        "foi lido é pulado."
    )
    Params = ParamsDadosGoogle
    Resultado = resp.ResultadoDadosGoogle

    def rotulo(self, p: ParamsDadosGoogle) -> str:
        return "Ler dados do retorno do Google" + (f" (fonte #{p.fonte_id})" if p.fonte_id else "")

    def validar(self, p: ParamsDadosGoogle, conn: sqlite3.Connection) -> None:
        if p.fonte_id is not None:
            r = conn.execute("SELECT tipo FROM fontes WHERE id = ?", (p.fonte_id,)).fetchone()
            if not r or r["tipo"] != "google_telematico":
                raise ValueError("Esta operação é só para fontes do retorno do Google.")
        elif not conn.execute("SELECT 1 FROM fontes WHERE tipo = 'google_telematico'").fetchone():
            raise ValueError("O caso não tem fonte do retorno do Google. Importe o retorno primeiro.")

    def parcial(self, resultado: dict) -> str | None:
        n = sum(
            len(f["dados"]["recusados"])
            + sum(
                len((f["dados"].get(k) or {}).get("recusados") or [])
                for k in ("gmail", "drive", "backup", "atividade", "fotos")
            )
            for f in resultado["fontes"]
        )
        return f"{n} arquivos não puderam ser lidos: veja o registro da tarefa." if n else None

    def executar(self, ctx: Contexto, p: ParamsDadosGoogle) -> dict:
        sql = "SELECT id, rotulo FROM fontes WHERE tipo = 'google_telematico' AND (? IS NULL OR id = ?) ORDER BY id"
        fontes = [
            {
                "fonte_id": f["id"],
                "rotulo": f["rotulo"],
                "dados": _ler_dados(
                    ctx,
                    f["id"],
                    gmail=p.gmail,
                    drive=p.drive,
                    backup=p.backup,
                    atividade=p.atividade,
                    fotos=p.fotos,
                ),
            }
            for f in ctx.conn.execute(sql, (p.fonte_id, p.fonte_id)).fetchall()
        ]
        if any(f["dados"]["itens"] for f in fontes):
            _cruzar_fontes(ctx)
        return {"fontes": fontes}
