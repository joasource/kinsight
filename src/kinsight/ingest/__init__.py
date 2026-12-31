"""Ingestão: o que vale para as fontes de qualquer tipo."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from kinsight.db import transaction
from kinsight.hashes import sha256_hex

Progresso = Callable[[int], None]


SEM_TRANSCRICAO = ("pendente", "sem_arquivo")  # áudios do UFDR ainda sem texto / sem arquivo para transcrever


def status_transcricao(texto: str, confianca: float | None, limiar: float) -> str:
    if not texto:
        return "vazia"
    if confianca is None:
        return "sem_confianca"
    return "baixa_confianca" if confianca < limiar else "ok"


# SHA-256 de um arquivo de 0 bytes (mídia não baixada, item vazio no IPED): todos os vazios têm este
# hash, o que não indica mesmo conteúdo — não contam como ocorrência repetida nem ligam conversas.
SHA256_VAZIO = "E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855"


def conteudo_vazio(sha256: str | None, tamanho: int | None) -> bool:
    return tamanho == 0 or (sha256 or "").upper() == SHA256_VAZIO


def atualizar_ocorrencias(conn: sqlite3.Connection) -> None:
    # Só contam as cópias das fontes ativas (as de uma fonte fora do caso não são "conteúdo repetido").
    from kinsight.query import FONTES_FORA

    conn.execute(
        f"""
        UPDATE audios SET n_ocorrencias = CASE
            WHEN tamanho = 0 OR upper(sha256) = ? THEN 1
            ELSE max(1, (SELECT count(*) FROM audios a2 WHERE a2.sha256 = audios.sha256 AND a2.duplicata_de IS NULL
                         AND a2.fonte_id NOT IN {FONTES_FORA})) END
        WHERE sha256 IS NOT NULL
    """,
        (SHA256_VAZIO,),
    )


def calcular_sessoes(conn: sqlite3.Connection, gap_min: int) -> None:
    """Numera sessões por conversa: um intervalo > gap_min abre nova sessão."""
    gap = gap_min * 60
    rows = conn.execute(
        "SELECT id, conversa_id, ts_epoch FROM audios ORDER BY conversa_id, ts_epoch IS NULL, ts_epoch, id"
    ).fetchall()
    updates: list[tuple[int, int]] = []
    conv_atual, sessao, ultimo = None, 0, None
    for r in rows:
        if r["conversa_id"] != conv_atual:
            conv_atual, sessao, ultimo = r["conversa_id"], 1, r["ts_epoch"]
        elif r["ts_epoch"] is not None and ultimo is not None and r["ts_epoch"] - ultimo > gap:
            sessao += 1
        if r["ts_epoch"] is not None:
            ultimo = r["ts_epoch"]
        updates.append((sessao, r["id"]))
    conn.executemany("UPDATE audios SET sessao=? WHERE id=?", updates)


def sha256_arquivo(caminho: str | Path, bloco: int = 1 << 20) -> str:
    return sha256_hex(caminho, bloco=bloco).upper()


@dataclass
class ResultadoReprocessamento:
    itens: int = 0
    horarios_alterados: int = 0
    status_alterados: int = 0


def reprocessar(
    conn: sqlite3.Connection,
    *,
    timezone: str,
    limiar_confianca: float,
    gap_sessao_min: int,
    progresso: Progresso | None = None,
) -> ResultadoReprocessamento:
    """Recalcula, sem reler as fontes, o que depende da configuração do caso: horário local,
    situação da transcrição e sessões de conversa."""
    tz = ZoneInfo(timezone)
    res = ResultadoReprocessamento()
    rows = conn.execute(
        "SELECT id, ts_utc, ts_local, transcricao, confianca, status_transcricao, tipo FROM audios"
    ).fetchall()
    updates = []
    for n, r in enumerate(rows, 1):
        ts_utc = r["ts_utc"]
        ts = datetime.strptime(ts_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) if ts_utc else None
        ts_local = ts.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") if ts else None
        # Só áudios já transcritos: textos, ligações etc. e áudios aguardando/sem arquivo mantêm a situação.
        status = r["status_transcricao"]
        if r["tipo"] == "audio" and status not in SEM_TRANSCRICAO:
            status = status_transcricao(r["transcricao"] or "", r["confianca"], limiar_confianca)
        res.horarios_alterados += ts_local != r["ts_local"]
        res.status_alterados += status != r["status_transcricao"]
        updates.append((ts_utc, int(ts.timestamp()) if ts else None, ts_local, status, r["id"]))
        if progresso and n % 1000 == 0:
            progresso(n)
    res.itens = len(rows)
    with transaction(conn):
        conn.executemany("UPDATE audios SET ts_utc=?, ts_epoch=?, ts_local=?, status_transcricao=? WHERE id=?", updates)
        calcular_sessoes(conn, gap_sessao_min)
    if progresso:
        progresso(len(rows))
    return res


def remover_fonte(conn: sqlite3.Connection, fonte_id: int) -> int:
    """Remove a fonte e seus itens (com revisões e etiquetas); limpa contas/conversas órfãs."""
    with transaction(conn):
        n = conn.execute("DELETE FROM audios WHERE fonte_id = ?", (fonte_id,)).rowcount
        conn.execute("DELETE FROM fontes WHERE id = ?", (fonte_id,))
        conn.execute(
            "DELETE FROM conversas WHERE id NOT IN (SELECT DISTINCT conversa_id FROM audios "
            "WHERE conversa_id IS NOT NULL)"
        )
        conn.execute(
            "DELETE FROM contas WHERE id NOT IN (SELECT DISTINCT conta_id FROM audios "
            "WHERE conta_id IS NOT NULL) AND id NOT IN (SELECT DISTINCT conta_id FROM conversas "
            "WHERE conta_id IS NOT NULL) AND id NOT IN (SELECT DISTINCT conta_id FROM acessos_conta "
            "WHERE conta_id IS NOT NULL)"
        )
        conn.execute(
            "DELETE FROM evidencias WHERE id NOT IN (SELECT DISTINCT evidencia_id FROM audios "
            "WHERE evidencia_id IS NOT NULL)"
        )
        atualizar_ocorrencias(conn)
    return n
