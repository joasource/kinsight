"""Painel do caso: uma função por aba (cada aba é carregada só quando aberta).

Todas as consultas sobre itens respeitam os filtros da barra (``Filtros``). Os blocos que descrevem o caso como um
todo (aparelhos, fontes, fios, temas, dossiês, PIX, fila de identificação) não dependem dos filtros e dizem isso na
tela.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict

from kinsight.query import Filtros

from .achados import conteudo
from .alvos import _interlocutores, pessoas
from .base import APAGADO, NAO_SISTEMA, _nome_conv, _rows, _segundos, _w
from .comunicacoes import comunicacao
from .faixa import cabecalho
from .financeiro import CATEGORIAS_FINANCEIRAS, INSTITUICOES, dinheiro, nome_instituicao
from .geral import _por_tipo, visao_geral
from .integridade import custodia
from .linha_tempo import _lacunas, tempo
from .progresso import andamento, funil

__all__ = [
    "APAGADO",
    "CATEGORIAS_FINANCEIRAS",
    "INSTITUICOES",
    "NAO_SISTEMA",
    "_interlocutores",
    "_lacunas",
    "_nome_conv",
    "_por_tipo",
    "_rows",
    "_segundos",
    "_w",
    "andamento",
    "cabecalho",
    "comunicacao",
    "conteudo",
    "custodia",
    "dinheiro",
    "funil",
    "nome_instituicao",
    "para_relatorio",
    "pessoas",
    "tempo",
    "visao_geral",
]


def para_relatorio(conn: sqlite3.Connection, cc, conversas: list[int] | None = None) -> dict:
    """O essencial do painel para o anexo "Visão geral do material" do relatório (no escopo do relatório)."""
    tz, f = cc.timezone, Filtros(conversas=list(conversas or []))
    vg = visao_geral(conn, tz, f)
    por_mes: dict[str, dict[str, int]] = defaultdict(Counter)
    for a in vg["atividade"]:
        por_mes[a["dia"][:7]][a["tipo"]] += a["n"]
    tp = tempo(conn, tz, f)
    co = comunicacao(conn, tz, f)
    ct = conteudo(conn, tz, f, cc)
    return {
        "resumo": vg["resumo"],
        "por_tipo": vg["por_tipo"],
        "picos": vg["picos"][:8],
        "por_mes": [{"mes": m, "n": sum(c.values()), "tipos": dict(c)} for m, c in sorted(por_mes.items())],
        "faixas": tp["faixas"],
        "cobertura": tp["cobertura"],
        "apagados_mes": tp["apagados_mes"],
        "conversas": [
            {
                "conversa": _nome_conv(c),
                "tipo": c["tipo"],
                "n": c["n"],
                "inicio": c["inicio"],
                "fim": c["fim"],
                "relevantes": c.get("relevantes") or 0,
            }
            for c in co["conversas"][:12]
        ],
        "ligacoes": co["ligacoes"],
        "uf": co["uf"][:10],
        "categorias": [
            {"categoria": c["categoria"], "descricao": c["descricao"], "n": c["n"], "relevancia": c["relevancia"]}
            for c in ct["categorias"]
        ],
        "funil": funil(conn, tz, f),
        "hashes": custodia(conn, [], admin=False)["hashes"],
    }
