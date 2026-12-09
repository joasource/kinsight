"""Avaliação às cegas de duas versões da transcrição.

Uma amostra (metade de áudios relevantes, metade sorteados) é mostrada ao analista, que ouve o
áudio e escolhe entre "transcrição 1" e "transcrição 2" sem saber qual versão é cada uma (a ordem é
sorteada por áudio). O resultado diz quantas vezes cada versão foi preferida e se a diferença é
estatisticamente consistente (teste do sinal, bilateral, sem os empates).
"""

from __future__ import annotations

import random
import secrets
import sqlite3
from datetime import datetime
from math import comb

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.db import now_iso
from kinsight.pipeline.analise import normalizar
from kinsight.transcricao import VERSAO_IPED, texto_versao

ESCOLHAS = ("1", "2", "empate", "ambas_ruins")
DURACAO_MIN = 2.0


def criar(conn: sqlite3.Connection, versao: str, n: int = 100, *, semente: int | None = None) -> dict:
    """Sorteia a amostra (áudios com arquivo e transcrição do IPED; um por conteúdo)."""
    rng = random.Random(semente if semente is not None else secrets.randbits(64))
    base = (
        """SELECT a.id, a.sha256 FROM audios a LEFT JOIN llm_itens l ON l.audio_id = a.id
              LEFT JOIN revisoes rv ON rv.audio_id = a.id
              WHERE """
        + tem_arquivo_sql("a", "audios")  # solto ou dentro de um zip
        + """ AND coalesce(a.duracao, 0) >= ? AND a.transcricao_versao IS NULL
                AND coalesce(a.transcricao, '') != '' {} ORDER BY a.id"""
    )
    relevantes = conn.execute(base.format("AND coalesce(rv.relevancia, l.relevancia) >= 2"), (DURACAO_MIN,)).fetchall()
    todos = conn.execute(base.format(""), (DURACAO_MIN,)).fetchall()
    vistos: set[str] = set()

    def sortear(rows, k: int) -> list[int]:
        rows = list(rows)
        rng.shuffle(rows)
        out = []
        for r in rows:
            if len(out) >= k:
                break
            chave = r["sha256"] or f"id{r['id']}"
            if chave in vistos:
                continue
            vistos.add(chave)
            out.append(r["id"])
        return out

    rel = sortear(relevantes, n // 2)
    alea = sortear(todos, n - len(rel))
    nome = f"avaliacao-{datetime.now():%Y%m%d-%H%M%S}"
    itens = [(a, "relevante") for a in rel] + [(a, "aleatorio") for a in alea]
    rng.shuffle(itens)
    agora = now_iso()
    for ordem, (aid, estrato) in enumerate(itens):
        v1, v2 = (VERSAO_IPED, versao) if rng.random() < 0.5 else (versao, VERSAO_IPED)
        conn.execute(
            "INSERT INTO avaliacoes_transcricao(nome, audio_id, estrato, versao_1, versao_2, ordem, "
            "criado_em) VALUES (?,?,?,?,?,?,?)",
            (nome, aid, estrato, v1, v2, ordem, agora),
        )
    conn.commit()
    return {"nome": nome, "audios": [a for a, _ in itens], "relevantes": len(rel), "aleatorios": len(alea)}


def listar(conn: sqlite3.Connection) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute("""
        SELECT nome, min(criado_em) AS criado_em, count(*) AS itens, count(escolha) AS avaliados,
               max(CASE WHEN versao_1 != 'iped' THEN versao_1 ELSE versao_2 END) AS versao
        FROM avaliacoes_transcricao GROUP BY nome ORDER BY nome DESC""")
    ]


def _iguais(t1: str | None, t2: str | None) -> bool:
    return t1 is not None and t2 is not None and normalizar(t1) == normalizar(t2)


def itens(conn: sqlite3.Connection, nome: str) -> list[dict]:
    """Itens às cegas: textos "1" e "2", sem dizer a versão. Item sem as duas transcrições fica pendente;
    textos iguais (ignorando caixa, acentos e pontuação) não precisam de voto."""
    out = []
    for r in conn.execute("SELECT * FROM avaliacoes_transcricao WHERE nome = ? ORDER BY ordem", (nome,)):
        t1, t2 = texto_versao(conn, r["audio_id"], r["versao_1"]), texto_versao(conn, r["audio_id"], r["versao_2"])
        out.append(
            {
                "audio_id": r["audio_id"],
                "ordem": r["ordem"],
                "texto_1": t1,
                "texto_2": t2,
                "pronto": t1 is not None and t2 is not None,
                "iguais": _iguais(t1, t2),
                "escolha": r["escolha"],
            }
        )
    if not out:
        raise KeyError("Avaliação não encontrada.")
    return out


def votar(conn: sqlite3.Connection, nome: str, audio_id: int, escolha: str | None, usuario: str | None) -> None:
    if escolha is not None and escolha not in ESCOLHAS:
        raise ValueError("Escolha inválida.")
    cur = conn.execute(
        "UPDATE avaliacoes_transcricao SET escolha = ?, usuario = ?, decidido_em = ? WHERE nome = ? AND audio_id = ?",
        (escolha, usuario if escolha else None, now_iso() if escolha else None, nome, audio_id),
    )
    if not cur.rowcount:
        raise KeyError("Item da avaliação não encontrado.")
    conn.commit()


def teste_do_sinal(a: int, b: int) -> float | None:
    """p-valor bilateral de a×b preferências sob a hipótese de que as duas versões são equivalentes."""
    n = a + b
    if not n:
        return None
    k = min(a, b)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2**n)


def resultado(conn: sqlite3.Connection, nome: str) -> dict:
    rows = conn.execute("SELECT * FROM avaliacoes_transcricao WHERE nome = ?", (nome,)).fetchall()
    if not rows:
        raise KeyError("Avaliação não encontrada.")
    versao = next(v for r in rows for v in (r["versao_1"], r["versao_2"]) if v != VERSAO_IPED)

    iguais = {
        r["audio_id"]
        for r in rows
        if _iguais(texto_versao(conn, r["audio_id"], r["versao_1"]), texto_versao(conn, r["audio_id"], r["versao_2"]))
    }

    def contar(sel) -> dict:
        c = {"iped": 0, "nova": 0, "empate": 0, "ambas_ruins": 0, "iguais": 0}
        for r in sel:
            if r["audio_id"] in iguais and not r["escolha"]:
                c["iguais"] += 1
            elif r["escolha"] in ("1", "2"):
                v = r["versao_1"] if r["escolha"] == "1" else r["versao_2"]
                c["iped" if v == VERSAO_IPED else "nova"] += 1
            elif r["escolha"]:
                c[r["escolha"]] += 1
        c["p_valor"] = teste_do_sinal(c["iped"], c["nova"])
        return c

    return {
        "nome": nome,
        "versao": versao,
        "itens": len(rows),
        "avaliados": sum(1 for r in rows if r["escolha"] or r["audio_id"] in iguais),
        "geral": contar(rows),
        "relevantes": contar([r for r in rows if r["estrato"] == "relevante"]),
        "aleatorios": contar([r for r in rows if r["estrato"] == "aleatorio"]),
    }
