"""Mescla das classificações da IA, com a análise de origem (perfil, modelo, prompt) registrada no destino."""

from __future__ import annotations

import json

from kinsight.db import now_iso
from kinsight.resultados.base import MAX_EXEMPLOS, _contando
from kinsight.resultados.mapas import _Mapas


def _analise_importada(conn, n: dict | None, cache: dict, pacote: dict) -> int | None:
    """Análise de origem do resultado importado: uma linha ``analises`` por (início, perfil, modelo, prompt), marcada em
    ``escopo`` como importada. Sem contagens nem blocos: o que ela guarda é a proveniência."""
    if not n:
        return None
    chave = (n["iniciado_em"], n.get("perfil"), n.get("modelo"), n.get("prompt_versao"))
    if chave in cache:
        return cache[chave]
    r = conn.execute(
        "SELECT id FROM analises WHERE iniciado_em = ? AND perfil = ? AND modelo = ? AND prompt_versao = ?",
        (chave[0], chave[1] or "", chave[2] or "", chave[3] or ""),
    ).fetchone()
    if r:
        cache[chave] = r[0]
        return r[0]
    cur = conn.execute(
        "INSERT INTO analises(iniciado_em, finalizado_em, estado, perfil, provedor, modelo, remoto, prompt_versao, "
        "contexto_hash, escopo, usuario) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            n["iniciado_em"],
            n["iniciado_em"],
            "concluida",
            n.get("perfil") or "",
            n.get("provedor") or "",
            n.get("modelo") or "",
            n.get("remoto") or 0,
            n.get("prompt_versao") or "",
            n.get("contexto_hash"),
            json.dumps({"importada_de": pacote.get("computador"), "caso": pacote.get("caso")}, ensure_ascii=False),
            "importado",
        ),
    )
    cache[chave] = cur.lastrowid
    return cur.lastrowid


def _mesclar_classificacoes(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, ctx) -> set[int]:
    pacote = ctx["manifesto"]
    analises: dict = {}
    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        aid = mapas.item(d["fonte"], d["item"])
        if aid is None:
            st["sem_correspondencia"] += 1
            continue
        atual = conn.execute("SELECT relevancia, resumo FROM llm_itens WHERE audio_id = ?", (aid,)).fetchone()
        if atual is not None:
            if atual[0] == d["relevancia"] and (atual[1] or "") == (d.get("resumo") or ""):
                st["iguais"] += 1
            else:
                st["conflitos"] += 1
                if len(exemplos) < MAX_EXEMPLOS:
                    exemplos.append({"dominio": "classificacoes", "item": aid})
            continue
        h = mapas.item(*d["herdado"]) if d.get("herdado") else None
        conn.execute(
            """INSERT INTO llm_itens(audio_id, bloco_id, analise_id, relevancia, categorias, resumo, trechos,
                                     trechos_ok, herdado_de, texto_hash, atualizado_em)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                aid,
                None,
                _analise_importada(conn, d.get("analise"), analises, pacote),
                d["relevancia"],
                d.get("categorias"),
                d.get("resumo"),
                d.get("trechos"),
                d.get("trechos_ok"),
                h,
                d.get("texto_hash"),
                d.get("atualizado_em") or now_iso(),
            ),
        )
        conn.executemany(
            "INSERT OR IGNORE INTO llm_item_categorias(audio_id, categoria) VALUES (?,?)",
            [(aid, c) for c in d.get("categorias_itens") or []],
        )
        conn.executemany(
            "INSERT INTO mencoes(audio_id, tipo, valor, valor_norm, confere) VALUES (?,?,?,?,?)",
            [(aid, m["tipo"], m["valor"], m["valor_norm"], m.get("confere")) for m in d.get("mencoes") or []],
        )
        st["novos"] += 1
    return set()
