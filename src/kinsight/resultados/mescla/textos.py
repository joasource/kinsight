"""Mescla do que é texto: versões de transcrição, texto das mídias e os embeddings da busca."""

from __future__ import annotations

import base64

from kinsight.resultados.base import MAX_EXEMPLOS, _colunas, _contando
from kinsight.resultados.mapas import _Mapas


def _mesclar_transcricoes(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, _ctx=None) -> set[int]:
    cols_local = set(_colunas(conn, "transcricoes", ("id",)))
    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        aid = mapas.item(d["fonte"], d["item"])
        if aid is None:
            st["sem_correspondencia"] += 1
            continue
        atual = conn.execute(
            "SELECT texto FROM transcricoes WHERE audio_id = ? AND versao = ?", (aid, d["versao"])
        ).fetchone()
        if atual is not None:
            if (atual[0] or "") == (d.get("texto") or ""):
                st["iguais"] += 1
            else:
                st["conflitos"] += 1
                if len(exemplos) < MAX_EXEMPLOS:
                    exemplos.append({"dominio": "transcricoes", "item": aid, "versao": d["versao"]})
            continue
        h = mapas.item(*d["herdado"]) if d.get("herdado") else None
        reg = {c: d.get(c) for c in cols_local if c in d and c not in ("audio_id", "herdado_de")}
        reg.update(audio_id=aid, herdado_de=h)
        conn.execute(
            f"INSERT INTO transcricoes({','.join(reg)}) VALUES ({','.join('?' * len(reg))})", list(reg.values())
        )
        st["novos"] += 1
    return set()


def _mesclar_extracoes(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, _ctx=None) -> set[int]:
    cols_local = set(_colunas(conn, "extracoes", ("id",)))
    tocados: set[int] = set()
    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        ax = mapas.anexo(d["fonte"], d["item"], d["seq"])
        if ax is None:
            st["sem_correspondencia"] += 1
            continue
        anexo_id, sha_local = ax
        if sha_local and d.get("anexo_sha256") and sha_local.lower() != d["anexo_sha256"].lower():
            st["arquivo_diferente"] += 1
            continue
        atual = conn.execute(
            "SELECT texto, status FROM extracoes WHERE anexo_id = ? AND tipo = ? AND versao = ?",
            (anexo_id, d["tipo"], d["versao"]),
        ).fetchone()
        if atual is not None:
            if (atual[0] or "") == (d.get("texto") or "") and atual[1] == d["status"]:
                st["iguais"] += 1
            else:
                st["conflitos"] += 1
                if len(exemplos) < MAX_EXEMPLOS:
                    exemplos.append(
                        {"dominio": "extracoes", "anexo": anexo_id, "tipo": d["tipo"], "versao": d["versao"]}
                    )
            continue
        h = None
        if d.get("herdado"):
            hx = mapas.anexo(*d["herdado"])
            h = hx[0] if hx else None
        reg = {c: d.get(c) for c in cols_local if c in d and c not in ("anexo_id", "herdado_de")}
        reg.update(anexo_id=anexo_id, herdado_de=h)
        # Só vira "em uso" se o anexo não tinha outra versão em uso: a escolha do destino prevalece.
        if conn.execute(
            "SELECT 1 FROM extracoes WHERE anexo_id = ? AND tipo = ? AND em_uso = 1", (anexo_id, d["tipo"])
        ).fetchone():
            reg["em_uso"] = 0
        conn.execute(f"INSERT INTO extracoes({','.join(reg)}) VALUES ({','.join('?' * len(reg))})", list(reg.values()))
        st["novos"] += 1
        a = conn.execute("SELECT audio_id FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
        if a:
            tocados.add(a[0])
    return tocados


def _mesclar_embeddings(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, _ctx=None) -> set[int]:
    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        aid = mapas.item(d["fonte"], d["item"])
        if aid is None:
            st["sem_correspondencia"] += 1
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO emb_trechos(audio_id, modelo, seq, inicio, fim, texto_hash, vetor) "
            "VALUES (?,?,?,?,?,?,?)",
            (aid, d["modelo"], d["seq"], d["inicio"], d["fim"], d["texto_hash"], base64.b64decode(d["vetor"])),
        )
        st["novos" if cur.rowcount else "iguais"] += 1
    return set()
