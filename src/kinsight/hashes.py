"""SHA-256 em blocos, um só laço para arquivo e membro de zip.

Devolve em **minúsculas**; quem grava em maiúsculas (``audios``/``anexos``, ``ingest.sha256_arquivo``) converte. Os
zips do caso (``fonte_arquivos``, ``fontes``) ficam em minúsculas, como já estão gravados."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import IO

BLOCO = 1 << 20


def sha256_fluxo(f: IO[bytes], tick: Callable[[int], None] | None = None, bloco: int = BLOCO) -> str:
    """``tick`` recebe o tamanho de cada pedaço lido (progresso e cancelamento)."""
    h = hashlib.sha256()
    while pedaco := f.read(bloco):
        h.update(pedaco)
        if tick:
            tick(len(pedaco))
    return h.hexdigest()


def sha256_hex(caminho: str | Path, tick: Callable[[int], None] | None = None, bloco: int = BLOCO) -> str:
    with open(caminho, "rb") as f:
        return sha256_fluxo(f, tick, bloco)
