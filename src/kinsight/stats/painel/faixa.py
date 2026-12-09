"""Faixa do caso, no topo de todas as abas (não depende dos filtros)."""

from __future__ import annotations

import sqlite3

from kinsight.query import ativa, principal

from .base import NAO_SISTEMA, _rows


def cabecalho(conn: sqlite3.Connection, cc) -> dict:
    per = conn.execute(
        f"SELECT min(ts_local), max(ts_local), count(*) FROM audios a WHERE {NAO_SISTEMA} "
        f"AND {principal()} AND {ativa()}"
    ).fetchone()
    return {
        "nome": cc.nome,
        "descricao": cc.descricao,
        "orgao": cc.orgao,
        "procedimento": cc.procedimento,
        "responsavel": cc.responsavel,
        "timezone": cc.timezone,
        "inicio": per[0],
        "fim": per[1],
        "itens": per[2],
        "alvos": _rows(
            conn,
            "SELECT id, nome, tipo FROM entidades WHERE alvo = 1 AND estado = 'ativa' ORDER BY nome COLLATE NOCASE",
        ),
        "aparelhos": _rows(
            conn,
            "SELECT ap.id, ap.fonte_id, ap.nome, ap.fabricante, ap.modelo, ap.imei, "
            "ap.extracao_tipo, ap.extracao_inicio, ap.ferramenta, ap.ferramenta_versao, "
            f"ap.examinador FROM aparelhos ap WHERE {ativa('ap.fonte_id')} ORDER BY ap.id",
        ),
        "fontes": _rows(
            conn,
            "SELECT id, tipo, rotulo, itens, importado_em, importado_por, atualizado_em "
            "FROM fontes WHERE fora_em IS NULL ORDER BY id",
        ),
        # fontes deixadas fora do caso pelo analista (o painel não as considera; ver kinsight.fontes_ativas)
        "fontes_fora": _rows(
            conn, "SELECT id, tipo, rotulo, itens, fora_em FROM fontes WHERE fora_em IS NOT NULL ORDER BY id"
        ),
        "ultima_importacao": conn.execute("SELECT max(coalesce(atualizado_em, importado_em)) FROM fontes").fetchone()[
            0
        ],
    }
