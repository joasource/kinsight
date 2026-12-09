"""Caso portátil: o módulo Síntese da IA (fatos, linha do tempo e, no pacote do caso inteiro, temas, fios e dossiês).

Fatos e linha do tempo se prendem a item: cada fato aponta para o item de onde saiu e a linha do tempo é feita de fatos
e dos itens de relevância alta; os dois são recalculados sobre os itens que estão no pacote. Vão com a camada ``fatos``
(os fatos e a decisão do analista sobre cada um); os itens de relevância alta da linha do tempo, com a ``ia``; a nota
do analista, com ``comentarios``.

**Temas, fios e dossiês** descrevem o caso inteiro (agrupam e resumem mensagens de várias conversas) e por isso só
entram no pacote **do caso inteiro** (sem recorte nas mensagens nem conversas escolhidas): Temas e Fios com a camada
``ia`` e os Dossiês com a ``dossie``. Mesmo assim cada lista é filtrada pelos itens que estão no pacote. Quem decidiu
ou revisou sai (fica só que foi revisado); a nota do analista, só com ``comentarios``; o "desatualizado" do dossiê
(estado de hoje do caso) não é calculado. Cada tema e cada dossiê ficam em arquivo próprio, lido quando a aba o abre.

Os filtros da página (tipo, estado, busca; tipos, itens, só confirmados; situação e decisão dos fios) rodam no
navegador (``portatil/listas.ts``)."""

from __future__ import annotations

import sqlite3

from kinsight import sintese as st
from kinsight.api.respostas import conferir
from kinsight.api.respostas.sintese import (
    DossieDetalhe,
    DossiesLista,
    FatosLista,
    FiosLista,
    LinhaDoTempo,
    TemaDetalhe,
    TemasLista,
)
from kinsight.export.leitor.recorte import Recorte

SEM_LIMITE = 10**9
ABAS_DO_CASO_INTEIRO = ("temas", "fios", "dossies")


def _filtra_fato(f: dict, notas: bool) -> dict:
    return f | {"nota": f["nota"] if notas else None, "decidido_por": None, "sintese_ia_id": None}


def _temas(conn: sqlite3.Connection, itens: set[int]) -> tuple[list[dict], dict[str, dict]]:
    """Lista e detalhe dos temas refeitos só com os itens do pacote (o tema sem nenhum item dele some)."""
    lista, detalhes = [], {}
    for t in st.listar_temas(conn):
        d = st.tema(conn, t["id"])
        audios = [a for a in d["audios"] if a["id"] in itens]
        if not audios:
            continue
        datas = [a["ts_local"] for a in audios if a["ts_local"]]
        novo = {k: v for k, v in d.items() if k != "audios"} | {
            "n_audios": len(audios),
            "conversas": len({a["conversa_id"] for a in audios if a["conversa_id"]}),
            "inicio": min(datas, default=None),
            "fim": max(datas, default=None),
        }
        lista.append(novo)
        detalhes[f"/sintese/temas/{t['id']}"] = novo | {"audios": audios}
    return lista, detalhes


def _fios(conn: sqlite3.Connection, itens: set[int], notas: bool) -> list[dict]:
    """Todos os fios (inclusive os descartados, para o filtro por decisão) cujo item de origem está no pacote."""
    todos = st.listar_fios(conn) + st.listar_fios(conn, estado="descartado")
    return [
        f
        | {
            "audios": [a for a in f["audios"] if a in itens],
            "nota": f["nota"] if notas else None,
            "decidido_por": None,
            "decidido_em": None,
        }
        for f in todos
        if f["audio_inicio"] in itens
    ]


