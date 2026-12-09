"""Texto extraído enorme nas telas ao vivo.

Autos de processo em PDF chegam a 87 MB de texto cada; três deles numa conversa viravam uma resposta de 270 MB e a
tela não abria. Só o que vai para o navegador é cortado: o banco, a busca, a IA, o relatório e os pacotes usam o
texto inteiro."""

from __future__ import annotations

import sqlite3

from kinsight.query import ativa

LIMITE_TEXTO_TELA = 20_000


def cortar(texto: str | None, limite: int = LIMITE_TEXTO_TELA) -> tuple[str | None, int | None]:
    """``(texto a mandar, tamanho total)``; o total só vem quando houve corte. Corta na última quebra de linha."""
    if texto is None or len(texto) <= limite:
        return texto, None
    fim = texto.rfind("\n", limite // 2, limite)
    return texto[: fim if fim > 0 else limite], len(texto)


def acertos_cortados(conn: sqlite3.Connection, fq: str, limite: int = LIMITE_TEXTO_TELA) -> list[int]:
    """Itens com texto extraído cortado na tela que casam com a consulta FTS ``fq``: a busca dentro da conversa
    roda no navegador e não enxerga o que ficou de fora.

    ``octet_length`` (bytes) não lê o texto; ``length`` lia os 270 MB do caso a cada busca. Como byte ≥ caractere,
    pode entrar um item que nem foi cortado, o que não faz mal."""
    if not fq:
        return []
    return [
        r[0]
        for r in conn.execute(
            f"""SELECT a.id FROM audios_fts JOIN audios a ON a.id = audios_fts.rowid
               WHERE audios_fts MATCH ? AND {ativa()} AND a.id IN (
                   SELECT an.audio_id FROM extracoes e JOIN anexos an ON an.id = e.anexo_id
                   WHERE e.em_uso = 1 AND octet_length(e.texto) > ?)
               ORDER BY a.id""",
            (fq, limite),
        )
    ]
