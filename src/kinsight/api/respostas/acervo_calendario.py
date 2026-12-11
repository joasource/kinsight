"""Respostas da página Calendário (``/api/calendario``)."""

from __future__ import annotations

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.acervo_notas import MarcadorAcervo


class CalendarioAcervo(Resposta):
    id: int  # a conversa do calendário
    nome: str
    conta: str
    nota: str | None  # com quem a agenda é compartilhada (Google)
    n: int


class Calendarios(Resposta):
    calendarios: list[CalendarioAcervo]
    primeiro_dia: str | None
    ultimo_dia: str | None


class EventoAcervo(Resposta):
    id: int
    titulo: str
    dia: str | None  # AAAA-MM-DD no fuso do caso (dia inteiro: o dia marcado, sem depender do fuso)
    hora: str | None  # HH:MM do início no fuso do caso; nulo no dia inteiro
    fim_dia: str | None  # último dia, só se o evento passa de um dia
    fim_hora: str | None
    dia_inteiro: bool
    ts_utc: str | None
    local: str | None
    descricao: str
    organizador: str | None
    participantes: list[str]
    repete: str | None
    repete_texto: str | None
    excecao: bool
    meet: str | None
    status: str | None
    apagado: bool
    calendario_id: int
    calendario: str
    conta: str
    origem: list[str]
    relevancia: int | None
    relevancia_ia: int | None
    marcadores: list[str]


class ListaEventos(Resposta):
    itens: list[EventoAcervo]
    total: int
    pagina: int
    limite: int
    marcadores: list[MarcadorAcervo]


class LocalEvento(Resposta):
    calendario: int
    dia: str | None
    item: int | None
