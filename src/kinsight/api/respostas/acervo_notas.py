"""Respostas da página Notas (``/api/notas``)."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class ContaNotas(Resposta):
    id: int | None
    rotulo: str
    n: int


class ContasNotas(Resposta):
    contas: list[ContaNotas]


class AnexoNota(Resposta):
    id: int
    nome: str | None
    tipo: str
    mime: str | None
    tamanho: int | None
    sha256: str | None
    tem_arquivo: bool


class NotaResumo(Resposta):
    id: int
    titulo: str
    trecho: str
    ts_utc: str | None
    data_aproximada: bool  # a data é a do arquivo no zip, não a da nota
    apagada: bool
    conta_id: int | None
    conta: str
    n_anexos: int
    relevancia: int | None
    relevancia_ia: int | None
    marcadores: list[str]


class NotaCompleta(NotaResumo):
    texto: str
    anexos: list[AnexoNota]
    origem: list[str]
    sha256: str | None
    aviso_data: str | None


class MarcadorAcervo(Resposta):
    nome: str
    cor: str


class ListaNotas(Resposta):
    itens: list[NotaResumo]
    total: int
    pagina: int
    limite: int
    marcadores: list[MarcadorAcervo]


class LocalNota(Resposta):
    item: int | None
    conta: int | None
