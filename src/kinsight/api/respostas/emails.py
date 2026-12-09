"""Respostas da página E-mails."""

from __future__ import annotations

from typing import Any

from kinsight.api.respostas import Resposta


class ContaEmail(Resposta):
    id: int
    numero: str
    email: str | None
    rotulo: str | None
    n: int


class Pasta(Resposta):
    chave: str  # para o filtro ``pasta``
    nome: str
    n: int


class Contada(Resposta):
    nome: str
    n: int


class MarcadorContado(Resposta):
    nome: str
    cor: str
    n: int


class Caixas(Resposta):
    total: int  # e-mails (não fios)
    sem_cabecalhos: int  # sem Cco e fio por cabeçalho: falta "Montar fios dos e-mails"
    contas: list[ContaEmail]
    pastas: list[Pasta]
    rotulos: list[Contada]
    categorias: list[Contada]
    marcadores: list[MarcadorContado]


class FioEmail(Resposta):
    fio: str
    mensagens: int
    assunto: str
    correspondentes: list[str]
    trecho: str
    ts_utc: str | None
    ids: list[int]  # todos os itens ("marcar o fio todo")
    ids_recente: list[int]  # os da mensagem mais recente
    contas: list[int]
    pastas: list[str]
    rotulos: list[str]
    marcadores: list[str]
    tem_anexo: bool
    apagado: bool
    spam: bool
    nao_lido: bool
    so_cabecalho: bool
    por_assunto: bool  # fio montado pelo assunto
    relevancia: int | None
    relevancia_ia: int | None


class FiosEmail(Resposta):
    total: int
    itens: list[FioEmail]


class AnexoEmail(Resposta):
    id: int
    tipo: str
    nome: str | None
    mime: str | None
    tamanho: int | None
    sha256: str | None
    tem_arquivo: bool


class Copia(Resposta):
    id: int
    conta_id: int | None
    fonte_id: int


class Mensagem(Resposta):
    id: int
    conta_id: int | None
    fonte_id: int
    ts_utc: str | None
    assunto: str
    de: str | None
    de_nome: str | None
    de_titular: bool
    para: list[str]
    cc: list[str]
    cco: list[str]
    cabecalhos_lidos: bool
    pasta: str
    pasta_nome: str
    rotulos: list[str]
    texto: str
    apagado: bool
    estado_origem: str | None
    so_cabecalho: bool
    tem_original: bool
    relatorio_cellebrite: bool  # vem do UFDR: não há .eml nem cabeçalhos do protocolo
    sha256: str | None
    relevancia: int | None
    relevancia_ia: int | None
    marcadores: list[str]
    anexos: list[AnexoEmail]
    detalhes: dict[str, Any]
    copias: list[Copia]


class FioAberto(Resposta):
    fio: str
    assunto: str
    por_assunto: bool
    mensagens: list[Mensagem]


class FioLocalizado(Resposta):
    fio: str
    conta_id: int | None
    item_id: int


class OriginalEmail(Resposta):
    item_id: int
    sha256: str  # conferido contra os bytes lidos antes de responder
    tamanho: int
    tem_html: bool
    html: str | None  # documento higienizado para ``iframe sandbox`` + ``srcdoc``; nulo se o e-mail só tem texto
    imagens_bloqueadas: int
    imagens_embutidas: int
    cabecalhos: list[list[str]]
