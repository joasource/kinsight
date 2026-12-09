"""Modelos de resposta da API: o contrato que a interface web consome (web/openapi.json → schema.d.ts).

Um módulo por domínio, com os mesmos nomes dos tipos da interface (``web/src/api/types.ts``). Cada rota declara o
seu com ``@router.get(..., **contrato(X))``.

Em produção o modelo só documenta: a rota devolve o dict que montou, pelo caminho rápido do FastAPI. Validar cada
resposta custava caro nas rotas grandes (numa conversa de milhares de itens, parte visível do tempo). Nos testes
(``KINSIGHT_CONTRATO_ESTRITO=1``, ligado no conftest) o modelo vira ``response_model`` de verdade, com
``exclude_unset`` (o JSON sai igual ao montado) e campo extra proibido: resposta fora do contrato vira erro 500.

Convenção dos campos:

- ``x: T`` — sempre presente;
- ``x: T | None`` (sem padrão) — sempre presente, pode ser nulo;
- ``x: T | None = None`` — só em parte das respostas (a interface o vê como opcional).

"""

from __future__ import annotations

import json
import os
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, PlainSerializer, TypeAdapter

ESTRITO = os.environ.get("KINSIGHT_CONTRATO_ESTRITO") == "1"


def contrato(modelo: Any) -> dict[str, Any]:
    """Argumentos do decorador da rota: documenta o modelo da resposta (e o valida nos testes)."""
    if ESTRITO:
        return {"response_model": modelo, "response_model_exclude_unset": True}
    return {"responses": {200: {"model": modelo}}}


def conferir(modelo: Any, dados: Any) -> None:
    """Nos testes, confere ``dados`` (como sairiam em JSON) com o modelo, para o que não passa por rota com
    ``contrato`` (prévia e resultado de operação); em produção, nada."""
    if ESTRITO and modelo is not None:
        TypeAdapter(modelo).validate_python(json.loads(json.dumps(dados, ensure_ascii=False, default=str)))


def _sem_additional(esquema: dict[str, Any]) -> None:
    esquema.pop("additionalProperties", None)  # o contrato publicado não depende do modo estrito


class Resposta(BaseModel):
    model_config = ConfigDict(extra="forbid" if ESTRITO else "ignore", json_schema_extra=_sem_additional)


# Chave de contagem por coluna que pode ser NULL (ex.: ``app``): sai "null" no JSON, como no json.dumps.
Chave = Annotated[str | None, PlainSerializer(lambda v: "null" if v is None else v, return_type=str)]
Contagem = dict[Chave, int]


class Ok(Resposta):
    ok: bool
