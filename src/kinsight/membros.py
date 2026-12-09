"""Membros de um grupo, como a fonte informa (``conversa_membros``), prontos para a tela da conversa e o leitor.

Os ex-membros (quem saiu ou foi removido, segundo o banco do WhatsApp; ``ingest.membros_whatsapp``) vêm na mesma
lista, com ``ex``; quem é membro atual por um lado do diálogo é atual.

Cada membro sai com o rótulo do analista, o nome segundo as fontes e os remetentes brutos das mensagens do grupo
que são dele (o mesmo telefone, com ou sem o nono dígito) — quem mostra conta as mensagens por esses remetentes,
para a contagem bater com o que está na tela.
"""

from __future__ import annotations

import sqlite3

from kinsight.ingest.paths import format_phone
from kinsight.ingest.ufdr import telefone_do_id
from kinsight.nomes import variantes
from kinsight.query import ativa


def _chave(identificador: str) -> str:
    return telefone_do_id(identificador) or identificador


def da_conversa(conn: sqlite3.Connection, ids: list[int]) -> list[dict]:
    """Membros das conversas ``ids`` (a conversa e, mostrando os dois lados juntos, as ligadas a ela), um por
    pessoa. Vazio quando a fonte não lista os participantes."""
    marcas = ",".join("?" * len(ids))
    linhas = conn.execute(
        f"""SELECT m.identificador, m.telefone, m.nome, m.admin, m.titular, nf.nome_fonte, nf.origem_nome,
                   m.origem, m.entrou_em, m.saiu_em, m.como_saiu, m.dono
            FROM conversa_membros m LEFT JOIN nomes_fonte nf ON nf.chave = coalesce(m.telefone, m.identificador)
            WHERE m.conversa_id IN ({marcas}) AND (m.fonte_id IS NULL OR {ativa("m.fonte_id")})
              AND m.identificador != '0'""",  # "0": marcador vazio do relatório, não é uma pessoa
        ids,
    ).fetchall()
    if not linhas:
        return []
    # rótulo do analista: o da conversa com o número ou, sendo dono de backup, o da conta
    rotulos = dict(conn.execute("SELECT numero, rotulo FROM contas WHERE rotulo IS NOT NULL").fetchall())
    rotulos |= dict(
        conn.execute("SELECT numero, rotulo FROM conversas WHERE rotulo IS NOT NULL AND numero IS NOT NULL")
    )
    por_chave: dict[str, dict] = {}
    for r in linhas:
        k = r["telefone"] or _chave(r["identificador"])
        m = por_chave.get(k)
        if m is None:
            m = por_chave[k] = {
                "chave": k,
                "identificador": r["identificador"],
                "numero": r["telefone"],
                "telefone": format_phone(r["telefone"]),
                "rotulo": rotulos.get(r["telefone"]),
                "nome_relatorio": None,
                "nome_fonte": r["nome_fonte"],
                "nome_origem": r["origem_nome"],
                "admin": False,
                "titular": False,
                "dono": False,
                "ex": True,
                "como_saiu": None,
                "saiu_em": None,
                "entrou_em": None,
                "so_no_banco": True,
                "remetentes": [],
            }
        m["nome_relatorio"] = m["nome_relatorio"] or r["nome"]
        # quem saiu deixa de ser administrador (o relatório repete a marca de quando era membro)
        m["admin"] = m["admin"] or (bool(r["admin"]) and r["como_saiu"] is None)
        m["titular"] = m["titular"] or bool(r["titular"])
        m["dono"] = m["dono"] or bool(r["dono"])
        m["so_no_banco"] = m["so_no_banco"] and r["origem"] == "banco"
        if r["entrou_em"]:
            m["entrou_em"] = min(m["entrou_em"] or r["entrou_em"], r["entrou_em"])
        if r["como_saiu"] is None:
            m["ex"] = False
        elif m["ex"] and (r["saiu_em"] or "") >= (m["saiu_em"] or ""):
            m["como_saiu"], m["saiu_em"] = r["como_saiu"], r["saiu_em"]
    # remetente bruto → membro, pelas formas equivalentes do telefone
    alvo = {v: m for k, m in por_chave.items() for v in variantes(k)}
    for (rem,) in conn.execute(
        f"SELECT DISTINCT remetente FROM audios a WHERE a.conversa_id IN ({marcas}) AND remetente IS NOT NULL",
        ids,
    ):
        m = next((alvo[v] for v in variantes(_chave(rem)) if v in alvo), None)
        if m is not None:
            m["remetentes"].append(rem)
    for m in por_chave.values():
        if not m["ex"]:
            m["como_saiu"] = m["saiu_em"] = None
    return list(por_chave.values())
