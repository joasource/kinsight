"""Pergunte à IA: seleção dos trechos e previsão (cabe inteira, lotes da varredura)."""

from __future__ import annotations

import json
import re
import sqlite3
import statistics
from typing import Literal

from kinsight.log import logger
from kinsight.pipeline.blocos import CARACTERES_POR_TOKEN
from kinsight.sintese.base import (
    CARACTERES_POR_TOKEN_JANELA,
    em_lotes,
    limite_pedido,
    lote_na_janela,
    tokens_pedido,
)

from .base import FRACAO_TRECHOS, VIZINHOS, Linha, Material, material
from .prompts import pedido

log = logger(__name__)


TOKENS_LOTE = 5000  # lote da varredura na janela de referência (cresce com a janela, como o dossiê)
# Modo trechos: os achados das duas buscas, fundidos. Medido contra a varredura (kinsight medir-perguntas):
# cortar pela similaridade ou deixar só uma fração para os espalhados economizava ~35% dos tokens mas levava metade
# dos itens que a varredura citou (34% × 67%); os itens que contam nem sempre são os mais parecidos com a pergunta.
MAX_ACHADOS = 60
RRF_K = 60


# ─── Seleção dos trechos ─────────────────────────────────────────────────────

_PALAVRAS_VAZIAS = frozenset(
    """
a o as os um uma uns umas de do da dos das no na nos nas em por para pra pro com sem sobre entre ate até que qual
quais quando onde como quem porque porquê se e ou mas nao não sim ele ela eles elas isso isto esse essa este esta
aquele aquela foi era ser estar tem têm ter há houve qualquer algum alguma alguns algumas tudo todo toda todos todas
mais menos muito muita conversa conversas mensagem mensagens fala falam falou falaram disse dizem diz assunto alguém
alguem
""".split()  # noqa: SIM905
)


def _termos(pergunta: str) -> list[str]:
    vistos: list[str] = []
    for p in re.findall(r"\w+", pergunta.lower(), flags=re.UNICODE):
        if len(p) >= 3 and p not in _PALAVRAS_VAZIAS and p not in vistos:
            vistos.append(p)
    return vistos[:12]


def por_palavras(conn: sqlite3.Connection, pergunta: str, ids: set[int]) -> list[int]:
    """Itens do alvo com algum termo da pergunta (qualquer um), os que têm mais termos primeiro."""
    termos = _termos(pergunta)
    if not termos or not ids:
        return []
    fq = " OR ".join(f'"{t}"*' for t in termos)
    try:
        achados = [
            r[0]
            for r in conn.execute(
                "SELECT rowid FROM audios_fts WHERE audios_fts MATCH ? AND rowid IN (SELECT value FROM json_each(?)) "
                "ORDER BY rank LIMIT 500",
                (fq, json.dumps(sorted(ids))),
            )
        ]
    except sqlite3.OperationalError:
        return []
    return achados


Busca = Literal["ambas", "palavras", "significado_falhou"]


def por_significado(conn: sqlite3.Connection, cfg_embeddings, pergunta: str, ids: set[int]) -> tuple[list[int], Busca]:
    """Itens do alvo pela busca por significado e as buscas que valeram: "palavras" se o caso não tem o índice,
    "significado_falhou" se o Ollama não respondeu (a resposta sai só com a busca por palavras)."""
    if cfg_embeddings is None or not ids:
        return [], "palavras"
    from kinsight import semantica

    try:
        cliente = semantica.ClienteEmbeddings(cfg_embeddings, semantica.TEMPO_CONSULTA_S)
    except ValueError:
        return [], "palavras"
    try:
        return [a.audio_id for a in semantica.buscar(conn, cliente, pergunta, "semantica", ids, limite=300)], "ambas"
    except semantica.IndiceVazio:
        return [], "palavras"
    except semantica.ErroEmbeddings as e:
        log.info("Pergunte à IA sem a busca por significado: %s", e)
        return [], "significado_falhou"
    finally:
        cliente.fechar()


def achados(significado: list[int], palavras: list[int]) -> list[int]:
    """Os itens ligados à pergunta, do mais ao menos pertinente: as ordens das duas buscas fundidas pela RRF (como a
    busca híbrida), até ``MAX_ACHADOS``."""
    pontos: dict[int, float] = {}
    for lista in (significado[:MAX_ACHADOS], palavras[:MAX_ACHADOS]):
        for n, i in enumerate(lista):
            pontos[i] = pontos.get(i, 0.0) + 1 / (RRF_K + n + 1)
    return sorted(pontos, key=lambda i: -pontos[i])[:MAX_ACHADOS]


def _espalhados(n: int) -> list[int]:
    """Posições 0..n-1 numa ordem que cobre a conversa toda desde o começo (cada nova cai longe das anteriores)."""
    return sorted(range(n), key=lambda k: (k * 0.6180339887498949) % 1)


