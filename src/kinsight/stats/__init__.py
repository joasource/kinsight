"""Estatísticas de atividade, participantes e espelhos (sem LLM); a rede de vínculos fica em ``kinsight.rede``."""

from __future__ import annotations

import json
import sqlite3
import statistics

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.ingest.paths import format_phone
from kinsight.query import BASE_FROM, Filtros, ativa


def _where(f: Filtros | None, tz: str) -> tuple[str, list]:
    return (f or Filtros()).sql(tz)


def resumo(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> dict:
    where, p = _where(f, tz)
    r = conn.execute(
        f"""
        SELECT count(*) AS itens,
               count(DISTINCT a.sha256) AS conteudos,
               coalesce(sum(a.duracao), 0) AS segundos,
               -- arquivos do aparelho sem conversa não são conta nem conversa
               count(DISTINCT CASE WHEN coalesce(a.app, '') != 'aparelho' THEN a.conta_id END) AS contas,
               count(DISTINCT CASE WHEN coalesce(a.app, '') != 'aparelho' THEN a.conversa_id END) AS conversas,
               min(a.ts_local) AS inicio, max(a.ts_local) AS fim,
               sum(a.n_ocorrencias > 1) AS espelhados,
               sum({tem_arquivo_sql("a", "audios")}) AS localizados,
               sum(a.hash_ok = 1) AS hash_ok,
               sum(a.hash_ok = 0) AS hash_divergente,
               sum(coalesce(r.verificado, 0)) AS verificados,
               avg(a.duracao) AS duracao_media,
               sum(a.ts_epoch IS NULL) AS sem_data
        {BASE_FROM} WHERE {where}
    """,
        p,
    ).fetchone()
    status = {
        row[0]: row[1]
        for row in conn.execute(f"SELECT a.status_transcricao, count(*) {BASE_FROM} WHERE {where} GROUP BY 1", p)
    }
    tipos = {row[0]: row[1] for row in conn.execute(f"SELECT c.tipo, count(*) {BASE_FROM} WHERE {where} GROUP BY 1", p)}
    ts_fonte = {
        row[0]: row[1] for row in conn.execute(f"SELECT a.ts_fonte, count(*) {BASE_FROM} WHERE {where} GROUP BY 1", p)
    }
    return {**dict(r), "status_transcricao": status, "tipos_conversa": tipos, "fonte_timestamp": ts_fonte}


def atividade_diaria(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> list[dict]:
    where, p = _where(f, tz)
    rows = conn.execute(
        f"""
        SELECT substr(a.ts_local, 1, 10) AS dia, a.conta_id, count(*) AS n, sum(a.duracao) AS seg
        {BASE_FROM} WHERE {where} AND a.ts_local IS NOT NULL
        GROUP BY dia, a.conta_id ORDER BY dia
    """,
        p,
    ).fetchall()
    return [dict(r) for r in rows]


def mapa_calor(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> list[list[int]]:
    """Matriz 7×24: [dia_da_semana 0=domingo][hora local] → quantidade."""
    where, p = _where(f, tz)
    m = [[0] * 24 for _ in range(7)]
    for r in conn.execute(
        f"""
        SELECT CAST(strftime('%w', a.ts_local) AS INTEGER), CAST(strftime('%H', a.ts_local) AS INTEGER), count(*)
        {BASE_FROM} WHERE {where} AND a.ts_local IS NOT NULL GROUP BY 1, 2
    """,
        p,
    ):
        m[r[0]][r[1]] = r[2]
    return m


def rajadas(conn: sqlite3.Connection, tz: str, f: Filtros | None = None, z: float = 3.0) -> list[dict]:
    """Dias com volume anormal (z-score acima do limiar sobre a média dos dias ativos)."""
    where, p = _where(f, tz)
    rows = conn.execute(
        f"""
        SELECT substr(a.ts_local, 1, 10) AS dia, count(*) AS n, count(DISTINCT a.conversa_id) AS conversas
        {BASE_FROM} WHERE {where} AND a.ts_local IS NOT NULL GROUP BY dia
    """,
        p,
    ).fetchall()
    if len(rows) < 3:
        return []
    valores = [r["n"] for r in rows]
    media, desvio = statistics.mean(valores), statistics.pstdev(valores) or 1.0
    saida = [
        {"dia": r["dia"], "n": r["n"], "conversas": r["conversas"], "z": round((r["n"] - media) / desvio, 2)}
        for r in rows
        if (r["n"] - media) / desvio >= z
    ]
    return sorted(saida, key=lambda x: -x["z"])


def top_conversas(conn: sqlite3.Connection, tz: str, f: Filtros | None = None, limite: int = 20) -> list[dict]:
    where, p = _where(f, tz)
    rows = conn.execute(
        f"""
        SELECT c.id, c.jid, c.tipo, c.numero, c.rotulo, ct.numero AS conta, ct.rotulo AS conta_rotulo,
               coalesce(c.nome, nfc.nome_fonte) AS nome_fonte, ct.nome AS conta_nome,
               count(*) AS n, sum(a.duracao) AS seg, min(a.ts_local) AS inicio, max(a.ts_local) AS fim
        {BASE_FROM} WHERE {where} GROUP BY c.id ORDER BY n DESC LIMIT ?
    """,
        [*p, limite],
    ).fetchall()
    return [dict(r) | {"telefone": format_phone(r["numero"])} for r in rows]


def distribuicoes(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> dict:
    where, p = _where(f, tz)
    faixas_dur = [(0, 5), (5, 10), (10, 20), (20, 30), (30, 60), (60, 120), (120, 300), (300, 10**9)]
    dur = []
    for lo, hi in faixas_dur:
        n = conn.execute(
            f"SELECT count(*) {BASE_FROM} WHERE {where} AND a.duracao >= ? AND a.duracao < ?", [*p, lo, hi]
        ).fetchone()[0]
        dur.append({"faixa": f"{lo}–{hi}s" if hi < 10**9 else f"{lo}s+", "n": n})
    conf = []
    for i in range(10):
        lo, hi = i / 10, (i + 1) / 10 + (1e-9 if i == 9 else 0)
        n = conn.execute(
            f"SELECT count(*) {BASE_FROM} WHERE {where} AND a.confianca >= ? AND a.confianca < ?", [*p, lo, hi]
        ).fetchone()[0]
        conf.append({"faixa": f"{lo:.1f}", "n": n})
    return {"duracao": dur, "confianca": conf}


# Conta de uma fonte ativa (ou ainda sem itens): a conta só vista por fontes fora do caso não aparece.
_CONTA_ATIVA = (
    "(NOT EXISTS (SELECT 1 FROM audios x WHERE x.conta_id = contas.id) OR EXISTS "
    f"(SELECT 1 FROM audios x WHERE x.conta_id = contas.id AND {ativa('x.fonte_id')}))"
)


def participantes(conn: sqlite3.Connection) -> list[dict]:
    """Camada A: cada número (telefone) visto no PATH, com seu papel em relação às contas.

    - dono: é dono de uma conta (backup);
    - comum: conversa com duas ou mais contas;
    - contato: conversa com uma conta.
    """
    contas = {r["numero"]: dict(r) for r in conn.execute(f"SELECT * FROM contas WHERE {_CONTA_ATIVA}")}
    por_numero: dict[str, dict] = {}
    rows = conn.execute(f"""
        SELECT c.id AS conversa_id, c.numero, c.tipo, c.uf, c.rotulo, ct.numero AS conta, ct.id AS conta_id,
               count(a.id) AS n, sum(a.duracao) AS seg, min(a.ts_local) AS inicio, max(a.ts_local) AS fim
        FROM conversas c JOIN contas ct ON ct.id = c.conta_id LEFT JOIN audios a ON a.conversa_id = c.id AND {ativa()}
        WHERE c.numero IS NOT NULL GROUP BY c.id
        HAVING n > 0 OR NOT EXISTS (SELECT 1 FROM audios x WHERE x.conversa_id = c.id)
    """).fetchall()
    for r in rows:
        d = por_numero.setdefault(
            r["numero"],
            {
                "numero": r["numero"],
                "telefone": format_phone(r["numero"]),
                "uf": r["uf"],
                "rotulo": r["rotulo"],
                "conversas": [],
                "n": 0,
                "seg": 0.0,
                "inicio": None,
                "fim": None,
            },
        )
        d["rotulo"] = d["rotulo"] or r["rotulo"]
        d["conversas"].append(
            {
                "conversa_id": r["conversa_id"],
                "conta": r["conta"],
                "conta_id": r["conta_id"],
                "tipo": r["tipo"],
                "n": r["n"],
            }
        )
        d["n"] += r["n"]
        d["seg"] += r["seg"] or 0
        d["inicio"] = min(filter(None, [d["inicio"], r["inicio"]]), default=None)
        d["fim"] = max(filter(None, [d["fim"], r["fim"]]), default=None)
    for numero, c in contas.items():
        d = por_numero.setdefault(
            numero,
            {
                "numero": numero,
                "telefone": format_phone(numero),
                "uf": None,
                "rotulo": None,
                "conversas": [],
                "n": 0,
                "seg": 0.0,
                "inicio": None,
                "fim": None,
            },
        )
        d["rotulo"] = c["rotulo"] or d["rotulo"]
    for numero, d in por_numero.items():
        contas_com = {c["conta"] for c in d["conversas"] if c["tipo"] != "proprio"}
        d["contas_em_contato"] = sorted(contas_com)
        if numero in contas:
            d["papel"] = "dono"
            d["conta_id"] = contas[numero]["id"]
            d["email"] = contas[numero]["email"]
        elif len(contas_com) >= 2:
            d["papel"] = "comum"
        else:
            d["papel"] = "contato"
    nomes = {r[0]: r for r in conn.execute("SELECT chave, nome_fonte, origem_nome, alternativas FROM nomes_fonte")}
    for numero, d in por_numero.items():
        nf = nomes.get(numero)
        d["nome_fonte"], d["nome_origem"] = (nf[1], nf[2]) if nf else (None, None)
        d["nome_alternativas"] = json.loads(nf[3]) if nf and nf[3] else []
    ordem = {"dono": 0, "comum": 1, "contato": 2}
    return sorted(por_numero.values(), key=lambda d: (ordem[d["papel"]], -d["n"]))


def espelhos(conn: sqlite3.Connection, limite: int = 500) -> dict:
    """Conteúdos (sha256) presentes em mais de um lugar: espelho entre contas ou encaminhamento."""
    grupos = conn.execute(
        f"""
        SELECT a.sha256, count(*) AS n, count(DISTINCT a.conta_id) AS contas,
               count(DISTINCT a.conversa_id) AS conversas, min(a.ts_local) AS primeiro, max(a.duracao) AS duracao,
               max(a.transcricao) AS transcricao
        FROM audios a WHERE a.n_ocorrencias > 1 AND {ativa()} GROUP BY a.sha256 ORDER BY n DESC, primeiro LIMIT ?
    """,
        (limite,),
    ).fetchall()
    total = conn.execute(
        f"SELECT count(DISTINCT sha256) FROM audios a WHERE n_ocorrencias > 1 AND {ativa()}"
    ).fetchone()[0]
    entre_contas = conn.execute(f"""
        SELECT count(*) FROM (SELECT sha256 FROM audios a WHERE n_ocorrencias > 1 AND {ativa()}
        GROUP BY sha256 HAVING count(DISTINCT conta_id) > 1)
    """).fetchone()[0]
    return {"total_conteudos": total, "entre_contas": entre_contas, "grupos": [dict(g) for g in grupos]}
