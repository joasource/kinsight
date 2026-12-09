"""Pergunte à IA: limites, o material do alvo (itens numerados [ref N]) e as perguntas anteriores do seguimento."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Literal

from kinsight import colecoes as col
from kinsight.pipeline.blocos import cabecalho_conversa
from kinsight.pipeline.conteudo import ROTULO_TIPO, Remetentes, conteudos, data_item, linha_contexto
from kinsight.query import ativa
from kinsight.sintese.base import (
    estimar_tokens,
)

PROMPT_VERSAO = "1.2"  # 1.1: divergência entre partes na junção da varredura; 1.2: datas DD/MM/AAAA nos itens
Modo = Literal["inteira", "trechos", "varredura"]
Estado = Literal["pensando", "pronta", "falhou", "cancelada"]

MAX_PERGUNTA = 2000
MAX_TEXTO_ITEM = 1500  # caracteres do texto de um item no pedido
MAX_DESCRICAO = 400  # descrição de imagem por IA
MAX_PARAGRAFOS = 10
MAX_TEXTO_PARAGRAFO = 1200
MAX_REFS = 12
MAX_HISTORICO = 3  # perguntas anteriores que vão junto no seguimento
MAX_CONTEXTO = 1500  # resumo do dossiê / memória (sem ref)
FRACAO_TRECHOS = 0.7  # do que o pedido pode ocupar, para os itens no modo trechos


VIZINHOS = 1  # itens antes e depois de cada achado, no modo trechos


class SemMaterial(ValueError):
    """O alvo não tem nada que a IA possa ler."""


def _limpo(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


# ─── Material ────────────────────────────────────────────────────────────────


@dataclass
class Linha:
    item_id: int
    ts: str | None
    texto: str  # a linha, sem a ref

    def custo(self) -> int:
        return estimar_tokens(self.texto) + 4


@dataclass
class Material:
    alvo: str
    titulo: str
    cabecalho: str
    contexto: str = ""  # resumo do dossiê ou da memória (orientação, sem ref)
    conversa_id: int | None = None
    linhas: list[Linha] = field(default_factory=list)

    def refs(self) -> dict[int, int]:
        return {ln.item_id: n for n, ln in enumerate(self.linhas, 1)}

    def tokens(self) -> int:
        return sum(ln.custo() for ln in self.linhas)

    @staticmethod
    def periodo(linhas: list[Linha]) -> str:
        ds = [ln.ts[:10] for ln in linhas if ln.ts]
        if not ds:
            return "datas desconhecidas"
        br = lambda d: f"{d[8:10]}/{d[5:7]}/{d[:4]}"  # noqa: E731
        return br(ds[0]) if ds[0] == ds[-1] else f"{br(ds[0])} a {br(ds[-1])}"


_CAMPOS = """a.id, a.tipo, a.ts_local, a.texto, a.transcricao, a.duracao, a.remetente, a.remetente_nome,
    a.de_titular, a.encaminhada, l.resumo, coalesce(c.rotulo, c.nome, c.numero, c.jid) AS conversa_nome"""
_FROM = "FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id LEFT JOIN llm_itens l ON l.audio_id = a.id"


def _contexto_conversa(conn: sqlite3.Connection, conversa_id: int) -> str:
    d = conn.execute("SELECT conteudo FROM dossies WHERE conversa_id = ?", (conversa_id,)).fetchone()
    if d:
        sint = json.loads(d[0]).get("sintese") or []
        texto = " ".join(s.get("texto", "") if isinstance(s, dict) else str(s) for s in sint)
        if texto.strip():
            return "Resumo da conversa pelo dossiê da IA: " + _limpo(
                re.sub(r"\(#\d+(?:, #\d+)*\)", "", texto), MAX_CONTEXTO
            )
    m = conn.execute("SELECT memoria FROM memorias_conversa WHERE conversa_id = ?", (conversa_id,)).fetchone()
    if m and (resumo := json.loads(m[0]).get("resumo")):
        return "Resumo da conversa pela memória da IA: " + _limpo(resumo, MAX_CONTEXTO)
    return ""


def material(conn: sqlite3.Connection, alvo: str | int) -> Material:
    """Todos os itens do alvo (conversa ou coleção) que têm algo a ler, em ordem de data. KeyError: alvo não existe."""
    alvo = str(alvo)
    if col.eh_chave(alvo):
        cab = col.cabecalho(conn, alvo)
        rows = col.itens(conn, alvo, _CAMPOS, _FROM)
        m = Material(
            alvo,
            cab["nome"],
            f"Coleção do aparelho: {cab['nome']} ({cab.get('sub') or ''}). Os itens vêm de várias conversas e de "
            "arquivos do aparelho sem conversa; cada linha diz de onde.",
        )
    else:
        if not alvo.isdigit():
            raise KeyError("Conversa não encontrada.")
        conv = conn.execute(
            "SELECT c.*, ct.numero AS conta_numero, ct.rotulo AS conta_rotulo FROM conversas c "
            "LEFT JOIN contas ct ON ct.id = c.conta_id WHERE c.id = ?",
            (int(alvo),),
        ).fetchone()
        if conv is None:
            raise KeyError("Conversa não encontrada.")
        rows = conn.execute(
            f"SELECT {_CAMPOS} {_FROM} WHERE a.conversa_id = ? AND {ativa()} "
            "ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id",
            (int(alvo),),
        ).fetchall()
        m = Material(
            alvo,
            conv["rotulo"] or conv["nome"] or conv["numero"] or conv["jid"] or f"Conversa {alvo}",
            cabecalho_conversa(conv),
            _contexto_conversa(conn, int(alvo)),
            int(alvo),
        )
    conts = conteudos(conn, rows)
    rem = Remetentes(conn)
    com_ligacoes = any(r["tipo"] == "ligacao" for r in rows)
    colecao = col.eh_chave(alvo)
    for r in rows:
        c = conts[r["id"]]
        de = rem.rotulo(r["remetente"], r["remetente_nome"], r["de_titular"])
        onde = f" · em {r['conversa_nome']}" if colecao and r["conversa_nome"] else ""
        texto = " ".join((c.citavel or "").split())
        if texto or c.descricao:
            if len(texto) > MAX_TEXTO_ITEM:
                texto = texto[:MAX_TEXTO_ITEM] + "…"
            if c.descricao:
                texto += f"{' ' if texto else ''}(descrição da imagem por IA, não é texto do item: "
                texto += f"{_limpo(c.descricao, MAX_DESCRICAO)})"
            data = data_item(r["ts_local"], br=True)
            tipo = ROTULO_TIPO.get(c.tipo, c.tipo) + (" encaminhado" if r["encaminhada"] else "")
            linha = f"{data}{f' · de {de}' if de else ''} · {tipo}{onde}: {texto}"
        else:
            if not (linha := linha_contexto(r, c, de, com_ligacoes=com_ligacoes, data_br=True)):
                continue
            linha += onde
        m.linhas.append(Linha(r["id"], r["ts_local"], linha))
    return m


def historico(conn: sqlite3.Connection, anterior_id: int | None) -> list[dict]:
    """As perguntas anteriores do seguimento (as prontas), da mais antiga à mais recente, até MAX_HISTORICO."""
    out: list[dict] = []
    vistos: set[int] = set()
    while anterior_id and len(out) < MAX_HISTORICO and anterior_id not in vistos:
        vistos.add(anterior_id)
        r = conn.execute(
            "SELECT pergunta, resposta, estado, anterior_id FROM perguntas_ia WHERE id = ?", (anterior_id,)
        ).fetchone()
        if r is None:
            break
        if r["estado"] == "pronta" and r["resposta"]:
            out.append({"pergunta": r["pergunta"], **json.loads(r["resposta"])})
        anterior_id = r["anterior_id"]
    return list(reversed(out))