def trechos(m: Material, ordem: list[int], orcamento: int) -> list[Linha]:
    """Os achados (na ordem de pertinência) com os vizinhos, até o orçamento de tokens; o que sobra do orçamento vai
    para itens espalhados pela conversa (a busca não acha tudo: "dinheiro" × "15 mil em espécie").
    Em ordem de data."""
    pos = {ln.item_id: n for n, ln in enumerate(m.linhas)}
    escolhidos: set[int] = set()
    usado = 0
    for i in (i for i in ordem if i in pos):
        p = pos[i]
        grupo = [
            m.linhas[k].item_id
            for k in range(max(0, p - VIZINHOS), min(len(m.linhas), p + VIZINHOS + 1))
            if m.linhas[k].item_id not in escolhidos
        ]
        custo = sum(m.linhas[pos[x]].custo() for x in grupo)
        if usado + custo > orcamento:
            if usado + m.linhas[p].custo() <= orcamento and i not in escolhidos:  # só o achado, sem os vizinhos
                escolhidos.add(i)
                usado += m.linhas[p].custo()
            continue
        escolhidos.update(grupo)
        usado += custo
    for k in _espalhados(len(m.linhas)):
        ln = m.linhas[k]
        if ln.item_id not in escolhidos and usado + ln.custo() <= orcamento:
            escolhidos.add(ln.item_id)
            usado += ln.custo()
    return [ln for ln in m.linhas if ln.item_id in escolhidos]


def selecionar(
    conn: sqlite3.Connection,
    m: Material,
    perfil,
    pergunta: str,
    anteriores: list[dict] | None,
    briefing: str | None,
    cfg_embeddings=None,
) -> tuple[list[Linha], str, Busca]:
    """Os itens do modo trechos, a observação que vai com eles no pedido e as buscas que valeram."""
    ids = {ln.item_id for ln in m.linhas}
    significado, busca = por_significado(conn, cfg_embeddings, pergunta, ids)
    ordem = achados(significado, por_palavras(conn, pergunta, ids))
    orcamento = int((limite_pedido(perfil) - _reserva(pergunta, anteriores, m, briefing)) * FRACAO_TRECHOS)
    sel = trechos(m, ordem, max(orcamento, 50))
    obs = (
        f"o material tem {len(m.linhas)} itens; seguem {len(sel)}: os mais ligados à pergunta, com os vizinhos "
        "de cada um, e outros espalhados pela conversa. Se a resposta depender de algo fora deles, diga isso"
        if ordem
        else f"o material tem {len(m.linhas)} itens e a busca não achou nenhum ligado à pergunta; seguem "
        f"{len(sel)} espalhados pela conversa. Diga se não encontrar a resposta neles"
    )
    return sel, obs, busca


# ─── Previsão ────────────────────────────────────────────────────────────────


def _reserva(pergunta: str, anteriores: list[dict] | None, m: Material, briefing: str | None) -> int:
    """Tokens do pedido sem os itens (sistema, cabeçalho, histórico e pergunta)."""
    return tokens_pedido(pedido(m, [], pergunta, briefing, anteriores=anteriores)) + 64


def cabe_inteira(m: Material, perfil, pergunta: str = "", anteriores=None, briefing: str | None = None) -> bool:
    if m.tokens() > limite_pedido(perfil) * 2:  # nem perto: não monta o pedido inteiro só para medir
        return False
    return tokens_pedido(pedido(m, m.linhas, pergunta, briefing, anteriores=anteriores)) <= limite_pedido(perfil)


def tokens_lote(perfil, reserva: int = 0) -> int:
    """Lote da varredura: cresce com a janela, como o dossiê, mas nunca passa do que sobra na janela depois do
    pedido sem os itens (``reserva``: sistema, cabeçalho, histórico e pergunta), com folga de 10%."""
    sobra = (limite_pedido(perfil) - reserva) * 0.9
    cabe = int(min(sobra, limite_pedido(perfil) * 0.6) * CARACTERES_POR_TOKEN_JANELA / CARACTERES_POR_TOKEN)
    return max(100, min(lote_na_janela(perfil, TOKENS_LOTE), cabe))


def lotes(m: Material, perfil, pergunta: str = "", anteriores=None, briefing: str | None = None) -> list[list[Linha]]:
    reserva = _reserva(pergunta, anteriores, m, briefing) + 40  # + a observação "parte N de M"
    return em_lotes(m.linhas, Linha.custo, tokens_lote(perfil, reserva))


SEGUNDOS_CHAMADA = 15  # estimativa de uma chamada ao modelo quando o caso ainda não tem perguntas respondidas
AMOSTRA_CHAMADAS = 50  # últimas chamadas que entram na estimativa


def segundos_chamada(conn: sqlite3.Connection, modelo: str | None) -> float:
    """Mediana das últimas chamadas do Pergunte à IA neste caso (com o modelo do perfil, se já houver), para estimar
    o tempo da varredura. Mediana e não média: uma chamada que esperou o Ollama travado não infla a estimativa."""
    sql = (
        "SELECT duracao_s FROM sintese_ia WHERE chave LIKE 'pergunta|%' AND duracao_s > 0{} ORDER BY rowid DESC LIMIT ?"
    )
    ds = [r[0] for r in conn.execute(sql.format(" AND modelo = ?"), (modelo or "", AMOSTRA_CHAMADAS))] or [
        r[0] for r in conn.execute(sql.format(""), (AMOSTRA_CHAMADAS,))
    ]
    return round(statistics.median(ds), 1) if ds else SEGUNDOS_CHAMADA


def previa(conn: sqlite3.Connection, alvo: str, perfil, briefing: str | None = None) -> dict:
    m = material(conn, alvo)
    n_lotes = len(lotes(m, perfil, briefing=briefing)) if perfil and m.linhas else 0
    return {
        "itens": len(m.linhas),
        "tokens": m.tokens(),
        "cabe_inteira": bool(perfil and m.linhas and cabe_inteira(m, perfil, briefing=briefing)),
        "lotes_varredura": n_lotes,
        "chamadas_varredura": n_lotes + (1 if n_lotes > 1 else 0),
        "segundos_chamada": segundos_chamada(conn, perfil.modelo if perfil else None),
    }
