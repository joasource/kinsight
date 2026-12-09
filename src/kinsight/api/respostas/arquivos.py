"""Arquivos do servidor (seletor de pastas) e fotos de perfil em cache."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta


class ItemFs(Resposta):
    nome: str
    tipo: Literal["dir", "arquivo"]
    ext: str
    tamanho: int | None
    modificado: int


class AtalhoFs(Resposta):
    rotulo: str
    caminho: str


class ListagemFs(Resposta):
    caminho: str
    pai: str | None
    itens: list[ItemFs]
    truncado: bool
    arquivos: int
    audios: int
    atalhos: list[AtalhoFs]


class DadosFoto(Resposta):
    modificado_em: str | None
    titular: bool
    hash_ok: int | None


class FotosPerfil(Resposta):
    por_chave: dict[str, int]  # jid (55…@s.whatsapp.net, …@g.us) e telefone → id da foto
    fotos: dict[int, DadosFoto]
