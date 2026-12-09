"""Caso portátil: o módulo Painel (Visão geral, Tempo, Comunicação e, conforme as camadas, Conteúdo e Dinheiro).

Cada aba sai com os mesmos dados que a rota ``/api/stats/painel/<aba>`` devolve, recalculados só sobre os itens que
entraram no pacote (``Filtros(ids=…, principal_so_nos_ids=True)``: a cópia de outra fonte só se esconde quando a
principal também está no pacote) e conferidos contra o mesmo modelo de resposta. Três regras, porque várias abas
misturam consultas por item com blocos do **caso inteiro** (``docs/caso-portatil.md``, seção 12, Painel):

1. **Lista branca de chaves por aba.** O que não está na lista não sai (``fios``, ``temas``, ``dossies``, ``pix``:
   texto e consultas do caso todo, que podem citar mensagem fora do recorte). O modelo da resposta exige a chave,
   então ela sai vazia, com o formato certo.
2. **Camadas.** Bloco que é saída de IA, de fatos ou de triagem sai vazio quando a camada não foi levada: um pacote
   "sem IA" não pode entregar IA pelo Painel.
3. **Só o que é entrega.** Andamento, Custódia e Pessoas e alvos não entram (fila e auditoria são operacionais; a
   Integridade do pacote já faz a custódia; Pessoas é outro módulo).

Os links dos blocos para itens (``/explorar?audio=N``) dependem de saber a conversa do item: ``itens_conversa`` leva só
os itens citados pelo Painel."""

from __future__ import annotations

import sqlite3

from kinsight.api.respostas import conferir
from kinsight.api.respostas.painel import (
    PainelComunicacao,
    PainelConteudo,
    PainelDinheiro,
    PainelTempo,
    PainelVisao,
)
from kinsight.export.leitor.recorte import Recorte
from kinsight.query import Filtros
from kinsight.stats import painel as pn

# aba → (rótulo, modelo da resposta, chaves que podem sair)
ABAS: dict[str, tuple[str, type, frozenset[str]]] = {
    "visao": (
        "Visão geral",
        PainelVisao,
        frozenset({"resumo", "por_tipo", "atividade", "marcos", "picos", "destaques", "fatos"}),
    ),
    "tempo": (
        "Tempo e comportamento",
        PainelTempo,
        frozenset({"calor", "picos", "cobertura", "apagados_mes", "apagados_conversas", "direcao", "faixas"}),
    ),
    "comunicacao": (
        "Comunicação",
        PainelComunicacao,
        frozenset({"conversas", "ligacoes", "uf", "tipos_conversa", "apps"}),
    ),
    "conteudo": (
        "Conteúdo e achados",
        PainelConteudo,
        frozenset({"categorias", "no_tempo", "fatos", "relevancia", "triagem"}),
    ),
    "dinheiro": (
        "Dinheiro",
        PainelDinheiro,
        frozenset({"por_mes", "por_conversa", "transacoes", "totais", "mencoes", "categorias"}),
    ),
}

# O que a lista branca corta, no formato que o modelo pede (a página desenha "sem o que mostrar").
_CORTADO: dict[str, dict] = {
    "visao": {"fios": []},
    # fatos sobre a conta Google inteira, não sobre o recorte
    "tempo": {"exclusoes_massa": []},
    "conteudo": {
        "temas": [],
        "dossies": {"gerados": 0, "revisados": 0, "conversas": 0, "pendentes": 0, "desatualizados": 0},
    },
    "dinheiro": {"pix": {"chaves": 0, "titulares": 0, "consultas": 0, "instituicoes": [], "contas": []}},
}
_SEM_FATOS_DINHEIRO = {
    "por_mes": [],
    "por_conversa": [],
    "transacoes": [],
    "totais": {"confirmado": None, "sugerido": None, "fatos": 0},
}


def abas_disponiveis(r: Recorte) -> list[str]:
    """As abas que o pacote leva. Conteúdo é quase todo IA; Dinheiro vive de fatos e de menções da IA."""
    out = ["visao", "tempo", "comunicacao"]
    if r.tem("ia"):
        out.append("conteudo")
    if r.tem("ia") or r.tem("fatos"):
        out.append("dinheiro")
    return out


