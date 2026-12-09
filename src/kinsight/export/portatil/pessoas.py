"""Caso portátil: o módulo Pessoas (o cadastro de pessoas e entidades, com conversas, contas e citações).

Mesmos dados das rotas ``/api/entidades`` (lista) e ``/api/entidades/<id>`` (perfil), conferidos com os mesmos modelos,
mas **recalculados sobre o que está no pacote**: o perfil do kinsight mistura o cadastro (que descreve o caso todo) com
contagens, citações e conversas que alcançam mensagens de fora do recorte. Aqui:

- citações só de itens do pacote (resumo e relevância da IA só com a camada ``ia``);
- conversas só as do pacote, com a contagem e o período dos itens que ficaram;
- resoluções só as confirmadas e com menção dentro do pacote, com a contagem refeita;
- coocorrências refeitas sobre as citações que ficaram;
- sem sugestões da IA a revisar, sem quem decidiu ou criou, e a justificativa da IA só com a camada ``ia``.

O que é cadastro (nome, telefones e documentos confirmados da pessoa) vai como está: é o que o módulo entrega."""

from __future__ import annotations

import json
import sqlite3

from kinsight.api.respostas import conferir
from kinsight.api.respostas.entidades import EntidadePerfil, EntidadesLista
from kinsight.entidades import SQL_CITACOES
from kinsight.entidades import listar as listar_entidades
from kinsight.entidades import perfil as perfil_entidade
from kinsight.export.leitor.recorte import Recorte

from .itens_pacote import TABELA, tabela


def _por_conversa(conn: sqlite3.Connection) -> dict[int, dict]:
    return {
        r[0]: {"n": r[1], "inicio": r[2], "fim": r[3]}
        for r in conn.execute(
            f"SELECT a.conversa_id, count(*), min(a.ts_local), max(a.ts_local) FROM audios a "
            f"JOIN temp.{TABELA} t ON t.id = a.id WHERE a.conversa_id IS NOT NULL GROUP BY 1"
        )
    }


def _n_mencoes(conn: sqlite3.Connection, tipo: str, norm: str, conversa_id: int) -> int:
    return conn.execute(
        f"SELECT count(*) FROM mencoes m JOIN audios a ON a.id = m.audio_id JOIN temp.{TABELA} t ON t.id = a.id "
        "WHERE m.tipo = ? AND m.valor_norm = ? AND (? = 0 OR a.conversa_id = ?)",
        (tipo, norm, conversa_id, conversa_id),
    ).fetchone()[0]


def _entidade(e: dict, r: Recorte) -> dict:
    return e | {
        "mesclada_em": None,
        "criado_por": None,
        "descricao": e["descricao"] if r.tem("comentarios") else None,
        "justificativa": e["justificativa"] if r.tem("ia") else None,
    }


def _perfil(conn: sqlite3.Connection, bruto: dict, conv: dict[int, dict], no_pacote: set[int], r: Recorte) -> dict:
    ia = r.tem("ia")
    citacoes = [
        c | {"relevancia": c["relevancia"] if ia else None, "resumo": c["resumo"] if ia else None}
        for c in bruto["citacoes"]
        if c["id"] in no_pacote
    ]
    conversas = [
        c | {k: conv[c["id"]][k] for k in ("n", "inicio", "fim")} for c in bruto["conversas"] if c["id"] in conv
    ]
    resolucoes = []
    for x in bruto["resolucoes"]:
        n = _n_mencoes(conn, x["mencao_tipo"], x["mencao_norm"], x["conversa_id"])
        if x["estado"] != "confirmado" or not n:
            continue
        resolucoes.append(
            x
            | {
                "n": n,
                "decidido_por": None,
                "justificativa": x["justificativa"] if ia else None,
                "evidencias": [i for i in x["evidencias"] if i in no_pacote],
            }
        )
    cooc: list[dict] = []
    if citacoes:
        cooc = [
            dict(c) | {"alvo": bool(c["alvo"])}
            for c in conn.execute(
                f"""
                SELECT e2.id, e2.nome, e2.tipo, e2.alvo, count(DISTINCT x.audio_id) AS n
                FROM ({SQL_CITACOES}) x JOIN entidades e2 ON e2.id = x.entidade_id
                WHERE x.audio_id IN (SELECT value FROM json_each(?)) AND x.entidade_id != ? AND e2.estado = 'ativa'
                GROUP BY e2.id ORDER BY n DESC LIMIT 20""",
                (json.dumps([c["id"] for c in citacoes]), bruto["id"]),
            )
        ]
    return _entidade(bruto, r) | {
        "ids": [i | {"decidido_por": None} for i in bruto["ids"] if i["estado"] == "confirmado"],
        "resolucoes": resolucoes,
        "conversas": conversas,
        "contas": bruto["contas"],
        "citacoes": citacoes,
        "coocorrencias": cooc,
        "mesclou": bruto["mesclou"],
    }


def gerar(conn: sqlite3.Connection, itens: list[int], r: Recorte, parcial: bool) -> dict[str, object]:
    """``/entidades`` e ``/entidades/<id>`` das pessoas ativas, sobre ``itens`` (os ids que ficaram no pacote).

    ``parcial`` (o pacote não é o caso inteiro): só vai quem tem citação ou conversa dentro do pacote; no pacote do caso
    inteiro, o cadastro todo."""
    with tabela(conn, itens):
        conv, no_pacote = _por_conversa(conn), set(itens)
        dados: dict[str, object] = {}
        resumos = []
        for e in listar_entidades(conn):
            p = _perfil(conn, perfil_entidade(conn, e["id"]), conv, no_pacote, r)
            conferir(EntidadePerfil, p)
            dados[f"/entidades/{e['id']}"] = p
            resumos.append(
                _entidade(e, r)
                | {
                    "n_citacoes": len(p["citacoes"]),
                    "n_conversas": len(p["conversas"]),
                    "n_contas": len(p["contas"]),
                    "n_sugestoes": 0,
                    "apelidos": e["apelidos"],
                    "telefones": e["telefones"],
                }
            )
        if parcial:
            fica = {x["id"] for x in resumos if x["n_citacoes"] + x["n_conversas"] > 0}
            resumos = [x for x in resumos if x["id"] in fica]
            for k in [k for k in dados if int(k.rsplit("/", 1)[1]) not in fica]:
                del dados[k]
            for p in dados.values():
                p["coocorrencias"] = [c for c in p["coocorrencias"] if c["id"] in fica]
                p["mesclou"] = []  # nomes de cadastro que podem ser só do que ficou de fora
        resumos.sort(key=lambda d: (not d["alvo"], -(d["n_citacoes"] + d["n_conversas"]), d["nome"].casefold()))
        lista = {"itens": resumos, "pendentes": 0}
        conferir(EntidadesLista, lista)
        dados["/entidades"] = lista
        return dados
