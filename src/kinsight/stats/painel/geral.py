"""Aba Visão geral."""

from __future__ import annotations

import sqlite3

from kinsight.query import BASE_FROM, Filtros
from kinsight.stats import rajadas

from .base import APAGADO, NAO_SISTEMA, _nome_conv, _rows, _segundos, _w


def _por_tipo(conn: sqlite3.Connection, where: str, p: list) -> list[dict]:
    tipos = _rows(
        conn,
        f"""
        SELECT a.tipo, count(*) AS n, sum({APAGADO}) AS apagados, sum(coalesce(a.encaminhada, 0)) AS encaminhados,
               coalesce(sum(a.duracao), 0) AS segundos
        {BASE_FROM} WHERE {where} GROUP BY a.tipo ORDER BY n DESC""",
        p,
    )
    lig = next((t for t in tipos if t["tipo"] == "ligacao"), None)
    if lig:
        lig["segundos"] = sum(
            _segundos(r[0])
            for r in conn.execute(
                f"SELECT json_extract(a.detalhes, '$.duracao') {BASE_FROM} WHERE {where} AND a.tipo = 'ligacao'", p
            )
        )
    return tipos


def visao_geral(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> dict:
    where, p = _w(f, tz)
    r = conn.execute(
        f"""
        SELECT count(*) AS itens,
               count(DISTINCT CASE WHEN coalesce(a.app, '') != 'aparelho' THEN a.conversa_id END) AS conversas,
               count(DISTINCT CASE WHEN coalesce(a.app, '') != 'aparelho' THEN a.conta_id END) AS contas,
               min(a.ts_local) AS inicio, max(a.ts_local) AS fim,
               sum({APAGADO}) AS apagados,
               sum(coalesce(a.encaminhada, 0)) AS encaminhados,
               sum(l.audio_id IS NOT NULL) AS analisados,
               sum(l.relevancia >= 2) AS relevantes,
               sum(l.relevancia = 3 AND l.triagem IS NULL) AS graves_pendentes,
               sum(coalesce(r.verificado, 0)) AS verificados,
               sum(a.hash_ok = 0) AS hash_divergente,
               sum(a.n_ocorrencias > 1) AS repetidos
        {BASE_FROM} WHERE {where} AND {NAO_SISTEMA}""",
        p,
    ).fetchone()
    # Filtro sem itens: as somas do SQL saem nulas; aqui são zero (início e fim seguem nulos).
    resumo = {k: v if k in ("inicio", "fim") else v or 0 for k, v in dict(r).items()}
    resumo["anexos_divergentes"] = conn.execute(
        f"SELECT count(*) FROM anexos x WHERE x.hash_ok = 0 AND x.audio_id IN (SELECT a.id {BASE_FROM} WHERE {where})",
        p,
    ).fetchone()[0]
    resumo["fios_abertos"] = conn.execute(
        "SELECT count(*) FROM fios WHERE situacao = 'aberto' AND estado IN ('pendente', 'acompanhar')"
    ).fetchone()[0]

    atividade = _rows(
        conn,
        f"""
        SELECT substr(a.ts_local, 1, 10) AS dia, a.tipo, count(*) AS n
        {BASE_FROM} WHERE {where} AND {NAO_SISTEMA} AND a.ts_local IS NOT NULL GROUP BY dia, a.tipo ORDER BY dia""",
        p,
    )
    marcos = _rows(
        conn,
        f"""
        SELECT substr(a.ts_local, 1, 10) AS dia, count(*) AS n, sum(ft.valor_num) AS valor,
               sum(ft.estado = 'confirmado') AS confirmados
        {BASE_FROM} JOIN fatos ft ON ft.audio_id = a.id
        WHERE {where} AND ft.estado != 'descartado' AND a.ts_local IS NOT NULL GROUP BY dia""",
        p,
    )

    destaques = _rows(
        conn,
        f"""
        SELECT a.id, a.tipo, a.ts_local, l.relevancia, l.resumo, l.triagem, a.conversa_id,
               c.rotulo, c.nome, c.numero, c.jid, nfc.nome_fonte
        {BASE_FROM} WHERE {where} AND l.relevancia >= 3 AND coalesce(l.triagem, '') != 'descartado'
        ORDER BY a.ts_epoch DESC LIMIT 10""",
        p,
    )
    for d in destaques:
        d["conversa"] = _nome_conv(d)
    fatos = _rows(
        conn,
        f"""
        SELECT ft.id, ft.tipo, ft.descricao, ft.valor, ft.valor_num, ft.estado, ft.audio_id, a.ts_local
        {BASE_FROM} JOIN fatos ft ON ft.audio_id = a.id
        WHERE {where} AND ft.estado != 'descartado' AND ft.valor_num IS NOT NULL
        ORDER BY ft.valor_num DESC LIMIT 5""",
        p,
    )
    fios = _rows(
        conn,
        """
        SELECT fi.id, fi.texto, fi.conversa_id, fi.audio_inicio, fi.atualizado_em, c.rotulo, c.nome, c.numero, c.jid
        FROM fios fi LEFT JOIN conversas c ON c.id = fi.conversa_id
        WHERE fi.estado = 'acompanhar' ORDER BY fi.atualizado_em DESC LIMIT 5""",
    )
    for d in fios:
        d["conversa"] = _nome_conv(d)
    return {
        "resumo": resumo,
        "por_tipo": _por_tipo(conn, where, p),
        "atividade": atividade,
        "marcos": marcos,
        "picos": rajadas(conn, tz, f)[:10],
        "destaques": destaques,
        "fatos": fatos,
        "fios": fios,
    }
