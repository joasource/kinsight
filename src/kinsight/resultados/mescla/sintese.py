"""Mescla dos produtos da síntese: fatos, temas, dossiês das conversas e fios abertos."""

from __future__ import annotations

import json

from kinsight.db import now_iso
from kinsight.resultados.base import MAX_EXEMPLOS, _contando
from kinsight.resultados.mapas import _Mapas


def _mesclar_fatos(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, _ctx=None) -> set[int]:
    """Fatos chegam ``sugerido``, sem nota nem decisão. A ``chave`` é recalculada aqui (conversa e item deste
    banco), então um fato já extraído ou já importado é reconhecido; o mesmo fato com valor ou data diferentes é
    conflito e o local fica. A conferência da citação é refeita contra o texto do item daqui."""
    from kinsight.pipeline.analise import normalizar, trecho_confere
    from kinsight.sintese.fatos import _chave

    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        aid = mapas.item(d["fonte"], d["item"])
        if aid is None:
            st["sem_correspondencia"] += 1
            continue
        item = conn.execute("SELECT conversa_id, transcricao, texto, midia FROM audios WHERE id = ?", (aid,)).fetchone()
        chave = _chave(item[0], aid, d["tipo"], d["descricao"])
        atual = conn.execute("SELECT valor, quando FROM fatos WHERE chave = ?", (chave,)).fetchone()
        if atual is not None:
            if (atual[0] or "", atual[1] or "") == (d.get("valor") or "", d.get("quando") or ""):
                st["iguais"] += 1
            else:
                st["conflitos"] += 1
                if len(exemplos) < MAX_EXEMPLOS:
                    exemplos.append({"dominio": "fatos", "item": aid})
            continue
        trecho = d.get("trecho")
        confere = int(trecho_confere(trecho, normalizar(" ".join(x for x in item[1:] if x)))) if trecho else None
        conn.execute(
            """INSERT INTO fatos(chave, tipo, descricao, quando, valor, valor_num, partes, conversa_id, audio_id,
                                 trecho, trecho_confere, trecho_llm, sintese_ia_id, criado_em)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL,?)""",
            (
                chave,
                d["tipo"],
                d["descricao"],
                d.get("quando"),
                d.get("valor"),
                d.get("valor_num"),
                d.get("partes"),
                item[0],
                aid,
                trecho,
                confere,
                d.get("trecho_llm"),
                d.get("criado_em") or now_iso(),
            ),
        )
        st["novos"] += 1
    return set()


def _mesclar_temas(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, _ctx=None) -> set[int]:
    """Temas só entram num caso que ainda não tem nenhum: agrupar() refaz a tabela inteira (DELETE FROM temas), então
    misturar dois agrupamentos daria temas sobrepostos sem sentido. Havendo temas aqui, nada entra: o tema que já
    está aqui com o mesmo nome e os mesmos itens é igual (é o que acontece ao reimportar o mesmo pacote) e o resto é
    conflito, e o local fica. ``n_audios`` é recalculado com os membros que existem neste caso; tema sem membro aqui
    não entra."""
    daqui: set[tuple[str, frozenset[int]]] = set()
    for t in conn.execute("SELECT id, nome FROM temas").fetchall():
        itens = frozenset(r[0] for r in conn.execute("SELECT audio_id FROM tema_audios WHERE tema_id = ?", (t[0],)))
        daqui.add((t[1], itens))
    tem = bool(daqui)
    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        membros = []
        for m in d["membros"]:
            aid = mapas.item(m["fonte"], m["item"])
            if aid is not None:
                membros.append((aid, m.get("similaridade")))
        if tem:
            igual = bool(membros) and (d["nome"], frozenset(a for a, _ in membros)) in daqui
            st["iguais" if igual else "conflitos"] += 1
            if not igual and len(exemplos) < MAX_EXEMPLOS:
                exemplos.append({"dominio": "temas", "nome": d["nome"]})
            continue
        if not membros:
            st["sem_correspondencia"] += 1
            continue
        tid = conn.execute(
            "INSERT INTO temas(nome, descricao, nome_origem, n_audios, coesao, criado_em) VALUES (?,?,?,?,?,?)",
            (
                d["nome"],
                d.get("descricao"),
                d.get("nome_origem") or "llm",
                len({a for a, _ in membros}),
                d.get("coesao"),
                d.get("criado_em") or now_iso(),
            ),
        ).lastrowid
        conn.executemany(
            "INSERT OR IGNORE INTO tema_audios(tema_id, audio_id, similaridade) VALUES (?,?,?)",
            [(tid, a, v) for a, v in membros],
        )
        st["novos"] += 1
    return set()


