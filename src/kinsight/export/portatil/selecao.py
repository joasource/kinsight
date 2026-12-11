"""O que o pacote leva: conversas escolhidas, o que é e-mail e o recorte de cada parte."""

from __future__ import annotations

import dataclasses
import sqlite3

from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.recorte import Recorte
from kinsight.query import ativa


def conversas_do_caso(conn: sqlite3.Connection) -> list[int]:
    """Todas as conversas com algum item ativo (o Caso portátil leva o caso inteiro, não só o que a IA analisou)."""
    return [
        r[0]
        for r in conn.execute(
            f"SELECT DISTINCT a.conversa_id FROM audios a WHERE a.conversa_id IS NOT NULL AND {ativa()} ORDER BY 1"
        )
    ]


def sem_leitor(r: Recorte, mods: list) -> Recorte:
    """Sem o módulo Conversas o pacote é "só mídias": o recorte passa a levar só os itens de mídia, sem o texto das
    mensagens (os dados das conversas seguem no pacote porque a Análise abre o item por eles, mas sem o chat).
    O pacote "só e-mails" não é "só mídias": das conversas não vai nada (ver ``separar_emails``)."""
    if any(m.chave == "conversas" for m in mods) or _so_emails(mods):
        return r
    return dataclasses.replace(r, so_midias=True)


def _so_emails(mods: list) -> bool:
    """Com o módulo E-mails e sem Conversas nem Explorador não há onde ver o resto do caso."""
    chaves = {m.chave for m in mods}
    return "emails" in chaves and not {"conversas", "explorador"} & chaves


def conversas_escolhidas(conn: sqlite3.Connection, conversas: list[int] | None) -> list[int]:
    return sorted(set(conversas)) if conversas else conversas_do_caso(conn)


def recorte_emails(r: Recorte) -> Recorte:
    """O recorte aplicado aos e-mails: nunca "só mídias" (o e-mail é texto), mesmo no pacote sem o módulo Conversas."""
    return dataclasses.replace(r, so_midias=False) if r.so_midias else r


def separar_emails(conn: sqlite3.Connection, ids: list[int], mods: list) -> tuple[list[int], list[int]]:
    """``(conversas do leitor, conversas de e-mail)``. Com o módulo E-mails, os e-mails saem de Conversas (têm página
    própria); sem ele ficam onde sempre estiveram."""
    if not any(m.chave == "emails" for m in mods):
        return ids, []
    de_email = set(rc.conversas_de_email(conn, ids))
    # "só e-mails": o que não é e-mail não entra (nem texto nem mídia)
    resto = [] if _so_emails(mods) else [c for c in ids if c not in de_email]
    return resto, [c for c in ids if c in de_email]


def separar_acervos(conn: sqlite3.Connection, ids: list[int], mods: list) -> tuple[list[int], list[int]]:
    """``(conversas do leitor, conversas de acervo)``. Acervo (Drive, Fotos, Atividade, Notas…): não é diálogo,
    fora da lista e da busca do módulo Conversas. Com o módulo Explorador os itens vão no pacote assim mesmo
    (a Análise abre o item pelos arquivos da conversa); sem ele não há onde vê-los e ficam de fora."""
    de_acervo = set(rc.conversas_de_acervo(conn, ids))
    if not de_acervo:
        return ids, []
    resto = [c for c in ids if c not in de_acervo]
    if not any(m.chave == "explorador" for m in mods):
        return resto, []
    return resto, [c for c in ids if c in de_acervo]


def nomes_fonte(conn: sqlite3.Connection, r: Recorte) -> dict[int, str]:
    """O rótulo das fontes escolhidas no recorte (só delas: o nome das outras não vai para o pacote)."""
    if not r.fontes:
        return {}
    marcas = ",".join("?" * len(r.fontes))
    return {
        x["id"]: x["rotulo"] or f"fonte #{x['id']}"
        for x in conn.execute(f"SELECT id, rotulo FROM fontes WHERE id IN ({marcas})", list(r.fontes))
    }
