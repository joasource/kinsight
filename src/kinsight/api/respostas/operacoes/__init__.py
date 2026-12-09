"""Prévias e resultados das operações (tarefas em segundo plano), um módulo por domínio como em
``kinsight.tarefas.operacoes``.

Cada operação aponta os seus em ``Previa`` (se ``tem_previa``) e ``Resultado``. ``MapaPrevias`` e
``MapaResultados`` reúnem todos, um campo por operação: entram no contrato publicado (web/openapi.json) e dão à
interface o tipo da prévia e do resultado pelo nome da operação (``Schemas["MapaResultados"]["importar_ufdr"]``).
"""

from __future__ import annotations

from functools import cache
from typing import Any

from pydantic import BaseModel, create_model

from kinsight.api.respostas import Resposta


@cache
def mapas() -> tuple[type[BaseModel], type[BaseModel]]:
    """``(MapaPrevias, MapaResultados)``, montados do registro de operações (internas inclusive)."""
    from kinsight.tarefas.base import operacoes_disponiveis

    ops = sorted(operacoes_disponiveis(), key=lambda op: op.nome)
    previas = {op.nome: (op.Previa or dict[str, Any], ...) for op in ops if op.tem_previa}
    resultados = {op.nome: (op.Resultado or dict[str, Any], ...) for op in ops}
    return (
        create_model("MapaPrevias", __base__=Resposta, __module__=__name__, **previas),  # type: ignore[call-overload]
        create_model("MapaResultados", __base__=Resposta, __module__=__name__, **resultados),  # type: ignore[call-overload]
    )
