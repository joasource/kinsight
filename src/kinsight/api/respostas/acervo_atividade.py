"""Respostas da página Atividade (``/api/atividade``)."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class LugarAtividade(Resposta):
    lat: float
    lon: float


class RegistroAtividade(Resposta):
    id: int
    titulo: str
    trecho: str
    tipo: str
    produto: str
    grupo: str | None
    url: str | None
    dominio: str | None
    vezes: int | None
    lugar: LugarAtividade | None  # lugar CONSULTADO no Maps; não é a localização do aparelho
    ts_utc: str | None
    dia: str | None  # AAAA-MM-DD no fuso do caso; nulo = sem data
    hora: str | None
    apagado: bool
    relevancia: int | None
    relevancia_ia: int | None
    marcadores: list[str]
    conversa_id: int


class ResumoProdutoAtividade(Resposta):
    produto: str
    n: int


class ResumoGrupoAtividade(Resposta):
    grupo: str
    n: int


class MarcadorAtividade(Resposta):
    nome: str
    cor: str


class PaginaAtividade(Resposta):
    itens: list[RegistroAtividade]
    total: int
    pagina: int
    limite: int
    produtos: list[ResumoProdutoAtividade]  # só na primeira página
    grupos: list[ResumoGrupoAtividade]
    escondidos: int  # tirados pelo corte padrão (0 com ``todos``)
    marcadores: list[MarcadorAtividade]


class LocalAtividade(Resposta):
    item: int | None
    produto: str
    dia: str | None
    todos: bool  # o corte padrão esconderia o item: abrir com "mostrar tudo"
