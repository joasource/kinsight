"""Temas do caso: os áudios relevantes agrupados pelo significado, com nome e descrição dados pela IA.

1. Cada áudio relevante vira um vetor: a média dos vetores dos seus trechos no índice da busca
   semântica (Etapa 3a), normalizada. Conteúdo repetido (herdado) entra uma vez só.
2. K-médias esférico (similaridade de cosseno), com semente fixa: a mesma entrada dá os mesmos grupos.
   O número de grupos cresce com a raiz do número de áudios.
3. Grupos pequenos demais vão para "Outros assuntos".
4. A IA lê os resumos dos áudios mais centrais de cada grupo e propõe nome e descrição.

Os temas são recalculados a cada execução. Um nome dado pelo analista é mantido quando o novo grupo
tem, em sua maior parte, os mesmos áudios do grupo renomeado.
"""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Callable

import numpy as np

from kinsight.db import now_iso
from kinsight.entidades.resolucao import ConsultaIA

MIN_GRUPO = 3
MAX_TEMAS = 40
AMOSTRA_NOME = 10
SEMENTE = 20260928
JACCARD_MANTER = 0.5

SISTEMA = """\
Você é analista de inteligência policial. Recebe resumos de áudios de WhatsApp apreendidos que um \
algoritmo agrupou por semelhança de assunto. Dê ao grupo:
- "nome": um título curto (até 6 palavras) para o assunto comum, sem nomes de pessoas a menos que \
sejam o próprio assunto;
- "descricao": uma frase (até 30 palavras) dizendo o que esses áudios tratam.
Se os resumos não tiverem assunto comum claro, diga isso na descrição. Não invente fatos."""

# Casos com mensagens (UFDR): os resumos são de mensagens, áudios e mídias.
SISTEMA_MSG = SISTEMA.replace(
    "resumos de áudios de WhatsApp apreendidos", "resumos de itens (mensagens, áudios e mídias) de WhatsApp apreendidos"
).replace("o que esses áudios tratam", "o que esses itens tratam")

ESQUEMA = {
    "type": "object",
    "properties": {"nome": {"type": "string"}, "descricao": {"type": "string"}},
    "required": ["nome", "descricao"],
    "additionalProperties": False,
}


def vetores(conn: sqlite3.Connection, modelo: str, min_relevancia: int = 2) -> tuple[list[int], np.ndarray]:
    """IDs e vetores (média dos trechos, norma 1) dos áudios relevantes indexados."""
    rows = conn.execute(
        """
        SELECT e.audio_id, e.vetor FROM emb_trechos e JOIN llm_itens l ON l.audio_id = e.audio_id
        LEFT JOIN revisoes rv ON rv.audio_id = e.audio_id
        WHERE e.modelo = ? AND l.herdado_de IS NULL AND coalesce(rv.relevancia, l.relevancia) >= ?
        ORDER BY e.audio_id, e.seq""",
        (modelo, min_relevancia),
    ).fetchall()
    ids: list[int] = []
    somas: list[np.ndarray] = []
    for aid, blob in rows:
        v = np.frombuffer(blob, np.float32)
        if ids and ids[-1] == aid:
            somas[-1] = somas[-1] + v
        else:
            ids.append(aid)
            somas.append(v.astype(np.float64))
    if not ids:
        return [], np.zeros((0, 0), np.float32)
    m = np.vstack(somas)
    m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-12)
    return ids, m.astype(np.float32)


def n_grupos(n: int) -> int:
    return max(1, min(MAX_TEMAS, round(math.sqrt(n / 2)))) if n >= 2 * MIN_GRUPO else 1


