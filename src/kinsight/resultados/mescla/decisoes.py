"""Mescla das decisões do analista: marcadores, etiquetas, ajustes, triagem, revisão, fatos e fios."""

from __future__ import annotations

import json
from typing import Any

from kinsight.resultados.base import MAX_EXEMPLOS, _contando
from kinsight.resultados.mapas import _Mapas


def _mesclar_decisoes(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, ctx) -> set[int]:
    """Decisões do analista, só onde o destino ainda não decidiu: o que já está aqui nunca é sobrescrito (conflito).
    Ajustes e triagem exigem o resultado da IA no item (``classificacoes``, no mesmo pacote ou já aqui); a revisão de
    relevância não. Os ajustes entram antes da triagem, e descartar recalcula aqui o que o descarte esconde.

    Em fato e fio a nota faz parte da decisão: o mesmo estado com nota diferente é conflito (antes contava como igual
    e a nota do pacote sumia sem aviso), e uma nota escrita aqui num fato ainda sugerido ou num fio ainda pendente
    também não é sobrescrita."""
    from kinsight import llm_ajustes

    def conflito(d: dict, **alvo: Any) -> None:
        # o alvo diz onde olhar: o item, a conversa (fio) ou o nome (marcador, que não pertence a item nenhum)
        st["conflitos"] += 1
        if len(exemplos) < MAX_EXEMPLOS:
            exemplos.append({"dominio": "decisoes", "tipo": d["tipo"], **alvo})

    # estável: marcadores antes das etiquetas, ajustes e revisões antes da triagem
    ordem = {"marcador": 0, "triagem": 2}  # fato e demais ficam no meio (ordem 1)
    pedidos = sorted(linhas, key=lambda d: ordem.get(d["tipo"], 1))
    for d in _contando(pedidos, progresso):
        st["lidos"] += 1
        x = d["dados"]
        if d["tipo"] == "marcador":
            atual = conn.execute("SELECT cor, comentario FROM marcadores WHERE nome = ?", (x["nome"],)).fetchone()
            if atual is None:
                # a tecla é única no caso: se o destino já a usa para outro marcador, o importado vem sem tecla
                livre = (
                    x["tecla"]
                    and not conn.execute("SELECT 1 FROM marcadores WHERE tecla = ?", (x["tecla"],)).fetchone()
                )
                conn.execute(
                    "INSERT INTO marcadores(nome, cor, comentario, tecla, criado_por, criado_em) VALUES (?,?,?,?,?,?)",
                    (
                        x["nome"],
                        x["cor"],
                        x["comentario"],
                        x["tecla"] if livre else None,
                        x["criado_por"],
                        x["criado_em"],
                    ),
                )
                st["novos"] += 1
            elif (atual[0], atual[1] or "") == (x["cor"], x["comentario"] or ""):
                st["iguais"] += 1
            else:
                conflito(d, nome=x["nome"])
            continue
        if d["tipo"] == "fio":
            cid = mapas.conversa(x["conta"], x["jid"])
            atual = (
                conn.execute(
                    "SELECT estado, nota FROM fios WHERE conversa_id = ? AND texto_norm = ?", (cid, x["texto_norm"])
                ).fetchone()
                if cid is not None
                else None
            )
            if atual is None:  # o domínio fios não veio (ou o fio não existe aqui): não há onde decidir
                st["sem_correspondencia"] += 1
            elif (atual[0], atual[1] or "") == (x["estado"], x["nota"] or ""):
                st["iguais"] += 1
            elif atual[0] == "pendente" and not atual[1]:
                conn.execute(
                    "UPDATE fios SET estado = ?, nota = ?, decidido_por = ?, decidido_em = ? "
                    "WHERE conversa_id = ? AND texto_norm = ?",
                    (x["estado"], x["nota"], x["decidido_por"], x["decidido_em"], cid, x["texto_norm"]),
                )
                st["novos"] += 1
            else:
                conflito(d, conversa=cid)
            continue
        aid = mapas.item(d["fonte"], d["item"])
        if d["tipo"] == "fato":
            if aid is None:
                st["sem_correspondencia"] += 1
                continue
            from kinsight.sintese.fatos import _chave

            conv = conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (aid,)).fetchone()[0]
            atual = conn.execute(
                "SELECT estado, nota FROM fatos WHERE chave = ?", (_chave(conv, aid, x["fato_tipo"], x["descricao"]),)
            ).fetchone()
            if atual is None:  # o domínio fatos não veio (ou o fato não existe aqui): não há onde decidir
                st["sem_correspondencia"] += 1
            elif (atual[0], atual[1] or "") == (x["estado"], x["nota"] or ""):
                st["iguais"] += 1
            elif atual[0] == "sugerido" and not atual[1]:
                conn.execute(
                    "UPDATE fatos SET estado = ?, nota = ?, decidido_por = ?, decidido_em = ? WHERE chave = ?",
                    (
                        x["estado"],
                        x["nota"],
                        x["decidido_por"],
                        x["decidido_em"],
                        _chave(conv, aid, x["fato_tipo"], x["descricao"]),
                    ),
                )
                st["novos"] += 1
            else:
                conflito(d, item=aid)
            continue
        tem_llm = aid is not None and conn.execute("SELECT 1 FROM llm_itens WHERE audio_id = ?", (aid,)).fetchone()
        if aid is None or (d["tipo"] not in ("revisao", "tag") and not tem_llm):
            st["sem_correspondencia"] += 1
            continue
        if d["tipo"] == "tag":
            if conn.execute("SELECT 1 FROM audio_tags WHERE audio_id = ? AND tag = ?", (aid, x["tag"])).fetchone():
                st["iguais"] += 1
            else:
                from kinsight import marcadores

                marcadores.garantir(conn, [x["tag"]])  # etiqueta sem definição no pacote ganha cor automática
                conn.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (?,?)", (aid, x["tag"]))
                st["novos"] += 1
        elif d["tipo"] == "revisao":
            atual = conn.execute(
                "SELECT relevancia, verificado, nota FROM revisoes WHERE audio_id = ?", (aid,)
            ).fetchone()
            if atual is None:
                conn.execute(
                    "INSERT INTO revisoes(audio_id, relevancia, verificado, nota, usuario, atualizado_em) "
                    "VALUES (?,?,?,?,?,?)",
                    (aid, x["relevancia"], x["verificado"], x["nota"], x["usuario"], x["atualizado_em"]),
                )
                st["novos"] += 1
            elif (atual[0], atual[1], atual[2] or "") == (x["relevancia"], x["verificado"], x["nota"] or ""):
                st["iguais"] += 1
            else:
                conflito(d, item=aid)
        elif d["tipo"] == "triagem":
            atual = conn.execute("SELECT triagem FROM llm_itens WHERE audio_id = ?", (aid,)).fetchone()[0]
            if atual is None:
                conn.execute(
                    "UPDATE llm_itens SET triagem=?, triagem_por=?, triagem_em=? WHERE audio_id=?",
                    (x["estado"], x["por"], x["em"], aid),
                )
                if x["estado"] == "descartado":
                    llm_ajustes.esconder_do_descarte(conn, aid, x["por"] or "importado")
                st["novos"] += 1
            elif atual == x["estado"]:
                st["iguais"] += 1
            else:
                conflito(d, item=aid)
        else:  # ajuste
            atual = conn.execute(
                "SELECT acao, valor FROM llm_ajustes WHERE audio_id = ? AND campo = ? AND tipo = ? AND valor_norm = ?",
                (aid, x["campo"], x["tipo"], x["valor_norm"]),
            ).fetchone()
            if atual is not None:
                if (atual[0], atual[1]) == (x["acao"], x["valor"]):
                    st["iguais"] += 1
                else:
                    conflito(d, item=aid)
                continue
            # O resultado da IA do pacote já traz o ajuste aplicado, então ajustar() pode achar "nada a esconder" e não
            # gravar: grava-se a linha de qualquer jeito, senão uma reanálise aqui devolveria o que foi tirado.
            llm_ajustes.ajustar(conn, aid, x["campo"], x["acao"], x["valor"], x["por"] or "importado", tipo=x["tipo"])
            o = json.loads(x["original"]) if x.get("original") else None
            if o is not None:
                o.pop("bloco_id", None)  # id de bloco só vale no banco de origem
            original = json.dumps(o) if o is not None else None
            chave = (aid, x["campo"], x["tipo"], x["valor_norm"])
            if (
                conn.execute(
                    "UPDATE llm_ajustes SET por = ?, em = ?, original = COALESCE(?, original) "
                    "WHERE audio_id = ? AND campo = ? AND tipo = ? AND valor_norm = ?",
                    (x["por"], x["em"], original, *chave),
                ).rowcount
                == 0
            ):
                conn.execute(
                    "INSERT INTO llm_ajustes(audio_id, campo, acao, tipo, valor, valor_norm, original, origem, por, "
                    "em) VALUES (?,?,?,?,?,?,?,'analista',?,?)",
                    (aid, x["campo"], x["acao"], x["tipo"], x["valor"], x["valor_norm"], original, x["por"], x["em"]),
                )
            st["novos"] += 1
    return set()
