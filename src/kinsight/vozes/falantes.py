"""Quem fala em cada áudio, pela voz (leitura): um áudio, ou vários de uma vez.

Fica à parte do ``__init__`` do pacote, que já é grande. Só importa ``sqlite3``: quem precisa saber o falante de um
áudio (pedidos à IA, relatório, MCP) importa daqui sem puxar o resto das vozes.
"""

from __future__ import annotations

import sqlite3


def falante(conn: sqlite3.Connection, audio_id: int) -> dict | None:
    r = conn.execute(
        """SELECT v.id, v.rotulo, v.estado, v.entidade_id, e.nome AS entidade, va.similaridade, va.fixo
                        FROM voz_audios va JOIN vozes v ON v.id = va.voz_id
                        LEFT JOIN entidades e ON e.id = v.entidade_id WHERE va.audio_id = ?""",
        (audio_id,),
    ).fetchone()
    return dict(r) if r else None


def falantes(conn: sqlite3.Connection, audio_ids: list[int]) -> dict[int, dict]:
    """Voz de cada áudio que tem uma, em lote: ``{voz_id, rotulo, pessoa}``.

    ``pessoa`` só vem preenchida quando o analista confirmou a voz (``estado = 'confirmada'``) e a pessoa existe:
    é a única regra que transforma um agrupamento por semelhança de voz em nome. Voz sem confirmação sai só com o
    rótulo ("Voz 12"), que é pista. Áudio sem voz não aparece no resultado."""
    out: dict[int, dict] = {}
    for i in range(0, len(audio_ids), 900):
        parte = audio_ids[i : i + 900]
        for r in conn.execute(
            f"""
            SELECT va.audio_id, v.id AS voz_id, v.rotulo,
                   CASE WHEN v.estado = 'confirmada' THEN e.nome END AS pessoa
            FROM voz_audios va JOIN vozes v ON v.id = va.voz_id LEFT JOIN entidades e ON e.id = v.entidade_id
            WHERE va.audio_id IN ({",".join("?" * len(parte))})""",
            parte,
        ):
            out[r["audio_id"]] = {"voz_id": r["voz_id"], "rotulo": r["rotulo"], "pessoa": r["pessoa"]}
    return out


def falantes_confirmados(conn: sqlite3.Connection, audio_ids: list[int]) -> dict[int, str]:
    """Pessoa (confirmada pelo analista) de cada áudio, pela voz. Só isto sai desta página."""
    return {a: f["pessoa"] for a, f in falantes(conn, audio_ids).items() if f["pessoa"]}
