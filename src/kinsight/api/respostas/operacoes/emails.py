"""Prévia e resultado de ``montar_fios_email``."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class PreviaFios(Resposta):
    emails: int
    a_ler: int
    so_cabecalho: int


class ResultadoFios(Resposta):
    lidos: int
    divergentes: int
    indisponiveis: int
    fios_mudados: int
