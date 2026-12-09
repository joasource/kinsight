"""Pergunte à IA: medição do consumo e da cobertura da seleção de trechos num conjunto fixo de perguntas.

Para cada pergunta ``{"conversa": …, "pergunta": …}`` mede, sem chamar o modelo, o que o modo natural (inteira ou
trechos) mandaria: itens e tokens estimados do pedido. Com ``ia``, responde de verdade (tokens contados pelo
provedor, tempo, itens citados). Com ``varrer``, responde também pela varredura completa, a referência: os itens que
ela cita são os que a seleção de trechos deveria ter levado. A **cobertura** é a fração desses itens que a seleção
levou (sem o modelo) e a fração que a resposta por trechos citou (com o modelo).

As perguntas são gravadas no banco recebido; rode num rascunho (cópia do banco do caso) para não deixar respostas de
teste no leitor.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable

from kinsight.sintese.base import tokens_pedido

from .base import historico, material
from .prompts import pedido
from .registro import criar, executar, obter
from .selecao import cabe_inteira, selecionar


def _citados(p: dict) -> list[int]:
    return sorted({i for par in (p.get("resposta") or {}).get("paragrafos") or [] for i in par.get("itens") or []})


def _responder(conn, ia, perfil, q: dict, briefing, cfg_embeddings, *, varrer: bool) -> dict:
    antes_e, antes_s, antes_c = ia.tokens_entrada, ia.tokens_saida, ia.chamadas
    t0 = time.monotonic()
    pid = criar(conn, q["conversa"], q["pergunta"], perfil, autor="medicao", varrer=varrer, briefing=briefing)
    executar(conn, ia, pid, briefing=briefing, cfg_embeddings=cfg_embeddings)
    p = obter(conn, pid)
    return {
        "pergunta_id": pid,
        "estado": p["estado"],
        "erro": p.get("erro"),
        "modo": p["modo"],
        "citados": _citados(p),
        "chamadas": ia.chamadas - antes_c,
        "tokens_entrada": ia.tokens_entrada - antes_e,
        "tokens_saida": ia.tokens_saida - antes_s,
        "segundos": round(time.monotonic() - t0, 1),
    }


def medir(
    conn: sqlite3.Connection,
    perguntas: list[dict],
    perfil,
    *,
    briefing: str | None = None,
    cfg_embeddings=None,
    ia=None,
    ia_varredura=None,
    referencia: dict[tuple[str, str], list[int]] | None = None,
    progresso: Callable[[int, int, dict], None] | None = None,
) -> list[dict]:
    """Mede cada pergunta (ver o módulo). ``ia``: responde pelo modo natural; ``ia_varredura``: responde também pela
    varredura (referência); ``referencia``: itens citados por uma varredura anterior, por ``(conversa, pergunta)``."""
    out: list[dict] = []
    for n, q in enumerate(perguntas, 1):
        alvo, pergunta = str(q["conversa"]), " ".join(q["pergunta"].split())
        m = material(conn, alvo)
        anteriores = historico(conn, None)
        if cabe_inteira(m, perfil, pergunta, anteriores, briefing):
            modo, sel, obs = "inteira", m.linhas, ""
        else:
            modo = "trechos"
            sel, obs, _ = selecionar(conn, m, perfil, pergunta, anteriores, briefing, cfg_embeddings)
        r: dict = {
            "conversa": alvo,
            "pergunta": pergunta,
            "modo": modo,
            "itens_total": len(m.linhas),
            "tokens_material": m.tokens(),
            "itens_selecionados": len(sel),
            "tokens_pedido": tokens_pedido(pedido(m, sel, pergunta, briefing, anteriores=anteriores, observacao=obs)),
        }
        escolhidos = {ln.item_id for ln in sel}
        if ia is not None:
            r["resposta"] = _responder(conn, ia, perfil, q, briefing, cfg_embeddings, varrer=False)
        ref = (referencia or {}).get((alvo, pergunta))
        if ia_varredura is not None:
            r["varredura"] = _responder(conn, ia_varredura, perfil, q, briefing, cfg_embeddings, varrer=True)
            ref = r["varredura"]["citados"]
        if ref is not None:
            r["referencia"] = ref
            if ref:
                r["cobertura_selecao"] = round(len(escolhidos & set(ref)) / len(ref), 3)
                if "resposta" in r:
                    r["cobertura_resposta"] = round(len(set(r["resposta"]["citados"]) & set(ref)) / len(ref), 3)
        out.append(r)
        if progresso:
            progresso(n, len(perguntas), r)
    return out


def referencia_de(resultados: list[dict]) -> dict[tuple[str, str], list[int]]:
    """Os itens de referência de uma medição anterior (o JSON gravado), para medir de novo sem refazer a varredura."""
    return {
        (str(r["conversa"]), " ".join(r["pergunta"].split())): r["referencia"]
        for r in resultados
        if r.get("referencia") is not None
    }


def ler_perguntas(texto: str) -> list[dict]:
    dados = json.loads(texto)
    ok = isinstance(dados, list) and all(isinstance(q, dict) and q.get("conversa") and q.get("pergunta") for q in dados)
    if not ok:
        raise ValueError('O arquivo deve ser uma lista de {"conversa": …, "pergunta": …}.')
    return dados
