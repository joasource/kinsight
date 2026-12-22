"""Cruzamento entre as fontes do caso (``kinsight.cruzamento``)."""

from __future__ import annotations

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.google import AparelhoGoogle, DadosGoogle
from kinsight.api.respostas.itens import TipoConversa, TipoItem


class TitularFonte(Resposta):
    numero: str
    telefone: str | None
    nome: str | None
    app: str | None


class FonteCruzada(Resposta):
    id: int
    tipo: str
    rotulo: str | None
    itens: int | None
    modelo: str | None
    aparelho: str | None
    imei: str | None
    titulares: list[TitularFonte]


class LadoDialogo(Resposta):
    """A mesma conversa vista de um aparelho."""

    id: int
    jid: str
    tipo: TipoConversa
    nome: str | None
    conta: str | None
    conta_nome: str | None
    conta_telefone: str | None
    itens: int
    de: str | None
    ate: str | None
    apagadas: int
    so_neste: int  # mensagens sem a mesma do outro lado
    so_no_periodo: int  # dessas, as que caem no período coberto por outro lado, em outro aparelho
    fontes: list[int]


class Dialogo(Resposta):
    dialogo_id: int
    comuns: int  # mensagens presentes em mais de um lado
    lados: list[LadoDialogo]
    fontes: list[int]  # fontes com item nas conversas (avisos de sistema inclusive)
    # Só nos grupos:
    jid: str | None = None
    nome: str | None = None


class NumeroNaFonte(Resposta):
    nomes: list[str]
    conversas: list[int]
    grupos: int
    itens: int
    contato: bool  # está na agenda do aparelho


class NumeroCruzado(Resposta):
    telefone: str | None
    numero: str
    rotulo: str | None
    por_fonte: dict[int, NumeroNaFonte]
    conversas: list[int]
    fontes_com_conversa: int
    itens: int


class ItemArquivo(Resposta):
    id: int
    fonte_id: int
    conversa_id: int | None
    ts_local: str | None
    tipo: TipoItem
    conversa: str | None


class ArquivoCruzado(Resposta):
    sha256: str
    tipo: TipoItem
    fontes: int
    itens: list[ItemArquivo]


class ParFontes(Resposta):
    """O que duas fontes de aparelhos diferentes têm em comum, contado antes dos cortes das listas."""

    a: int
    b: int
    numeros: int
    numeros_com_conversa: int  # números com conversa direta nas duas
    grupos: int
    entre: int  # conversas entre os aparelhos
    arquivos: int


class ContaDoEmail(Resposta):
    item_id: int
    fonte_id: int
    conta: str | None


class EmailEmContas(Resposta):
    """O mesmo Message-ID em contas diferentes: itens separados, listados para o analista."""

    assunto: str | None
    ts_local: str | None
    contas: list[ContaDoEmail]


class Cruzamento(Resposta):
    fontes: list[FonteCruzada]
    varias: bool
    aparelhos_google: list[AparelhoGoogle] | None = None  # só com fonte do Google
    dados_google: DadosGoogle | None = None  # só com fonte ou ofício do Google e algo a avisar
    emails_em_contas: list[EmailEmContas] | None = None  # só quando houver
    # Só com duas fontes ou mais:
    entre_aparelhos: list[Dialogo] | None = None
    grupos: list[Dialogo] | None = None
    mesmo_aparelho: list[Dialogo] | None = None  # só quando houver: contas diferentes num aparelho só
    numeros_total: int | None = None
    numeros: list[NumeroCruzado] | None = None  # os 3000 mais relevantes
    arquivos_total: int | None = None
    arquivos: list[ArquivoCruzado] | None = None  # os 200 mais repetidos
    pares: list[ParFontes] | None = None  # só com três aparelhos ou mais, em ordem de (a, b)
    duplicatas: dict[str, int] | None = None  # itens marcados como duplicata, por critério
