"""Aba Andamento da análise."""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict

from kinsight.query import BASE_FROM, Filtros

from .base import NAO_SISTEMA, _rows, _w


def funil(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> dict:
    """Quanto do material passou por cada etapa da análise."""
    where, p = _w(f, tz)
    out = dict(
        conn.execute(
            f"""
        SELECT count(*) AS itens,
               sum(coalesce(a.transcricao, '') != '' OR coalesce(a.texto, '') != '' OR a.midia IS NOT NULL)
                 AS com_texto,
               sum(l.audio_id IS NOT NULL) AS classificados,
               sum(l.triagem IS NOT NULL) AS triados,
               sum(l.triagem IN ('confirmado', 'ajustado') OR coalesce(r.verificado, 0) = 1) AS confirmados
        {BASE_FROM} WHERE {where} AND {NAO_SISTEMA}""",
            p,
        ).fetchone()
    )
    out["em_fatos_confirmados"] = conn.execute(
        f"""
        SELECT count(DISTINCT audio_id) FROM fatos WHERE estado = 'confirmado'
          AND audio_id IN (SELECT a.id {BASE_FROM} WHERE {where})""",
        p,
    ).fetchone()[0]
    return {k: v or 0 for k, v in out.items()}


def andamento(conn: sqlite3.Connection, tz: str, f: Filtros | None, cfg, admin: bool) -> dict:
    from kinsight.processamento import situacao
    from kinsight.stats import distribuicoes

    where, p = _w(f, tz)
    funil_ = funil(conn, tz, f)
    pend = situacao(conn, cfg, por_fonte=False)
    pend["sintese"].pop("conversas_ids", None)
    status = _rows(
        conn,
        f"""
        SELECT a.status_transcricao AS status, count(*) AS n {BASE_FROM}
        WHERE {where} AND a.tipo = 'audio' GROUP BY 1""",
        p,
    )
    extracoes = _rows(
        conn,
        f"""
        SELECT x.tipo, x.status, count(*) AS n, avg(x.confianca) AS confianca FROM extracoes x
        JOIN anexos an ON an.id = x.anexo_id WHERE x.em_uso = 1
          AND an.audio_id IN (SELECT a.id {BASE_FROM} WHERE {where}) GROUP BY 1, 2""",
        p,
    )
    ia = dict(
        conn.execute("""
        SELECT count(*) AS analises, sum(remoto) AS remotas, sum(tokens_entrada) AS tokens_entrada,
               sum(tokens_saida) AS tokens_saida, sum(custo_usd) AS custo_usd,
               sum((julianday(finalizado_em) - julianday(iniciado_em)) * 86400) AS segundos
        FROM analises""").fetchone()
    )
    for tabela in ("sintese_ia", "resolucoes_ia"):
        r = conn.execute(
            f"SELECT coalesce(sum(tokens_entrada), 0), coalesce(sum(tokens_saida), 0), "
            f"coalesce(sum(duracao_s), 0) FROM {tabela}"
        ).fetchone()
        ia["tokens_entrada"] = (ia["tokens_entrada"] or 0) + r[0]
        ia["tokens_saida"] = (ia["tokens_saida"] or 0) + r[1]
        ia["segundos"] = (ia["segundos"] or 0) + r[2]
    ia["segundos_transcricao"] = conn.execute(
        "SELECT coalesce(sum(duracao_proc), 0) FROM transcricoes WHERE versao != 'iped'"
    ).fetchone()[0]
    ia["segundos_midia"] = conn.execute("SELECT coalesce(sum(duracao_proc), 0) FROM extracoes").fetchone()[0]
    ia["modelos"] = _rows(
        conn,
        "SELECT modelo, provedor, max(remoto) AS remoto, count(*) AS n FROM analises "
        "GROUP BY modelo, provedor ORDER BY n DESC",
    )
    out = {
        "funil": funil_,
        "pendencias": pend,
        "status_transcricao": status,
        "extracoes": extracoes,
        "ia": ia,
        "distribuicoes": distribuicoes(conn, tz, f),
    }
    if admin:
        equipe: dict[str, Counter] = defaultdict(Counter)
        consultas = [
            ("verificados", "SELECT usuario, count(*) FROM revisoes WHERE verificado = 1 GROUP BY 1"),
            ("triados", "SELECT triagem_por, count(*) FROM llm_itens WHERE triagem IS NOT NULL GROUP BY 1"),
            ("fatos", "SELECT decidido_por, count(*) FROM fatos WHERE decidido_por IS NOT NULL GROUP BY 1"),
            ("fios", "SELECT decidido_por, count(*) FROM fios WHERE decidido_por IS NOT NULL GROUP BY 1"),
            (
                "identificacoes",
                "SELECT decidido_por, count(*) FROM resolucoes WHERE decidido_por IS NOT NULL GROUP BY 1",
            ),
            ("dossies", "SELECT revisado_por, count(*) FROM dossies WHERE revisado_por IS NOT NULL GROUP BY 1"),
        ]
        for chave, sql in consultas:
            for u, n in conn.execute(sql):
                equipe[u or "—"][chave] += n
        out["equipe"] = [{"usuario": u, **c} for u, c in sorted(equipe.items(), key=lambda x: -sum(x[1].values()))]
    return out
