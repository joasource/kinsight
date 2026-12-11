"""Página Calendário: agenda (lista por dia) e mês dos eventos (``audios.app = 'calendario'``: Apple e Google).

É uma forma de ver: o item continua na tabela ``audios`` e nada é copiado nem muda no esquema.

O que os ingestores (``ingest/apple/itens/categorias.py::ler_calendarios`` e ``ingest/google/dados.py::_gravar_agenda``)
guardam por evento:

* Uma **conversa por calendário** (``jid = 'calendario:<nome>'``), por conta; a conversa do Google traz em
  ``conversas.notas`` com quem a agenda é compartilhada. A chave do calendário na API é o id dessa conversa.
* ``audios.nome``: o título; ``audios.texto``: ``título\\n[Local: x\\n]descrição`` (a descrição não é guardada à parte:
  é o que sobra tirando a primeira linha e a linha ``Local:``); ``ts_epoch``/``ts_utc``: o **início** em UTC
  (``ts_fonte = 'agendado'``, hora marcada e não de algo que aconteceu); ``remetente``: o organizador; ``msg_uid``: o
  UID do iCalendar; ``status_msg``: STATUS (CONFIRMED, CANCELLED…).
* ``detalhes``: ``calendario`` (nome), ``fim`` (UTC; no dia inteiro é a meia-noite **exclusiva** do dia seguinte),
  ``dia_inteiro`` (``true`` ou ausente), ``local``, ``organizador``, ``participantes``, ``repete`` (a RRULE crua),
  ``criado``, ``alterado``, ``origem``. O Google acrescenta ``excecao_de`` (esta é a exceção de uma ocorrência da
  série), ``ocorrencias_excluidas``, ``meet`` e ``anexos_citados``.

**O dia.** Tudo na tela é por *dia* (``"AAAA-MM-DD"``), calculado aqui e nunca no navegador:

* evento com hora: o dia no fuso do caso (``ConfigCaso.timezone``);
* **dia inteiro**: o ingestor grava a meia-noite do dia no fuso do caso *da importação*, convertida para UTC. O fuso do
  caso pode ter mudado depois, então o dia não depende do fuso atual: vale ``(início UTC + 12 h).date()``, certo para
  qualquer fuso de -12 h a +12 h. Assim um evento de dia inteiro nunca "anda" de dia. O fim exclusivo vira o último dia
  do evento (``fim - 1 dia``).

O filtro ``de``/``ate`` e a ordem usam esse mesmo dia, por isso o filtro e a paginação são feitos em Python sobre as
linhas que já passaram pelo calendário, pela conta e pela busca (uma agenda tem de centenas a poucos milhares de
eventos, e o mês inteiro cabe numa página). Ordem: dia, dia inteiro primeiro, início, ``id``; sem início, no fim.

A recorrência (``repete``) é só descrita ("toda semana, até…"): as ocorrências **não** são expandidas, e um evento de
vários dias aparece no dia em que começa. Só itens ``principal()`` de fontes ``ativa()``."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from kinsight.arquivos import marcas_por_id
from kinsight.marcadores import listar as listar_marcadores
from kinsight.query import ativa, principal

MAX_LIMITE = 1000
_DE = (
    "FROM audios a JOIN conversas c ON c.id = a.conversa_id LEFT JOIN contas ct ON ct.id = c.conta_id "
    f"WHERE a.app = 'calendario' AND c.app = 'calendario' AND {ativa()} AND {principal()}"
)
_FREQ = {"DAILY": ("todo dia", "dias"), "WEEKLY": ("toda semana", "semanas"), "MONTHLY": ("todo mês", "meses"),
         "YEARLY": ("todo ano", "anos")}  # fmt: skip
_DIAS = {"MO": "seg", "TU": "ter", "WE": "qua", "TH": "qui", "FR": "sex", "SA": "sáb", "SU": "dom"}


def _utc(texto: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).astimezone(UTC) if texto else None
    except ValueError:
        return None


def dia_do_evento(inicio: datetime | None, dia_inteiro: bool, tz: ZoneInfo) -> date | None:
    """O dia do início (regra no docstring do módulo)."""
    if inicio is None:
        return None
    return (inicio + timedelta(hours=12)).date() if dia_inteiro else inicio.astimezone(tz).date()


def repete_texto(rrule: str | None) -> str | None:
    """A RRULE em português ("toda semana (seg, qua), até 2025-06-30"); o que não entende volta crua."""
    if not rrule:
        return None
    try:
        p = dict(x.split("=", 1) for x in rrule.split(";") if "=" in x)
        base, plural = _FREQ[p["FREQ"]]
        texto = base if int(p.get("INTERVAL", "1")) == 1 else f"a cada {p['INTERVAL']} {plural}"
        if p.get("BYDAY"):
            texto += " (" + ", ".join(_DIAS.get(d[-2:], d) for d in p["BYDAY"].split(",")) + ")"
        if p.get("COUNT"):
            texto += f", {p['COUNT']} vezes"
        if p.get("UNTIL"):
            u = p["UNTIL"]
            texto += f", até {u[0:4]}-{u[4:6]}-{u[6:8]}" if len(u) >= 8 else f", até {u}"
        return texto
    except (KeyError, ValueError):
        return rrule


def _descricao(texto: str | None, local: str | None) -> str:
    linhas = (texto or "").split("\n")[1:]  # a 1ª linha é o título
    if local and linhas and linhas[0] == f"Local: {local}":
        linhas = linhas[1:]
    return "\n".join(linhas).strip()


def _nome_do_calendario(det: dict, conversa_nome: str | None) -> str:
    return det.get("calendario") or (conversa_nome or "").removeprefix("Calendário — ") or "Calendário"


def _evento(r: sqlite3.Row, tz: ZoneInfo, marcas, ia, rev) -> dict:
    det = json.loads(r["detalhes"] or "{}")
    inteiro = bool(det.get("dia_inteiro"))
    ini = datetime.fromtimestamp(r["ts_epoch"], UTC) if r["ts_epoch"] is not None else None
    fim = _utc(det.get("fim"))
    dia = dia_do_evento(ini, inteiro, tz)
    fim_dia = fim_hora = None
    if fim is not None and dia is not None:
        ultimo = (fim - timedelta(days=1) + timedelta(hours=12)).date() if inteiro else fim.astimezone(tz).date()
        fim_dia = ultimo if ultimo > dia else None
        if not inteiro:
            fim_hora = fim.astimezone(tz).strftime("%H:%M")
    local = det.get("local")
    return {
        "id": r["id"],
        "titulo": r["nome"],
        "dia": dia.isoformat() if dia else None,
        "hora": ini.astimezone(tz).strftime("%H:%M") if ini and not inteiro else None,
        "fim_dia": fim_dia.isoformat() if fim_dia else None,
        "fim_hora": fim_hora,
        "dia_inteiro": inteiro,
        "ts_utc": r["ts_utc"],
        "local": local,
        "descricao": _descricao(r["texto"], local),
        "organizador": r["remetente"] or det.get("organizador"),
        "participantes": det.get("participantes") or [],
        "repete": det.get("repete"),
        "repete_texto": repete_texto(det.get("repete")),
        "excecao": bool(det.get("excecao_de")),
        "meet": det.get("meet"),
        "status": r["status_msg"],
        "apagado": bool(r["deleted"]),
        "calendario_id": r["conversa_id"],
        "calendario": _nome_do_calendario(det, r["conversa_nome"]),
        "conta": r["conta_rotulo"] or r["conta_email"] or r["conta_numero"] or "conta sem nome",
        "origem": [o.get("arquivo") for o in det.get("origem") or [] if o.get("arquivo")],
        "relevancia": rev.get(r["id"]),
        "relevancia_ia": ia.get(r["id"]),
        "marcadores": marcas.get(r["id"], []),
    }


def calendarios(conn: sqlite3.Connection, tz: ZoneInfo) -> dict:
    """Os calendários (um por conversa) com a contagem, e o primeiro e o último dia com evento no recorte."""
    linhas = conn.execute(
        "SELECT c.id, c.nome AS conversa_nome, c.notas, ct.rotulo AS conta_rotulo, ct.email AS conta_email, "
        "ct.numero AS conta_numero, a.ts_epoch, a.detalhes "
        f"{_DE}"
    ).fetchall()
    por: dict[int, dict] = {}
    dias: list[str] = []
    for r in linhas:
        det = json.loads(r["detalhes"] or "{}")
        c = por.setdefault(
            r["id"],
            {
                "id": r["id"],
                "nome": _nome_do_calendario(det, r["conversa_nome"]),
                "conta": r["conta_rotulo"] or r["conta_email"] or r["conta_numero"] or "conta sem nome",
                "nota": r["notas"],
                "n": 0,
            },
        )
        c["n"] += 1
        if r["ts_epoch"] is not None:
            dia = dia_do_evento(datetime.fromtimestamp(r["ts_epoch"], UTC), bool(det.get("dia_inteiro")), tz)
            dias.append(dia.isoformat())
    lista = sorted(por.values(), key=lambda c: (c["nome"].casefold(), c["conta"].casefold(), c["id"]))
    return {"calendarios": lista, "primeiro_dia": min(dias, default=None), "ultimo_dia": max(dias, default=None)}


def _like(texto: str) -> str:
    return "%" + texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def eventos(
    conn: sqlite3.Connection,
    tz: ZoneInfo,
    *,
    de: str | None = None,
    ate: str | None = None,
    calendario: int | None = None,
    q: str | None = None,
    item: int | None = None,
    pagina: int = 0,
    limite: int = 200,
) -> dict:
    """Eventos do recorte em páginas. ``item`` traz só esse evento, sem filtro de data (o link direto a um evento sem
    data, que nenhum intervalo alcança). ``de``/``ate`` (``AAAA-MM-DD``, inclusivos) filtram pelo dia do início; sem
    nenhum dos dois, os eventos sem data vêm no fim (``dia`` nulo); com algum, ficam de fora."""
    where, par = "", []
    if item is not None:
        where += " AND a.id = ?"
        par.append(item)
        de = ate = None
    if calendario is not None:
        where += " AND c.id = ?"
        par.append(calendario)
    if q and q.strip():
        where += (
            " AND (a.nome LIKE ? ESCAPE '\\' OR a.texto LIKE ? ESCAPE '\\' "
            "OR json_extract(a.detalhes, '$.participantes') LIKE ? ESCAPE '\\')"
        )
        par += [_like(q.strip())] * 3
    linhas = conn.execute(
        "SELECT a.id, a.nome, a.texto, a.ts_epoch, a.ts_utc, a.remetente, a.status_msg, a.deleted, a.detalhes, "
        "a.conversa_id, c.nome AS conversa_nome, ct.rotulo AS conta_rotulo, ct.email AS conta_email, "
        f"ct.numero AS conta_numero {_DE}{where}",
        par,
    ).fetchall()
    achados = []
    for r in linhas:
        det = json.loads(r["detalhes"] or "{}")
        dia = None
        if r["ts_epoch"] is not None:
            dia = dia_do_evento(datetime.fromtimestamp(r["ts_epoch"], UTC), bool(det.get("dia_inteiro")), tz)
        d = dia.isoformat() if dia else None
        if (de or ate) and d is None:
            continue
        if (de and d < de) or (ate and d > ate):
            continue
        achados.append((d is None, d or "", not det.get("dia_inteiro"), r["ts_epoch"] or 0, r["id"], r))
    achados.sort(key=lambda x: x[:5])
    limite = max(1, min(limite, MAX_LIMITE))
    pagina = max(0, pagina)
    da_pagina = [x[5] for x in achados[pagina * limite : (pagina + 1) * limite]]
    ia, rev, marcas = marcas_por_id(conn, [r["id"] for r in da_pagina])
    return {
        "itens": [_evento(r, tz, marcas, ia, rev) for r in da_pagina],
        "total": len(achados),
        "pagina": pagina,
        "limite": limite,
        "marcadores": [{"nome": m["nome"], "cor": m["cor"]} for m in listar_marcadores(conn)],
    }


def localizar(
    conn: sqlite3.Connection, tz: ZoneInfo, *, item: int | None = None, conversa: int | None = None
) -> dict | None:
    """Para onde vai um link de evento (ou de conversa de calendário): o calendário, o dia e o item."""
    if item is not None:
        r = conn.execute(
            "SELECT a.id, a.ts_epoch, a.detalhes, a.conversa_id FROM audios a JOIN conversas c ON c.id = a.conversa_id "
            "WHERE a.id = ? AND a.app = 'calendario' AND c.app = 'calendario'",
            (item,),
        ).fetchone()
        if r is None:
            return None
        ini = datetime.fromtimestamp(r["ts_epoch"], UTC) if r["ts_epoch"] is not None else None
        dia = dia_do_evento(ini, bool(json.loads(r["detalhes"] or "{}").get("dia_inteiro")), tz)
        return {"calendario": r["conversa_id"], "dia": dia.isoformat() if dia else None, "item": r["id"]}
    if (
        conversa is not None
        and conn.execute("SELECT 1 FROM conversas WHERE id = ? AND app = 'calendario'", (conversa,)).fetchone()
    ):
        return {"calendario": conversa, "dia": None, "item": None}
    return None
