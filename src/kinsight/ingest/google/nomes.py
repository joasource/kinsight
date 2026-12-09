"""Nomes dos arquivos do retorno do Google.

Camada externa: ``<protocolo>-<AAAAMMDD>-<N>.zip`` (só fatia a entrega). Dentro dela, um zip por conta e produto,
``<email>.<id>.<Produto>.<Recurso>_<NNN>[.<NNN>].zip``, e alguns arquivos soltos (``<email>.Waze.pdf``). O ``<id>``
é o Google Account ID, ou o Android ID do aparelho em AndroidDeviceConfigurationService."""

from __future__ import annotations

import re
from typing import NamedTuple

PRODUTO_APARELHO = "AndroidDeviceConfigurationService"
PRODUTO_FOTOS = "GooglePhotos"
PRODUTO_BACKUP = "DriveMobileBackups"

# Dados cadastrais (conta, aparelhos, acessos): são KB e identificam quem é a fonte; lidos sempre, fora das caixas.
CADASTRO = "cadastro"
PRODUTOS_CADASTRO = frozenset({"GoogleAccount", PRODUTO_APARELHO, "Timeline", "Waze"})

# O que se escolhe importar agora ou depois.
GRUPOS = {"fotos": "Fotos", "backup": "Backup", "demais": "Demais dados"}


def grupo_do_produto(produto: str) -> str:
    if produto in PRODUTOS_CADASTRO:
        return CADASTRO
    return {PRODUTO_FOTOS: "fotos", PRODUTO_BACKUP: "backup"}.get(produto, "demais")


ROTULOS = {
    "AndroidDeviceConfigurationService": "Aparelhos Android",
    "Calendar": "Agenda",
    "Drive": "Google Drive",
    "DriveMobileBackups": "Backups de celular no Drive",
    "GoogleAccount": "Dados da conta",
    "GooglePhotos": "Google Fotos",
    "Keep": "Keep (notas)",
    "Mail": "Gmail",
    "MyActivity": "Minha atividade",
    "Timeline": "Linha do tempo (localização)",
    "Waze": "Waze",
}

_EXTERNO = re.compile(r"^(\d+)-(\d{8})-(\d+)\.zip$", re.IGNORECASE)
_INTERNO = re.compile(
    r"^(?P<email>[^@/]+@[^/]+?)\.(?P<id>\d+)\.(?P<produto>[A-Za-z]+)\.(?P<recurso>[A-Za-z]+)"
    r"_(?P<parte>\d{3})(?:\.(?P<sub>\d{3}))?\.zip$"
)
_SOLTO = re.compile(r"^(?P<email>[^@/]+@[^/]+?)\.(?P<produto>Waze)[A-Za-z]*\.[A-Za-z0-9]+$")


class NomeExterno(NamedTuple):
    protocolo: str
    data: str  # AAAAMMDD
    numero: int


class NomeInterno(NamedTuple):
    email: str  # em minúsculas
    codigo: str | None  # Google Account ID ou Android ID; None nos arquivos soltos
    produto: str
    recurso: str | None
    parte: int | None

    @property
    def aparelho(self) -> bool:
        return self.produto == PRODUTO_APARELHO


def analisar_externo(nome: str) -> NomeExterno | None:
    m = _EXTERNO.match(nome)
    return NomeExterno(m[1], m[2], int(m[3])) if m else None


def analisar_interno(nome: str) -> NomeInterno | None:
    if m := _INTERNO.match(nome):
        return NomeInterno(m["email"].lower(), m["id"], m["produto"], m["recurso"], int(m["parte"]))
    if m := _SOLTO.match(nome):
        return NomeInterno(m["email"].lower(), None, m["produto"], None, None)
    return None
