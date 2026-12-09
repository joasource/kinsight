"""Usuário logado, casos e configuração do caso."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict, Field

from kinsight import casos
from kinsight.api.respostas import Resposta

Papel = Literal["admin", "usuario"]
NivelAcesso = Literal["leitura", "escrita"]


class Usuario(Resposta):
    id: int
    login: str
    nome: str | None
    papel: Papel


class ConfigCaso(casos.ConfigCaso):
    """A configuração gravada sai sempre completa (``model_dump``): na resposta, nenhum campo é opcional."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class _CasoPublico(Resposta):
    id: int
    slug: str
    nome: str
    descricao: str | None
    pasta: str
    arquivado: bool
    criado_em: str
    criado_por: str | None


class Caso(_CasoPublico):
    """Um caso na lista de casos, com o nível de acesso de quem pediu."""

    disponivel: bool
    itens: int | None
    fontes: int | None
    config: ConfigCaso | None = None  # ausente se o banco do caso não abriu (versão antiga, migra ao abrir)
    acesso: NivelAcesso


class CasoSelecionado(_CasoPublico):
    """O caso selecionado, com a configuração e o esquema JSON do formulário dela."""

    acesso: NivelAcesso
    config: ConfigCaso
    schema_: dict[str, Any] = Field(alias="schema")  # "schema" colide com método do pydantic


class ConfigSalva(Resposta):
    config: ConfigCaso
    reprocessar: list[str]
