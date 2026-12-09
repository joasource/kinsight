"""Faixa do caso, no topo de todas as abas."""

from __future__ import annotations

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.entidades import TipoEntidade


class AlvoCaso(Resposta):
    id: int
    nome: str
    tipo: TipoEntidade


class AparelhoCaso(Resposta):
    id: int
    fonte_id: int
    nome: str | None
    fabricante: str | None
    modelo: str | None
    imei: str | None
    extracao_tipo: str | None
    extracao_inicio: str | None
    ferramenta: str | None
    ferramenta_versao: str | None
    examinador: str | None


class FonteCaso(Resposta):
    id: int
    tipo: str
    rotulo: str | None
    itens: int | None
    importado_em: str
    importado_por: str | None
    atualizado_em: str | None


class FonteForaCaso(Resposta):
    id: int
    tipo: str
    rotulo: str | None
    itens: int | None
    fora_em: str


class PainelCaso(Resposta):
    nome: str
    descricao: str | None
    orgao: str | None
    procedimento: str | None
    responsavel: str | None
    timezone: str
    inicio: str | None
    fim: str | None
    itens: int
    alvos: list[AlvoCaso]
    aparelhos: list[AparelhoCaso]
    fontes: list[FonteCaso]
    fontes_fora: list[FonteForaCaso]  # deixadas fora do caso pelo analista: o painel não as considera
    ultima_importacao: str | None


# ─── Visão geral ─────────────────────────────────────────────────────────────
