"""Cruzamento entre casos.

Cada caso guarda no próprio ``caso.db`` o índice das suas chaves (``indice``). Comparar os índices dos casos
permitidos é etapa posterior.
"""

from kinsight.entre_casos.indice import VERSAO, assinatura, montar, situacao

__all__ = ["VERSAO", "assinatura", "montar", "situacao"]
