"""Caso portátil: o caso (conversas, mídias, busca…) num pacote que abre em qualquer navegador, sem servidor.

Projeto e decisões: ``docs/caso-portatil.md``. O visualizador (React, em ``web/src/portatil``) é compilado num só
script clássico por ``npm run build`` e copiado para cada pacote; as conversas são lidas pelo leitor de
``export/leitor`` em modo fragmentado."""

from __future__ import annotations

from . import predefinicoes
from .conversas import BLOCO_ITENS
from .escrita import VERSAO_FORMATO, zipar
from .estimativa import previa
from .geracao import PREFIXO, gerar, listar, pasta_pacote
from .modulos import MODULOS, POR_CHAVE, Modulo, escolhidos
from .selecao import conversas_do_caso

__all__ = [
    "BLOCO_ITENS",
    "MODULOS",
    "POR_CHAVE",
    "PREFIXO",
    "VERSAO_FORMATO",
    "Modulo",
    "conversas_do_caso",
    "escolhidos",
    "gerar",
    "listar",
    "pasta_pacote",
    "predefinicoes",
    "previa",
    "zipar",
]
