"""Aba Pessoas e alvos."""

from __future__ import annotations

import sqlite3
from collections import defaultdict

from kinsight.ingest.paths import format_phone
from kinsight.query import BASE_FROM, Filtros, ativa

from .base import NAO_SISTEMA, _nome_conv, _rows, _w


def _interlocutores(conn: sqlite3.Connection, where: str, p: list) -> list[dict]:
    rows = _rows(
        conn,
        f"""
        SELECT c.id, c.tipo, c.rotulo, c.nome, c.numero, c.jid, c.uf, nfc.nome_fonte,
               count(*) AS n, sum(l.relevancia >= 2) AS relevantes, sum(l.relevancia = 3) AS graves,
               avg(l.relevancia) AS rel_media, min(a.ts_local) AS inicio, max(a.ts_local) AS fim
        {BASE_FROM} WHERE {where} AND {NAO_SISTEMA} AND c.tipo NOT IN ('grupo', 'proprio', 'arquivos', 'status')
        GROUP BY c.id""",
        p,
    )
    for d in rows:
        d["conversa"] = _nome_conv(d)
        d["telefone"] = format_phone(d["numero"])
    return rows


def pessoas(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> dict:
    from kinsight.entidades import SQL_CONTAS, SQL_CONVERSAS, filtro_audios, listar

    where, p = _w(f, tz)
    alvos = []
    for e in conn.execute(
        "SELECT id, nome, tipo, descricao FROM entidades WHERE alvo = 1 AND estado = 'ativa' "
        "ORDER BY nome COLLATE NOCASE"
    ).fetchall():
        cond, pe = filtro_audios(e["id"])
        w2, p2 = f"{where} AND {NAO_SISTEMA} AND {cond}", [*p, *pe]
        r = dict(
            conn.execute(
                f"""
            SELECT count(*) AS n, count(DISTINCT a.conversa_id) AS conversas, min(a.ts_local) AS inicio,
                   max(a.ts_local) AS fim, sum(l.relevancia >= 2) AS relevantes
            {BASE_FROM} WHERE {w2}""",
                p2,
            ).fetchone()
        )
        r["categorias"] = _rows(
            conn,
            f"""
            SELECT lc.categoria, count(*) AS n FROM llm_item_categorias lc
            WHERE lc.audio_id IN (SELECT a.id {BASE_FROM} WHERE {w2}) GROUP BY 1 ORDER BY 2 DESC LIMIT 3""",
            p2,
        )
        r["vozes"] = _rows(
            conn, "SELECT id, rotulo, n_audios FROM vozes WHERE entidade_id = ? AND estado = 'confirmada'", (e["id"],)
        )
        r["rostos"] = _rows(
            conn,
            "SELECT id, rotulo, n_rostos, n_arquivos, capa_id FROM rosto_grupos WHERE "
            "entidade_id = ? AND estado = 'confirmada'",
            (e["id"],),
        )
        r["pix"] = _rows(
            conn, "SELECT numero, cpf_cnpj, nome FROM pix_titular_escolhido WHERE entidade_id = ?", (e["id"],)
        )
        r["telefones"] = [
            format_phone(x[0])
            for x in conn.execute(
                "SELECT valor_norm FROM entidade_ids WHERE entidade_id = ? AND tipo = 'telefone' AND "
                "estado = 'confirmado'",
                (e["id"],),
            )
        ]
        alvos.append(dict(e) | r)

    inter = _interlocutores(conn, where, p)
    por_volume = sorted(inter, key=lambda d: -d["n"])[:12]
    # Peso: itens graves contam mais que os de relevância média (quem fala pouco, mas fala coisa grave).
    por_relevancia = sorted(
        [d for d in inter if d["relevantes"]], key=lambda d: -((d["graves"] or 0) * 3 + (d["relevantes"] or 0))
    )[:12]

    citados = defaultdict(list)
    for r in conn.execute(
        f"""
            SELECT m.tipo, m.valor_norm, max(m.valor) AS valor, count(DISTINCT m.audio_id) AS n
            FROM mencoes m WHERE m.tipo IN ('pessoa', 'empresa', 'veiculo', 'local')
              AND m.audio_id IN (SELECT a.id {BASE_FROM} WHERE {where})
            GROUP BY m.tipo, m.valor_norm ORDER BY n DESC""",
        p,
    ):
        if len(citados[r["tipo"]]) < 10:
            citados[r["tipo"]].append({"valor": r["valor"], "n": r["n"]})

    fila = {
        "pessoas_sugeridas": conn.execute("SELECT count(*) FROM entidades WHERE estado = 'sugerida'").fetchone()[0],
        "resolucoes_sugeridas": conn.execute("SELECT count(*) FROM resolucoes WHERE estado = 'sugerido'").fetchone()[0],
        "vozes_sem_identidade": conn.execute("SELECT count(*) FROM vozes WHERE estado = 'sem_identidade'").fetchone()[
            0
        ],
        "sugestoes_voz": conn.execute("SELECT count(*) FROM voz_sugestoes WHERE estado = 'sugerida'").fetchone()[0],
        "rostos_sem_identidade": conn.execute(
            "SELECT count(*) FROM rosto_grupos WHERE estado = 'sem_identidade' AND n_rostos > 0"
        ).fetchone()[0],
        "sugestoes_rosto": conn.execute("SELECT count(*) FROM rosto_sugestoes WHERE estado = 'sugerida'").fetchone()[0],
    }

    # Mini-rede: cada alvo, as contas de que é titular e as conversas em que é o interlocutor; nas contas do alvo,
    # os interlocutores mais frequentes.
    nos: dict[str, dict] = {}
    arestas: list[dict] = []
    for a in alvos:
        an = f"e:{a['id']}"
        nos[an] = {"id": an, "label": a["nome"], "tipo": "alvo"}
        for c in conn.execute(
            f"""
                SELECT c.id, c.rotulo, c.nome, c.numero, c.jid, ct.numero AS conta, ct.rotulo AS conta_rotulo,
                       (SELECT count(*) FROM audios x WHERE x.conversa_id = c.id AND {ativa("x.fonte_id")}) AS n
                FROM ({SQL_CONVERSAS}) s JOIN conversas c ON c.id = s.conversa_id JOIN contas ct ON ct.id = c.conta_id
                WHERE s.entidade_id = ? ORDER BY n DESC LIMIT 8""",
            (a["id"],),
        ):
            cn = f"n:{c['conta']}"
            nos.setdefault(cn, {"id": cn, "label": c["conta_rotulo"] or format_phone(c["conta"]), "tipo": "conta"})
            arestas.append({"source": an, "target": cn, "n": c["n"], "conversa_id": c["id"]})
        for c in conn.execute(
            f"""
                SELECT c.id, c.rotulo, c.nome, c.numero, c.jid, nf.nome_fonte, count(x.id) AS n
                FROM ({SQL_CONTAS}) s JOIN conversas c ON c.conta_id = s.conta_id
                LEFT JOIN audios x ON x.conversa_id = c.id AND {ativa("x.fonte_id")}
                LEFT JOIN nomes_fonte nf ON nf.chave = c.numero
                WHERE s.entidade_id = ? AND c.tipo NOT IN ('proprio', 'arquivos', 'status')
                GROUP BY c.id HAVING n > 0 OR NOT EXISTS (SELECT 1 FROM audios y WHERE y.conversa_id = c.id)
                ORDER BY n DESC LIMIT 10""",
            (a["id"],),
        ):
            d = dict(c)
            vn = f"c:{c['numero'] or c['jid']}"
            nos.setdefault(vn, {"id": vn, "label": _nome_conv(d), "tipo": "contato"})
            arestas.append({"source": an, "target": vn, "n": c["n"], "conversa_id": c["id"]})

    mais_vinculos = [
        {
            "id": e["id"],
            "nome": e["nome"],
            "tipo": e["tipo"],
            "alvo": e["alvo"],
            "n_citacoes": e["n_citacoes"],
            "n_conversas": e["n_conversas"],
        }
        for e in listar(conn)[:12]
    ]
    return {
        "alvos": alvos,
        "por_volume": por_volume,
        "por_relevancia": por_relevancia,
        "citados": citados,
        "fila": fila,
        "rede": {"nos": list(nos.values()), "arestas": arestas},
        "entidades": mais_vinculos,
    }
