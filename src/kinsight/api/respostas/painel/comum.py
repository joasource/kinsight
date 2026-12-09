"""O que as abas do Painel têm em comum."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import (
    TriagemEstado,
)

Numero = int | float


Triagem = TriagemEstado | Literal["pendente"]  # coalesce(triagem, 'pendente')


class _ConversaNomeada(Resposta):
    """Conversa com o nome de exibição já resolvido (rótulo, nome, agenda, telefone ou JID)."""

    conversa: str


class _ColunasConversa(_ConversaNomeada):
    rotulo: str | None
    nome: str | None
    numero: str | None
    jid: str | None


# ─── Faixa do caso ───────────────────────────────────────────────────────────
