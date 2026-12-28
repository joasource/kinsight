"""Aba Dinheiro."""

from __future__ import annotations

import json
import re
import sqlite3

from kinsight.query import BASE_FROM, Filtros

from .base import _nome_conv, _rows, _w

# Raiz do CNPJ (8 dígitos) → nome, só das instituições mais comuns; as demais ficam só com o CNPJ.
INSTITUICOES = {
    "00000000": "Banco do Brasil",
    "00360305": "Caixa Econômica Federal",
    "60701190": "Itaú Unibanco",
    "60746948": "Bradesco",
    "90400888": "Santander",
    "18236120": "Nubank (Nu Pagamentos)",
    "00416968": "Banco Inter",
    "31872495": "C6 Bank",
    "22896431": "PicPay",
    "10573521": "Mercado Pago",
    "08561701": "PagSeguro (PagBank)",
    "16501555": "Stone",
    "30306294": "BTG Pactual",
    "02038232": "Sicoob (Bancoob)",
    "92894922": "Banco Original",
    # raízes conferidas na lista de participantes do STR do Banco Central
    "30680829": "Nu Financeira",
    "09516419": "PicPay Bank",
    "01181521": "Sicredi",
    "28127603": "Banestes",
    "92702067": "Banrisul",
    "00000208": "BRB",
    "07237373": "Banco do Nordeste",
    "04902979": "Banco da Amazônia",
    "04913711": "Banpará",
    "13009717": "Banese",
    "59285411": "Banco Pan",
    "61186680": "BMG",
    "58160789": "Safra",
    "59588111": "Banco Votorantim",
    "01858774": "Banco BV",
    "62232889": "Daycoval",
    "17184037": "Mercantil",
    "10664513": "Agibank",
    "20855875": "Neon Pagamentos",
    "27098060": "Digio",
    "71027866": "BS2",
    "60889128": "Sofisa",
    "02332886": "XP Investimentos",
    "33264668": "Banco XP",
    "53505601": "Stone (financeira)",
    "18189547": "CloudWalk (InfinitePay)",
    "01027058": "Cielo",
    "10440482": "Getnet",
    "37241230": "SumUp",
    "19540550": "Asaas",
    "09089356": "Efí",
    "23862762": "Will Financeira",
    "37880206": "Cora",
    "13935893": "Celcoin",
    "13370835": "Dock",
    "24313102": "99Pay",
    "61033106": "Crefisa",
}


def nome_instituicao(cnpj: str | None) -> str | None:
    raiz = re.sub(r"\D", "", (cnpj or "").split("/")[0])[:8]
    return INSTITUICOES.get(raiz) if len(raiz) == 8 else None


CATEGORIAS_FINANCEIRAS = ("dinheiro_especie", "movimentacao_financeira", "patrimonio", "ocultacao")


