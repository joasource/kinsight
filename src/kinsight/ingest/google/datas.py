"""Datas do retorno do Google, sempre em UTC. Três formatos, como vêm: ``2025-08-24 21:24:09 Z`` (acessos, Waze,
ExportSummary), ``May 22, 2023, 7:19:00 PM UTC`` (aparelhos) e ``April 17, 1990`` (nascimento); o JSON da Linha do
tempo usa ISO 8601. Os meses são escritos por extenso em inglês: interpretados aqui, sem depender do locale."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

_MESES = {m: n for n, m in enumerate(("jan feb mar apr may jun jul aug sep oct nov dec").split(), 1)}  # noqa: SIM905
_NUMERICA = re.compile(r"^(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d):(\d\d)(?:\.\d+)?\s*(?:Z|UTC|\+00:00)$")
_EXTENSO = re.compile(r"^([A-Za-z]{3,})\.? (\d{1,2}), (\d{4})(?:,? (\d{1,2}):(\d\d):(\d\d)\s*([AP]M)\s*(?:UTC|Z))?$")


def instante(texto: str | None) -> datetime | None:
    """Instante em UTC, ou ``None`` se o texto não é um dos formatos com hora e UTC explícito."""
    t = " ".join((texto or "").split())  # o Google põe espaço estreito (U+202F) antes de AM/PM
    try:
        if m := _NUMERICA.match(t):
            return datetime(*(int(x) for x in m.groups()), tzinfo=UTC)
        if (m := _EXTENSO.match(t)) and m[4]:
            hora = int(m[4]) % 12 + (12 if m[7] == "PM" else 0)
            return datetime(int(m[3]), _MESES[m[1][:3].lower()], int(m[2]), hora, int(m[5]), int(m[6]), tzinfo=UTC)
    except (ValueError, KeyError):
        return None
    return None


def iso(texto: str | None) -> str | None:
    d = instante(texto)
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def dia(texto: str | None) -> str | None:
    """``April 17, 1990`` → ``1990-04-17``."""
    m = _EXTENSO.match(" ".join((texto or "").split()))
    try:
        return date(int(m[3]), _MESES[m[1][:3].lower()], int(m[2])).isoformat() if m else None
    except (ValueError, KeyError):
        return None
