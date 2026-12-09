"""Consumo de IA: tokens, custo e chamadas por provedor, modelo, finalidade, operação e tarefa (tabela uso_ia).

Um caso ou todos (só o admin vê consumo). Com todos, cada caso.db é lido à parte e as somas são juntadas aqui; o
caso que ainda não abriu nesta versão (sem uso_ia) aparece em ``sem_registro`` em vez de sumir calado.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from kinsight.casos import Caso
from kinsight.db import connect

_SOMAS = (
    "count(*) AS chamadas, sum(estado <> 'ok') AS falhas, sum(tokens_entrada) AS tokens_entrada, "
    "sum(tokens_saida) AS tokens_saida, sum(custo_usd) AS custo_usd, sum(segundos) AS segundos"
)
_NUMEROS = ("chamadas", "falhas", "tokens_entrada", "tokens_saida", "custo_usd", "segundos")
TOP_TAREFAS = 15


def _desde(dias: int | None, agora: datetime) -> str | None:
    return (agora - timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%SZ") if dias else None


def _somar(destino: dict, r: sqlite3.Row | dict) -> None:
    for k in _NUMEROS:
        v = r[k]
        if v is not None:
            destino[k] = (destino.get(k) or 0) + v


def _zero() -> dict:
    return {"chamadas": 0, "falhas": 0, "tokens_entrada": 0, "tokens_saida": 0, "custo_usd": None, "segundos": 0}


class _Acumulador:
    """Somas por chave, juntando um caso depois do outro."""

    def __init__(self) -> None:
        self.grupos: dict[tuple, dict] = {}

    def add(self, chave: tuple, campos: dict, r: sqlite3.Row) -> None:
        g = self.grupos.setdefault(chave, campos | _zero())
        _somar(g, r)

    def lista(self, ordem=lambda g: -(g["tokens_entrada"] + g["tokens_saida"])) -> list[dict]:
        # desempate explícito pela chave: a ordem não depende de qual caso foi lido primeiro
        return [g for _, g in sorted(self.grupos.items(), key=lambda kv: (ordem(kv[1]), tuple(map(str, kv[0]))))]


def _ler_caso(
    conn: sqlite3.Connection, slug: str, desde: str | None, ate: str | None, fuso: ZoneInfo, acc: dict
) -> dict | None:
    """Soma o consumo de um caso no período nos acumuladores. None: o caso não tem uso_ia (ainda não migrado)."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'uso_ia'").fetchone():
        return None
    cond, args = ["1=1"], []
    if desde:
        cond.append("ts >= ?")
        args.append(desde)
    if ate:
        cond.append("ts < ?")
        args.append(ate)
    w = " AND ".join(cond)

    tot = conn.execute(
        f"SELECT {_SOMAS}, sum(CASE WHEN remoto = 1 THEN tokens_entrada + tokens_saida ELSE 0 END) AS remotos, "
        "sum(CASE WHEN remoto = 1 AND custo_usd IS NULL AND estado = 'ok' THEN 1 ELSE 0 END) AS remotas_sem_preco, "
        "sum(historico) AS historicas, max(CASE WHEN historico = 1 THEN ts END) AS historico_ate, "
        f"min(ts) AS primeira, max(ts) AS ultima FROM uso_ia WHERE {w}",
        args,
    ).fetchone()
    t = acc["totais"]
    _somar(t, tot)
    for k in ("remotos", "remotas_sem_preco", "historicas"):
        t[k] += tot[k] or 0
    for k, f in (("historico_ate", max), ("primeira", min), ("ultima", max)):
        if tot[k]:
            t[k] = f(t[k], tot[k]) if t[k] else tot[k]
    for r in conn.execute(f"SELECT estado, count(*) FROM uso_ia WHERE {w} GROUP BY estado", args):
        acc["estados"][r[0]] = acc["estados"].get(r[0], 0) + r[1]

    # Por dia no fuso de exibição: o SQLite não converte fuso, então agrupa por hora UTC e converte aqui.
    for r in conn.execute(
        f"SELECT substr(ts, 1, 13) AS h, coalesce(tipo, '?') AS tipo, {_SOMAS} FROM uso_ia WHERE {w} GROUP BY 1, 2",
        args,
    ):
        dia = datetime.strptime(r["h"], "%Y-%m-%dT%H").replace(tzinfo=UTC).astimezone(fuso).date().isoformat()
        acc["dias"].add((dia, r["tipo"]), {"dia": dia, "tipo": r["tipo"]}, r)

    for r in conn.execute(
        f"SELECT perfil, tipo, modelo, coalesce(remoto, -1) AS remoto, {_SOMAS}, "
        "min(ts) AS primeira, max(ts) AS ultima "
        f"FROM uso_ia WHERE {w} GROUP BY perfil, tipo, modelo, coalesce(remoto, -1)",
        args,
    ):
        chave = (r["perfil"] or "", r["tipo"] or "", r["modelo"] or "", r["remoto"])
        campos = {
            "perfil": r["perfil"],
            "tipo": r["tipo"],
            "modelo": r["modelo"],
            "remoto": None if r["remoto"] < 0 else bool(r["remoto"]),
            "primeira": r["primeira"],
            "ultima": r["ultima"],
        }
        g = acc["provedores"].grupos.get(chave)
        acc["provedores"].add(chave, campos, r)
        if g:
            g["primeira"], g["ultima"] = min(g["primeira"], r["primeira"]), max(g["ultima"], r["ultima"])

    for col in ("finalidade", "origem"):
        for r in conn.execute(f"SELECT {col} AS k, {_SOMAS} FROM uso_ia WHERE {w} GROUP BY 1", args):
            acc[col].add((r["k"],), {col: r["k"]}, r)

    for r in conn.execute(
        f"SELECT tarefa_id, ref, origem, min(usuario) AS usuario, {_SOMAS}, min(ts) AS primeira, max(ts) AS ultima "
        f"FROM uso_ia WHERE {w} AND (tarefa_id IS NOT NULL OR ref IS NOT NULL) GROUP BY tarefa_id, ref, origem "
        f"ORDER BY sum(tokens_entrada + tokens_saida) DESC LIMIT {TOP_TAREFAS}",
        args,
    ):
        campos = {k: r[k] for k in ("tarefa_id", "ref", "origem", "usuario", "primeira", "ultima")} | {"caso": slug}
        acc["tarefas"].add((slug, r["tarefa_id"] or 0, r["ref"] or "", r["origem"]), campos, r)
    return dict(tot)


