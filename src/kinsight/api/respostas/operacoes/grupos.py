"""Fotos e backup: importar depois e mover os zips."""

from __future__ import annotations

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.operacoes.apple import ItensApple


class ZipGrupo(Resposta):
    nome: str
    tamanho: int
    situacao: str  # novo | cadastrado | divergente | ausente | ilegivel


class PreviaGrupo(Resposta):
    fonte_id: int
    grupo: str
    pasta: str
    valido: bool
    zips: list[ZipGrupo]
    tamanho: int  # a ler
    vazao_bps: int | None
    segundos: int | None
    espaco_extra_bytes: int  # sempre 0: lê no lugar
    avisos: list[str]


class ResultadoGrupo(Resposta):
    fonte_id: int
    grupo: str
    pasta: str
    estado: str | None
    zips: int
    divergentes: list[str]
    itens: ItensApple | None  # None quando não havia o que ler
    avisos: list[str]


class ZipMover(Resposta):
    nome: str
    tamanho: int
    origem: str
    ja_no_destino: bool  # mesmo nome e tamanho: não copia, só confere o SHA-256


class PreviaMover(Resposta):
    fonte_id: int
    grupo: str
    destino: str
    valido: bool
    zips: list[ZipMover]
    tamanho: int
    livre: int
    problemas: list[str]


class ResultadoMover(Resposta):
    fonte_id: int
    grupo: str
    destino: str
    zips: int
    tamanho: int
    apagados: int  # zips removidos da origem
    avisos: list[str]
