"""Que anexos das provas têm miniatura: foto, figurinha, vídeo, PDF e a prévia do link, desde que haja os bytes."""

from __future__ import annotations

import sqlite3

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.query import ativa

# o vídeo da Live Photo fica de fora, como na galeria: a foto já o representa
_VISUAL = (
    f"{tem_arquivo_sql('x')} AND coalesce(x.vinculo, '') <> 'live' AND (x.tipo IN ('imagem', 'video', 'figurinha', "
    "'link') OR x.mime LIKE 'image/%' OR x.mime LIKE 'video/%' OR x.mime = 'application/pdf' "
    "OR lower(x.nome) LIKE '%.pdf')"
)


def dos_itens(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[dict]]:
    """Por item, os anexos com miniatura, na ordem de ``seq``."""
    saida: dict[int, list[dict]] = {}
    for i in range(0, len(ids), 500):
        lote = ids[i : i + 500]
        for r in conn.execute(
            f"SELECT x.audio_id, x.id, x.tipo, x.nome, x.sha256 FROM anexos x WHERE x.audio_id IN "
            f"({','.join('?' * len(lote))}) AND {_VISUAL} ORDER BY x.audio_id, x.seq, x.id",
            lote,
        ):
            saida.setdefault(r["audio_id"], []).append(
                {"id": r["id"], "tipo": r["tipo"], "nome": r["nome"], "sha256": r["sha256"]}
            )
    return saida


def dos_arquivos(conn: sqlite3.Connection, chaves: list[str]) -> dict[str, int]:
    """Por SHA-256 (a chave do índice), um anexo de fonte ativa que tenha miniatura."""
    if not chaves:
        return {}
    formas = [*chaves, *(c.lower() for c in chaves)]  # o hash é gravado como a fonte o trouxe
    sql = (
        "SELECT upper(x.sha256), min(x.id) FROM anexos x JOIN audios a ON a.id = x.audio_id "
        f"WHERE x.sha256 IN ({','.join('?' * len(formas))}) AND {ativa()} AND {_VISUAL} GROUP BY 1"
    )
    return {r[0]: r[1] for r in conn.execute(sql, formas)}
