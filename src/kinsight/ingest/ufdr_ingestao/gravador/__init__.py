"""Gravação de um UFDR no banco do caso: uma classe por parte (base: aparelho, contas, conversas e arquivos; itens:
o item e os anexos; mensagens: mensagens, chats, SMS, ligações e contatos), juntas em ``_Gravador``."""

from __future__ import annotations

from .emails import _Emails

__all__ = ["_Gravador"]


class _Gravador(_Emails):
    pass