def _mesclar_dossies(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, _ctx=None) -> set[int]:
    """Dossiê só entra em conversa que ainda não tem um. Onde já há, o local fica: é igual se o conteúdo (com os
    itens já remapeados) e o ``entrada_hash`` são os mesmos, como ao reimportar o mesmo pacote, e conflito se não. Os
    itens de cada entrada são remapeados para os ids daqui; entrada que perde todos os itens fica ``sem_fonte``.
    Chega sem revisão."""
    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        cid = mapas.conversa(d["conta"], d["jid"])
        if cid is None:
            st["sem_correspondencia"] += 1
            continue
        cont = d["conteudo"]
        for lista in cont.values():
            if isinstance(lista, list):
                for e in lista:
                    if isinstance(e, dict):
                        e["audios"] = mapas.itens_de(e.get("audios"))
                        if e["audios"]:
                            e.pop("sem_fonte", None)
                        else:
                            e["sem_fonte"] = True
        atual = conn.execute("SELECT conteudo, entrada_hash FROM dossies WHERE conversa_id = ?", (cid,)).fetchone()
        if atual is not None:
            try:
                igual = atual[1] == d["entrada_hash"] and json.loads(atual[0]) == cont
            except (TypeError, ValueError):
                igual = False
            if igual:
                st["iguais"] += 1
            else:
                st["conflitos"] += 1
                if len(exemplos) < MAX_EXEMPLOS:
                    exemplos.append({"dominio": "dossies", "conversa": cid})
            continue
        conn.execute(
            "INSERT INTO dossies(conversa_id, conteudo, entrada_hash, modelo, itens, refs_invalidas, gerado_em) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                cid,
                json.dumps(cont, ensure_ascii=False),
                d["entrada_hash"],
                d.get("modelo"),
                d.get("itens"),
                d.get("refs_invalidas") or 0,
                d.get("gerado_em") or now_iso(),
            ),
        )
        st["novos"] += 1
    return set()


def _mesclar_fios(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, _ctx=None) -> set[int]:
    """Fios chegam ``pendente``, sem nota. Chave: conversa + ``texto_norm``; já existente com a mesma situação é igual,
    com outra é conflito e o local fica."""
    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        cid = mapas.conversa(d["conta"], d["jid"])
        if cid is None:
            st["sem_correspondencia"] += 1
            continue
        atual = conn.execute(
            "SELECT situacao FROM fios WHERE conversa_id = ? AND texto_norm = ?", (cid, d["texto_norm"])
        ).fetchone()
        if atual is not None:
            if atual[0] == d["situacao"]:
                st["iguais"] += 1
            else:
                st["conflitos"] += 1
                if len(exemplos) < MAX_EXEMPLOS:
                    exemplos.append({"dominio": "fios", "conversa": cid})
            continue
        ini, fim = (mapas.itens_de([d.get(k)]) for k in ("audio_inicio", "audio_fim"))
        conn.execute(
            "INSERT INTO fios(conversa_id, texto, texto_norm, situacao, audio_inicio, audio_fim, audios, atualizado_em)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (
                cid,
                d["texto"],
                d["texto_norm"],
                d["situacao"],
                ini[0] if ini else None,
                fim[0] if fim else None,
                json.dumps(mapas.itens_de(d.get("audios"))),
                d.get("atualizado_em") or now_iso(),
            ),
        )
        st["novos"] += 1
    return set()
