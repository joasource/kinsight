"""Caso portátil: os ids dos itens que ficaram no pacote, numa tabela temporária (fora do arquivo do caso).

Consultas que precisam "só os itens do pacote" juntam com ela em vez de passar centenas de milhares de ids por
``json_each``."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

TABELA = "portatil_itens"
SELECT_IDS = f"SELECT id FROM temp.{TABELA}"


@contextmanager
def tabela(conn: sqlite3.Connection, itens: list[int]) -> Iterator[str]:
    """Cria ``temp.portatil_itens`` com ``itens`` e devolve o subselect dos ids; some ao sair."""
    conn.execute(f"DROP TABLE IF EXISTS temp.{TABELA}")
    conn.execute(f"CREATE TEMP TABLE {TABELA} (id INTEGER PRIMARY KEY)")
    conn.executemany(f"INSERT INTO temp.{TABELA} VALUES (?)", ((i,) for i in itens))
    try:
        yield SELECT_IDS
    finally:
        conn.execute(f"DROP TABLE IF EXISTS temp.{TABELA}")
        # O INSERT na temporária abre uma transação que ninguém fechava: ela segurava a foto do banco (WAL) e, se outra
        # conexão gravasse no caso nesse meio-tempo, a auditoria final do pacote falhava na hora com "database is
        # locked" (minutos de geração perdidos, sem esperar o timeout).
        conn.commit()
