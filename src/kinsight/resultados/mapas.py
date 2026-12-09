"""Chaves naturais do pacote → ids do banco de destino (itens, anexos e conversas)."""

from __future__ import annotations

import sqlite3

from kinsight.resultados.base import _CHAVE_ITEM


class _Mapas:
    """Chaves naturais → ids do banco de destino."""

    def __init__(self, conn: sqlite3.Connection):
        self.itens: dict[tuple[str, str], int] = {}
        for r in conn.execute(
            f"""SELECT f.sha256, {_CHAVE_ITEM}, a.id FROM audios a JOIN fontes f ON f.id = a.fonte_id
                WHERE f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL ORDER BY f.id, a.id"""
        ):
            self.itens.setdefault((r[0], r[1]), r[2])  # fonte duplicada: vale a de menor id
        self._anexos: dict[tuple[int, int], tuple[int, str | None]] | None = None
        self._conversas: dict[tuple[str, str], int] | None = None
        self._conn = conn

    def item(self, fonte: str, item: str) -> int | None:
        return self.itens.get((fonte, item))

    def conversa(self, conta: str, jid: str) -> int | None:
        if self._conversas is None:
            self._conversas = {
                (r[0], r[1]): r[2]
                for r in self._conn.execute(
                    "SELECT ct.numero, c.jid, c.id FROM conversas c JOIN contas ct ON ct.id = c.conta_id"
                )
            }
        return self._conversas.get((conta, jid))

    def itens_de(self, chaves) -> list[int]:
        """Chaves (fonte, item) → ids daqui, sem repetir e sem os que não casam."""
        ids = (self.item(k[0], k[1]) for k in chaves or [] if isinstance(k, list) and len(k) == 2)
        return list(dict.fromkeys(i for i in ids if i is not None))

    def anexo(self, fonte: str, item: str, seq: int) -> tuple[int, str | None] | None:
        if self._anexos is None:
            self._anexos = {
                (r[0], r[1]): (r[2], r[3]) for r in self._conn.execute("SELECT audio_id, seq, id, sha256 FROM anexos")
            }
        a = self.item(fonte, item)
        return self._anexos.get((a, seq)) if a is not None else None
