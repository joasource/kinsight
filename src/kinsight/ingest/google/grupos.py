"""Grupos do retorno do Google (Fotos, backup, demais dados) numa fonte, e os zips que podem mudar de lugar.

Diferente da Apple, o estado não é guardado à parte: sai dos próprios zips internos (conferidos ou não) e, nas Fotos,
do que a leitura anotou. Um externo só de Fotos pode ter zips de mais de uma conta: ele muda de lugar para todas."""

from __future__ import annotations

import json
import os
import sqlite3

from kinsight.ingest import disco_zips as disco
from kinsight.ingest.google.nomes import CADASTRO, GRUPOS, analisar_interno, grupo_do_produto

SO_FOTOS = "ENTREGA_FOTOS"


def internos(conn: sqlite3.Connection, fonte_id: int, grupo: str) -> list[sqlite3.Row]:
    return [
        r
        for r in conn.execute(
            "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NOT NULL ORDER BY zip_nome",
            (fonte_id,),
        )
        if (d := analisar_interno(r["zip_nome"])) and grupo_do_produto(d.produto) == grupo
    ]


def estado(conn: sqlite3.Connection, fonte_id: int, grupo: str) -> str | None:
    """``depois`` | ``importado`` | ``parcial``; ``None`` se a fonte não tem zips do grupo."""
    linhas = internos(conn, fonte_id, grupo)
    if not linhas:
        return None
    conferidos = [r for r in linhas if r["sha512"]]
    if not conferidos:
        return "depois"
    if len(conferidos) < len(linhas) or any(r["sha512_google"] not in (None, r["sha512"]) for r in linhas):
        return "parcial"
    if grupo == "fotos":
        par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
        lidos = (par.get("google_fotos") or {}).get("lidos") or {}
        if any(not (lidos.get(r["zip_nome"]) or {}).get("completo") for r in linhas):
            return "parcial"
    return "importado"


def resumo(conn: sqlite3.Connection, fonte_id: int) -> list[dict]:
    """Uma linha por grupo para o cartão da fonte. Só olha o disco (tamanho dos zips externos), sem hash."""
    fonte = conn.execute("SELECT caminho FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
    externos = {
        r["id"]: r
        for r in conn.execute(
            "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NULL", (fonte_id,)
        )
    }
    saida = []
    for grupo, rotulo in GRUPOS.items():
        linhas = internos(conn, fonte_id, grupo)
        if not linhas:
            continue
        pais = [externos[i] for i in sorted({r["contentor_pai_id"] for r in linhas}) if i in externos]
        pastas = [os.path.dirname(r["zip_caminho"]) for r in pais]
        # nas Fotos, a pasta que se mostra é a dos externos que podem mudar de lugar
        moveis = [os.path.dirname(r["zip_caminho"]) for r in pais if grupo == "fotos" and r["categoria"] == SO_FOTOS]
        escolha = moveis or pastas
        pasta = disco.pasta_mais_comum(escolha) or fonte["caminho"]
        saida.append(
            {
                "grupo": grupo,
                "rotulo": rotulo,
                "estado": estado(conn, fonte_id, grupo),
                "pasta": pasta,
                "zips": len(linhas),
                "tamanho": sum(r["tamanho"] or 0 for r in linhas),
                "livre": disco.livre(pasta),
                "indisponiveis": disco.indisponiveis(pais),
                # mesma chave da Apple no contrato; no Google o que confere cada interno é o SHA-512
                "sem_sha256": sum(not r["sha512"] for r in linhas),
            }
        )
    return saida


def da_conta(conn: sqlite3.Connection, fonte_id: int) -> dict:
    """Quanto dos zips da entrega é desta conta. O externo só fatia a entrega e pode ter zips de várias contas: somar
    o externo inteiro dava a uma conta pequena o tamanho da entrega toda."""
    externos, compartilhados = conn.execute(
        "SELECT count(*), coalesce(sum(EXISTS (SELECT 1 FROM fonte_arquivos o WHERE o.fonte_id <> e.fonte_id "
        "AND o.contentor_pai_id IS NULL AND o.zip_nome = e.zip_nome)), 0) "
        "FROM fonte_arquivos e WHERE e.fonte_id = ? AND e.contentor_pai_id IS NULL",
        (fonte_id,),
    ).fetchone()
    linhas = conn.execute(
        "SELECT zip_nome, tamanho FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NOT NULL "
        "AND coalesce(categoria, '') <> 'mbox'",  # o mbox é derivado do zip do Gmail: contaria duas vezes
        (fonte_id,),
    ).fetchall()
    return {
        "externos": externos,
        "compartilhados": compartilhados,
        "tamanho_conta": sum(r["tamanho"] or 0 for r in linhas),
        "cadastro": sum(
            bool((d := analisar_interno(r["zip_nome"])) and grupo_do_produto(d.produto) == CADASTRO) for r in linhas
        ),
    }


def externos_so_de_fotos(conn: sqlite3.Connection, fonte_id: int) -> list[sqlite3.Row]:
    """Os externos que só têm Google Fotos, da mesma entrega (protocolo) desta fonte, em todas as contas: um por nome.
    Os que misturam Fotos com outros produtos ficam onde estão."""
    return list(
        conn.execute(
            "SELECT min(id) AS id, zip_nome, zip_caminho, tamanho, max(sha256) AS sha256 FROM fonte_arquivos "
            "WHERE contentor_pai_id IS NULL AND categoria = ? AND alvo IN "
            "(SELECT alvo FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NULL) "
            "GROUP BY zip_nome, zip_caminho, tamanho ORDER BY zip_nome",
            (SO_FOTOS, fonte_id),
        )
    )
