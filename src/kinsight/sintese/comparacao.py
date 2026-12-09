"""Comparação de dois perfis (em geral, a janela atual × a candidata) em conversas reais do caso, em rascunho.

Fatos e dossiês são gerados num banco temporário em memória: os resultados que valem no caso não mudam. Pedidos
idênticos aos já feitos no caso são reaproveitados (só leitura), então o perfil atual costuma sair quase de graça.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from kinsight.entidades.resolucao import ConsultaIA
from kinsight.llm.provedores import ErroLLM, Provedor
from kinsight.sintese import dossie, fatos
from kinsight.sintese.base import conversas_com_material, material


def rascunho() -> sqlite3.Connection:
    """Banco em memória com o esquema do caso (sem dados), para gravar o que a comparação gerar."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript((Path(__file__).parents[1] / "db" / "schema.sql").read_text(encoding="utf-8"))
    return conn


def amostra(conn: sqlite3.Connection, n: int, conversas: list[int] | None = None) -> list[int]:
    """As conversas pedidas, ou as ``n`` com mais itens relevantes (onde a janela faz diferença)."""
    return conversas_com_material(conn, conversas=conversas or None)[: (len(conversas) if conversas else n)]


def _rodar(
    conn: sqlite3.Connection,
    prov: Provedor,
    cids: list[int],
    briefing: str | None,
    log: Callable[[str], None],
    verificar: Callable[[], None],
    rotulo: str,
) -> dict[int, dict]:
    db = rascunho()
    ia = ConsultaIA(db, prov, "sintese_ia", cache_extra=conn)
    out: dict[int, dict] = {}
    try:
        for cid in cids:
            verificar()
            mat = material(conn, cid)
            ch0, re0, t0 = ia.chamadas, ia.reaproveitadas, time.monotonic()
            r: dict = {"itens": len(mat.itens)}
            try:
                rf = fatos.extrair(db, ia, mat, briefing)
                rd = dossie.gerar(db, ia, mat, briefing, refazer=True)
                d = json.loads(db.execute("SELECT conteudo FROM dossies WHERE conversa_id = ?", (cid,)).fetchone()[0])
                r |= {
                    "fatos": rf.fatos,
                    "fatos_refs_invalidas": rf.refs_invalidas,
                    "trechos_divergentes": rf.trechos_divergentes,
                    "dossie_refs_invalidas": rd.refs_invalidas,
                    "sem_fonte": rd.sem_fonte,
                    "pessoas": len(d.get("pessoas") or []),
                    "cronologia": len(d.get("cronologia") or []),
                    "dossie": d,
                    "fatos_lista": [
                        dict(x)
                        for x in db.execute(
                            "SELECT tipo, descricao, valor, audio_id, trecho_confere FROM fatos WHERE conversa_id = ? "
                            "ORDER BY audio_id",
                            (cid,),
                        )
                    ],
                }
            except ErroLLM as e:
                r["erro"] = str(e)
            r |= {
                "chamadas": ia.chamadas - ch0,
                "reaproveitadas": ia.reaproveitadas - re0,
                "segundos": round(time.monotonic() - t0),
            }
            out[cid] = r
            log(
                f"{rotulo} · conversa #{cid}: "
                + (
                    f"falhou ({r['erro']})"
                    if "erro" in r
                    else f"{r['fatos']} fatos · {r['cronologia']} entradas na cronologia · "
                    f"{r['sem_fonte']} sem fonte · "
                    f"{r['chamadas']} chamadas novas, {r['reaproveitadas']} reaproveitadas · {r['segundos']} s"
                )
            )
    finally:
        db.close()
    return out


def veredito(tot: dict) -> dict:
    """A candidata é aprovada se não piora nos sinais de erro e não perde fatos. Referências inválidas (fato
    descartado por apontar item que não existe, número errado no dossiê) é o que costuma reprovar a janela maior:
    o modelo erra o número do item com lote maior."""
    a, c = tot["atual"], tot["candidata"]
    refs = {
        lado: x["fatos_refs_invalidas"] + x["dossie_refs_invalidas"] for lado, x in (("atual", a), ("candidata", c))
    }
    motivos = []
    if c["erros"] > a["erros"]:
        motivos.append(f"falhou em {c['erros']} conversa(s) (atual: {a['erros']})")
    if refs["candidata"] > refs["atual"]:
        motivos.append(f"{refs['candidata']} referências a itens inexistentes (atual: {refs['atual']})")
    for k, nome in (("trechos_divergentes", "citações que não conferem"), ("sem_fonte", "afirmações sem fonte")):
        if c[k] > a[k] + max(1, a[k] // 10):
            motivos.append(f"{c[k]} {nome} (atual: {a[k]})")
    if c["fatos"] < 0.9 * a["fatos"]:
        motivos.append(f"{c['fatos']} fatos (atual: {a['fatos']})")
    return {"aprovada": not motivos, "motivos": motivos, "refs_invalidas": refs}


def comparar(
    conn: sqlite3.Connection,
    prov_atual: Provedor,
    prov_cand: Provedor,
    cids: list[int],
    briefing: str | None,
    log: Callable[[str], None] = print,
    verificar: Callable[[], None] = lambda: None,
) -> dict:
    pa, pc = prov_atual.perfil, prov_cand.perfil
    a = _rodar(conn, prov_atual, cids, briefing, log, verificar, f"Atual ({pa.context_window})")
    c = _rodar(conn, prov_cand, cids, briefing, log, verificar, f"Candidata ({pc.context_window})")
    campos = (
        "fatos",
        "fatos_refs_invalidas",
        "trechos_divergentes",
        "dossie_refs_invalidas",
        "sem_fonte",
        "pessoas",
        "cronologia",
        "chamadas",
        "segundos",
    )
    tot = {
        lado: {k: sum(x.get(k) or 0 for x in res.values()) for k in campos}
        | {"erros": sum("erro" in x for x in res.values())}
        for lado, res in (("atual", a), ("candidata", c))
    }
    v = veredito(tot)
    log(
        f"Veredito: janela {pc.context_window} "
        + (
            "APROVADA: não piorou nas conversas comparadas."
            if v["aprovada"]
            else "REPROVADA: " + "; ".join(v["motivos"]) + "."
        )
    )
    from kinsight.llm.calibracao import versao_sintese

    return {
        "perfil": prov_atual.nome,
        "modelo": pa.modelo,
        "veredito": v,
        "sintese_versao": versao_sintese(),
        "atual": {"context_window": pa.context_window, "max_tokens_saida": pa.max_tokens_saida},
        "candidata": {"context_window": pc.context_window, "max_tokens_saida": pc.max_tokens_saida},
        "conversas": [{"id": cid, "itens": a[cid]["itens"], "atual": a[cid], "candidata": c[cid]} for cid in cids],
        "totais": tot,
    }