def _dossies(
    conn: sqlite3.Connection, itens: set[int], conversas: set[int], notas: bool, ia: bool
) -> tuple[list, dict]:
    com_dossie = {r[0] for r in conn.execute("SELECT conversa_id FROM dossies")}
    lista = [
        d | {"revisado_por": "analista" if d["revisado_por"] else None}
        for d in st.listar_dossies(conn, verificar=False)
        if d["conversa_id"] in conversas and d["conversa_id"] in com_dossie
    ]
    detalhes = {}
    for d in lista:
        v = st.ver_dossie(conn, d["conversa_id"], verificar=False)
        detalhes[f"/sintese/dossies/{d['conversa_id']}"] = v | {
            "revisado_por": "analista" if v["revisado_por"] else None,
            "nota": v["nota"] if notas else None,
            "audios": {
                k: a | {"resumo": a["resumo"] if ia else None, "relevancia": a["relevancia"] if ia else None}
                for k, a in v["audios"].items()
                if int(k) in itens
            },
            # os fios são o que a IA acompanhou na conversa: só com a camada de IA
            "fios": [f | {"nota": f["nota"] if notas else None} for f in v["fios"]] if ia else [],
            "refs_fora": [],
            "fatos": [_filtra_fato(f, notas) for f in v["fatos"] if f["audio_id"] in itens],
        }
    return lista, detalhes


def gerar(
    conn: sqlite3.Connection, itens: set[int], r: Recorte, conversas: set[int] | None = None
) -> tuple[dict[str, object], dict[str, dict], list[str]]:
    """``/sintese/fatos`` e ``/sintese/linha-do-tempo`` (as listas inteiras), o mapa item → conversa dos citados e,
    com ``conversas`` (as do pacote, só quando ele é do caso inteiro), as listas de temas, fios e dossiês.

    Devolve (dados do arquivo da síntese, detalhes em arquivo próprio por chave, abas que o pacote leva)."""
    notas = r.tem("comentarios")
    fatos = [
        _filtra_fato(f, notas) for f in st.listar_fatos(conn, limite=SEM_LIMITE)["itens"] if f["audio_id"] in itens
    ]
    soma = sum(f["valor_num"] for f in fatos if f["valor_num"] is not None)
    lista_fatos = {
        "itens": fatos,
        "total": len(fatos),
        "soma_valores": soma if any(f["valor_num"] for f in fatos) else None,
    }
    eventos = [
        e
        for e in st.linha_do_tempo(conn, limite=SEM_LIMITE)["itens"]
        if e["audio_id"] in itens and (e["tipo"] == "fato" or r.tem("ia"))
    ]
    linha = {"itens": eventos, "total": len(eventos)}
    conferir(FatosLista, lista_fatos)
    conferir(LinhaDoTempo, linha)
    mapa = {str(f["audio_id"]): f["conversa_id"] for f in fatos if f["conversa_id"]}
    mapa |= {str(e["audio_id"]): e["conversa_id"] for e in eventos if e["conversa_id"]}
    dados: dict[str, object] = {
        "/sintese/fatos": lista_fatos,
        "/sintese/linha-do-tempo": linha,
        "/portatil/item-conversa/sintese": mapa,
    }
    detalhes: dict[str, dict] = {}
    abas = ["fatos", "tempo"]
    if conversas is not None:
        if r.tem("ia"):
            temas, det = _temas(conn, itens)
            conferir(TemasLista, {"itens": temas})
            for d in det.values():
                conferir(TemaDetalhe, d)
            if temas:
                dados["/sintese/temas"] = {"itens": temas}
                detalhes |= det
                abas.append("temas")
            fios = _fios(conn, itens, notas)
            conferir(FiosLista, {"itens": fios})
            if fios:
                dados["/sintese/fios"] = {"itens": fios}
                abas.append("fios")
        if r.tem("dossie"):
            lista, det = _dossies(conn, itens, conversas, notas, r.tem("ia"))
            conferir(DossiesLista, {"itens": lista})
            for d in det.values():
                conferir(DossieDetalhe, d)
            if lista:
                dados["/sintese/dossies"] = {"itens": lista}
                detalhes |= det
                abas.insert(0, "dossies")
    return dados, detalhes, abas
