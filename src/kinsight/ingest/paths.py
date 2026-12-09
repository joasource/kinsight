"""Telefones e identificadores (JID) do WhatsApp."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

_RE_GRUPO_ANTIGO = re.compile(r"^(\d+)-(\d{9,10})@g\.us$")


@dataclass(slots=True)
class JidInfo:
    tipo: str  # individual | grupo | lid | proprio | export | outro
    numero: str | None = None
    uf: str | None = None
    notas: str | None = None


def classify_jid(jid: str | None, conta: str | None) -> JidInfo:
    if not jid:
        return JidInfo("avulso")
    if jid.startswith("export:"):
        return JidInfo("export")
    user, _, server = jid.partition("@")
    if server == "s.whatsapp.net" and user.isdigit():
        tipo = "proprio" if user == conta else "individual"
        return JidInfo(tipo, numero=user, uf=uf_from_number(user))
    if server == "g.us":
        notas = None
        m = _RE_GRUPO_ANTIGO.match(jid)
        if m:
            criado = datetime.fromtimestamp(int(m.group(2)), UTC).strftime("%d/%m/%Y")
            notas = f"Grupo criado por {format_phone(m.group(1))} em {criado} (pelo identificador)"
        return JidInfo("grupo", notas=notas)
    if server == "lid":
        return JidInfo("lid", notas="Identificador oculto (LID): o WhatsApp não expõe o telefone")
    return JidInfo("outro")


# DDD → UF (Anatel).
_DDD_UF: dict[str, str] = {}
for _uf, _ddds in {
    "SP": "11 12 13 14 15 16 17 18 19",
    "RJ": "21 22 24",
    "ES": "27 28",
    "MG": "31 32 33 34 35 37 38",
    "PR": "41 42 43 44 45 46",
    "SC": "47 48 49",
    "RS": "51 53 54 55",
    "DF": "61",
    "GO": "62 64",
    "TO": "63",
    "MT": "65 66",
    "MS": "67",
    "AC": "68",
    "RO": "69",
    "BA": "71 73 74 75 77",
    "SE": "79",
    "PE": "81 87",
    "AL": "82",
    "PB": "83",
    "RN": "84",
    "CE": "85 88",
    "PI": "86 89",
    "PA": "91 93 94",
    "AM": "92 97",
    "RR": "95",
    "AP": "96",
    "MA": "98 99",
}.items():
    for _d in _ddds.split():
        _DDD_UF[_d] = _uf


def uf_from_number(numero: str) -> str | None:
    if numero.startswith("55") and len(numero) in (12, 13):
        return _DDD_UF.get(numero[2:4])
    return None


def format_phone(numero: str | None) -> str | None:
    """5527999990001 → +55 (27) 99999-0001. Números não brasileiros ficam como +<número>."""
    if not numero:
        return None
    if numero.startswith("55") and len(numero) in (12, 13):
        ddd, resto = numero[2:4], numero[4:]
        return f"+55 ({ddd}) {resto[:-4]}-{resto[-4:]}"
    return f"+{numero}"
