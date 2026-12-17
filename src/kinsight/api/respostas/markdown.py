"""Pacote de markdown para IA: opções da tela, conversas selecionáveis, modelos salvos e pacotes já gerados."""

from __future__ import annotations

from typing import Any

from kinsight.api.respostas import Resposta


class OpcaoMarkdown(Resposta):
    valor: str
    rotulo: str


class ContaMarkdown(Resposta):
    id: int
    rotulo: str


class FonteMarkdown(Resposta):
    id: int
    rotulo: str


class MarcadorMarkdown(Resposta):
    nome: str
    cor: str
    itens: int


class OpcoesMarkdown(Resposta):
    tipos_item: list[OpcaoMarkdown]
    acervos: list[OpcaoMarkdown]
    conteudos: list[OpcaoMarkdown]
    recortes: list[OpcaoMarkdown]
    contas: list[ContaMarkdown]
    fontes: list[FonteMarkdown]
    marcadores: list[MarcadorMarkdown]
    fuso: str
    max_tokens_padrao: int
    autorizacao_registrada: bool


class ConversaMarkdown(Resposta):
    id: int
    nome: str
    tipo: str
    categoria: str  # conversa | emails | arquivos | fotos | notas | calendario | atividade
    conta_id: int | None
    conta: str | None
    fontes: list[int]
    itens: int
    relevantes: int
    inicio: str | None
    fim: str | None


class ListaConversasMarkdown(Resposta):
    itens: list[ConversaMarkdown]


class ParticipanteMarkdown(Resposta):
    id: str
    nome: str
    n: int


class ListaParticipantesMarkdown(Resposta):
    itens: list[ParticipanteMarkdown]


class ModeloMarkdown(Resposta):
    nome: str
    parametros: dict[str, Any]  # os campos de ParamsMarkdown (menos destino e pasta de destino)


class ListaModelosMarkdown(Resposta):
    itens: list[ModeloMarkdown]


class ConteudoPacoteMarkdown(Resposta):
    conversas: int
    itens: int
    arquivos: int
    tokens_estimados: int
    itens_por_tipo: dict[str, int]
    itens_maiores_que_o_limite: int
    dossies: int
    fatos_confirmados: int
    fatos_sugeridos: int


class PacoteMarkdown(Resposta):
    nome: str
    gerado_em: str | None
    gerado_por: str | None
    conteudo: ConteudoPacoteMarkdown | None
    manifesto_sha256: str
    destino: str | None
    bytes: int


class PacotesMarkdown(Resposta):
    itens: list[PacoteMarkdown]
