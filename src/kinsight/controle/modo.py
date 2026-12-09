"""Modo administrador: sessão elevada, aberta com a senha e um motivo, que expira por inatividade.

Fica só na memória do servidor (reiniciar o servidor encerra o modo de todos) — nada muda nos bancos.
A CLI não usa o modo: quem tem o terminal já tem acesso total; lá o motivo vai em ``--motivo``.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

INATIVIDADE_S = 30 * 60


@dataclass
class SessaoAdmin:
    usuario_id: int
    login: str
    motivo: str
    desde: float
    ultimo: float

    @property
    def expira_em(self) -> float:
        return self.ultimo + INATIVIDADE_S

    def publica(self) -> dict:
        return {
            "ativo": True,
            "motivo": self.motivo,
            "desde": _iso(self.desde),
            "expira_em": _iso(self.expira_em),
            "inatividade_min": INATIVIDADE_S // 60,
        }


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


_ATIVAS: dict[str, SessaoAdmin] = {}
_LOCK = threading.Lock()


def ativar(token_hash: str, usuario_id: int, login: str, motivo: str) -> SessaoAdmin:
    agora = time.time()
    with _LOCK:
        s = _ATIVAS[token_hash] = SessaoAdmin(usuario_id, login, motivo.strip(), agora, agora)
    return s


def obter(token_hash: str | None, usuario_id: int, tocar: bool = False) -> SessaoAdmin | None:
    """Sessão ativa desta sessão de login (``tocar`` renova o prazo de inatividade)."""
    if not token_hash:
        return None
    agora = time.time()
    with _LOCK:
        s = _ATIVAS.get(token_hash)
        if s is None:
            return None
        if s.usuario_id != usuario_id or agora > s.expira_em:
            _ATIVAS.pop(token_hash, None)
            return None
        if tocar:
            s.ultimo = agora
        return s


def trocar_motivo(token_hash: str, motivo: str) -> None:
    with _LOCK:
        if token_hash in _ATIVAS:
            _ATIVAS[token_hash].motivo = motivo.strip()


def encerrar(token_hash: str | None) -> bool:
    with _LOCK:
        return _ATIVAS.pop(token_hash or "", None) is not None


def encerrar_usuario(usuario_id: int) -> None:
    with _LOCK:
        for k in [k for k, s in _ATIVAS.items() if s.usuario_id == usuario_id]:
            del _ATIVAS[k]
