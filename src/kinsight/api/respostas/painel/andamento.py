"""Aba Andamento da análise."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import (
    StatusExtracao,
    StatusTranscricao,
    TipoExtracao,
)
from kinsight.api.respostas.processamento import SituacaoEtapas

from .comum import Numero


class Funil(Resposta):
    itens: int
    com_texto: int
    classificados: int
    triados: int
    confirmados: int
    em_fatos_confirmados: int


class StatusContado(Resposta):
    status: StatusTranscricao | None
    n: int


class ExtracoesContadas(Resposta):
    tipo: TipoExtracao
    status: StatusExtracao | Literal["sem_arquivo"]
    n: int
    confianca: Numero | None


class ModeloUsado(Resposta):
    modelo: str
    provedor: str
    remoto: int | None
    n: int


class UsoIa(Resposta):
    analises: int
    remotas: int | None
    tokens_entrada: int
    tokens_saida: int
    custo_usd: Numero | None
    segundos: Numero
    segundos_transcricao: Numero
    segundos_midia: Numero
    modelos: list[ModeloUsado]


class FaixaContada(Resposta):
    faixa: str
    n: int


class Distribuicoes(Resposta):
    duracao: list[FaixaContada]
    confianca: list[FaixaContada]


class ProducaoAnalista(Resposta):
    usuario: str
    verificados: int | None = None
    triados: int | None = None
    fatos: int | None = None
    fios: int | None = None
    identificacoes: int | None = None
    dossies: int | None = None


class PainelAndamento(Resposta):
    funil: Funil
    pendencias: SituacaoEtapas
    status_transcricao: list[StatusContado]
    extracoes: list[ExtracoesContadas]
    ia: UsoIa
    distribuicoes: Distribuicoes
    equipe: list[ProducaoAnalista] | None = None  # só para administradores


# ─── Integridade e custódia ──────────────────────────────────────────────────
