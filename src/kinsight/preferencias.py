"""Personalização da interface: preferências de exibição por usuário e por tipo de aparelho.

Camadas, da menos para a mais específica (a interface junta nesta ordem; ``web/src/lib/preferencias.ts``):
padrão do código → padrão da instalação → do usuário → do aparelho (``pc`` ou ``celular``). Chave travada pelo
admin fica com o valor da instalação; o que o usuário mandar nela é ignorado e o que ele já tinha fica guardado.

Cada camada guarda só o que muda, como objeto de chaves pontuadas (``{"aparencia.tema": "claro"}``). O servidor
não conhece as chaves: confere só a forma, e a interface ignora o que não reconhece (chave de versão antiga).
Não entra na auditoria: muda só a exibição, nunca dados, provas ou relatórios.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from kinsight.db import get_meta, now_iso, set_meta, transaction

ESCOPOS = ("usuario", "pc", "celular")
MAX_BYTES = 64 * 1024
MAX_CHAVES = 500
_CHAVE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_-]+){1,4}$")


class PreferenciaInvalida(ValueError):
    pass


def _valor_ok(v: Any) -> bool:
    if v is None or isinstance(v, bool | int | float | str):
        return not isinstance(v, str) or len(v) <= 2000
    if isinstance(v, list):
        return len(v) <= 200 and all(isinstance(x, str | int | float | bool) for x in v)
    return False


def validar(dados: Any) -> dict[str, Any]:
    if not isinstance(dados, dict):
        raise PreferenciaInvalida("As preferências devem ser um objeto.")
    if len(dados) > MAX_CHAVES:
        raise PreferenciaInvalida(f"Preferências demais (máximo {MAX_CHAVES}).")
    for k, v in dados.items():
        if not isinstance(k, str) or not _CHAVE.match(k):
            raise PreferenciaInvalida(f"Chave inválida: {k!r}")
        if not _valor_ok(v):
            raise PreferenciaInvalida(f"Valor inválido em {k}.")
    if len(json.dumps(dados, ensure_ascii=False).encode()) > MAX_BYTES:
        raise PreferenciaInvalida("Preferências grandes demais.")
    return dados


def _meta_json(conn: sqlite3.Connection, chave: str, vazio: Any) -> Any:
    try:
        v = json.loads(get_meta(conn, chave) or "null")
    except ValueError:
        return vazio
    return v if isinstance(v, type(vazio)) else vazio


def instalacao(conn: sqlite3.Connection) -> dict[str, Any]:
    return _meta_json(conn, "preferencias_instalacao", {})


def travas(conn: sqlite3.Connection) -> list[str]:
    return [t for t in _meta_json(conn, "preferencias_travas", []) if isinstance(t, str)]


def ler(conn: sqlite3.Connection, usuario_id: int) -> dict[str, Any]:
    """Todas as camadas que vêm do servidor, separadas (a interface escolhe o aparelho e junta)."""
    escopos: dict[str, dict[str, Any]] = {e: {} for e in ESCOPOS}
    for r in conn.execute("SELECT escopo, dados FROM preferencias WHERE usuario_id = ?", (usuario_id,)):
        try:
            d = json.loads(r["dados"])
        except ValueError:
            continue
        if isinstance(d, dict):
            escopos[r["escopo"]] = d
    return {"instalacao": instalacao(conn), "travas": travas(conn), **escopos}


def gravar(conn: sqlite3.Connection, usuario_id: int, escopo: str, dados: Any) -> dict[str, Any]:
    """Substitui a camada ``escopo`` do usuário (vazia apaga a linha). Devolve o que ficou gravado."""
    if escopo not in ESCOPOS:
        raise PreferenciaInvalida(f"Escopo inválido: {escopo}")
    presas = set(travas(conn))
    dados = {k: v for k, v in validar(dados).items() if k not in presas}
    # Chave travada: fica o que estava gravado (volta a valer se o admin destravar), não o que chegou.
    row = conn.execute(
        "SELECT dados FROM preferencias WHERE usuario_id = ? AND escopo = ?", (usuario_id, escopo)
    ).fetchone()
    try:
        antes = json.loads(row["dados"]) if row else {}
    except ValueError:
        antes = {}
    if isinstance(antes, dict):
        dados |= {k: v for k, v in antes.items() if k in presas}
    with transaction(conn):
        if dados:
            conn.execute(
                "INSERT INTO preferencias(usuario_id, escopo, dados, atualizado_em) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(usuario_id, escopo) DO UPDATE SET dados = excluded.dados, "
                "atualizado_em = excluded.atualizado_em",
                (usuario_id, escopo, json.dumps(dados, ensure_ascii=False), now_iso()),
            )
        else:
            conn.execute("DELETE FROM preferencias WHERE usuario_id = ? AND escopo = ?", (usuario_id, escopo))
    return dados


def gravar_instalacao(conn: sqlite3.Connection, dados: Any, travas_: Any) -> dict[str, Any]:
    """Substitui o padrão da instalação e as travas (só o admin; a rota confere). Vale para todos os usuários."""
    dados = validar(dados)
    if not isinstance(travas_, list) or len(travas_) > MAX_CHAVES:
        raise PreferenciaInvalida("As travas devem ser uma lista de chaves.")
    for t in travas_:
        if not isinstance(t, str) or not _CHAVE.match(t):
            raise PreferenciaInvalida(f"Trava inválida: {t!r}")
    travas_ = sorted(set(travas_))
    with transaction(conn):
        set_meta(conn, "preferencias_instalacao", json.dumps(dados, ensure_ascii=False))
        set_meta(conn, "preferencias_travas", json.dumps(travas_))
    return {"instalacao": dados, "travas": travas_}


def zerar(conn: sqlite3.Connection, chaves: Any) -> int:
    """Tira as ``chaves`` das camadas de todos os usuários (e aparelhos): voltam a ver o padrão da instalação.
    Devolve quantos usuários tinham alguma delas."""
    if not isinstance(chaves, list) or not chaves or not all(isinstance(k, str) and _CHAVE.match(k) for k in chaves):
        raise PreferenciaInvalida("Informe as chaves a zerar.")
    alvo = set(chaves)
    usuarios: set[int] = set()
    with transaction(conn):
        for r in conn.execute("SELECT usuario_id, escopo, dados FROM preferencias").fetchall():
            try:
                d = json.loads(r["dados"])
            except ValueError:
                continue
            if not isinstance(d, dict) or not alvo & d.keys():
                continue
            usuarios.add(r["usuario_id"])
            resto = {k: v for k, v in d.items() if k not in alvo}
            if resto:
                conn.execute(
                    "UPDATE preferencias SET dados = ?, atualizado_em = ? WHERE usuario_id = ? AND escopo = ?",
                    (json.dumps(resto, ensure_ascii=False), now_iso(), r["usuario_id"], r["escopo"]),
                )
            else:
                conn.execute(
                    "DELETE FROM preferencias WHERE usuario_id = ? AND escopo = ?", (r["usuario_id"], r["escopo"])
                )
    return len(usuarios)
