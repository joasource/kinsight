"""Respostas da página Fotos (``/api/fotos-acervo``). O nome ``fotos.py`` e ``/api/fotos`` são das fotos de perfil."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class ContaFotos(Resposta):
    id: int | None
    app: str
    origem: str
    rotulo: str
    n: int


class AlbumFotos(Resposta):
    nome: str
    n: int


class FiltrosFotos(Resposta):
    contas: list[ContaFotos]
    albuns: list[AlbumFotos]
    total: int
    com_gps: int
    com_lugar: int
    live: int
    apagadas: int
    videos: int


class FotoAcervo(Resposta):
    id: int
    nome: str
    tipo: str
    origem: str
    conta: str
    ts_utc: str | None
    mes: str | None  # AAAA-MM no fuso do caso; nulo = sem data
    anexo_id: int | None  # o arquivo da miniatura; nulo = sem arquivo no caso
    live: bool
    gps: bool  # coordenada gravada no arquivo (só o Google Fotos)
    lugar_reconhecido: bool  # palpite do Google pelo conteúdo da imagem: NÃO é localização
    apagado: bool
    relevancia: int | None
    relevancia_ia: int | None
    marcadores: list[str]
    conversa_id: int


class MesFotos(Resposta):
    mes: str | None
    n: int


class MarcadorFotos(Resposta):
    nome: str
    cor: str


class PaginaFotos(Resposta):
    itens: list[FotoAcervo]
    total: int
    pagina: int
    limite: int
    meses: list[MesFotos]  # só na primeira página; nas outras, vazio
    marcadores: list[MarcadorFotos]


class LocalFotos(Resposta):
    item: int | None
    origem: str
    conta: int | None
