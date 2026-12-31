"""Respostas da página Atividade do aparelho (``/api/atividade-aparelho``)."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class FonteAtividadeAparelho(Resposta):
    id: int
    nome: str
    n: int  # registros desta fonte
    lido_em: str | None  # nulo = a atividade nunca foi lida desta fonte (importada antes da v47)


class ResumoAtividadeAparelho(Resposta):
    aberturas: int
    energia: int
    notificacoes: int
    conexoes: int
    janelas_rede: int
    redes_wifi: int
    eventos: int
    inicio: str | None  # AAAA-MM-DD no fuso do caso
    fim: str | None
    ultimo_desligamento: str | None


class AppAtividadeAparelho(Resposta):
    app: str
    aberturas: int
    bytes_rx: int | None  # None: o aparelho não informou
    bytes_tx: int | None


class RedeAtividadeAparelho(Resposta):
    app: str | None
    rede: str | None
    modo: str | None
    roaming: bool
    janelas: int
    bytes_rx: int | None  # None: o aparelho não informou
    bytes_tx: int | None


class WifiAtividadeAparelho(Resposta):
    rede: str | None
    seguranca: str | None


class LacunaAtividadeAparelho(Resposta):
    inicio: str
    fim: str
    horas: float
    apos_desligamento: bool  # houve um desligamento dentro do intervalo
    janelas_rede: int  # janelas de tráfego que cruzam o intervalo (aparelho ligado e conectado)
    fonte_id: int | None = None  # de qual aparelho é o intervalo, quando há mais de um


class PainelAtividadeAparelho(Resposta):
    fontes: list[FonteAtividadeAparelho]
    resumo: ResumoAtividadeAparelho
    mapa: list[list[int]]  # 7 dias (seg=0) × 24 horas
    apps: list[AppAtividadeAparelho]
    rede: list[RedeAtividadeAparelho]
    redes_wifi: list[WifiAtividadeAparelho]
    lacunas: list[LacunaAtividadeAparelho]


class EventoAtividadeAparelho(Resposta):
    id: int
    fonte_id: int
    tipo: str
    app: str | None
    origem: str | None
    acao: str | None
    texto: str
    ts_utc: str | None
    dia: str | None  # AAAA-MM-DD no fuso do caso; nulo = sem data
    hora: str | None


class GrupoAtividadeAparelho(Resposta):
    grupo: str
    n: int


class LinhaDoTempoAtividadeAparelho(Resposta):
    eventos: list[EventoAtividadeAparelho]
    total: int
    pagina: int
    limite: int
    grupos: list[GrupoAtividadeAparelho]  # só na primeira página
