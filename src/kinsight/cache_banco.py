"""Guardar em memória o que só muda quando o banco do caso muda (contagens que varrem a tabela de itens inteira)."""

from __future__ import annotations

import copy
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Callable


class CacheBanco:
    def __init__(self, maximo: int = 8):
        self.maximo = maximo
        self._dados: OrderedDict[tuple, object] = OrderedDict()
        self._trava = threading.Lock()

    def guardado(self, conn: sqlite3.Connection, args: tuple, calcular: Callable[[sqlite3.Connection], object]):
        """O resultado de ``calcular`` enquanto o banco não muda. Sem impressão (banco em memória) ou dentro de uma
        transação aberta (gravações que a impressão não vê), calcula sempre."""
        from kinsight.rede.montagem import _impressao

        impressao = None if conn.in_transaction else _impressao(conn)
        if impressao is None:
            return calcular(conn)
        chave = (impressao, args)
        with self._trava:
            if chave in self._dados:
                self._dados.move_to_end(chave)
                return copy.deepcopy(self._dados[chave])
        valor = calcular(conn)
        with self._trava:
            self._dados[chave] = valor
            while len(self._dados) > self.maximo:
                self._dados.popitem(last=False)
        return copy.deepcopy(valor)
