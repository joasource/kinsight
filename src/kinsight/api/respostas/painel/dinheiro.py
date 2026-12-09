"""Aba Dinheiro."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.sintese import EstadoFato

from .comum import Numero, _ColunasConversa
from .pessoas import Citado


class TransacoesMes(Resposta):
    mes: str
    estado: EstadoFato
    n: int
    valor: Numero | None


class TransacoesConversa(_ColunasConversa):
    id: int
    nome_fonte: str | None
    n: int
    valor: Numero | None


class TransacaoPainel(Resposta):
    id: int
    descricao: str
    quando: str | None
    valor: str | None
    valor_num: Numero | None
    estado: EstadoFato
    partes: list[str]
    audio_id: int
    ts_local: str | None


class TotaisDinheiro(Resposta):
    confirmado: Numero | None
    sugerido: Numero | None
    fatos: int


class CategoriaRelevancia(Resposta):
    categoria: str
    relevancia: int
    n: int


class InstituicaoPix(Resposta):
    instituicao: str
    instituicao_nome: str | None
    n: int


class ContaPix(Resposta):
    chave: str
    tipo_chave: str | None
    numero: str | None
    cpf_cnpj: str | None
    nome: str | None
    instituicao: str | None
    instituicao_nome: str | None
    abertura_conta: str | None
    criacao_chave: str | None
    status: str | None
    pessoa: str | None  # titular escolhido pelo analista, quando ligado a uma pessoa


class PixPainel(Resposta):
    chaves: int
    titulares: int
    consultas: int
    instituicoes: list[InstituicaoPix]
    contas: list[ContaPix]


class PainelDinheiro(Resposta):
    por_mes: list[TransacoesMes]
    por_conversa: list[TransacoesConversa]
    transacoes: list[TransacaoPainel]
    totais: TotaisDinheiro
    mencoes: dict[Literal["valor", "conta_financeira"], list[Citado]]
    categorias: list[CategoriaRelevancia]
    pix: PixPainel


# ─── Comunicação ─────────────────────────────────────────────────────────────
