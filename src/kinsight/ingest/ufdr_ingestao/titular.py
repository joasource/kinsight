"""Ingestão UFDR: itens da conta provisória para a conta do titular."""

from __future__ import annotations

import sqlite3

from kinsight.ingest.ufdr import (
    telefone_do_id,
)


def unificar_titular(conn: sqlite3.Connection, fonte_id: int, aparelho_id: str) -> int:
    """Leva para a conta do titular os itens que a fonte gravou numa conta provisória — titular sem número
    (``<app>:aparelho:<IMEI>``) ou identificado só por um código interno (o iPhone marca SMS com o UUID do chip) —
    quando o aplicativo tem um único titular com número nesta fonte. Devolve quantos itens mudaram de conta."""
    contas = conn.execute(
        "SELECT DISTINCT ct.id, ct.numero, ct.app FROM contas ct JOIN audios a ON a.conta_id = ct.id "
        "WHERE a.fonte_id = ?",
        (fonte_id,),
    ).fetchall()
    movidos = 0
    for grupo in (("whatsapp",), ("telefone", "sms")):

        def com_numero(n: str) -> bool:
            return n.isdigit() if grupo == ("whatsapp",) else n.startswith("tel:")  # noqa: B023

        alvos = [c for c in contas if c[2] in grupo and com_numero(c[1])]
        provisorias = [
            c
            for c in contas
            if c[2] in grupo
            and not com_numero(c[1])
            and (
                c[1] == f"{c[2]}:aparelho:{aparelho_id}"
                or (grupo != ("whatsapp",) and telefone_do_id(c[1].split(":", 1)[1]) is None)
            )
        ]
        if len(alvos) != 1 or not provisorias:
            continue
        alvo = alvos[0][0]
        nota = "Titular não identificado pelo relatório nestes registros: atribuído ao único titular do aplicativo"
        for prov, _numero, _app in provisorias:
            for cid, jid in conn.execute("SELECT id, jid FROM conversas WHERE conta_id = ?", (prov,)).fetchall():
                destino = conn.execute(
                    "SELECT id FROM conversas WHERE conta_id = ? AND jid = ?", (alvo, jid)
                ).fetchone()
                if destino and _referencias(conn, "conversa_id", cid, ("audios", "conversa_membros")):
                    continue  # já analisada (reimportação de fonte antiga): fica onde está
                if destino:
                    movidos += conn.execute(
                        "UPDATE audios SET conversa_id = ?, conta_id = ? WHERE conversa_id = ?", (destino[0], alvo, cid)
                    ).rowcount
                    conn.execute(
                        "INSERT OR IGNORE INTO conversa_membros(conversa_id, identificador, telefone, nome, "
                        "admin, titular, fonte_id) SELECT ?, identificador, telefone, nome, admin, titular, "
                        "fonte_id FROM conversa_membros WHERE conversa_id = ?",
                        (destino[0], cid),
                    )
                    conn.execute("DELETE FROM conversa_membros WHERE conversa_id = ?", (cid,))
                    conn.execute("DELETE FROM conversas WHERE id = ?", (cid,))
                else:
                    conn.execute(
                        "UPDATE conversas SET conta_id = ?, notas = CASE WHEN notas IS NULL THEN ? "
                        "ELSE notas || '; ' || ? END WHERE id = ?",
                        (alvo, nota, nota, cid),
                    )
                    movidos += conn.execute(
                        "UPDATE audios SET conta_id = ? WHERE conversa_id = ?", (alvo, cid)
                    ).rowcount
            if not _referencias(conn, "conta_id", prov):
                conn.execute("DELETE FROM contas WHERE id = ?", (prov,))
    return movidos


def _referencias(conn: sqlite3.Connection, coluna: str, valor: int, ignorar: tuple[str, ...] = ()) -> bool:
    """Alguma tabela do caso (fora as ignoradas) ainda aponta para ``valor`` pela coluna?"""
    for (tabela,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE '%fts%'"):
        if tabela in ignorar:
            continue
        if (
            coluna in {r[1] for r in conn.execute(f"PRAGMA table_info({tabela})")}
            and conn.execute(f"SELECT 1 FROM {tabela} WHERE {coluna} = ? LIMIT 1", (valor,)).fetchone()
        ):
            return True
    return False
