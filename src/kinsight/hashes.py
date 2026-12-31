"""SHA-256 e MD5 em blocos, um só laço para arquivo e membro de zip.

Devolve em **minúsculas**; quem grava em maiúsculas (``audios``/``anexos``, ``ingest.sha256_arquivo``) converte. Os
zips do caso (``fonte_arquivos``, ``fontes``) ficam em minúsculas, como já estão gravados."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import IO

BLOCO = 1 << 20
SHA256_VAZIO = hashlib.sha256(b"").hexdigest().upper()
MD5_VAZIO = hashlib.md5(b"", usedforsecurity=False).hexdigest().upper()


def hashes_fluxo(
    f: IO[bytes],
    *,
    sha256: bool = True,
    md5: bool = False,
    tick: Callable[[int], None] | None = None,
    bloco: int = BLOCO,
) -> tuple[str | None, str | None]:
    """Lê ``f`` uma única vez e devolve ``(sha256_lower | None, md5_lower | None)``.

    ``tick`` recebe o tamanho de cada pedaço lido (progresso e cancelamento).
    """
    h_sha = hashlib.sha256() if sha256 else None
    h_md5 = hashlib.md5(usedforsecurity=False) if md5 else None
    while pedaco := f.read(bloco):
        if h_sha is not None:
            h_sha.update(pedaco)
        if h_md5 is not None:
            h_md5.update(pedaco)
        if tick:
            tick(len(pedaco))
    return (
        h_sha.hexdigest() if h_sha is not None else None,
        h_md5.hexdigest() if h_md5 is not None else None,
    )


def hashes_bytes(
    dados: bytes,
    *,
    sha256: bool = True,
    md5: bool = False,
) -> tuple[str | None, str | None]:
    return (
        hashlib.sha256(dados).hexdigest() if sha256 else None,
        hashlib.md5(dados, usedforsecurity=False).hexdigest() if md5 else None,
    )


def sha256_fluxo(f: IO[bytes], tick: Callable[[int], None] | None = None, bloco: int = BLOCO) -> str:
    """``tick`` recebe o tamanho de cada pedaço lido (progresso e cancelamento)."""
    sha, _ = hashes_fluxo(f, sha256=True, md5=False, tick=tick, bloco=bloco)
    return sha or ""


def sha256_hex(caminho: str | Path, tick: Callable[[int], None] | None = None, bloco: int = BLOCO) -> str:
    with open(caminho, "rb") as f:
        return sha256_fluxo(f, tick, bloco)


def md5_dos_anexos(conn: sqlite3.Connection, item_id: int) -> dict[str, str]:
    """SHA-256 → MD5 dos anexos do item, para quem os apaga e regrava sem calcular o MD5 de novo."""
    sql = "SELECT sha256, md5 FROM anexos WHERE audio_id = ? AND sha256 IS NOT NULL AND md5 IS NOT NULL"
    return dict(conn.execute(sql, (item_id,)).fetchall())


# No upsert de ``audios``: reimportar sem calcular o MD5 não apaga o que havia, se o conteúdo registrado é o mesmo.
MANTER_MD5 = "coalesce(excluded.md5, CASE WHEN audios.sha256 IS excluded.sha256 THEN audios.md5 END)"


def limpar_anexos_trocados(conn, item_id: int, novos: dict[int, tuple[str | None, int | None]]) -> None:
    """Antes de regravar os anexos de um item: sai só a linha cujo arquivo mudou ou deixou de existir
    (``novos`` = seq → (SHA-256, tamanho)). Apagar todas levava junto, em cascata, o texto extraído (inclusive o
    corrigido pelo analista), o que a IA viu e os rostos do anexo que continuava igual."""
    for r in conn.execute("SELECT id, seq, sha256, tamanho FROM anexos WHERE audio_id = ?", (item_id,)).fetchall():
        if novos.get(r[1]) != (r[2], r[3]):
            conn.execute("DELETE FROM anexos WHERE id = ?", (r[0],))