def dinheiro(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> dict:
    where, p = _w(f, tz)
    sub = f"SELECT a.id {BASE_FROM} WHERE {where}"
    por_mes = _rows(
        conn,
        f"""
        SELECT substr(a.ts_local, 1, 7) AS mes, ft.estado, count(*) AS n, sum(ft.valor_num) AS valor
        FROM fatos ft JOIN audios a ON a.id = ft.audio_id
        WHERE ft.tipo = 'transacao' AND ft.estado != 'descartado' AND ft.audio_id IN ({sub}) AND a.ts_local IS NOT NULL
        GROUP BY 1, 2 ORDER BY 1""",
        p,
    )
    por_conversa = _rows(
        conn,
        f"""
        SELECT c.id, c.rotulo, c.nome, c.numero, c.jid, nf.nome_fonte, count(*) AS n, sum(ft.valor_num) AS valor
        FROM fatos ft JOIN audios a ON a.id = ft.audio_id LEFT JOIN conversas c ON c.id = a.conversa_id
        LEFT JOIN nomes_fonte nf ON nf.chave = c.numero
        WHERE ft.tipo = 'transacao' AND ft.estado != 'descartado' AND ft.audio_id IN ({sub})
        GROUP BY c.id ORDER BY valor DESC NULLS LAST, n DESC LIMIT 10""",
        p,
    )
    for d in por_conversa:
        d["conversa"] = _nome_conv(d)
    transacoes = _rows(
        conn,
        f"""
        SELECT ft.id, ft.descricao, ft.quando, ft.valor, ft.valor_num, ft.estado, ft.partes, ft.audio_id, a.ts_local
        FROM fatos ft JOIN audios a ON a.id = ft.audio_id
        WHERE ft.tipo IN ('transacao', 'bem') AND ft.estado != 'descartado' AND ft.audio_id IN ({sub})
        ORDER BY ft.valor_num DESC NULLS LAST, a.ts_epoch DESC LIMIT 20""",
        p,
    )
    for d in transacoes:
        d["partes"] = json.loads(d["partes"] or "[]")
    totais = dict(
        conn.execute(
            f"""
        SELECT sum(CASE WHEN estado = 'confirmado' THEN valor_num END) AS confirmado,
               sum(CASE WHEN estado = 'sugerido' THEN valor_num END) AS sugerido,
               count(*) AS fatos
        FROM fatos WHERE tipo = 'transacao' AND estado != 'descartado' AND audio_id IN ({sub})""",
            p,
        ).fetchone()
    )

    mencoes = {}
    for tipo in ("valor", "conta_financeira"):
        mencoes[tipo] = _rows(
            conn,
            f"""
            SELECT max(m.valor) AS valor, count(DISTINCT m.audio_id) AS n FROM mencoes m
            WHERE m.tipo = ? AND m.audio_id IN ({sub}) GROUP BY m.valor_norm ORDER BY n DESC LIMIT 12""",
            [tipo, *p],
        )
    categorias = _rows(
        conn,
        f"""
        SELECT lc.categoria, l.relevancia, count(*) AS n FROM llm_item_categorias lc
        JOIN llm_itens l ON l.audio_id = lc.audio_id
        WHERE lc.categoria IN ({",".join("?" * len(CATEGORIAS_FINANCEIRAS))}) AND lc.audio_id IN ({sub})
        GROUP BY 1, 2""",
        [*CATEGORIAS_FINANCEIRAS, *p],
    )

    pix = {
        "chaves": conn.execute("SELECT count(DISTINCT chave) FROM pix_chaves").fetchone()[0],
        "titulares": conn.execute(
            "SELECT count(DISTINCT cpf_cnpj) FROM pix_chaves WHERE cpf_cnpj IS NOT NULL"
        ).fetchone()[0],
        "consultas": conn.execute("SELECT count(*) FROM pix_importacoes").fetchone()[0],
        "instituicoes": _rows(
            conn,
            """
            SELECT instituicao, count(DISTINCT chave) AS n FROM pix_chaves WHERE instituicao IS NOT NULL
            GROUP BY 1 ORDER BY 2 DESC LIMIT 10""",
        ),
        "contas": _rows(
            conn,
            """
            SELECT p.chave, p.tipo_chave, p.numero, p.cpf_cnpj, p.nome, p.instituicao, p.abertura_conta,
                   p.criacao_chave, p.status,
                   (SELECT e.nome FROM pix_titular_escolhido t JOIN entidades e ON e.id = t.entidade_id
                    WHERE t.numero = p.numero AND t.cpf_cnpj = p.cpf_cnpj) AS pessoa
            FROM pix_chaves p WHERE p.id IN (SELECT max(id) FROM pix_chaves GROUP BY chave, cpf_cnpj)
            ORDER BY p.abertura_conta DESC NULLS LAST LIMIT 15""",
        ),
    }
    for d in (*pix["instituicoes"], *pix["contas"]):
        d["instituicao_nome"] = nome_instituicao(d["instituicao"])
    return {
        "por_mes": por_mes,
        "por_conversa": por_conversa,
        "transacoes": transacoes,
        "totais": totais,
        "mencoes": mencoes,
        "categorias": categorias,
        "pix": pix,
    }
