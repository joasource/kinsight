"""Aba Conteúdo e achados."""

from __future__ import annotations

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.sintese import EstadoFato, TipoFato

from .comum import Numero, Triagem


class CategoriaPainel(Resposta):
    categoria: str
    descricao: str | None
    n: int
    relevancia: list[int]  # itens por relevância 0..3
    triagem: dict[Triagem, int]


class CategoriaNoMes(Resposta):
    categoria: str
    mes: str
    n: int


class FatosContados(Resposta):
    tipo: TipoFato
    estado: EstadoFato
    n: int
    valor: Numero | None


class TemaPainel(Resposta):
    id: int
    nome: str
    descricao: str | None
    n_audios: int
    coesao: Numero | None


class DossiesPainel(Resposta):
    gerados: int
    revisados: int
    conversas: int
    pendentes: int
    desatualizados: int


class RelevanciaContada(Resposta):
    relevancia: int
    n: int


class TriagemContada(Resposta):
    triagem: Triagem
    n: int


class PainelConteudo(Resposta):
    categorias: list[CategoriaPainel]
    no_tempo: list[CategoriaNoMes]
    fatos: list[FatosContados]
    temas: list[TemaPainel]
    dossies: DossiesPainel
    relevancia: list[RelevanciaContada]
    triagem: list[TriagemContada]  # dos itens de relevância 2 ou 3


# ─── Linha do tempo e comportamento ──────────────────────────────────────────
