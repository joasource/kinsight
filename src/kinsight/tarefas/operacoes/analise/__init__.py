"""Análise com IA: classificação por LLM, busca semântica, pessoas e entidades, síntese, rede.

A ordem dos imports é a ordem do registro, que é a ordem da lista de operações na interface.
"""

# isort: off
from kinsight.tarefas.operacoes.analise.base import (
    ParamsAnalise,
    _cfg_embeddings,
    _log_janela,
    _plano,
    provedor_da_analise,
)
from kinsight.tarefas.operacoes.analise.llm import AnaliseLLM
from kinsight.tarefas.operacoes.analise.busca import (
    ExtrairIdentificadores,
    IndexarBusca,
    ParamsIdentificadores,
    ParamsIndexacao,
)
from kinsight.tarefas.operacoes.analise.entre_casos import IndexarCruzamento, ParamsIndiceCruzamento
from kinsight.tarefas.operacoes.analise.pessoas import IdentificarPessoas, ParamsIdentificacao
from kinsight.tarefas.operacoes.analise.sintese import SEG_CHAMADA, ParamsSintese, Sintetizar
from kinsight.tarefas.operacoes.analise.rede import ParamsRedeIA, RedeIA, _alvos_rede, _rede_ia
# isort: on

__all__ = [
    "SEG_CHAMADA",
    "AnaliseLLM",
    "ExtrairIdentificadores",
    "IdentificarPessoas",
    "IndexarBusca",
    "IndexarCruzamento",
    "ParamsAnalise",
    "ParamsIdentificacao",
    "ParamsIdentificadores",
    "ParamsIndexacao",
    "ParamsIndiceCruzamento",
    "ParamsRedeIA",
    "ParamsSintese",
    "RedeIA",
    "Sintetizar",
    "_alvos_rede",
    "_cfg_embeddings",
    "_log_janela",
    "_plano",
    "_rede_ia",
    "provedor_da_analise",
]
