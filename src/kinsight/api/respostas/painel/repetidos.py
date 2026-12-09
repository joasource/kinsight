"""Conteúdo repetido entre conversas."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta

from .comum import Numero


class PadraoRepetido(Resposta):
    id: Literal["lados", "pres", "diss", "rep", "re"]
    motivo: str


class AnexoRepetido(Resposta):
    id: int
    tipo: str
    mime: str | None


class GrupoRepetido(Resposta):
    sha256: str
    item_id: int
    nome: str
    tipo: str
    tamanho: int | None
    duracao: Numero | None
    padroes: list[PadraoRepetido]
    envios: int
    sem_horario: int
    conversas: int
    contas: list[str]
    n_contas: int
    primeiro: str | None
    ultimo: str | None
    origem_remetente: str | None
    origem_conta: str | None
    remetentes: list[str]
    nomes_conversas: list[str]
    relevancia_ia: int | None
    relevancia: int | None
    marcadores: list[str]
    ids: list[int]
    trecho: str | None
    anexo: AnexoRepetido | None


class ContagensRepetidos(Resposta):
    todos: int
    lados: int
    pres: int
    diss: int
    rep: int
    re: int
    tipos: list[str]


class Repetidos(Resposta):
    total: int
    contagens: ContagensRepetidos
    grupos: list[GrupoRepetido]


class RegistroEnvio(Resposta):
    item_id: int
    conta: str | None
    direcao: Literal["enviada", "recebida"] | None


class EnvioRepetido(Resposta):
    quando: str | None
    horario_da_mensagem: bool
    remetente: str | None
    conversa: str | None
    registros: list[RegistroEnvio]


class OcorrenciasRepetido(Resposta):
    grupo: GrupoRepetido
    linha: list[EnvioRepetido]
