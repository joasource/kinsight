"""Busca da página E-mails no estilo do Gmail: de: para: cc: assunto: tem:anexo antes: depois: rotulo: marcador: conta:.

É uma camada própria, antes da gramática do Explorador (que não conhece destinatário nem rótulo): o que não é operador
vira palavra livre e tem de aparecer no assunto, no texto, no remetente ou nos destinatários. Aspas juntam palavras."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

OPERADORES = ("de", "para", "cc", "assunto", "tem", "antes", "depois", "rotulo", "marcador", "conta")
_PEDACO = re.compile(r'(?:(\w+):)?(?:"([^"]*)"|(\S+))')


@dataclass
class Busca:
    de: list[str] = field(default_factory=list)
    para: list[str] = field(default_factory=list)
    cc: list[str] = field(default_factory=list)
    assunto: list[str] = field(default_factory=list)
    rotulo: list[str] = field(default_factory=list)
    marcador: list[str] = field(default_factory=list)
    conta: list[str] = field(default_factory=list)
    termos: list[str] = field(default_factory=list)
    tem_anexo: bool = False
    antes: str | None = None
    depois: str | None = None

    @property
    def vazia(self) -> bool:
        return self == Busca()


def _dia(valor: str) -> str | None:
    """AAAA-MM-DD ou DD/MM/AAAA (ou com ponto/barra) para AAAA-MM-DD; data impossível não filtra."""
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", valor) or None
    if m:
        a, mes, d = (int(x) for x in m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", valor)
        if not m:
            return None
        d, mes, a = (int(x) for x in m.groups())
    try:
        return date(a, mes, d).isoformat()
    except ValueError:
        return None


def analisar(texto: str | None) -> Busca:
    b = Busca()
    for m in _PEDACO.finditer(texto or ""):
        op, entre_aspas, solto = m.group(1), m.group(2), m.group(3)
        valor = (entre_aspas if entre_aspas is not None else solto).strip()
        op = op.lower() if op else None
        if not valor:
            continue
        if op not in OPERADORES:
            b.termos.append(m.group(0).strip('"') if op is None else f"{op}:{valor}")
        elif op == "tem":
            if valor.lower() in ("anexo", "anexos"):
                b.tem_anexo = True
            else:
                b.termos.append(f"{op}:{valor}")
        elif op in ("antes", "depois"):
            dia = _dia(valor)
            if dia:
                setattr(b, op, dia)
        else:
            getattr(b, op).append(valor)
    return b


def _like(v: str) -> str:
    return "%" + v.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def condicoes(b: Busca) -> tuple[str, list]:
    """O trecho do WHERE (começa com ``AND``) sobre ``emails e`` e ``audios a``."""
    w: list[str] = []
    p: list = []
    for v in b.de:
        w.append("(a.remetente LIKE ? ESCAPE '\\' OR a.remetente_nome LIKE ? ESCAPE '\\')")
        p += [_like(v)] * 2
    for campo, valores in (("para", b.para), ("cc", b.cc)):
        for v in valores:
            w.append(f"e.{campo} LIKE ? ESCAPE '\\'")
            p.append(_like(v))
    for v in b.assunto:
        w.append("a.nome LIKE ? ESCAPE '\\'")
        p.append(_like(v))
    for v in b.termos:
        w.append(
            "(a.nome LIKE ? ESCAPE '\\' OR a.texto LIKE ? ESCAPE '\\' OR a.remetente LIKE ? ESCAPE '\\' "
            "OR a.remetente_nome LIKE ? ESCAPE '\\' OR e.para LIKE ? ESCAPE '\\' OR e.cc LIKE ? ESCAPE '\\')"
        )
        p += [_like(v)] * 6
    if b.tem_anexo:
        w.append("e.tem_anexo = 1")
    if b.depois:
        w.append("a.ts_utc >= ?")
        p.append(b.depois)
    if b.antes:
        w.append("a.ts_utc < ?")
        p.append(b.antes)
    for v in b.rotulo:
        w.append("EXISTS (SELECT 1 FROM json_each(e.rotulos) j WHERE j.value = ? COLLATE NOCASE)")
        p.append(v)
    for v in b.marcador:
        w.append("EXISTS (SELECT 1 FROM audio_tags t WHERE t.audio_id = a.id AND t.tag = ? COLLATE NOCASE)")
        p.append(v)
    for v in b.conta:
        w.append(
            "a.conta_id IN (SELECT id FROM contas WHERE numero = ? OR email LIKE ? ESCAPE '\\' "
            "OR rotulo LIKE ? ESCAPE '\\')"
        )
        p += [v, _like(v), _like(v)]
    return "".join(f" AND {x}" for x in w), p
