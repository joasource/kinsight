"""Agenda do Google: o ``events.ics`` pelo leitor da Apple, mais o que o Google acrescenta (Meet, exceção de
recorrência, anexo citado) e o ``subscribers.json`` (quem tem a agenda)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from kinsight.ingest.apple.itens.formatos import Evento, Linha, blocos, data_ics, desescapar, ler_eventos


@dataclass
class EventoGoogle:
    ev: Evento
    meet: str | None
    excecao_de: datetime | None  # RECURRENCE-ID: a ocorrência da série que este evento substitui (UTC)
    anexos: list[str]
    excluidas: list[str]  # EXDATE: ocorrências apagadas da série


def nome_do_calendario(texto: str) -> str | None:
    for ln in texto.splitlines():
        if ln.startswith("X-WR-CALNAME:"):
            return desescapar(ln.partition(":")[2]).strip() or None
        if ln.startswith("BEGIN:VEVENT"):
            break
    return None


def _de(linhas: list[Linha], nome: str) -> list[Linha]:
    return [ln for ln in linhas if ln.nome == nome]


def ler_agenda(texto: str, tz: ZoneInfo) -> list[EventoGoogle]:
    saida = []
    for ev, ls in zip(ler_eventos(texto, tz), blocos(texto, "VEVENT"), strict=True):
        meet = _de(ls, "X-GOOGLE-CONFERENCE")
        excecao = _de(ls, "RECURRENCE-ID")
        excluidas = []
        for ln in _de(ls, "EXDATE"):
            for v in ln.valor.split(","):
                d, _ = data_ics(Linha(ln.nome, ln.params, v), tz)
                if d:
                    excluidas.append(d.strftime("%Y-%m-%dT%H:%M:%SZ"))
        saida.append(
            EventoGoogle(
                ev,
                meet=meet[0].valor.strip() or None if meet else None,
                excecao_de=data_ics(excecao[0], tz)[0] if excecao else None,
                anexos=[ln.params.get("FILENAME") or ln.valor for ln in _de(ls, "ATTACH")],
                excluidas=sorted(excluidas),
            )
        )
    return saida


def ler_assinantes(dados: bytes) -> list[str]:
    """IDs de conta Google (decimal) que têm a agenda. No JSON vêm como ``g:<ID em hexadecimal>``."""
    j = json.loads(dados.decode("utf-8-sig"))
    ids = set()
    for s in j.get("Subscribers") or []:
        sid = str((s.get("Data") or {}).get("subscriberId") or "")
        if sid.startswith("g:"):
            try:
                ids.add(str(int(sid[2:], 16)))
            except ValueError:
                ids.add(sid)
        elif sid:
            ids.add(sid)
    return sorted(ids)
