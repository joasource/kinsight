"""Respostas de /api/momento (o que aconteceu no mesmo momento, em todos os aparelhos)."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.google import Acesso, LoginGoogle
from kinsight.api.respostas.itens import AudioItem


class ItemMomento(AudioItem):
    delta: int  # segundos em relação ao centro (negativo = antes)
    horario_aproximado: bool  # data do arquivo, não da mensagem


class ResumoMomento(Resposta):
    itens: int
    fontes: int
    conversas: int
    ligacoes: int
    apagados: int


class Momento(Resposta):
    centro_id: int | None
    centro_ts: int | None  # epoch UTC; nulo = item sem horário
    centro_local: str | None  # no fuso do caso
    centro_aproximado: bool
    de_local: str | None
    ate_local: str | None
    antes: int  # minutos
    depois: int
    aproximados: bool  # se os de horário aproximado entraram
    total: int
    cortado: bool
    resumo: ResumoMomento
    itens: list[ItemMomento]
    acessos: list[Acesso]  # acessos às contas Google no intervalo (à parte dos itens)
    total_acessos: int
    # últimos acessos do cadastro da conta Google no intervalo (sem IP: fora de ``acessos``); o portátil não tem
    logins_google: list[LoginGoogle] | None = None


class UnidadeMomento(Resposta):
    id: int  # fonte ou conversa (ver ``unidade``)
    rotulo: str
    itens: int | None  # pico: itens no bloco; apagadas: quantos apagados
    normal: float | None  # pico: o normal daquele dia da semana e hora
    horas: float | None  # silêncio: quanto durou
    item_id: int  # onde abrir a conversa: pico = 1º do bloco; silêncio = último antes da pausa; apagadas = 1º apagado
    conversa_id: int | None


class MomentoForaDoPadrao(Resposta):
    tipo: Literal["pico", "silencio", "apagadas"]
    inicio_ts: int
    inicio_local: str
    fim_local: str
    item_id: int  # de onde abrir "No mesmo momento"
    unidades: list[UnidadeMomento]
    forca: float  # para ordenar: quanto foge do normal


class MomentosForaDoPadrao(Resposta):
    unidade: Literal["fonte", "conversa"]  # caso de uma fonte só: as conversas maiores
    unidades: int
    pico: list[MomentoForaDoPadrao]
    silencio: list[MomentoForaDoPadrao]
    apagadas: list[MomentoForaDoPadrao]
