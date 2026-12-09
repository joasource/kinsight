"""Caso portátil: o módulo Financeiro e PIX (chaves PIX consultadas ao BACEN: titular, CPF/CNPJ, instituição, datas).

É cadastro do caso (importado pelo analista), não derivado de mensagem. No pacote do **caso inteiro** vai tudo; no
pacote **parcial** (recorte nas mensagens ou conversas escolhidas) vão só as chaves ligadas a número de conversa do
pacote (a chave de telefone guarda o número do caso; as demais, sem número, ficam de fora). Mesmos campos e modelo do
bloco ``pix`` do Painel (``PixPainel``), sem o limite de 15 contas daquela aba. As transações e os valores citados nas
mensagens, que dependem do recorte, ficam na aba Dinheiro do Painel."""

from __future__ import annotations

import json
import sqlite3

from kinsight.api.respostas import conferir
from kinsight.api.respostas.painel import PixPainel
from kinsight.stats.painel import nome_instituicao

LIMITE_CONTAS = 5000


def numeros_das_conversas(conn: sqlite3.Connection, conversas: list[int]) -> set[str]:
    """Os números (telefones) das conversas do pacote."""
    return {
        r[0]
        for r in conn.execute(
            "SELECT numero FROM conversas WHERE numero IS NOT NULL AND id IN (SELECT value FROM json_each(?))",
            (json.dumps(conversas),),
        )
    }


def gerar(conn: sqlite3.Connection, numeros: set[str] | None) -> dict[str, object]:
    """``numeros``: pacote parcial (só as chaves ligadas a eles); ``None``: o cadastro inteiro."""
    onde = "" if numeros is None else "AND p.numero IN (SELECT value FROM json_each(?))"
    par = () if numeros is None else (json.dumps(sorted(numeros)),)
    instituicoes = [
        dict(r)
        for r in conn.execute(
            f"""SELECT p.instituicao, count(DISTINCT p.chave) AS n FROM pix_chaves p
            WHERE p.instituicao IS NOT NULL {onde} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 100""",
            par,
        )
    ]
    contas = [
        dict(r)
        for r in conn.execute(
            f"""SELECT p.chave, p.tipo_chave, p.numero, p.cpf_cnpj, p.nome, p.instituicao, p.abertura_conta,
                      p.criacao_chave, p.status,
                      (SELECT e.nome FROM pix_titular_escolhido t JOIN entidades e ON e.id = t.entidade_id
                       WHERE t.numero = p.numero AND t.cpf_cnpj = p.cpf_cnpj) AS pessoa
            FROM pix_chaves p WHERE p.id IN (SELECT max(id) FROM pix_chaves GROUP BY chave, cpf_cnpj) {onde}
            ORDER BY p.abertura_conta DESC NULLS LAST, p.chave LIMIT ?""",
            (*par, LIMITE_CONTAS),
        )
    ]
    for d in (*instituicoes, *contas):
        d["instituicao_nome"] = nome_instituicao(d["instituicao"])
    totais = conn.execute(
        f"""SELECT count(DISTINCT p.chave), count(DISTINCT p.cpf_cnpj), count(DISTINCT p.importacao_id)
        FROM pix_chaves p WHERE 1 = 1 {onde}""",
        par,
    ).fetchone()
    consultas = totais[2]
    if numeros is None:
        consultas = conn.execute("SELECT count(*) FROM pix_importacoes").fetchone()[0]
    pix = {
        "chaves": totais[0],
        "titulares": totais[1],
        "consultas": consultas,
        "instituicoes": instituicoes,
        "contas": contas,
    }
    conferir(PixPainel, pix)
    return {"/portatil/pix": pix}
