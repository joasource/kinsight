"""Respostas da página Arquivos (``/api/arquivos``). O nome ``arquivos.py`` já é das fotos de perfil."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class RaizArquivos(Resposta):
    id: str
    app: str
    origem: str
    rotulo: str
    n: int
    tamanho: int
    apagados: int


class RaizesArquivos(Resposta):
    raizes: list[RaizArquivos]


class SubpastaArquivos(Resposta):
    nome: str
    caminho: str
    n: int  # arquivos dentro dela, subpastas inclusive
    tamanho: int


class ArquivoAcervo(Resposta):
    id: int
    nome: str
    ext: str | None
    tipo: str
    tamanho: int | None
    ts_utc: str | None
    sha256: str | None
    apagado: bool
    compartilhado: bool  # só o Drive do Google informa
    relevancia: int | None
    relevancia_ia: int | None
    marcadores: list[str]
    caminho: str  # a pasta do arquivo (na busca, de onde ele é)
    conversa_id: int


class MarcadorArquivos(Resposta):
    nome: str
    cor: str


class PastaArquivos(Resposta):
    raiz: str
    caminho: str
    pastas: list[SubpastaArquivos]
    itens: list[ArquivoAcervo]
    total: int
    pagina: int
    limite: int
    busca: bool
    marcadores: list[MarcadorArquivos]


class LocalArquivos(Resposta):
    raiz: str
    caminho: str
    item: int | None
