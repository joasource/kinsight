"""Personalização da interface."""

from __future__ import annotations

from typing import Any

from kinsight.api.respostas import Resposta

Camada = dict[str, Any]


class Preferencias(Resposta):
    instalacao: Camada
    travas: list[str]
    usuario: Camada
    pc: Camada
    celular: Camada


class PreferenciasGravadas(Resposta):
    dados: Camada


class PadraoInstalacao(Resposta):
    instalacao: Camada
    travas: list[str]


class Zeradas(Resposta):
    usuarios: int
