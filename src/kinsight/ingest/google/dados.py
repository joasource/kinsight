"""Lê os dados pequenos de uma fonte do Google: conta, aparelhos, localização, Waze, período da quebra, acessos
(tabela ``acessos_conta``) e agenda (itens). Reler atualiza no lugar, sem duplicar."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath
from zoneinfo import ZoneInfo

from kinsight.db import now_iso, transaction
from kinsight.ingest.apple.itens import fechar_itens
from kinsight.ingest.google import agenda, aparelhos, conta, leitura, resumo
from kinsight.ingest.google.gravador import GravadorGoogle
from kinsight.ingest.google.nomes import CADASTRO, analisar_interno, grupo_do_produto

# zip interno de outro produto até este tamanho é aberto só pelo ExportSummary (período da quebra)
_SO_RESUMO = 8 * 1024 * 1024


@dataclass
class ResultadoDados:
    conta: bool = False
    aparelhos: int = 0
    acessos: int = 0  # na fonte, depois da leitura
    acessos_novos: int = 0
    eventos: int = 0
    itens: int = 0
    recusados: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class _Lido:
    contas: list[dict] = field(default_factory=list)
    acessos: list[tuple[int, list[conta.Acesso]]] = field(default_factory=list)  # (arquivo_id, linhas)
    fichas: list[dict] = field(default_factory=list)
    localizacao: dict | None = None
    waze: dict | None = None
    periodos: dict[str, dict] = field(default_factory=dict)
    agendas: list[tuple[sqlite3.Row, str, bytes]] = field(default_factory=list)  # (zip, membro do ics, bytes)
    assinantes: dict[str, set[str]] = field(default_factory=dict)  # pasta da agenda → IDs de conta


def _periodo(lido: _Lido, produto: str, recurso: str, r: dict) -> None:
    chave = f"{produto}.{recurso}"
    antes = lido.periodos.get(chave)
    if antes:  # várias partes ou vários aparelhos: o período que cobre todos
        for k, escolhe in (("inicio", min), ("fim", max)):
            v = [x[k] for x in (antes, r) if x.get(k)]
            if v:
                r = r | {k: escolhe(v)}
    lido.periodos[chave] = r


def _ler_arquivo(lido: _Lido, linha: sqlite3.Row, res: ResultadoDados) -> None:
    d = analisar_interno(linha["zip_nome"])
    # Dos outros produtos só o resumo: um HTML enorme ao lado (Play Store, por exemplo) não pode recusar o zip.
    inteiro = d.produto == "Waze" or d.produto == "Calendar" or grupo_do_produto(d.produto) == CADASTRO
    quer = None if inteiro else lambda m: m.lower().endswith(".exportsummary.txt")
    for membro, dados in leitura.membros(linha, quer):
        nome = PurePosixPath(membro).name
        baixo = nome.lower()
        try:
            if baixo.endswith(".exportsummary.txt"):
                if r := resumo.ler_export_summary(dados):
                    _periodo(lido, d.produto, d.recurso or "", r)
            elif d.produto == "GoogleAccount" and baixo.endswith(".html"):
                c = conta.ler_subscriber(dados)
                if c.conta:
                    lido.contas.append(c.conta)
                lido.acessos.append((linha["id"], c.acessos))
                res.avisos += [f"{linha['zip_nome']}: {a}" for a in c.avisos]
            elif d.aparelho and baixo.endswith(".html"):
                if f := aparelhos.ler_ficha(dados):
                    lido.fichas.append(f | {"zip": linha["zip_nome"]})
                else:
                    res.avisos.append(f"{linha['zip_nome']}: ficha de aparelho sem Android ID legível")
            elif d.produto == "Timeline" and baixo == "settings.json":
                lido.localizacao = aparelhos.ler_timeline(dados)
            elif d.produto == "Waze" and baixo.endswith(".csv"):
                lido.waze = (lido.waze or {}) | resumo.ler_waze(dados)
            elif d.produto == "Calendar" and baixo.endswith(".ics"):
                lido.agendas.append((linha, membro, dados))
            elif d.produto == "Calendar" and baixo == "subscribers.json":
                pasta = str(PurePosixPath(membro).parent)
                lido.assinantes.setdefault(pasta, set()).update(agenda.ler_assinantes(dados))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            res.avisos.append(f"{linha['zip_nome']}: {membro} não lido ({e})")


def _quer(linha: sqlite3.Row) -> bool:
    """Cadastrais sempre; agenda só se a importação a conferiu ("Demais dados"); dos outros pequenos já conferidos, o
    ExportSummary."""
    d = analisar_interno(linha["zip_nome"])
    if not d:
        return False
    if d.produto == "Waze":
        return linha["zip_nome"].lower().endswith(".csv")
    if not linha["zip_nome"].lower().endswith(".zip"):
        return False
    if grupo_do_produto(d.produto) == CADASTRO:
        return True
    if not linha["sha512"]:
        return False
    return d.produto == "Calendar" or (linha["tamanho"] or 0) <= _SO_RESUMO


def _gravar_acessos(conn, fonte_id: int, conta_id: int, lido: _Lido) -> int:
    antes = conn.total_changes
    for arquivo_id, acessos in lido.acessos:
        vistos: Counter = Counter()
        linhas = []
        for a in acessos:
            vistos[a] += 1
            epoch = int(datetime.fromisoformat(a.ts_utc).timestamp())
            linhas.append(
                (
                    fonte_id,
                    conta_id,
                    arquivo_id,
                    a.ts_utc,
                    epoch,
                    a.tipo,
                    a.tipo_original,
                    a.ip,
                    a.android_id,
                    a.idfv,
                    a.user_agent,
                    vistos[a],
                )
            )
        conn.executemany(
            "INSERT INTO acessos_conta(fonte_id, conta_id, arquivo_id, ts_utc, ts_epoch, tipo, tipo_original, ip, "
            "android_id, idfv, user_agent, ocorrencia) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            linhas,
        )
    return conn.total_changes - antes


def _contas_do_caso(conn: sqlite3.Connection) -> dict[str, str]:
    """ID da conta Google → e-mail, das fontes do caso."""
    return {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT json_extract(parametros, '$.gaia'), json_extract(parametros, '$.email') FROM fontes "
            "WHERE tipo = 'google_telematico' AND json_extract(parametros, '$.gaia') IS NOT NULL ORDER BY id"
        )
    }


def _gravar_agenda(
    conn,
    g: GravadorGoogle,
    gaia: str | None,
    lido: _Lido,
    res: ResultadoDados,
    *,
    calcular_hashes: bool = False,
) -> None:
    conhecidas = _contas_do_caso(conn)
    vistos: set[tuple] = set()
    for linha, membro, dados in lido.agendas:
        texto = dados.decode("utf-8-sig", errors="replace")
        pasta = str(PurePosixPath(membro).parent)
        calendario = agenda.nome_do_calendario(texto) or PurePosixPath(pasta).name or "Agenda"
        outros = sorted(lido.assinantes.get(pasta, set()) - {gaia})
        notas = None
        if outros:
            nomes = [f"conta Google {i}" + (f" ({conhecidas[i]})" if i in conhecidas else "") for i in outros]
            notas = "Compartilhada com: " + ", ".join(nomes)
        eventos = agenda.ler_agenda(texto, g.tz)
        if not eventos:
            continue
        conversa = g.conversa(f"calendario:{calendario}", f"Calendário — {calendario}", app="calendario", notas=notas)
        sha = hashlib.sha256(dados).hexdigest().upper()
        md5 = hashlib.md5(dados, usedforsecurity=False).hexdigest().upper() if calcular_hashes else None
        for n, e in enumerate(eventos, 1):
            ev = e.ev
            excecao = e.excecao_de.strftime("%Y-%m-%dT%H:%M:%SZ") if e.excecao_de else None
            if ev.uid:  # a mesma agenda em duas partes da exportação não vira dois itens
                chave = (calendario, ev.uid, excecao)
                if chave in vistos:
                    continue
                vistos.add(chave)
            titulo = ev.titulo or "(evento sem título)"
            partes = [titulo]
            if ev.local:
                partes.append(f"Local: {ev.local}")
            if ev.descricao:
                partes.append(ev.descricao)
            # o identificador pelo evento, não pela posição, para a releitura de outra parte atualizar o mesmo item
            ident = f"{ev.uid}@{excecao or ''}" if ev.uid else str(n)
            g.item(
                origem_id=f"{linha['zip_nome']}:{membro}#{ident}",
                zip_nome=linha["zip_nome"],
                membro=membro,
                tipo="texto",
                app="calendario",
                conversa_id=conversa,
                nome=titulo,
                texto="\n".join(partes),
                ts=ev.inicio,
                ts_fonte="agendado",
                remetente=ev.organizador,
                sha256=sha,
                md5=md5,
                tamanho=len(dados),
                msg_uid=f"{ev.uid}@{excecao}" if excecao else ev.uid,
                status_msg=ev.status,
                detalhes={
                    "calendario": calendario,
                    "fim": ev.fim.strftime("%Y-%m-%dT%H:%M:%SZ") if ev.fim else None,
                    "dia_inteiro": ev.dia_inteiro or None,
                    "local": ev.local,
                    "organizador": ev.organizador,
                    "participantes": ev.participantes,
                    "repete": ev.repete,
                    "excecao_de": excecao,
                    "ocorrencias_excluidas": e.excluidas,
                    "meet": e.meet,
                    "anexos_citados": e.anexos,
                    "criado": ev.criado,
                    "alterado": ev.alterado,
                    "origem": [{"arquivo": f"{linha['zip_nome']} › {membro}", "tabela": None, "offset": None}],
                },
            )
            res.eventos += 1


def ler_dados(
    conn: sqlite3.Connection,
    fonte_id: int,
    *,
    tz: ZoneInfo,
    gap_min: int,
    calcular_hashes: bool = False,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> ResultadoDados:
    """Tudo numa transação (cancelar desfaz; rodar de novo atualiza). Não cruza fontes: quem chama decide."""
    fonte = conn.execute("SELECT * FROM fontes WHERE id = ? AND tipo = 'google_telematico'", (fonte_id,)).fetchone()
    if fonte is None:
        raise ValueError(f"A fonte #{fonte_id} não é um retorno do Google.")
    par = json.loads(fonte["parametros"] or "{}")
    linhas = [
        r
        for r in conn.execute(
            "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NOT NULL ORDER BY zip_nome",
            (fonte_id,),
        )
        if _quer(r)
    ]
    res = ResultadoDados()
    lido = _Lido()
    for n, linha in enumerate(linhas):
        if progresso:
            progresso(n, len(linhas), linha["zip_nome"])
        try:
            _ler_arquivo(lido, linha, res)
        except leitura.Recusado as e:
            res.recusados.append(str(e))
            if log:
                log(f"Não lido: {e}", "aviso")

    with transaction(conn):
        dados_conta = conta.unir_contas(lido.contas)
        if dados_conta:
            par["conta"] = dados_conta
            res.conta = True
        if lido.fichas or lido.localizacao:
            lista, localizacao = aparelhos.unir(lido.fichas, lido.localizacao)
            if lista:
                par["aparelhos"] = lista
            if localizacao:
                par["localizacao"] = localizacao
        if lido.waze:
            par["waze"] = lido.waze
        if lido.periodos:
            par["periodos"] = {k: lido.periodos[k] for k in sorted(lido.periodos)}
        res.aparelhos = len(par.get("aparelhos") or [])

        info = par.get("conta") or {}
        email = par.get("email") or ""
        g = GravadorGoogle(conn, fonte_id, str(par.get("gaia") or ""), {"apple_id": email}, tz)
        g.conta_info = {"ds_id": par.get("gaia"), "nome": info.get("nome")}
        res.acessos_novos = _gravar_acessos(conn, fonte_id, g.conta_id(), lido)
        res.acessos = conn.execute("SELECT count(*) FROM acessos_conta WHERE fonte_id = ?", (fonte_id,)).fetchone()[0]
        _gravar_agenda(conn, g, par.get("gaia"), lido, res, calcular_hashes=calcular_hashes)

        par["dados_lidos"] = {"em": now_iso(), "recusados": res.recusados, "avisos": res.avisos}
        conn.execute(
            "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
            (json.dumps(par, ensure_ascii=False), now_iso(), fonte_id),
        )
        fechar_itens(conn, fonte_id, res, gap_min)
    return res
