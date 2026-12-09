"""Prévia e resultado da exportação do conteúdo bruto de contas (``tarefas.operacoes.manutencao``)."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class ContaPrevista(Resposta):
    chave: str
    email: str
    arquivos: int
    bytes: int
    zips_externos: int


class PreviaContasBrutas(Resposta):
    contas: list[ContaPrevista]
    bytes: int
    destino: str
    livre: int  # no disco do destino


class ContaExportada(Resposta):
    chave: str
    email: str
    arquivo: str
    sha256: str
    tamanho: int
    arquivos: int
    nao_conferem: list[str]
    sem_hash: int


class ResultadoContasBrutas(Resposta):
    destino: str
    contas: list[ContaExportada]
