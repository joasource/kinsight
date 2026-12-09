"""Aba Linha do tempo."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import (
    TipoItem,
)

from .comum import _ColunasConversa
from .visao import Pico


class CalorTipo(Resposta):
    tipo: TipoItem
    dia: int  # 0 = domingo
    hora: int
    n: int


class Lacuna(Resposta):
    de: str
    ate: str
    dias: int


class CoberturaFonte(Resposta):
    fonte_id: int
    tipo: str
    rotulo: str | None
    inicio: str
    fim: str
    dias_ativos: int
    lacunas: list[Lacuna]  # 7 dias ou mais sem itens


class ApagadosMes(Resposta):
    mes: str
    tipo: TipoItem
    n: int


class ApagadosConversa(_ColunasConversa):
    id: int
    nome_fonte: str | None
    total: int
    apagados: int


class DirecaoMes(Resposta):
    mes: str
    enviados: int | None
    recebidos: int | None


class ExclusaoNaLinhaDoTempo(Resposta):
    fonte_id: int
    rotulo: str | None
    dia: str
    quantas: int  # registros distintos
    linhas: int | None = None  # linhas no arquivo do Google; ausente em leitura antiga
    de: str | None
    ate: str | None


class PainelTempo(Resposta):
    calor: list[CalorTipo]
    picos: list[Pico]
    cobertura: list[CoberturaFonte]
    apagados_mes: list[ApagadosMes]
    apagados_conversas: list[ApagadosConversa]
    direcao: list[DirecaoMes]
    faixas: dict[Literal["madrugada", "manha", "tarde", "noite"], int]
    exclusoes_massa: list[ExclusaoNaLinhaDoTempo]  # contas Google que apagaram muita atividade num dia


# ─── Dinheiro ────────────────────────────────────────────────────────────────
