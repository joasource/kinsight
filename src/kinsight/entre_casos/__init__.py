"""Cruzamento entre casos.

Cada caso guarda no próprio ``caso.db`` o índice das suas chaves (``indice``). A comparação (``consulta``) lê os
índices só dos casos que o usuário acessa e que têm autorização registrada (``elegiveis``), pontua a coincidência
(``forca``), busca a prova ao vivo em cada caso (``prova``), respeita ignorados e decisões do analista
(``decisoes``) e deixa registro em cada caso consultado (``auditoria``). ``mensagens`` casa a mesma mensagem em dois
casos e ``planilha`` leva o resultado para um XLSX à parte.
"""

from kinsight.entre_casos.chaves import TIPOS, ler_chave
from kinsight.entre_casos.consulta import cruzar, onde_aparece
from kinsight.entre_casos.elegiveis import situacao_dos_casos
from kinsight.entre_casos.indice import VERSAO, assinatura, montar, situacao
from kinsight.entre_casos.prova import provas

__all__ = [
    "TIPOS",
    "VERSAO",
    "assinatura",
    "cruzar",
    "ler_chave",
    "montar",
    "onde_aparece",
    "provas",
    "situacao",
    "situacao_dos_casos",
]
