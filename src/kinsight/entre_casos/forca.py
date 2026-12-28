"""Peso de cada papel e força da coincidência entre dois casos."""

from __future__ import annotations

FORCAS = ("fraca", "media", "forte")

_PESOS = {
    "titular": 3,
    "aparelho": 3,
    "grupo": 3,
    "conversa": 2,
    "pessoa": 2,
    "pix": 2,
    "conta_google": 2,
    "arquivo": 2,
    "membro": 1,
    "agenda": 1,
    "pessoa_sugerida": 0,
}
# todos os papéis do índice, na ordem em que os filtros os listam
PAPEIS = (
    "titular",
    "aparelho",
    "grupo",
    "conversa",
    "pessoa",
    "pix",
    "conta_google",
    "arquivo",
    "citado",
    "membro",
    "agenda",
    "pessoa_sugerida",
)


def peso(tipo: str, papel: str, sinal: str | None = None) -> int:
    """0: sugestão (não confirmada, link); 1: só de passagem; 2: relação no caso; 3: é do próprio alvo."""
    if papel == "citado":
        if sinal == "lista":
            return 1
        return 0 if tipo == "link" else 1 if tipo in ("telefone", "email") else 2
    if papel == "grupo" and sinal == "grupo_grande":
        return 2
    return _PESOS.get(papel, 0)


def forca(a: int, b: int) -> str:
    """Força do par pelos pesos de cada lado."""
    if max(a, b) >= 3 and min(a, b) >= 1:
        return "forte"
    return "media" if min(a, b) >= 2 else "fraca"
