"""Página Atividade do aparelho: o que o próprio aparelho registrou de uso (``atividade_aparelho``, v47).

Não confundir com ``atividade.py`` (Minha Atividade do Google, itens de ``audios``). Aqui não há mensagem: são
eventos do sistema (ligou, desligou, app em primeiro plano, notificação, Bluetooth) e janelas de tráfego por app.

Duas cautelas que a interface repete: o registro de uso do aparelho guarda poucas semanas e falha em economia de
bateria, então **silêncio não prova que o aparelho estava parado**; e o tráfego de rede vem em janelas de horas
com bytes por app, o que **não é prova de que alguém abriu o app**.

Só fontes ``ativa()``. Instantes gravados em UTC; dia e hora saem no fuso do caso. Ordem: do mais recente ao mais
antigo, ``id`` desempata, linha sem hora no fim."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from itertools import pairwise
from pathlib import PurePath
from zoneinfo import ZoneInfo

from kinsight.query import ativa

MAX_LIMITE = 500
GRUPOS = {
    "energia": "Ligar e desligar",
    "app": "Apps",
    "notificacao": "Notificações",
    "conexao": "Conexões",
    "evento": "Outros eventos",
}
TIPOS_LINHA = tuple(GRUPOS)  # o que aparece na linha do tempo; rede e wifi têm seções próprias
DIAS = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")
LACUNA_PADRAO_H = 6
_DE = f"FROM atividade_aparelho t WHERE {ativa('t.fonte_id')}"


def _dia_epoch(dia: str, fim: bool, tz: ZoneInfo) -> int:
    d = datetime.fromisoformat(dia)
    if fim:
        d = d.replace(hour=23, minute=59, second=59)
    return int(d.replace(tzinfo=tz).timestamp())


def _onde(tz: ZoneInfo, *, fonte: int | None = None, de: str | None = None, ate: str | None = None) -> tuple[str, list]:
    w, p = "", []
    if fonte is not None:
        w += " AND t.fonte_id = ?"
        p.append(fonte)
    if de:
        w += " AND t.ts_epoch >= ?"
        p.append(_dia_epoch(de, False, tz))
    if ate:
        w += " AND t.ts_epoch <= ?"
        p.append(_dia_epoch(ate, True, tz))
    return w, p


def _quando(ts: int | None, tz: ZoneInfo) -> tuple[str | None, str | None]:
    if ts is None:
        return None, None
    d = datetime.fromtimestamp(ts, tz)
    return d.strftime("%Y-%m-%d"), d.strftime("%H:%M:%S")


def fontes_com_atividade(conn: sqlite3.Connection) -> list[dict]:
    """As fontes ativas com algum registro, com o que foi lido de cada uma (para o seletor e o aviso de vazio)."""
    linhas = conn.execute(
        "SELECT f.id, f.rotulo, f.caminho, f.parametros, "
        "(SELECT count(*) FROM atividade_aparelho t WHERE t.fonte_id = f.id) AS n "
        f"FROM fontes f WHERE f.tipo = 'ufdr' AND {ativa('f.id')} ORDER BY f.id"
    ).fetchall()
    out = []
    for r in linhas:
        lido = (json.loads(r["parametros"] or "{}").get("atividade_aparelho") or {}).get("lido_em")
        nome = r["rotulo"] or PurePath(r["caminho"]).name
        out.append({"id": r["id"], "nome": nome, "n": r["n"], "lido_em": lido})
    return out


def resumo(conn: sqlite3.Connection, tz: ZoneInfo, **filtro) -> dict:
    w, p = _onde(tz, **filtro)
    cont = {r[0]: r[1] for r in conn.execute(f"SELECT t.tipo, count(*) {_DE}{w} GROUP BY 1", p)}
    ini, fim = conn.execute(f"SELECT min(t.ts_epoch), max(coalesce(t.fim_epoch, t.ts_epoch)) {_DE}{w}", p).fetchone()
    ultimo = conn.execute(
        f"SELECT t.ts_epoch {_DE}{w} AND t.tipo = 'energia' AND t.acao = 'desligou' AND t.ts_epoch IS NOT NULL "
        "ORDER BY t.ts_epoch DESC, t.id DESC LIMIT 1",
        p,
    ).fetchone()
    return {
        "aberturas": cont.get("app", 0),
        "energia": cont.get("energia", 0),
        "notificacoes": cont.get("notificacao", 0),
        "conexoes": cont.get("conexao", 0),
        "janelas_rede": cont.get("rede", 0),
        "redes_wifi": cont.get("wifi", 0),
        "eventos": cont.get("evento", 0),
        "inicio": _quando(ini, tz)[0],
        "fim": _quando(fim, tz)[0],
        "ultimo_desligamento": _quando(ultimo[0], tz)[0] if ultimo else None,
    }


def mapa(conn: sqlite3.Connection, tz: ZoneInfo, **filtro) -> list[list[int]]:
    """Aberturas de app por dia da semana (seg=0) e hora do dia (24), no fuso do caso."""
    w, p = _onde(tz, **filtro)
    grade = [[0] * 24 for _ in range(7)]
    for (ts,) in conn.execute(f"SELECT t.ts_epoch {_DE}{w} AND t.tipo = 'app' AND t.ts_epoch IS NOT NULL", p):
        d = datetime.fromtimestamp(ts, tz)
        grade[d.weekday()][d.hour] += 1
    return grade


def apps(conn: sqlite3.Connection, tz: ZoneInfo, limite: int = 12, **filtro) -> list[dict]:
    """Por app: aberturas (registro de uso) e bytes de rede. Ordem: aberturas, bytes, nome."""
    w, p = _onde(tz, **filtro)
    linhas = conn.execute(
        f"SELECT t.app, sum(t.tipo = 'app') AS aberturas, coalesce(sum(t.bytes_rx), 0) AS rx, "
        f"coalesce(sum(t.bytes_tx), 0) AS tx {_DE}{w} AND t.app IS NOT NULL AND t.tipo IN ('app', 'rede') "
        "GROUP BY t.app ORDER BY aberturas DESC, rx + tx DESC, t.app LIMIT ?",
        [*p, limite],
    ).fetchall()
    return [{"app": r["app"], "aberturas": r["aberturas"], "bytes_rx": r["rx"], "bytes_tx": r["tx"]} for r in linhas]


def rede(conn: sqlite3.Connection, tz: ZoneInfo, limite: int = 50, **filtro) -> list[dict]:
    w, p = _onde(tz, **filtro)
    linhas = conn.execute(
        f"SELECT t.app, t.rede, t.modo, coalesce(json_extract(t.detalhes, '$.roaming'), 0) AS roaming, "
        f"count(*) AS janelas, sum(t.bytes_rx) AS rx, sum(t.bytes_tx) AS tx {_DE}{w} AND t.tipo = 'rede' "
        "GROUP BY 1, 2, 3, 4 ORDER BY coalesce(rx, 0) + coalesce(tx, 0) DESC, t.app, t.rede LIMIT ?",
        [*p, limite],
    ).fetchall()
    return [
        {
            "app": r["app"],
            "rede": r["rede"],
            "modo": r["modo"],
            "roaming": bool(r["roaming"]),
            "janelas": r["janelas"],
            "bytes_rx": r["rx"] or 0,
            "bytes_tx": r["tx"] or 0,
        }
        for r in linhas
    ]


def redes_conhecidas(conn: sqlite3.Connection, fonte: int | None = None, **_filtro) -> list[dict]:
    w, p = _onde(ZoneInfo("UTC"), fonte=fonte)
    linhas = conn.execute(
        f"SELECT t.rede, json_extract(t.detalhes, '$.seguranca') AS seg {_DE}{w} AND t.tipo = 'wifi' "
        "GROUP BY 1, 2 ORDER BY t.rede",
        p,
    ).fetchall()
    return [{"rede": r["rede"], "seguranca": r["seg"]} for r in linhas]


def lacunas(
    conn: sqlite3.Connection, tz: ZoneInfo, *, minimo_h: int = LACUNA_PADRAO_H, limite: int = 50, **filtro
) -> list[dict]:
    """Intervalos sem nenhum registro de uso (app, energia, notificação, conexão) de ``minimo_h`` horas ou mais.

    Só o tráfego de rede fica de fora do cálculo: ele corre em segundo plano com o aparelho parado. Cada lacuna diz se
    começa num desligamento (o aparelho pode ter ficado desligado) e quantas janelas de rede a cruzam
    (se o aparelho estava ligado e conectado, o silêncio é do registro de uso). Mais longa primeiro,
    início desempata."""
    w, p = _onde(tz, **filtro)
    if filtro.get("fonte") is None:
        fontes = [r[0] for r in conn.execute(f"SELECT DISTINCT t.fonte_id {_DE}{w} ORDER BY t.fonte_id", p)]
        if len(fontes) > 1:  # cada aparelho tem o seu silêncio: o uso de um não preenche a lacuna do outro
            todas = [
                g | {"fonte_id": f}
                for f in fontes
                for g in lacunas(conn, tz, minimo_h=minimo_h, limite=limite, **(filtro | {"fonte": f}))
            ]
            todas.sort(key=lambda g: (-g["horas"], g["inicio"], g["fonte_id"]))
            return todas[:limite]
    base = f"SELECT t.ts_epoch {_DE}{w} AND t.ts_epoch IS NOT NULL AND "
    marcas = sorted(
        {r[0] for r in conn.execute(base + "t.tipo IN ('app', 'energia', 'notificacao', 'conexao', 'evento')", p)}
    )
    desligados = {r[0] for r in conn.execute(base + "t.tipo = 'energia' AND t.acao = 'desligou'", p)}
    out = []
    for a, b in pairwise(marcas):
        if b - a < minimo_h * 3600:
            continue
        janelas = conn.execute(
            f"SELECT count(*) {_DE}{w} AND t.tipo = 'rede' AND t.ts_epoch < ? "
            "AND coalesce(t.fim_epoch, t.ts_epoch) > ?",
            [*p, b, a],
        ).fetchone()[0]
        d1, h1 = _quando(a, tz)
        d2, h2 = _quando(b, tz)
        out.append(
            {
                "inicio": f"{d1} {h1}",
                "fim": f"{d2} {h2}",
                "horas": round((b - a) / 3600, 1),
                "apos_desligamento": a in desligados,
                "janelas_rede": janelas,
            }
        )
    out.sort(key=lambda g: (-g["horas"], g["inicio"]))
    return out[:limite]


def listar(
    conn: sqlite3.Connection,
    tz: ZoneInfo,
    *,
    pagina: int = 0,
    limite: int = 200,
    grupo: str | None = None,
    app: str | None = None,
    q: str | None = None,
    **filtro,
) -> dict:
    """A linha do tempo: eventos de ``TIPOS_LINHA``, filtrados por grupo, app e texto."""
    limite = min(max(limite, 1), MAX_LIMITE)
    w, p = _onde(tz, **filtro)
    marcas = ", ".join("?" * len(TIPOS_LINHA))
    base = f"{_DE}{w} AND t.tipo IN ({marcas})"
    par = [*p, *TIPOS_LINHA]
    if grupo and grupo in GRUPOS:
        base += " AND t.tipo = ?"
        par.append(grupo)
    if app:
        base += " AND t.app = ?"
        par.append(app)
    if q:
        base += " AND (t.valor LIKE ? ESCAPE '\\' OR t.app LIKE ? ESCAPE '\\' OR t.acao LIKE ? ESCAPE '\\')"
        termo = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        par += [termo] * 3
    total = conn.execute(f"SELECT count(*) {base}", par).fetchone()[0]
    linhas = conn.execute(
        f"SELECT t.id, t.fonte_id, t.tipo, t.ts_epoch, t.ts_utc, t.app, t.origem, t.acao, t.valor {base} "
        "ORDER BY t.ts_epoch IS NULL, t.ts_epoch DESC, t.id DESC LIMIT ? OFFSET ?",
        [*par, limite, pagina * limite],
    ).fetchall()
    eventos = []
    for r in linhas:
        dia, hora = _quando(r["ts_epoch"], tz)
        eventos.append(
            {
                "id": r["id"],
                "fonte_id": r["fonte_id"],
                "tipo": r["tipo"],
                "app": r["app"],
                "origem": r["origem"],
                "acao": r["acao"],
                "texto": r["valor"] or r["acao"] or "",
                "ts_utc": r["ts_utc"],
                "dia": dia,
                "hora": hora,
            }
        )
    grupos: list[dict] = []
    if pagina == 0:
        w2, p2 = _onde(tz, **filtro)
        grupos = [
            {"grupo": r[0], "n": r[1]}
            for r in conn.execute(
                f"SELECT t.tipo, count(*) {_DE}{w2} AND t.tipo IN ({marcas}) GROUP BY 1", [*p2, *TIPOS_LINHA]
            )
        ]
        grupos.sort(key=lambda g: TIPOS_LINHA.index(g["grupo"]))
    return {"eventos": eventos, "total": total, "pagina": pagina, "limite": limite, "grupos": grupos}


def painel(conn: sqlite3.Connection, tz: ZoneInfo, **filtro) -> dict:
    """Tudo da página menos a linha do tempo paginada: resumo, mapa de calor, apps, rede e lacunas."""
    return {
        "fontes": fontes_com_atividade(conn),
        "resumo": resumo(conn, tz, **filtro),
        "mapa": mapa(conn, tz, **filtro),
        "apps": apps(conn, tz, **filtro),
        "rede": rede(conn, tz, **filtro),
        "redes_wifi": redes_conhecidas(conn, **filtro),
        "lacunas": lacunas(conn, tz, **filtro),
    }