def _aplicar_camadas(aba: str, d: dict, r: Recorte) -> dict:
    ia, fatos, triagem = r.tem("ia"), r.tem("fatos"), r.tem("triagem")
    if aba == "visao":
        res = dict(d["resumo"])
        if not ia:
            res |= {"analisados": 0, "relevantes": 0, "graves_pendentes": 0}
            d["destaques"] = []
        if not triagem:
            res |= {"verificados": 0, "graves_pendentes": 0}
            d["destaques"] = [{**x, "triagem": None} for x in d["destaques"]]
        d["resumo"] = res | {"fios_abertos": 0}
        if not fatos:
            d["marcos"], d["fatos"] = [], []
    elif aba == "tempo" and not ia:
        d["picos"] = [{**p, "categoria": None} for p in d["picos"]]
    elif aba == "comunicacao" and not ia:
        d["conversas"] = [{**c, "rel_media": None, "relevantes": None} for c in d["conversas"]]
    elif aba == "conteudo":
        if not fatos:
            d["fatos"] = []
        if not triagem:
            d["triagem"] = []
            d["categorias"] = [{**c, "triagem": {}} for c in d["categorias"]]
    elif aba == "dinheiro":
        if not ia:
            d["mencoes"] = {"valor": [], "conta_financeira": []}
            d["categorias"] = []
        if not fatos:
            d |= _SEM_FATOS_DINHEIRO
    return d


def _calcular(conn: sqlite3.Connection, aba: str, tz: str, f: Filtros, cc) -> dict:
    if aba == "visao":
        return pn.visao_geral(conn, tz, f)
    if aba == "tempo":
        return pn.tempo(conn, tz, f)
    if aba == "comunicacao":
        return pn.comunicacao(conn, tz, f)
    if aba == "conteudo":
        return pn.conteudo(conn, tz, f, cc)
    return pn.dinheiro(conn, tz, f)


def aba(conn: sqlite3.Connection, nome: str, cc, itens: list[int], r: Recorte) -> dict:
    """Uma aba do Painel sobre ``itens``, já com a lista branca e as camadas, conferida com o modelo."""
    _, modelo, chaves = ABAS[nome]
    bruto = _calcular(conn, nome, cc.timezone, Filtros(ids=itens, principal_so_nos_ids=True), cc)
    dados = {k: v for k, v in bruto.items() if k in chaves} | _CORTADO.get(nome, {})
    dados = _aplicar_camadas(nome, dados, r)
    conferir(modelo, dados)
    return dados


def _itens_citados(dados: dict[str, dict]) -> set[int]:
    """Ids de item para os quais algum bloco do Painel tem um link (``/explorar?audio=N``)."""
    ids: set[int] = set()
    v = dados.get("/stats/painel/visao", {})
    ids |= {x["id"] for x in v.get("destaques", [])} | {x["audio_id"] for x in v.get("fatos", [])}
    ids |= {x["audio_id"] for x in dados.get("/stats/painel/dinheiro", {}).get("transacoes", [])}
    return ids


def gerar(conn: sqlite3.Connection, cc, itens: list[int], r: Recorte) -> tuple[dict[str, object], list[str]]:
    """Chave de dado (a rota que a página pede) → resposta, e as abas presentes. Inclui ``/portatil/item-conversa``
    (id do item → conversa) para os links que levam ao leitor."""
    presentes = abas_disponiveis(r)
    dados: dict[str, object] = {f"/stats/painel/{a}": aba(conn, a, cc, itens, r) for a in presentes}
    citados = sorted(_itens_citados(dados))  # type: ignore[arg-type]
    mapa: dict[str, int] = {}
    for i in range(0, len(citados), 500):
        lote = citados[i : i + 500]
        for linha in conn.execute(
            f"SELECT id, conversa_id FROM audios WHERE conversa_id IS NOT NULL AND id IN ({','.join('?' * len(lote))})",
            lote,
        ):
            mapa[str(linha[0])] = linha[1]
    dados["/portatil/item-conversa/painel"] = mapa
    return dados, presentes
