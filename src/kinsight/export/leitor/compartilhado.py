"""Leituras do caso inteiro que se repetem a cada conversa, memorizadas enquanto uma geração em lote as usa.

``conversa()`` e ``lista()`` releem, a cada chamada, tabelas que não mudam de uma conversa para a outra (nomes das
fontes, contas, mapa de fotos de perfil, rótulos dos remetentes). Para uma conversa isso é invisível; para as
milhares de um Caso portátil, as releituras eram a maior parte do tempo da geração. Dentro de ``instantaneo(conn)``
cada leitura é feita uma vez e reaproveitada; fora dele nada muda (cada chamada lê de novo, como sempre). O pacote é
gerado por tarefa exclusiva e só de leitura: o estado do caso não muda no meio, então a saída é a mesma."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TypeVar

T = TypeVar("T")

_ativos: dict[int, dict[str, object]] = {}
_trava = threading.Lock()


@contextmanager
def instantaneo(conn: sqlite3.Connection) -> Iterator[None]:
    """Dentro do bloco, ``compartilhar(conn, ...)`` lê cada coisa uma só vez. Não aninha: o mais externo vale."""
    with _trava:
        dono = id(conn) not in _ativos
        if dono:
            _ativos[id(conn)] = {}
    try:
        yield
    finally:
        if dono:
            with _trava:
                _ativos.pop(id(conn), None)


def compartilhar(conn: sqlite3.Connection, chave: str, ler: Callable[[], T]) -> T:
    """O valor de ``ler()`` — reaproveitado se há um ``instantaneo`` ativo nesta conexão, lido na hora se não há.
    Quem recebe não deve alterar o resultado (ele é o mesmo objeto nas chamadas seguintes)."""
    memoria = _ativos.get(id(conn))
    if memoria is None:
        return ler()
    if chave not in memoria:
        memoria[chave] = ler()
    return memoria[chave]  # type: ignore[return-value]
