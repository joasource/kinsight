"""Aba Linha do tempo e comportamento."""

from __future__ import annotations

import sqlite3
from datetime import date
from itertools import pairwise

from kinsight.ingest.google.minha_atividade import exclusoes_em_massa
from kinsight.query import BASE_FROM, Filtros
from kinsight.stats import rajadas

from .base import APAGADO, NAO_SISTEMA, _nome_conv, _rows, _w


def _lacunas(dias: list[str], minimo: int = 7) -> list[dict]:
    out = []
    for a, b in pairwise(dias):
        g = (date.fromisoformat(b) - date.fromisoformat(a)).days - 1
        if g >= minimo:
            out.append({"de": a, "ate": b, "dias": g})
    return out


def tempo(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> dict:
    where, p = _w(f, tz)
    calor = _rows(
        conn,
        f"""
        SELECT a.tipo, CAST(strftime('%w', a.ts_local) AS INTEGER) AS dia, CAST(strftime('%H', a.ts_local) AS INTEGER)
               AS hora, count(*) AS n
        {BASE_FROM} WHERE {where} AND {NAO_SISTEMA} AND a.ts_local IS NOT NULL GROUP BY 1, 2, 3""",
        p,
    )

    picos = rajadas(conn, tz, f)[:15]
    for pc in picos:
        r = conn.execute(
            f"""
            SELECT lc.categoria, count(*) AS n FROM llm_item_categorias lc JOIN llm_itens l ON l.audio_id = lc.audio_id
            WHERE l.relevancia >= 1 AND lc.audio_id IN (SELECT a.id {BASE_FROM} WHERE {where}
              AND substr(a.ts_local, 1, 10) = ?) GROUP BY 1 ORDER BY 2 DESC LIMIT 1""",
            [*p, pc["dia"]],
        ).fetchone()
        pc["categoria"] = r[0] if r else None

    cobertura = []
    for fo in conn.execute("SELECT id, tipo, rotulo FROM fontes ORDER BY id").fetchall():
        dias = [
            r[0]
            for r in conn.execute(
                f"""
            SELECT DISTINCT substr(a.ts_local, 1, 10) {BASE_FROM} WHERE {where} AND a.fonte_id = ?
              AND a.ts_local IS NOT NULL ORDER BY 1""",
                [*p, fo["id"]],
            )
        ]
        if dias:
            cobertura.append(
                {
                    "fonte_id": fo["id"],
                    "tipo": fo["tipo"],
                    "rotulo": fo["rotulo"],
                    "inicio": dias[0],
                    "fim": dias[-1],
                    "dias_ativos": len(dias),
                    "lacunas": _lacunas(dias),
                }
            )

    apagados_mes = _rows(
        conn,
        f"""
        SELECT substr(a.ts_local, 1, 7) AS mes, a.tipo, count(*) AS n
        {BASE_FROM} WHERE {where} AND {APAGADO} AND a.ts_local IS NOT NULL GROUP BY 1, 2 ORDER BY 1""",
        p,
    )
    apagados_conversas = _rows(
        conn,
        f"""
        SELECT c.id, c.rotulo, c.nome, c.numero, c.jid, nfc.nome_fonte, count(*) AS total, sum({APAGADO}) AS apagados
        {BASE_FROM} WHERE {where} AND {NAO_SISTEMA} GROUP BY c.id HAVING apagados > 0
        ORDER BY apagados DESC LIMIT 10""",
        p,
    )
    for d in apagados_conversas:
        d["conversa"] = _nome_conv(d)
    direcao = _rows(
        conn,
        f"""
        SELECT substr(a.ts_local, 1, 7) AS mes, sum(a.de_titular = 1) AS enviados, sum(a.de_titular = 0) AS recebidos
        {BASE_FROM} WHERE {where} AND {NAO_SISTEMA} AND a.ts_local IS NOT NULL GROUP BY 1 ORDER BY 1""",
        p,
    )
    faixas = dict(
        conn.execute(
            f"""
        SELECT CASE WHEN h < 6 THEN 'madrugada' WHEN h < 12 THEN 'manha' WHEN h < 18 THEN 'tarde' ELSE 'noite' END,
               count(*)
        FROM (SELECT CAST(strftime('%H', a.ts_local) AS INTEGER) AS h {BASE_FROM}
              WHERE {where} AND {NAO_SISTEMA} AND a.ts_local IS NOT NULL) GROUP BY 1""",
            p,
        ).fetchall()
    )
    return {
        "calor": calor,
        "picos": picos,
        "cobertura": cobertura,
        "apagados_mes": apagados_mes,
        "apagados_conversas": apagados_conversas,
        "direcao": direcao,
        "faixas": faixas,
        "exclusoes_massa": exclusoes_em_massa(conn, f.fontes_do_recorte() if f else None),
    }
