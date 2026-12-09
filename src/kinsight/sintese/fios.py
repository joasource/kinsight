"""Fios abertos: os assuntos pendentes que a memória da análise acompanhou em cada conversa.

A análise por LLM lê cada conversa em ordem e, a cada bloco, devolve a memória atualizada com os
"fios abertos" (pagamentos combinados, entregas marcadas, pessoas a identificar) e retira os que se
resolveram. Aqui esse histórico é percorrido bloco a bloco para saber, de cada fio, **em que áudios
surgiu**, até onde foi acompanhado e se continua aberto no fim da conversa ou se a IA o encerrou.
Nenhuma chamada ao modelo: é só a consolidação do que já foi gravado.

O modelo reescreve os fios de um bloco para outro; redações parecidas (ou uma que contém a outra) são
tratadas como o mesmo fio.
"""

from __future__ import annotations

import difflib
import json
import sqlite3

from kinsight.db import now_iso
from kinsight.pipeline.analise import normalizar

SEMELHANCA_MIN = 0.72


def _mesmo_fio(a: str, b: str) -> bool:
    if a == b or (min(len(a), len(b)) >= 25 and (a in b or b in a)):
        return True
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= SEMELHANCA_MIN


def historico(conn: sqlite3.Connection, conversa_id: int) -> list[dict]:
    """Fios de uma conversa: redação final, situação e áudios de origem, na ordem em que surgiram."""
    mem = conn.execute("SELECT bloco_id FROM memorias_conversa WHERE conversa_id = ?", (conversa_id,)).fetchone()
    if mem is None or mem[0] is None:
        return []
    analise = conn.execute("SELECT analise_id FROM analise_blocos WHERE id = ?", (mem[0],)).fetchone()
    if analise is None:
        return []
    blocos = conn.execute(
        "SELECT id, audio_ids, memoria FROM analise_blocos WHERE analise_id = ? AND conversa_id = ? "
        "AND memoria IS NOT NULL AND estado != 'falha' ORDER BY seq",
        (analise[0], conversa_id),
    ).fetchall()
    fios: list[dict] = []
    for b in blocos:
        audios = json.loads(b["audio_ids"])
        atuais = [str(f).strip() for f in (json.loads(b["memoria"]).get("fios_abertos") or []) if str(f).strip()]
        presentes: set[int] = set()
        for texto in atuais:
            norm = normalizar(texto)
            if not norm:
                continue
            achado = next(
                (
                    i
                    for i, f in enumerate(fios)
                    if i not in presentes
                    and f["situacao"] == "aberto"
                    and any(_mesmo_fio(norm, n) for n in f["_normas"])
                ),
                None,
            )
            if achado is None:
                fios.append(
                    {
                        "texto": texto,
                        "chave": norm,
                        "_normas": [norm],
                        "situacao": "aberto",
                        "audio_inicio": audios[0] if audios else None,
                        "audios": audios,
                        "audio_fim": audios[-1] if audios else None,
                    }
                )
                presentes.add(len(fios) - 1)
            else:
                f = fios[achado]
                f["texto"], f["audio_fim"] = texto, audios[-1] if audios else f["audio_fim"]
                if norm not in f["_normas"]:
                    f["_normas"].append(norm)
                presentes.add(achado)
        for i, f in enumerate(fios):
            if i not in presentes and f["situacao"] == "aberto":
                f["situacao"] = "encerrado"
    for f in fios:
        del f["_normas"]
    return fios


def consolidar(conn: sqlite3.Connection, conversas: list[int] | None = None) -> dict:
    """Grava os fios das conversas analisadas, preservando o que o analista decidiu sobre cada um."""
    if conversas is None:
        conversas = [r[0] for r in conn.execute("SELECT conversa_id FROM memorias_conversa")]
    agora = now_iso()
    n = abertos = 0
    for cid in conversas:
        fios = historico(conn, cid)
        chaves = [f["chave"] for f in fios]
        conn.execute(
            f"DELETE FROM fios WHERE conversa_id = ? AND estado = 'pendente' AND texto_norm NOT IN "
            f"({','.join('?' * len(chaves))})",
            (cid, *chaves),
        )
        for f in fios:
            conn.execute(
                "INSERT INTO fios(conversa_id, texto, texto_norm, situacao, audio_inicio, audio_fim, audios, "
                "atualizado_em) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(conversa_id, texto_norm) DO UPDATE SET "
                "texto=excluded.texto, situacao=excluded.situacao, audio_inicio=excluded.audio_inicio, "
                "audio_fim=excluded.audio_fim, audios=excluded.audios, atualizado_em=excluded.atualizado_em",
                (
                    cid,
                    f["texto"],
                    f["chave"],
                    f["situacao"],
                    f["audio_inicio"],
                    f["audio_fim"],
                    json.dumps(f["audios"]),
                    agora,
                ),
            )
            n += 1
            abertos += f["situacao"] == "aberto"
    conn.commit()
    return {"conversas": len(conversas), "fios": n, "abertos": abertos}
