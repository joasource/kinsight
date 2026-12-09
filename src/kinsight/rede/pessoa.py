"""Identidade de um nó: contas, nomes e entidades que o compõem."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Mapping

from kinsight.ingest.paths import format_phone
from kinsight.ingest.sobreposicao import chave_telefone, telefone_da_conta
from kinsight.query import ativa
from kinsight.rede.base import _APPS, Identidades, _exibir_conta, chave_tel, digitos_tel
from kinsight.rede.saida import juntar_dos_nos


def identidade(conn: sqlite3.Connection, no: str, contas: Mapping[int, str] | None = None) -> dict:
    """Por que tudo isto é a mesma pessoa: contas, telefones, entidade, vozes, rostos, Pix e nomes da agenda.
    ``contas``: o estado escolhido de cada conta na tela da rede (junta, separada, oculta)."""
    ident = Identidades.carregar(conn, juntar_dos_nos(no), contas)
    provas: list[dict] = []
    fontes = dict(conn.execute("SELECT id, coalesce(rotulo, 'Fonte ' || id) FROM fontes").fetchall())
    contas = [cid for cid, n in ident.titular_conta.items() if n == no]
    for cid in contas:
        c = ident.contas[cid]
        app = _APPS.get(c["app"] or "whatsapp", c["app"])
        perfil = c["rotulo"] or (c["nome"] if (c["nome"] or "").strip("~ ") else None)
        fs = [
            fontes[x[0]]
            for x in conn.execute(f"SELECT DISTINCT fonte_id FROM audios a WHERE conta_id = ? AND {ativa()}", (cid,))
        ]
        provas.append(
            {
                "tipo": "conta",
                "texto": f"{app} {_exibir_conta(c['numero'])}" + (f" ({perfil})" if perfil else ""),
                "detalhe": ident.motivo_conta[cid] + (f" · {', '.join(fs)}" if fs else ""),
            }
        )
    chaves: set[str] = set()
    if no.startswith("t:"):
        chaves.add(no[2:])
    entidade = None
    if no.startswith("e:"):
        eid = int(no[2:])
        chaves |= {k for k, e in ident.por_tel.items() if e.id == eid}
        entidade = _entidade(conn, eid, provas)
    juntados = sorted(x for x, a in ident.alias.items() if a == no)  # contas juntadas: os nós de antes
    eids = [int(x[2:]) for x in juntados if x.startswith("e:")]
    for x in juntados:
        if x.startswith("t:"):
            chaves.add(x[2:])
    for eid in eids:
        chaves |= {k for k, e in ident.por_tel.items() if e.id == eid}
        if len(juntados) == 1:
            entidade = _entidade(conn, eid, provas)
        elif e := ident.entidades.get(eid):
            provas.append(
                {"tipo": "entidade", "texto": e.nome, "detalhe": "pessoa confirmada de uma das contas juntadas"}
            )
    for cid in contas:
        if (t := telefone_da_conta(ident.contas[cid]["numero"])) and (k := chave_tel(t)):
            chaves.add(k)
    telefones: dict[str, set[str]] = defaultdict(set)  # dígitos → onde aparece
    for sql, onde in (
        ("SELECT numero FROM conversas WHERE numero IS NOT NULL AND tipo != 'grupo'", "conversa"),
        ("SELECT numero FROM contas", "conta do titular"),
        ("SELECT telefone FROM conversa_membros WHERE telefone IS NOT NULL", "membro de grupo"),
        ("SELECT valor_norm FROM entidade_ids WHERE tipo = 'telefone' AND estado = 'confirmado'", "pessoa"),
    ):
        for (v,) in conn.execute(sql):
            if (d := digitos_tel(v)) and chave_telefone(d) in chaves:
                telefones[d].add(onde)
    for d, onde in sorted(telefones.items()):
        provas.append({"tipo": "telefone", "texto": format_phone(d), "detalhe": " · ".join(sorted(onde))})
    for r in conn.execute("SELECT chave, nome_fonte, origem_nome, alternativas FROM nomes_fonte"):
        if chave_tel(r["chave"]) not in chaves:
            continue
        nomes = {(r["nome_fonte"], r["origem_nome"])}
        for alt in json.loads(r["alternativas"] or "[]"):
            nomes.add((alt.get("nome"), alt.get("origem")))
        for nome, origem in sorted(n for n in nomes if n[0]):
            provas.append({"tipo": "nome", "texto": nome, "detalhe": _ORIGEM_NOME.get(origem or "", origem or "")})
    sugestao = None
    for k in chaves:
        if (s := ident.sugerida.get(k)) and not entidade:
            sugestao = {"entidade_id": s.id, "nome": s.nome}
    vistas: set[tuple[str, str, str]] = set()
    provas = [x for x in provas if (k := (x["tipo"], x["texto"], x["detalhe"])) not in vistas and not vistas.add(k)]
    return {
        "id": no,
        "entidade": entidade,
        "sugestao": sugestao,
        "telefones": [format_phone(d) for d in sorted(telefones)],
        "provas": provas,
    }


_ORIGEM_NOME = {"agenda": "agenda do aparelho", "contato_app": "contato do aplicativo", "perfil": "nome de perfil"}


def _entidade(conn: sqlite3.Connection, eid: int, provas: list[dict]) -> dict | None:
    e = conn.execute("SELECT id, nome, tipo, alvo, descricao FROM entidades WHERE id = ?", (eid,)).fetchone()
    if not e:
        return None
    provas.append({"tipo": "entidade", "texto": e["nome"], "detalhe": "pessoa confirmada pelo analista"})
    for i in conn.execute(
        "SELECT tipo, valor FROM entidade_ids WHERE entidade_id = ? AND estado = 'confirmado' AND tipo != 'telefone' "
        "ORDER BY tipo, valor",
        (eid,),
    ):
        provas.append({"tipo": i["tipo"], "texto": i["valor"], "detalhe": "identificador confirmado"})
    for v in conn.execute("SELECT rotulo, n_audios FROM vozes WHERE entidade_id = ? AND estado = 'confirmada'", (eid,)):
        provas.append({"tipo": "voz", "texto": v["rotulo"], "detalhe": f"voz confirmada · {v['n_audios']} áudios"})
    for g in conn.execute(
        "SELECT rotulo, n_rostos FROM rosto_grupos WHERE entidade_id = ? AND estado = 'confirmada'", (eid,)
    ):
        provas.append({"tipo": "rosto", "texto": g["rotulo"], "detalhe": f"rosto confirmado · {g['n_rostos']} rostos"})
    for p in conn.execute("SELECT numero, cpf_cnpj, nome FROM pix_titular_escolhido WHERE entidade_id = ?", (eid,)):
        provas.append(
            {
                "tipo": "pix",
                "texto": p["nome"] or p["cpf_cnpj"] or "",
                "detalhe": "titular Pix do "
                + (format_phone(p["numero"]) or "número")
                + (f" · {p['cpf_cnpj']}" if p["cpf_cnpj"] else ""),
            }
        )
    return {"id": e["id"], "nome": e["nome"], "alvo": bool(e["alvo"]), "descricao": e["descricao"]}
