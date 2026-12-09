"""Grava o cadastro dos zips (``fonte_arquivos``) e o manifesto que identifica a fonte."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterable


def sha256_manifesto(linhas: Iterable[tuple[str, str]]) -> str:
    """SHA-256 do manifesto ``<sha256>  <zip_nome>\\n`` ordenado pelo nome: muda se qualquer zip mudar."""
    texto = "".join(f"{sha}  {nome}\n" for nome, sha in sorted(linhas))
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def registrar(conn: sqlite3.Connection, fonte_id: int, z, sha256: str | None) -> int:
    """Upsert de um zip: ``z`` é um ``ZipInventariado``. Devolve o id em ``fonte_arquivos``."""
    conn.execute(
        "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho, sha256, tamanho, categoria, alvo, parte) "
        "VALUES (?,?,?,?,?,?,?,?) "
        "ON CONFLICT(fonte_id, zip_nome) DO UPDATE SET zip_caminho=excluded.zip_caminho, sha256=excluded.sha256, "
        "tamanho=excluded.tamanho, categoria=excluded.categoria, alvo=excluded.alvo, parte=excluded.parte",
        (fonte_id, z.nome, z.caminho, sha256, z.tamanho, z.categoria, z.alvo, z.parte),
    )
    return conn.execute("SELECT id FROM fonte_arquivos WHERE fonte_id=? AND zip_nome=?", (fonte_id, z.nome)).fetchone()[
        0
    ]
