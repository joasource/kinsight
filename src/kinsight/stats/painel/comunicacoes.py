"""Aba Comunicação."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict

from kinsight.query import BASE_FROM, Filtros
from kinsight.stats import top_conversas

from .base import NAO_SISTEMA, _nome_conv, _rows, _segundos, _w


def comunicacao(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> dict:
    where, p = _w(f, tz)
    conversas = top_conversas(conn, tz, f, 15)
    if conversas:
        ids = [c["id"] for c in conversas]
        extra = {
            r["conversa_id"]: dict(r)
            for r in conn.execute(
                f"""
            SELECT a.conversa_id, avg(l.relevancia) AS rel_media, sum(l.relevancia >= 2) AS relevantes,
                   group_concat(DISTINCT a.tipo) AS tipos
            {BASE_FROM} WHERE {where} AND a.conversa_id IN ({",".join("?" * len(ids))}) GROUP BY 1""",
                [*p, *ids],
            )
        }
        for c in conversas:
            c |= {k: v for k, v in extra.get(c["id"], {}).items() if k != "conversa_id"}

    lig = defaultdict(lambda: {"n": 0, "segundos": 0})
    por_contato: dict[int, dict] = {}
    video = 0
    for r in conn.execute(
        f"""
            SELECT a.conversa_id, c.rotulo, c.nome, c.numero, c.jid, nfc.nome_fonte, a.detalhes
            {BASE_FROM} WHERE {where} AND a.tipo = 'ligacao'""",
        p,
    ):
        d = json.loads(r["detalhes"] or "{}")
        seg = _segundos(d.get("duracao"))
        direcao = {"Outgoing": "feita", "Incoming": "recebida"}.get(d.get("direcao") or "", "outra")
        situ = d.get("situacao") or ""
        resultado = (
            "atendida"
            if situ == "Established"
            else "perdida"
            if situ == "Missed"
            else "recusada"
            if situ == "Rejected"
            else "nao_completada"
        )
        lig[f"{direcao}|{resultado}"]["n"] += 1
        lig[f"{direcao}|{resultado}"]["segundos"] += seg
        video += bool(d.get("video"))
        pc = por_contato.setdefault(
            r["conversa_id"],
            {
                "conversa_id": r["conversa_id"],
                "conversa": _nome_conv(dict(r)),
                "n": 0,
                "segundos": 0,
                "feitas": 0,
                "recebidas": 0,
            },
        )
        pc["n"] += 1
        pc["segundos"] += seg
        pc["feitas" if direcao == "feita" else "recebidas"] += direcao != "outra"
    ligacoes = {
        "resumo": [{"direcao": k.split("|")[0], "resultado": k.split("|")[1], **v} for k, v in lig.items()],
        "video": video,
        "contatos": sorted(por_contato.values(), key=lambda d: (-d["segundos"], -d["n"]))[:12],
    }
    uf = _rows(
        conn,
        f"""
        SELECT c.uf, count(*) AS n, count(DISTINCT c.id) AS conversas {BASE_FROM}
        WHERE {where} AND {NAO_SISTEMA} AND c.uf IS NOT NULL GROUP BY 1 ORDER BY 2 DESC""",
        p,
    )
    tipos_conversa = _rows(
        conn,
        f"""
        SELECT c.tipo, count(*) AS n, count(DISTINCT c.id) AS conversas {BASE_FROM}
        WHERE {where} AND {NAO_SISTEMA} GROUP BY 1 ORDER BY 2 DESC""",
        p,
    )
    apps = _rows(
        conn,
        f"""
        SELECT coalesce(a.app, 'whatsapp') AS app, count(*) AS n {BASE_FROM}
        WHERE {where} AND {NAO_SISTEMA} GROUP BY 1 ORDER BY 2 DESC""",
        p,
    )
    return {"conversas": conversas, "ligacoes": ligacoes, "uf": uf, "tipos_conversa": tipos_conversa, "apps": apps}
