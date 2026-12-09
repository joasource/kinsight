"""Painel do caso: o que as abas têm em comum (filtros, linhas, durações e nomes de conversa)."""

from __future__ import annotations

import sqlite3

from kinsight.ingest.paths import format_phone
from kinsight.query import Filtros

# Itens que não são comunicação (avisos do aplicativo) não entram nos volumes.
NAO_SISTEMA = "coalesce(a.tipo, '') != 'sistema'"
APAGADO = "(a.deleted = 1 OR a.carved = 1)"


def _w(f: Filtros | None, tz: str) -> tuple[str, list]:
    return (f or Filtros()).sql(tz)


def _rows(conn: sqlite3.Connection, sql: str, p: list | tuple = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, p)]


def _segundos(hms: str | None) -> int:
    """'00:07:41' → 461 (duração das ligações, como vem da extração)."""
    if not hms:
        return 0
    try:
        partes = [int(x) for x in str(hms).split(":")]
    except ValueError:
        return 0
    s = 0
    for x in partes:
        s = s * 60 + x
    return s


def _nome_conv(r: dict) -> str:
    if (r.get("jid") or "").startswith("ligacao-grupo:"):
        return "Ligação em grupo"
    return (
        r.get("rotulo")
        or r.get("nome")
        or r.get("nome_fonte")
        or format_phone(r.get("numero"))
        or (r.get("jid") or "?").split("@")[0]
    )
