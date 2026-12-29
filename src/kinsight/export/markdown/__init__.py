"""Pacote de markdown do caso para outra IA generativa: seleção, formato, geração e modelos salvos."""

from __future__ import annotations

from .formato import CONTEUDOS, cabecalho_item, escapar, hora_local, item_markdown
from .modelos import apagar as apagar_modelo
from .modelos import listar as listar_modelos
from .modelos import salvar as salvar_modelo
from .pacote import PREFIXO, VERSAO_FORMATO, gerar, listar, particionar, pasta_pacote, previa, zipar
from .selecao import (
    ACERVOS,
    TIPOS_ITEM,
    ParamsMarkdown,
    conversas_selecionaveis,
    ids_da_conversa,
    itens_da_conversa,
    resumo_selecao,
)

__all__ = [
    "ACERVOS",
    "CONTEUDOS",
    "PREFIXO",
    "TIPOS_ITEM",
    "VERSAO_FORMATO",
    "ParamsMarkdown",
    "apagar_modelo",
    "cabecalho_item",
    "conversas_selecionaveis",
    "escapar",
    "gerar",
    "hora_local",
    "ids_da_conversa",
    "item_markdown",
    "itens_da_conversa",
    "listar",
    "listar_modelos",
    "particionar",
    "pasta_pacote",
    "previa",
    "resumo_selecao",
    "salvar_modelo",
    "zipar",
]
