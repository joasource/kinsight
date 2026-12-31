"""Registro do que o cruzamento leu. Cada caso consultado ganha uma linha, com o identificador comum da consulta e
**só o que saiu dele**: a auditoria do caso viaja no pacote, então nunca cita outro caso nem valor pesquisado que não
existe ali. A lista completa fica na auditoria da instância, que só o admin vê."""

from __future__ import annotations

import json
import sqlite3
import uuid

from kinsight.casos import Caso, CasoErro
from kinsight.db import audit, connect
from kinsight.rede.montagem import impressao_atual, reancorar


class AuditoriaErro(CasoErro):
    """O caso não aceitou o registro agora."""


def no_caso(caso: Caso, usuario: str, acao: str, detalhes: dict, ip: str | None = None) -> None:
    """Grava na auditoria do caso sem migrá-lo e sem jogar fora o cache da rede."""
    if not caso.db_path.is_file():  # connect() criaria um banco vazio no lugar
        raise AuditoriaErro(f"Banco do caso {caso.slug} não encontrado.")
    try:
        conn = connect(caso.db_path)
        try:
            antes = impressao_atual(conn)
            audit(conn, usuario, acao, caso.slug, json.dumps(detalhes, ensure_ascii=False), ip)
            reancorar(conn, antes)
        finally:
            conn.close()
    except sqlite3.OperationalError as e:
        # sem registro, nada é entregue
        raise AuditoriaErro(f"Não foi possível registrar a auditoria do caso {caso.slug} (ocupado gravando?).") from e


def registrar(
    inst: sqlite3.Connection,
    usuario: str,
    acao: str,
    por_caso: list[tuple[Caso, dict]],
    completo: dict,
    *,
    extra: dict | None = None,
    ip: str | None = None,
) -> str:
    """``por_caso``: os detalhes de cada caso; ``completo``: os da instância. ``extra`` vai nos dois (token do MCP)."""
    uid = uuid.uuid4().hex
    base = {"consulta": uid, **(extra or {})}
    for caso, detalhes in por_caso:
        no_caso(caso, usuario, acao, base | detalhes, ip)
    casos = [c.slug for c, _ in por_caso]
    audit(inst, usuario, acao, None, json.dumps(base | {"casos": casos} | completo, ensure_ascii=False), ip)
    return uid
