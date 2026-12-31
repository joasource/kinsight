"""Prévia e resultado de ``montar_fios_email`` e ``completar_anexos_email``."""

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


class PreviaAnexosEmail(Resposta):
    emails: int


class ResultadoAnexosEmail(Resposta):
    lidos: int
    emails_completados: int
    acrescentados: int
    so_listados: int
    divergentes: int
    indisponiveis: int
    indices_divergentes: int