def _vazio() -> dict:
    return {
        "totais": _zero()
        | dict.fromkeys(("remotos", "remotas_sem_preco", "historicas"), 0)
        | dict.fromkeys(("historico_ate", "primeira", "ultima")),
        "estados": {},
        "dias": _Acumulador(),
        "provedores": _Acumulador(),
        "finalidade": _Acumulador(),
        "origem": _Acumulador(),
        "tarefas": _Acumulador(),
    }


def consumo(
    casos: list[Caso],
    inst: sqlite3.Connection,
    *,
    dias: int | None,
    fuso: str,
    conn_atual: sqlite3.Connection | None = None,
    agora: datetime | None = None,
) -> dict:
    """Consumo no período (últimos ``dias``; None = tudo) e o total do período anterior de mesmo tamanho.
    ``conn_atual``: conexão já aberta do único caso pedido (escopo do caso)."""
    agora = agora or datetime.now(UTC)
    tz = ZoneInfo(fuso)
    desde = _desde(dias, agora)
    acc, ant = _vazio(), _vazio()
    por_caso, sem_registro = [], []
    for caso in casos:
        conn = conn_atual
        try:
            if conn is None:
                if not caso.db_path.is_file():
                    sem_registro.append(caso.slug)
                    continue
                conn = connect(caso.db_path)
            tot = _ler_caso(conn, caso.slug, desde, None, tz, acc)
            if tot is None:
                sem_registro.append(caso.slug)
                continue
            if dias:
                _ler_caso(conn, caso.slug, _desde(2 * dias, agora), desde, tz, ant)
            if tot["chamadas"]:
                por_caso.append(
                    {"caso": caso.slug, "nome": caso.nome, "ultima": tot["ultima"]}
                    | {k: tot[k] or 0 for k in _NUMEROS if k != "custo_usd"}
                    | {"custo_usd": tot["custo_usd"], "remotos": tot["remotos"] or 0}
                )
        except sqlite3.Error:
            sem_registro.append(caso.slug)
        finally:
            if conn is not None and conn is not conn_atual:
                conn.close()

    tarefas = acc["tarefas"].lista()[:TOP_TAREFAS]
    ids = sorted({t["tarefa_id"] for t in tarefas if t["tarefa_id"]})
    info = {}
    if ids:
        info = {
            r["id"]: r
            for r in inst.execute(
                f"SELECT id, operacao, titulo, estado FROM tarefas WHERE id IN ({','.join('?' * len(ids))})", ids
            )
        }
    for t in tarefas:
        r = info.get(t["tarefa_id"])
        t["titulo"] = r["titulo"] if r else None
        t["estado"] = r["estado"] if r else None

    por_caso.sort(key=lambda c: (-(c["tokens_entrada"] + c["tokens_saida"]), c["caso"]))
    t = acc["totais"]
    return {
        "dias": dias,
        "desde": desde,
        "fuso": fuso,
        "totais": t,
        "anterior": (
            {k: ant["totais"][k] for k in ("chamadas", "tokens_entrada", "tokens_saida", "custo_usd")} if dias else None
        ),
        "estados": dict(sorted(acc["estados"].items())),
        "por_dia": acc["dias"].lista(ordem=lambda g: 0),
        "provedores": acc["provedores"].lista(),
        "finalidades": acc["finalidade"].lista(),
        "origens": acc["origem"].lista(),
        "tarefas": tarefas,
        "casos": por_caso,
        "sem_registro": sorted(sem_registro),
    }
