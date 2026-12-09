"""Aba Conteúdo e achados."""

from __future__ import annotations

import sqlite3

from kinsight.query import BASE_FROM, Filtros

from .base import _rows, _w


def conteudo(conn: sqlite3.Connection, tz: str, f: Filtros | None, cc) -> dict:
    where, p = _w(f, tz)
    sub = f"SELECT a.id {BASE_FROM} WHERE {where}"
    descr = {c.chave: c.descricao for c in cc.categorias}
    cats: dict[str, dict] = {}
    for r in conn.execute(
        f"""
            SELECT lc.categoria, l.relevancia, coalesce(l.triagem, 'pendente') AS triagem, count(*) AS n
            FROM llm_item_categorias lc JOIN llm_itens l ON l.audio_id = lc.audio_id
            WHERE lc.audio_id IN ({sub}) GROUP BY 1, 2, 3""",
        p,
    ):
        d = cats.setdefault(
            r["categoria"],
            {
                "categoria": r["categoria"],
                "descricao": descr.get(r["categoria"]),
                "n": 0,
                "relevancia": [0, 0, 0, 0],
                "triagem": {},
            },
        )
        d["n"] += r["n"]
        d["relevancia"][max(0, min(3, r["relevancia"]))] += r["n"]
        d["triagem"][r["triagem"]] = d["triagem"].get(r["triagem"], 0) + r["n"]
    categorias = sorted(cats.values(), key=lambda d: -d["n"])

    no_tempo = _rows(
        conn,
        f"""
        SELECT lc.categoria, substr(a.ts_local, 1, 7) AS mes, count(*) AS n
        FROM llm_item_categorias lc JOIN llm_itens l ON l.audio_id = lc.audio_id JOIN audios a ON a.id = lc.audio_id
        WHERE lc.audio_id IN ({sub}) AND l.relevancia >= 1 AND a.ts_local IS NOT NULL GROUP BY 1, 2""",
        p,
    )

    fatos = _rows(
        conn,
        f"""
        SELECT ft.tipo, ft.estado, count(*) AS n, sum(ft.valor_num) AS valor
        FROM fatos ft WHERE ft.audio_id IN ({sub}) GROUP BY 1, 2""",
        p,
    )
    temas = _rows(conn, "SELECT id, nome, descricao, n_audios, coesao FROM temas ORDER BY n_audios DESC LIMIT 12")
    dossies = conn.execute("""
        SELECT count(*) AS gerados, sum(revisado_por IS NOT NULL) AS revisados FROM dossies""").fetchone()
    from kinsight.processamento import _sintese

    sint = _sintese(conn, None)(None)
    relevancia = _rows(
        conn,
        f"""
        SELECT l.relevancia, count(*) AS n {BASE_FROM} WHERE {where} AND l.audio_id IS NOT NULL GROUP BY 1""",
        p,
    )
    triagem = _rows(
        conn,
        f"""
        SELECT coalesce(l.triagem, 'pendente') AS triagem, count(*) AS n {BASE_FROM}
        WHERE {where} AND l.relevancia >= 2 GROUP BY 1""",
        p,
    )
    return {
        "categorias": categorias,
        "no_tempo": no_tempo,
        "fatos": fatos,
        "temas": temas,
        "dossies": {
            "gerados": dossies[0],
            "revisados": dossies[1] or 0,
            "conversas": sint["conversas"],
            "pendentes": sint["pendentes"],
            "desatualizados": sint["desatualizados"],
        },
        "relevancia": relevancia,
        "triagem": triagem,
    }
