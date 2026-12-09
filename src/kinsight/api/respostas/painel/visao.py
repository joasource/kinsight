"""Aba Visão geral."""

from __future__ import annotations

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import (
    TipoItem,
    TriagemEstado,
)
from kinsight.api.respostas.sintese import EstadoFato, TipoFato

from .comum import Numero, _ColunasConversa


class ResumoVisao(Resposta):
    itens: int
    conversas: int
    contas: int
    inicio: str | None
    fim: str | None
    apagados: int
    encaminhados: int
    analisados: int
    relevantes: int
    graves_pendentes: int
    verificados: int
    hash_divergente: int
    repetidos: int
    anexos_divergentes: int
    fios_abertos: int


class PorTipoItem(Resposta):
    tipo: TipoItem
    n: int
    apagados: int | None
    encaminhados: int
    segundos: Numero  # ligações: a duração informada pela extração


class AtividadeDia(Resposta):
    dia: str
    tipo: TipoItem
    n: int


class MarcoDia(Resposta):
    dia: str
    n: int
    valor: Numero | None
    confirmados: int


class Pico(Resposta):
    """Dia de volume anormal (z-score sobre a média dos dias ativos)."""

    dia: str
    n: int
    conversas: int
    z: Numero
    categoria: str | None = None  # aba Tempo: a categoria mais frequente do dia


class DestaqueVisao(_ColunasConversa):
    id: int
    tipo: TipoItem
    ts_local: str | None
    relevancia: int
    resumo: str | None
    triagem: TriagemEstado | None
    conversa_id: int
    nome_fonte: str | None


class FatoVisao(Resposta):
    id: int
    tipo: TipoFato
    descricao: str
    valor: str | None
    valor_num: Numero | None
    estado: EstadoFato
    audio_id: int
    ts_local: str | None


class FioVisao(_ColunasConversa):
    id: int
    texto: str
    conversa_id: int
    audio_inicio: int | None
    atualizado_em: str


class PainelVisao(Resposta):
    resumo: ResumoVisao
    por_tipo: list[PorTipoItem]
    atividade: list[AtividadeDia]
    marcos: list[MarcoDia]  # dias com fatos (valor somado)
    picos: list[Pico]
    destaques: list[DestaqueVisao]
    fatos: list[FatoVisao]  # os de maior valor
    fios: list[FioVisao]  # a acompanhar


# ─── Pessoas e alvos ─────────────────────────────────────────────────────────