def kmedias(x: np.ndarray, k: int, iteracoes: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """K-médias esférico com inicialização k-means++ determinística. Devolve (rótulos, centros)."""
    rng = np.random.default_rng(SEMENTE)
    n = len(x)
    centros = [x[rng.integers(n)]]
    for _ in range(1, k):
        dist = 1 - np.max(x @ np.array(centros).T, axis=1)
        dist = np.clip(dist, 0, None) ** 2
        p = dist / dist.sum() if dist.sum() > 0 else np.full(n, 1 / n)
        centros.append(x[rng.choice(n, p=p)])
    c = np.array(centros)
    rotulos = np.full(n, -1)
    for _ in range(iteracoes):
        novos = np.argmax(x @ c.T, axis=1)
        if np.array_equal(novos, rotulos):
            break
        rotulos = novos
        for j in range(k):
            membros = x[rotulos == j]
            if len(membros):
                s = membros.sum(axis=0)
                c[j] = s / max(np.linalg.norm(s), 1e-12)
    return rotulos, c


def _nomes_do_analista(conn: sqlite3.Connection) -> list[tuple[set[int], str, str | None]]:
    return [
        (
            {r[0] for r in conn.execute("SELECT audio_id FROM tema_audios WHERE tema_id = ?", (t["id"],))},
            t["nome"],
            t["descricao"],
        )
        for t in conn.execute("SELECT id, nome, descricao FROM temas WHERE nome_origem = 'analista'")
    ]


def agrupar(
    conn: sqlite3.Connection,
    modelo: str,
    ia: ConsultaIA | None,
    min_relevancia: int = 2,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    ids, x = vetores(conn, modelo, min_relevancia)
    if len(ids) < MIN_GRUPO:
        raise ValueError(
            f"Só {len(ids)} áudio(s) relevante(s) indexado(s): poucos para formar temas. Rode a "
            "análise por LLM e a indexação da busca semântica antes."
        )
    k = n_grupos(len(ids))
    rotulos, centros = kmedias(x, k)
    sims = np.einsum("ij,ij->i", x, centros[rotulos])
    grupos: list[tuple[list[int], list[float]]] = []
    outros: tuple[list[int], list[float]] = ([], [])
    for j in range(k):
        idx = np.where(rotulos == j)[0]
        idx = idx[np.argsort(-sims[idx])]
        membros = ([ids[i] for i in idx], [float(sims[i]) for i in idx])
        if len(idx) >= MIN_GRUPO:
            grupos.append(membros)
        else:
            outros[0].extend(membros[0])
            outros[1].extend(membros[1])
    grupos.sort(key=lambda g: -len(g[0]))

    from kinsight.pipeline.conteudo import com_mensagens

    msgs = com_mensagens(conn)
    anteriores = _nomes_do_analista(conn)
    resumos = dict(conn.execute("SELECT audio_id, coalesce(resumo, '') FROM llm_itens"))
    nomeados = []
    for n, (membros, s) in enumerate(grupos):
        if progresso:
            progresso(n, len(grupos))
        nome, desc, origem = f"Tema {n + 1}", None, "sistema"
        conj = set(membros)
        manter = next(
            ((nm, ds) for aud, nm, ds in anteriores if aud and len(aud & conj) / len(aud | conj) >= JACCARD_MANTER),
            None,
        )
        if manter:
            (nome, desc), origem = manter, "analista"
        elif ia is not None:
            amostra = [resumos.get(a) or "" for a in membros[:AMOSTRA_NOME]]
            texto = "\n".join(f"- {r}" for r in amostra if r)
            if texto:
                d = ia(
                    f"tema|{','.join(map(str, sorted(membros[:AMOSTRA_NOME])))}",
                    [
                        {"role": "system", "content": SISTEMA_MSG if msgs else SISTEMA},
                        {
                            "role": "user",
                            "content": f"## Resumos ({len(membros)} {'itens' if msgs else 'áudios'} "
                            "no grupo; os mais "
                            f"centrais)\n{texto}\n\nResponda em JSON.",
                        },
                    ],
                    ESQUEMA,
                    "tema",
                )
                nome = " ".join(str(d.get("nome") or "").split())[:80] or nome
                desc = " ".join(str(d.get("descricao") or "").split())[:400] or None
                origem = "llm"
        nomeados.append((nome, desc, origem, membros, s))
    if outros[0]:
        nomeados.append(("Outros assuntos", "Áudios que não formaram grupo com outros.", "sistema", *outros))

    agora = now_iso()
    conn.execute("DELETE FROM temas")
    for nome, desc, origem, membros, s in nomeados:
        tid = conn.execute(
            "INSERT INTO temas(nome, descricao, nome_origem, n_audios, coesao, criado_em) VALUES (?,?,?,?,?,?)",
            (nome, desc, origem, len(membros), round(float(np.mean(s)), 4), agora),
        ).lastrowid
        conn.executemany(
            "INSERT INTO tema_audios(tema_id, audio_id, similaridade) VALUES (?,?,?)",
            [(tid, a, round(v, 4)) for a, v in zip(membros, s, strict=True)],
        )
    conn.commit()
    if progresso:
        progresso(len(grupos), len(grupos))
    return {
        "audios": len(ids),
        "temas": len(grupos),
        "outros": len(outros[0]),
        "nomes_mantidos": sum(1 for x in nomeados if x[2] == "analista"),
    }


def previsao(conn: sqlite3.Connection, modelo: str, min_relevancia: int = 2) -> dict:
    ids, _ = vetores(conn, modelo, min_relevancia)
    return {"audios_indexados": len(ids), "temas_previstos": n_grupos(len(ids)) if len(ids) >= MIN_GRUPO else 0}
