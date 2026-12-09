"""Aba Comunicação."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import (
    TipoConversa,
)

from .comum import Numero, _ConversaNomeada


class ConversaComunicacao(Resposta):
    id: int
    jid: str
    tipo: TipoConversa
    numero: str | None
    rotulo: str | None
    conta: str | None
    conta_rotulo: str | None
    nome_fonte: str | None
    conta_nome: str | None
    n: int
    seg: Numero | None
    inicio: str | None
    fim: str | None
    telefone: str | None
    rel_media: Numero | None
    relevantes: int | None
    tipos: str | None  # tipos de item, separados por vírgula


class LigacoesResumo(Resposta):
    direcao: Literal["feita", "recebida", "outra"]
    resultado: Literal["atendida", "perdida", "recusada", "nao_completada"]
    n: int
    segundos: int


class LigacoesContato(_ConversaNomeada):
    conversa_id: int
    n: int
    segundos: int
    feitas: int
    recebidas: int


class Ligacoes(Resposta):
    resumo: list[LigacoesResumo]
    video: int
    contatos: list[LigacoesContato]


class UfContada(Resposta):
    uf: str
    n: int
    conversas: int


class TipoConversaContado(Resposta):
    tipo: TipoConversa
    n: int
    conversas: int


class AppContado(Resposta):
    app: str
    n: int


class PainelComunicacao(Resposta):
    conversas: list[ConversaComunicacao]
    ligacoes: Ligacoes
    uf: list[UfContada]
    tipos_conversa: list[TipoConversaContado]
    apps: list[AppContado]


# ─── Andamento da análise ────────────────────────────────────────────────────
