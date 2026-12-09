"""Pergunte à IA: responder (inteira, trechos ou varredura com junção) e conferir divergências."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from kinsight.sintese.base import (
    conferir_janela,
    limite_pedido,
    tokens_pedido,
)

from .base import Modo, SemMaterial, historico, material
from .prompts import ESQUEMA, ESQUEMA_CONFERENCIA, ESQUEMA_JUNCAO, SISTEMA_CONFERENCIA, pedido, pedido_juncao
from .refs import _parcial, _refs_do_texto, conferir_datas, validar
from .selecao import cabe_inteira, lotes, selecionar

# ─── Execução ────────────────────────────────────────────────────────────────


@dataclass
class Resultado:
    resposta: dict
    lidos: int
    chamadas: int
    refs_invalidas: int
    busca: str | None = None  # modo trechos: ambas | palavras | significado_falhou


class Cancelada(Exception):
    pass


def _cancelada(conn: sqlite3.Connection, pid: int) -> bool:
    r = conn.execute("SELECT cancelar, estado FROM perguntas_ia WHERE id = ?", (pid,)).fetchone()
    return r is None or bool(r["cancelar"]) or r["estado"] != "pensando"


def _progresso(conn: sqlite3.Connection, pid: int, feito: int, total: int) -> None:
    conn.execute("UPDATE perguntas_ia SET feito = ?, total = ? WHERE id = ?", (feito, total, pid))
    conn.commit()


def conferir_divergencias(ia, paragrafos: list[dict], pergunta: str, chave: str) -> list[dict]:
    """Marca ``divergencia`` nos pares de parágrafos que a conferência acha incompatíveis e põe cada par lado a lado
    (o segundo logo depois do primeiro). O texto não muda; parágrafo sem item de apoio fica de fora da conferência."""
    numerados = [(n, x) for n, x in enumerate(paragrafos, 1) if x.get("itens")]
    if len(numerados) < 2:
        return paragrafos
    corpo = "\n".join(f"{n}. {x['texto']}" for n, x in numerados)
    msgs = [
        {"role": "system", "content": SISTEMA_CONFERENCIA},
        {
            "role": "user",
            "content": f"## Pergunta do analista\n{pergunta}\n\n## Parágrafos\n{corpo}\n\nResponda em JSON.",
        },
    ]
    validos = {n for n, _ in numerados}
    pares = [
        (c["a"], c["b"])
        for c in ia(f"{chave}|conferencia", msgs, ESQUEMA_CONFERENCIA, "pergunta").get("conflitos") or []
        if isinstance(c, dict) and c.get("a") in validos and c.get("b") in validos and c.get("a") != c.get("b")
    ]
    if not pares:
        return paragrafos
    ordem = list(range(1, len(paragrafos) + 1))
    for a, b in pares:
        a, b = min(a, b), max(a, b)
        if ordem.index(b) != ordem.index(a) + 1:
            ordem.remove(b)
            ordem.insert(ordem.index(a) + 1, b)
    marcados = {n for par in pares for n in par}
    return [{**paragrafos[n - 1], **({"divergencia": True} if n in marcados else {})} for n in ordem]


def _juntar(ia, m, pergunta, briefing, anteriores, parciais: list[tuple[str, str]], chave: str, pid, conn):
    """Junta as respostas parciais ``(período, texto)``; em etapas se não couberem juntas na janela."""
    lim, chamadas, etapa = limite_pedido(ia.prov.perfil), 0, 0

    def msgs(textos):
        return pedido_juncao(m, pergunta, briefing, textos, anteriores)

    while tokens_pedido(msgs([t for _, t in parciais])) > lim:
        grupos: list[list[tuple[str, str]]] = [[]]
        for p in parciais:
            if grupos[-1] and tokens_pedido(msgs([t for _, t in grupos[-1] + [p]])) > lim:
                grupos.append([])
            grupos[-1].append(p)
        if len(grupos) == len(parciais):
            break
        etapa += 1
        novos = []
        for g, grupo in enumerate(grupos, 1):
            if _cancelada(conn, pid):
                raise Cancelada()
            if len(grupo) == 1:
                novos.append(grupo[0])
                continue
            per = f"{grupo[0][0].split(' a ')[0]} a {grupo[-1][0].split(' a ')[-1]}"
            d = ia(f"{chave}|j{etapa}.{g}", msgs([t for _, t in grupo]), ESQUEMA_JUNCAO, "pergunta")
            chamadas += 1
            texto, _ = _parcial(g, per, d, set().union(*(_refs_do_texto(t) for _, t in grupo)))
            if texto:
                novos.append((per, texto))
        parciais = novos
    final = conferir_janela(ia.prov.perfil, msgs([t for _, t in parciais]), "da junção da resposta")
    return ia(f"{chave}|final", final, ESQUEMA_JUNCAO, "pergunta"), chamadas + 1


def responder(
    conn: sqlite3.Connection,
    ia,
    pid: int,
    *,
    briefing: str | None = None,
    cfg_embeddings=None,
) -> Resultado:
    """Responde à pergunta ``pid`` (já gravada) e grava o resultado. Levanta ``Cancelada`` se pedirem para parar."""
    p = conn.execute("SELECT * FROM perguntas_ia WHERE id = ?", (pid,)).fetchone()
    m = material(conn, p["alvo"])
    if not m.linhas:
        raise SemMaterial("Não há itens com conteúdo para a IA ler.")
    anteriores = historico(conn, p["anterior_id"])
    pergunta, perfil, chave = p["pergunta"], ia.prov.perfil, f"pergunta|{pid}"
    modo: Modo = p["modo"]
    permitidas: set[int] | None = None  # na junção da varredura: as refs que vieram nos parciais
    busca = None
    if modo == "inteira" and not cabe_inteira(m, perfil, pergunta, anteriores, briefing):
        modo = "trechos"  # o histórico do seguimento passou do que cabia
    if modo == "inteira":
        dados = ia(
            chave,
            conferir_janela(perfil, pedido(m, m.linhas, pergunta, briefing, anteriores=anteriores), "da pergunta"),
            ESQUEMA,
            "pergunta",
        )
        lidos, chamadas = len(m.linhas), 1
    elif modo == "trechos":
        sel, obs, busca = selecionar(conn, m, perfil, pergunta, anteriores, briefing, cfg_embeddings)
        msgs = conferir_janela(
            perfil, pedido(m, sel, pergunta, briefing, anteriores=anteriores, observacao=obs), "da pergunta"
        )
        dados = ia(chave, msgs, ESQUEMA, "pergunta")
        lidos, chamadas = len(sel), 1
    else:
        partes = lotes(m, perfil, pergunta, anteriores, briefing)
        total = len(partes) + (1 if len(partes) > 1 else 0)
        _progresso(conn, pid, 0, total)
        parciais: list[tuple[str, str]] = []
        dados, fora, refs = {}, 0, m.refs()
        for n, lote in enumerate(partes, 1):
            if _cancelada(conn, pid):
                raise Cancelada()
            per = m.periodo(lote)
            obs = f"parte {n} de {len(partes)} da conversa, {per}" if len(partes) > 1 else ""
            msgs = conferir_janela(
                perfil, pedido(m, lote, pergunta, briefing, anteriores=anteriores, observacao=obs), "da varredura"
            )
            dados = ia(f"{chave}|{n}", msgs, ESQUEMA, "pergunta")
            if dados.get("encontrou") and dados.get("paragrafos"):
                texto, f = _parcial(n, per, dados, {refs[ln.item_id] for ln in lote})
                fora += f
                if texto:
                    parciais.append((per, texto))
            _progresso(conn, pid, n, total)
        chamadas = len(partes)
        if len(partes) > 1:
            if not parciais:
                dados = {"encontrou": False, "paragrafos": []}
            else:
                if _cancelada(conn, pid):
                    raise Cancelada()
                dados, extra = _juntar(ia, m, pergunta, briefing, anteriores, parciais, chave, pid, conn)
                chamadas += extra
                permitidas = set().union(*(_refs_do_texto(t) for _, t in parciais))
            _progresso(conn, pid, total, total)
        lidos = len(m.linhas)
    resposta, invalidas = validar(dados, m, permitidas)
    if modo == "varredura" and len(partes) > 1:  # com um lote só a resposta é o próprio lote
        invalidas += fora
    if permitidas is not None:  # houve junção
        if _cancelada(conn, pid):
            raise Cancelada()
        resposta["paragrafos"] = conferir_divergencias(ia, resposta["paragrafos"], pergunta, chave)
    resposta["paragrafos"] = conferir_datas(resposta["paragrafos"], m, pergunta)
    if not resposta["paragrafos"]:
        resposta["paragrafos"] = [
            {"texto": "A IA não encontrou nos itens lidos a resposta a esta pergunta.", "itens": [], "sem_fonte": True}
        ]
    resposta["modo"] = modo
    return Resultado(resposta, lidos, chamadas, invalidas, busca)
