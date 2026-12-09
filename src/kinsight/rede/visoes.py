"""Visões salvas da rede de vínculos: o recorte e a posição dos nós, para reabrir a mesma figura.

O estado é o que a página Rede precisa para remontar a figura (filtros da barra, camadas, mínimo de itens, foco
numa pessoa, cor por tipo ou comunidade, comunidade destacada); as posições são as coordenadas dos nós no
momento em que a visão foi salva. São escolhas de análise: ficam no caso, sem auditoria.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight.db import now_iso

_COLUNAS = "id, nome, descricao, estado, autor, criada_em, alterada_em"


class VisaoNaoEncontrada(LookupError):
    pass


def _linha(row: sqlite3.Row, posicoes: bool) -> dict:
    d = {k: row[k] for k in ("id", "nome", "descricao", "autor", "criada_em", "alterada_em")}
    d["estado"] = json.loads(row["estado"])
    if posicoes:
        d["posicoes"] = json.loads(row["posicoes"]) if row["posicoes"] else None
    return d


def listar(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(f"SELECT {_COLUNAS} FROM rede_visoes ORDER BY alterada_em DESC, id DESC").fetchall()
    return [_linha(r, False) for r in rows]


def obter(conn: sqlite3.Connection, visao_id: int) -> dict:
    row = conn.execute(f"SELECT {_COLUNAS}, posicoes FROM rede_visoes WHERE id = ?", (visao_id,)).fetchone()
    if row is None:
        raise VisaoNaoEncontrada(visao_id)
    return _linha(row, True)


def criar(
    conn: sqlite3.Connection,
    nome: str,
    estado: dict,
    posicoes: dict | None,
    descricao: str | None = None,
    autor: str | None = None,
) -> dict:
    agora = now_iso()
    pos = json.dumps(posicoes) if posicoes else None
    with conn:
        vid = conn.execute(
            """INSERT INTO rede_visoes(nome, descricao, estado, posicoes, autor, criada_em, alterada_em)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (nome.strip(), descricao, json.dumps(estado), pos, autor, agora, agora),
        ).lastrowid
    return obter(conn, vid)


def alterar(conn: sqlite3.Connection, visao_id: int, **campos) -> dict:
    """Muda nome, descrição, estado e/ou posições (os que vierem; ``None`` = não mexe)."""
    obter(conn, visao_id)
    sets, valores = [], []
    for k in ("nome", "descricao", "estado", "posicoes"):
        v = campos.get(k)
        if v is None:
            continue
        sets.append(f"{k} = ?")
        valores.append(json.dumps(v) if k in ("estado", "posicoes") else (v.strip() if k == "nome" else v))
    if sets:
        with conn:
            conn.execute(
                f"UPDATE rede_visoes SET {', '.join(sets)}, alterada_em = ? WHERE id = ?",
                (*valores, now_iso(), visao_id),
            )
    return obter(conn, visao_id)


def apagar(conn: sqlite3.Connection, visao_id: int) -> None:
    with conn:
        if conn.execute("DELETE FROM rede_visoes WHERE id = ?", (visao_id,)).rowcount == 0:
            raise VisaoNaoEncontrada(visao_id)
