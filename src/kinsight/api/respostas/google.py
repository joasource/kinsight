"""Dados do retorno do Google: cruzamentos dos aparelhos, acessos às contas e IPs em comum."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta


class AparelhoEmUfdr(Resposta):
    """Fonte de extração de aparelho com o mesmo IMEI (14 primeiros dígitos)."""

    fonte_id: int
    rotulo: str | None
    modelo: str | None
    imei: str


class ImeiCitado(Resposta):
    valor: str  # para o filtro identificador=imei:<valor>
    itens: int


class OutraConta(Resposta):
    email: str
    fonte_id: int | None  # se essa conta também é fonte do caso


class AparelhoGoogle(Resposta):
    fonte_id: int
    email: str | None
    android_id: str
    modelo: str | None
    mesmo_aparelho: list[AparelhoEmUfdr]
    citado: list[ImeiCitado]
    outras_contas: list[OutraConta]


class AparelhoNoGoogle(Resposta):
    """Do lado do UFDR: a conta Google em cuja ficha de aparelho está o IMEI dele."""

    fonte_id: int
    email: str | None
    modelo: str | None


TipoAcesso = Literal["login", "logout", "falha", "outro", "email", "drive", "fotos"]


class Acesso(Resposta):
    id: int
    fonte_id: int
    fonte_rotulo: str | None
    conta: str | None
    ts_utc: str
    ts_local: str  # no fuso do caso
    tipo: TipoAcesso
    tipo_original: str | None
    ip: str
    android_id: str | None
    android_hex: str | None
    aparelho: str | None  # modelo, quando há ficha do Android ID
    imeis: list[str]
    idfv: str | None
    user_agent: str | None
    agente: str | None  # resumo do user agent
    arquivo: str | None  # zip interno de origem
    item_id: int | None  # ação no Gmail: o e-mail


class FonteComAcessos(Resposta):
    id: int
    rotulo: str | None
    email: str | None
    acessos: int


class AparelhoComAcessos(Resposta):
    android_id: str
    modelo: str | None
    acessos: int


class Acessos(Resposta):
    total: int  # com os filtros
    itens: list[Acesso]
    fontes: list[FonteComAcessos]
    aparelhos: list[AparelhoComAcessos]
    aviso: str


class IpDaFonte(Resposta):
    fonte_id: int
    email: str | None
    acessos: int
    primeiro: str
    ultimo: str


class IpComum(Resposta):
    tipo: Literal["ip", "rede"]  # "rede": mesmo prefixo IPv6 /64 (não é o mesmo IP)
    ip: str
    ips: list[str]
    acessos: int
    fontes: list[IpDaFonte]


class IpsComuns(Resposta):
    itens: list[IpComum]
    aviso: str
