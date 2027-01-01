"""Cálculo dos hashes individuais (SHA-256 e MD5) que faltam nos arquivos do caso.

Princípios:
- **Nunca altera ``hash_ok``**: calcular um hash sem referência da origem não é conferência; ``hash_ok`` continua
  ``NULL`` (ou ``0``/``1`` se já havia referência).
- **Duas fases**: primeiro resolve em SQL tudo o que não exige reler disco (MD5 já gravado em
  ``detalhes.backup_google.md5``, conteúdo vazio, propagação entre ``audios`` e ``anexos`` com o mesmo ``sha256`` ou
  mesma localização física); depois lê cada arquivo físico uma única vez, agrupando por contentor e em ordem de offset.
- **Preserva ``fmt``**: os gatilhos ``audios_fmt_au`` e ``anexos_fmt_au`` zeram ``fmt`` ao alterar ``sha256``; aqui
  capturamos o cabeçalho (16 bytes) no mesmo stream ou restauramos o ``fmt`` pré-existente.
- **Confere antes de gravar**: toda leitura recalcula o SHA-256; se não bate com o registrado, nada é gravado (o MD5
  seria de outro conteúdo) e o arquivo é contado como divergente. Item com ``hash_ok = 0`` recebe o MD5 do arquivo que
  está no caso, mas nunca serve de origem nem de destino da propagação por SHA-256.
- **Lotes curtos**: grava e confirma a cada ``LOTE`` arquivos (ou ``LOTE_BYTES`` lidos) e também ao cancelar ou falhar.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from kinsight import anexos_io, formatos
from kinsight.db import transaction
from kinsight.hashes import BLOCO, MD5_VAZIO, SHA256_VAZIO
from kinsight.ingest import atualizar_ocorrencias
from kinsight.ingest.apple import mime as apple_mime
from kinsight.ingest.duplicatas import marcar_duplicatas
from kinsight.ingest.google import acesso
from kinsight.query import ativa

LOTE = 500
LOTE_BYTES = 1 << 30
# Um arquivo que não abre ou não descomprime conta como ilegível; não derruba os outros.
_ERROS_DE_LEITURA = (OSError, EOFError, KeyError, ValueError, RuntimeError, zipfile.BadZipFile, zlib.error)
_ERROS_DE_LEITURA += (acesso.FluxoCorrompido,)
ALGORITMOS_VALIDOS = ("sha256", "md5")


def _normalizar_algoritmos(algoritmos: Sequence[str] | None) -> tuple[bool, bool]:
    algs = set(algoritmos or ALGORITMOS_VALIDOS)
    inval = algs - set(ALGORITMOS_VALIDOS)
    if inval:
        raise ValueError(f"Algoritmo desconhecido: {', '.join(sorted(inval))}")
    quer_sha = "sha256" in algs
    quer_md5 = "md5" in algs
    if not quer_sha and not quer_md5:
        raise ValueError("Escolha ao menos um algoritmo (sha256 ou md5).")
    return quer_sha, quer_md5


def _filtro_fontes(alias: str, fontes: list[int] | None) -> tuple[str, list[Any]]:
    if fontes:
        marcas = ",".join("?" * len(fontes))
        return f"{alias}.fonte_id IN ({marcas})", list(fontes)
    return ativa(f"{alias}.fonte_id"), []


def _where_falta(alias: str, quer_sha: bool, quer_md5: bool) -> str:
    conds = []
    if quer_sha:
        conds.append(f"{alias}.sha256 IS NULL")
    if quer_md5:
        conds.append(f"{alias}.md5 IS NULL")
    return "(" + " OR ".join(conds) + ")"


def _vazio_contagem() -> dict[str, int]:
    return {
        "com_arquivo": 0,
        "com_sha256": 0,
        "com_md5": 0,
        "sem_sha256": 0,
        "sem_md5": 0,
        "pendentes": 0,
    }


def situacao(conn: sqlite3.Connection) -> tuple[dict[str, int], dict[int, dict[str, int]]]:
    """Contagem rápida (uma varredura SQL por tabela) dos arquivos com e sem hash, total e por fonte ativa.

    Conta anexos com arquivo, ``audios`` com arquivo próprio sem anexo espelho e ``fotos_perfil`` com arquivo solto.
    """
    por_fonte: dict[int, dict[str, int]] = defaultdict(_vazio_contagem)
    tem_anexo = anexos_io.tem_arquivo_sql("n", "anexos")
    for r in conn.execute(
        f"SELECT a.fonte_id, count(*) AS total, "
        f"sum(n.sha256 IS NOT NULL) AS com_sha, sum(n.md5 IS NOT NULL) AS com_md5, "
        f"sum(n.sha256 IS NULL) AS sem_sha, sum(n.md5 IS NULL) AS sem_md5, "
        f"sum(n.sha256 IS NULL OR n.md5 IS NULL) AS pend "
        f"FROM anexos n JOIN audios a ON a.id = n.audio_id "
        f"WHERE {ativa('a.fonte_id')} AND {tem_anexo} GROUP BY a.fonte_id"
    ):
        d = por_fonte[r["fonte_id"]]
        d["com_arquivo"] += r["total"] or 0
        d["com_sha256"] += r["com_sha"] or 0
        d["com_md5"] += r["com_md5"] or 0
        d["sem_sha256"] += r["sem_sha"] or 0
        d["sem_md5"] += r["sem_md5"] or 0
        d["pendentes"] += r["pend"] or 0

    tem_audio = anexos_io.tem_arquivo_sql("a", "audios")
    for r in conn.execute(
        f"SELECT a.fonte_id, count(*) AS total, "
        f"sum(a.sha256 IS NOT NULL) AS com_sha, sum(a.md5 IS NOT NULL) AS com_md5, "
        f"sum(a.sha256 IS NULL) AS sem_sha, sum(a.md5 IS NULL) AS sem_md5, "
        f"sum(a.sha256 IS NULL OR a.md5 IS NULL) AS pend "
        f"FROM audios a "
        f"WHERE {ativa('a.fonte_id')} AND {tem_audio} "
        f"AND NOT EXISTS (SELECT 1 FROM anexos n WHERE n.audio_id = a.id AND {tem_anexo}) "
        f"GROUP BY a.fonte_id"
    ):
        d = por_fonte[r["fonte_id"]]
        d["com_arquivo"] += r["total"] or 0
        d["com_sha256"] += r["com_sha"] or 0
        d["com_md5"] += r["com_md5"] or 0
        d["sem_sha256"] += r["sem_sha"] or 0
        d["sem_md5"] += r["sem_md5"] or 0
        d["pendentes"] += r["pend"] or 0

    for r in conn.execute(
        f"SELECT f.fonte_id, count(*) AS total, "
        f"sum(f.sha256 IS NOT NULL) AS com_sha, sum(f.sha256 IS NULL) AS sem_sha "
        f"FROM fotos_perfil f WHERE {ativa('f.fonte_id')} AND f.arquivo_local IS NOT NULL GROUP BY f.fonte_id"
    ):
        d = por_fonte[r["fonte_id"]]
        d["com_arquivo"] += r["total"] or 0
        d["com_sha256"] += r["com_sha"] or 0
        d["com_md5"] += r["total"] or 0  # fotos_perfil não tem coluna md5
        d["sem_sha256"] += r["sem_sha"] or 0
        d["pendentes"] += r["sem_sha"] or 0

    total = _vazio_contagem()
    for d in por_fonte.values():
        for k in total:
            total[k] += d[k]
    return total, dict(por_fonte)


def prever(
    conn: sqlite3.Connection,
    *,
    fontes: list[int] | None = None,
    algoritmos: Sequence[str] = ALGORITMOS_VALIDOS,
) -> dict[str, int]:
    """Prévia leve (só SQL, sem tocar em disco): quantos faltam, quantos são propagáveis e volume estimado."""
    quer_sha, quer_md5 = _normalizar_algoritmos(algoritmos)
    filtro_a, params_a = _filtro_fontes("a", fontes)
    filtro_f, params_f = _filtro_fontes("f", fontes)
    tem_n = anexos_io.tem_arquivo_sql("n", "anexos")
    tem_a = anexos_io.tem_arquivo_sql("a", "audios")
    falta_n = _where_falta("n", quer_sha, quer_md5)
    falta_a = _where_falta("a", quer_sha, quer_md5)

    rn = conn.execute(
        f"SELECT count(*) AS n, sum(n.sha256 IS NULL) AS s, sum(n.md5 IS NULL) AS m, "
        f"coalesce(sum(n.tamanho), 0) AS bytes "
        f"FROM anexos n JOIN audios a ON a.id = n.audio_id "
        f"WHERE {filtro_a} AND {tem_n} AND {falta_n}",
        params_a,
    ).fetchone()
    ra = conn.execute(
        f"SELECT count(*) AS n, sum(a.sha256 IS NULL) AS s, sum(a.md5 IS NULL) AS m, "
        f"coalesce(sum(a.tamanho), 0) AS bytes "
        f"FROM audios a WHERE {filtro_a} AND {tem_a} AND {falta_a} "
        f"AND NOT EXISTS (SELECT 1 FROM anexos n WHERE n.audio_id = a.id AND {tem_n} AND {falta_n})",
        params_a,
    ).fetchone()
    rf = (
        conn.execute(
            f"SELECT count(*) AS n FROM fotos_perfil f "
            f"WHERE {filtro_f} AND f.arquivo_local IS NOT NULL AND f.sha256 IS NULL",
            params_f,
        ).fetchone()
        if quer_sha
        else {"n": 0}
    )

    n_anexos = rn["n"] or 0
    n_audios = ra["n"] or 0
    n_fotos = rf["n"] or 0
    sem_sha = ((rn["s"] or 0) + (ra["s"] or 0) + n_fotos) if quer_sha else 0
    sem_md5 = ((rn["m"] or 0) + (ra["m"] or 0)) if quer_md5 else 0

    propagaveis = 0
    if quer_md5:
        propagaveis += (
            conn.execute(
                f"SELECT count(*) FROM audios a WHERE {filtro_a} AND a.md5 IS NULL "
                f"AND json_extract(a.detalhes, '$.backup_google.md5') IS NOT NULL",
                params_a,
            ).fetchone()[0]
            or 0
        )
        propagaveis += (
            conn.execute(
                f"SELECT count(*) FROM anexos n JOIN audios a ON a.id = n.audio_id "
                f"WHERE {filtro_a} AND n.md5 IS NULL AND n.sha256 IS NOT NULL "
                f"AND (n.sha256 = ? "
                f"OR EXISTS (SELECT 1 FROM audios x WHERE x.sha256 = n.sha256 AND x.md5 IS NOT NULL))",
                (*params_a, SHA256_VAZIO),
            ).fetchone()[0]
            or 0
        )

    bytes_est = int((rn["bytes"] or 0) + (ra["bytes"] or 0))
    return {
        "total": n_anexos + n_audios + n_fotos,
        "sem_sha256": sem_sha,
        "sem_md5": sem_md5,
        "anexos": n_anexos,
        "audios": n_audios,
        "fotos_perfil": n_fotos,
        "propagaveis": propagaveis,
        "bytes_estimados": bytes_est,
    }


def _propagar_sql(
    conn: sqlite3.Connection,
    fontes: list[int] | None,
    quer_sha: bool,
    quer_md5: bool,
) -> int:
    """Fase 0: preenche tudo o que já existe no próprio banco sem ler nenhum byte do disco."""
    filtro_a, params_a = _filtro_fontes("a", fontes)
    mudou = 0
    with transaction(conn):
        if quer_md5:
            cur = conn.execute(
                f"UPDATE audios AS a SET md5 = upper(json_extract(a.detalhes, '$.backup_google.md5')) "
                f"WHERE {filtro_a} AND a.md5 IS NULL AND json_extract(a.detalhes, '$.backup_google.md5') IS NOT NULL",
                params_a,
            )
            mudou += cur.rowcount

            # Conteúdo vazio conhecido
            mudou += conn.execute(
                f"UPDATE audios AS a SET md5 = ? WHERE {filtro_a} AND a.md5 IS NULL AND a.sha256 = ? "
                "AND a.hash_ok IS NOT 0",
                (*params_a, MD5_VAZIO, SHA256_VAZIO),
            ).rowcount
            mudou += conn.execute(
                "UPDATE anexos SET md5 = ? WHERE md5 IS NULL AND sha256 = ? AND hash_ok IS NOT 0 "
                f"AND audio_id IN (SELECT a.id FROM audios a WHERE {filtro_a})",
                (MD5_VAZIO, SHA256_VAZIO, *params_a),
            ).rowcount

            # audios ↔ anexos pelo mesmo sha256 dentro do caso
            mudou += conn.execute(
                "UPDATE anexos SET md5 = (SELECT x.md5 FROM audios x WHERE x.sha256 = anexos.sha256 "
                "AND x.md5 IS NOT NULL AND x.hash_ok IS NOT 0 LIMIT 1) "
                "WHERE md5 IS NULL AND sha256 IS NOT NULL AND hash_ok IS NOT 0 "
                f"AND audio_id IN (SELECT a.id FROM audios a WHERE {filtro_a}) "
                "AND EXISTS (SELECT 1 FROM audios x WHERE x.sha256 = anexos.sha256 AND x.md5 IS NOT NULL "
                "AND x.hash_ok IS NOT 0)",
                params_a,
            ).rowcount
            mudou += conn.execute(
                f"UPDATE audios AS a SET md5 = (SELECT x.md5 FROM anexos x WHERE x.sha256 = a.sha256 "
                "AND x.md5 IS NOT NULL AND x.hash_ok IS NOT 0 LIMIT 1) "
                f"WHERE {filtro_a} AND a.md5 IS NULL AND a.sha256 IS NOT NULL AND a.hash_ok IS NOT 0 "
                "AND EXISTS (SELECT 1 FROM anexos x WHERE x.sha256 = a.sha256 AND x.md5 IS NOT NULL "
                "AND x.hash_ok IS NOT 0)",
                params_a,
            ).rowcount
            # Entre anexos com mesmo sha256
            mudou += conn.execute(
                "UPDATE anexos SET md5 = (SELECT x.md5 FROM anexos x WHERE x.sha256 = anexos.sha256 "
                "AND x.md5 IS NOT NULL AND x.hash_ok IS NOT 0 LIMIT 1) "
                "WHERE md5 IS NULL AND sha256 IS NOT NULL AND hash_ok IS NOT 0 "
                f"AND audio_id IN (SELECT a.id FROM audios a WHERE {filtro_a}) "
                "AND EXISTS (SELECT 1 FROM anexos x WHERE x.sha256 = anexos.sha256 AND x.md5 IS NOT NULL "
                "AND x.hash_ok IS NOT 0)",
                params_a,
            ).rowcount
            # Entre audios com mesmo sha256
            mudou += conn.execute(
                f"UPDATE audios AS a SET md5 = (SELECT x.md5 FROM audios x WHERE x.sha256 = a.sha256 "
                "AND x.md5 IS NOT NULL AND x.hash_ok IS NOT 0 LIMIT 1) "
                f"WHERE {filtro_a} AND a.md5 IS NULL AND a.sha256 IS NOT NULL AND a.hash_ok IS NOT 0 "
                "AND EXISTS (SELECT 1 FROM audios x WHERE x.sha256 = a.sha256 AND x.md5 IS NOT NULL "
                "AND x.hash_ok IS NOT 0)",
                params_a,
            ).rowcount

        if quer_sha:
            mudou += conn.execute(
                f"UPDATE audios AS a SET sha256 = ? WHERE {filtro_a} AND a.sha256 IS NULL AND a.md5 = ?",
                (*params_a, SHA256_VAZIO, MD5_VAZIO),
            ).rowcount
            mudou += conn.execute(
                "UPDATE anexos SET sha256 = ? WHERE sha256 IS NULL AND md5 = ? "
                f"AND audio_id IN (SELECT a.id FROM audios a WHERE {filtro_a})",
                (SHA256_VAZIO, MD5_VAZIO, *params_a),
            ).rowcount
    return mudou


def _calcular_stream(
    f,
    *,
    quer_sha: bool,
    quer_md5: bool,
    ler_cab: bool = False,
) -> tuple[str | None, str | None, bytes]:
    h_sha = hashlib.sha256() if quer_sha else None
    h_md5 = hashlib.md5(usedforsecurity=False) if quer_md5 else None
    cab = b""
    while pedaco := f.read(BLOCO):
        if ler_cab and len(cab) < 16:
            cab += pedaco[: 16 - len(cab)]
        if h_sha is not None:
            h_sha.update(pedaco)
        if h_md5 is not None:
            h_md5.update(pedaco)
    return (
        h_sha.hexdigest().upper() if h_sha is not None else None,
        h_md5.hexdigest().upper() if h_md5 is not None else None,
        cab,
    )


def _gravar_lote(
    conn: sqlite3.Connection,
    updates: list[tuple[str, int, str | None, str | None, str | None]],
) -> tuple[int, int]:
    """Aplica updates ``(tabela, row_id, sha256_novo, md5_novo, fmt_preservado)`` preservando ``hash_ok`` e ``fmt``."""
    sha_n = 0
    md5_n = 0
    if not updates:
        return 0, 0
    with transaction(conn):
        for tabela, row_id, sha, md5, fmt in updates:
            if tabela == "fotos_perfil":
                if sha is not None:
                    sha_n += conn.execute(
                        "UPDATE fotos_perfil SET sha256 = coalesce(sha256, ?) WHERE id = ?",
                        (sha, row_id),
                    ).rowcount
                continue
            if sha is not None and md5 is not None:
                conn.execute(
                    f"UPDATE {tabela} SET sha256 = coalesce(sha256, ?), md5 = coalesce(md5, ?) WHERE id = ?",
                    (sha, md5, row_id),
                )
                if fmt is not None:
                    # o gatilho *_fmt_au zera fmt após mudar sha256; restaurar num segundo UPDATE (sem disparar gatilho)
                    conn.execute(f"UPDATE {tabela} SET fmt = coalesce(fmt, ?) WHERE id = ?", (fmt, row_id))
                sha_n += 1
                md5_n += 1
            elif sha is not None:
                conn.execute(
                    f"UPDATE {tabela} SET sha256 = coalesce(sha256, ?) WHERE id = ?",
                    (sha, row_id),
                )
                if fmt is not None:
                    conn.execute(f"UPDATE {tabela} SET fmt = coalesce(fmt, ?) WHERE id = ?", (fmt, row_id))
                sha_n += 1
            elif md5 is not None:
                conn.execute(
                    f"UPDATE {tabela} SET md5 = coalesce(md5, ?) WHERE id = ?",
                    (md5, row_id),
                )
                md5_n += 1
    return sha_n, md5_n


def _coletar_linhas(
    conn: sqlite3.Connection,
    fontes: list[int] | None,
    quer_sha: bool,
    quer_md5: bool,
) -> list[dict[str, Any]]:
    filtro_a, params_a = _filtro_fontes("a", fontes)
    filtro_f, params_f = _filtro_fontes("f", fontes)
    tem_n = anexos_io.tem_arquivo_sql("n", "anexos")
    tem_a = anexos_io.tem_arquivo_sql("a", "audios")
    falta_n = _where_falta("n", quer_sha, quer_md5)
    falta_a = _where_falta("a", quer_sha, quer_md5)
    linhas: list[dict[str, Any]] = []

    for r in conn.execute(
        f"SELECT 'anexos' AS tabela, n.id, n.sha256, n.md5, n.hash_ok, n.fmt, n.tamanho, n.arquivo_local, "
        f"n.contentor_id, n.contentor_offset, n.contentor_tamanho, n.contentor_membro, n.contentor_parte, "
        f"fa.zip_caminho, fa.tamanho AS zip_tamanho, fa.sha512 AS zip_sha512, "
        f"fa.contentor_pai_id "
        f"FROM anexos n JOIN audios a ON a.id = n.audio_id "
        f"LEFT JOIN fonte_arquivos fa ON fa.id = n.contentor_id "
        f"WHERE {filtro_a} AND {tem_n} AND {falta_n} "
        f"ORDER BY n.contentor_id, n.contentor_offset, n.contentor_membro, n.arquivo_local, n.id",
        params_a,
    ):
        linhas.append(dict(r))

    for r in conn.execute(
        f"SELECT 'audios' AS tabela, a.id, a.sha256, a.md5, a.hash_ok, a.fmt, a.tamanho, a.arquivo_local, "
        f"a.contentor_id, a.contentor_offset, a.contentor_tamanho, a.contentor_membro, NULL AS contentor_parte, "
        f"fa.zip_caminho, fa.tamanho AS zip_tamanho, fa.sha512 AS zip_sha512, "
        f"fa.contentor_pai_id "
        f"FROM audios a LEFT JOIN fonte_arquivos fa ON fa.id = a.contentor_id "
        f"WHERE {filtro_a} AND {tem_a} AND {falta_a} "
        f"ORDER BY a.contentor_id, a.contentor_offset, a.contentor_membro, a.arquivo_local, a.id",
        params_a,
    ):
        linhas.append(dict(r))

    if quer_sha:
        for r in conn.execute(
            f"SELECT 'fotos_perfil' AS tabela, f.id, f.sha256, NULL AS md5, NULL AS hash_ok, NULL AS fmt, "
            f"NULL AS tamanho, "
            f"f.arquivo_local, NULL AS contentor_id, NULL AS contentor_offset, NULL AS contentor_tamanho, "
            f"NULL AS contentor_membro, NULL AS contentor_parte, NULL AS zip_caminho, NULL AS zip_tamanho, "
            f"NULL AS zip_sha512, NULL AS contentor_pai_id "
            f"FROM fotos_perfil f WHERE {filtro_f} AND f.arquivo_local IS NOT NULL AND f.sha256 IS NULL "
            f"ORDER BY f.arquivo_local, f.id",
            params_f,
        ):
            linhas.append(dict(r))

    return linhas


def preencher(
    conn: sqlite3.Connection,
    *,
    fontes: list[int] | None = None,
    algoritmos: Sequence[str] = ALGORITMOS_VALIDOS,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> dict[str, int]:
    """Calcula e grava ``sha256`` e/ou ``md5`` faltantes nos arquivos do caso."""
    quer_sha, quer_md5 = _normalizar_algoritmos(algoritmos)
    propagados = _propagar_sql(conn, fontes, quer_sha, quer_md5)
    linhas = _coletar_linhas(conn, fontes, quer_sha, quer_md5)
    total = len(linhas)
    if total == 0:
        if progresso:
            progresso(0, 0, "Nada pendente")
        return {
            "total": 0,
            "propagados": propagados,
            "lidos": 0,
            "sha256_calculados": 0,
            "md5_calculados": 0,
            "bytes_lidos": 0,
            "ilegiveis": 0,
            "divergentes": 0,
            "duplicatas_novas": 0,
        }

    # Cache em memória para não reler conteúdo com sha256 já conhecido (md5) ou mesma chave física.
    sha_para_md5: dict[str, str] = {}
    if quer_md5:
        for t in ("audios", "anexos"):
            for s, m in conn.execute(
                f"SELECT sha256, md5 FROM {t} WHERE sha256 IS NOT NULL AND md5 IS NOT NULL AND hash_ok IS NOT 0"
            ):
                sha_para_md5.setdefault(s, m)

    # Descobrir pasta do caso para zips internos Google.
    db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    pasta_caso = Path(db_path).resolve().parent if db_path else None

    lidos = 0
    ilegiveis = 0
    bytes_lidos = 0
    sha_calc_total = 0
    md5_calc_total = 0
    divergentes = 0
    bytes_no_lote = 0
    pendentes_db: list[tuple[str, int, str | None, str | None, str | None]] = []
    por_fisico: dict[tuple, tuple[str | None, str | None, str | None]] = {}

    def _flush() -> None:
        nonlocal sha_calc_total, md5_calc_total, bytes_no_lote
        bytes_no_lote = bytes_lidos
        if pendentes_db:
            sn, mn = _gravar_lote(conn, pendentes_db)
            sha_calc_total += sn
            md5_calc_total += mn
            pendentes_db.clear()

    def _registrar(
        row: dict[str, Any],
        sha: str | None,
        md5: str | None,
        fmt_novo: str | None,
    ) -> None:
        """``sha`` é o do que foi lido agora (``None`` quando o MD5 veio da propagação, sem leitura)."""
        nonlocal divergentes
        confiavel = row["hash_ok"] != 0
        if confiavel and sha is not None and row["sha256"] is not None and sha != row["sha256"].upper():
            divergentes += 1
            if log and divergentes <= 20:
                log(f"SHA-256 diferente do registrado, nada gravado ({row['tabela']} #{row['id']})", "aviso")
            return
        sha_upd = sha if (quer_sha and row["sha256"] is None and sha is not None) else None
        md5_upd = (
            md5 if (quer_md5 and row["tabela"] != "fotos_perfil" and row["md5"] is None and md5 is not None) else None
        )
        fmt_upd = (row["fmt"] or fmt_novo) if sha_upd is not None else None
        if sha_upd is not None or md5_upd is not None:
            pendentes_db.append((row["tabela"], row["id"], sha_upd, md5_upd, fmt_upd))
            if confiavel and md5 and (sha or row["sha256"]):
                sha_para_md5.setdefault(sha or row["sha256"], md5)
        if len(pendentes_db) >= LOTE or bytes_lidos - bytes_no_lote >= LOTE_BYTES:
            _flush()

    def _propagavel(row: dict[str, Any]) -> bool:
        """Só falta o MD5 e outro arquivo conferido com o mesmo SHA-256 já o tem: não precisa ler."""
        falta_so_md5 = quer_md5 and row["md5"] is None and not (quer_sha and row["sha256"] is None)
        return falta_so_md5 and row["hash_ok"] != 0 and row["sha256"] in sha_para_md5

    # Agrupar por tipo físico para leitura sequencial eficiente.
    soltos: list[dict[str, Any]] = []
    zips_stored: dict[int, list[dict[str, Any]]] = defaultdict(list)
    zips_membro: dict[int, list[dict[str, Any]]] = defaultdict(list)
    partes_eml: dict[tuple[int, int, int], list[dict[str, Any]]] = defaultdict(list)

    for row in linhas:
        if row["arquivo_local"]:
            soltos.append(row)
        elif row["contentor_membro"]:
            zips_membro[row["contentor_id"]].append(row)
        elif row["contentor_parte"] is not None:
            chave_eml = (row["contentor_id"], row["contentor_offset"], row["contentor_tamanho"])
            partes_eml[chave_eml].append(row)
        elif row["contentor_id"] is not None and row["zip_caminho"]:
            zips_stored[row["contentor_id"]].append(row)
        else:
            ilegiveis += 1

    feitos = 0

    def _tick(rotulo: str) -> None:
        nonlocal feitos
        feitos += 1
        if progresso:
            progresso(feitos, total, rotulo)

    try:
        # 1. Arquivos soltos
        for row in soltos:
            precisa_md5 = quer_md5 and row["tabela"] != "fotos_perfil" and row["md5"] is None
            if _propagavel(row):
                _registrar(row, None, sha_para_md5[row["sha256"]], None)
                _tick("Propagando MD5")
                continue
            chave_f = ("arq", row["arquivo_local"])
            if chave_f not in por_fisico or (precisa_md5 and por_fisico[chave_f][1] is None):
                try:
                    with open(row["arquivo_local"], "rb") as f:
                        s_c, m_c, cab = _calcular_stream(f, quer_sha=True, quer_md5=quer_md5, ler_cab=True)
                    bytes_lidos += int(row["tamanho"] or os.path.getsize(row["arquivo_local"]))
                    lidos += 1
                    por_fisico[chave_f] = (s_c, m_c, formatos.do_cabecalho(cab))
                except _ERROS_DE_LEITURA:
                    ilegiveis += 1
                    _tick(os.path.basename(row["arquivo_local"]))
                    continue
            _registrar(row, *por_fisico[chave_f])
            _tick(os.path.basename(row["arquivo_local"]))

        # 2. Zips stored (Apple) — abre cada zip uma única vez em ordem de offset
        for cid in sorted(zips_stored):
            itens = sorted(zips_stored[cid], key=lambda r: (r["contentor_offset"] or 0, r["id"]))
            zp = itens[0]["zip_caminho"]
            tam_esp = itens[0]["zip_tamanho"]
            restam = len(itens)
            try:
                if tam_esp is not None and os.path.getsize(zp) != tam_esp:
                    ilegiveis += restam
                    if log:
                        log(f"Zip alterado (tamanho diferente), pulado: {os.path.basename(zp)}", "aviso")
                    continue
                with open(zp, "rb") as zf:
                    for row in itens:
                        restam -= 1
                        if _propagavel(row):
                            _registrar(row, None, sha_para_md5[row["sha256"]], None)
                            _tick(os.path.basename(zp))
                            continue
                        chave_f = ("zip", cid, row["contentor_offset"], row["contentor_tamanho"])
                        if chave_f not in por_fisico:
                            restante = int(row["contentor_tamanho"] or 0)
                            h_sha = hashlib.sha256()
                            h_md5 = hashlib.md5(usedforsecurity=False) if quer_md5 else None
                            cab = b""
                            zf.seek(int(row["contentor_offset"] or 0))
                            while restante > 0:
                                pedaco = zf.read(min(BLOCO, restante))
                                if not pedaco:
                                    break
                                if len(cab) < 16:
                                    cab += pedaco[: 16 - len(cab)]
                                h_sha.update(pedaco)
                                if h_md5 is not None:
                                    h_md5.update(pedaco)
                                restante -= len(pedaco)
                            if restante:  # zip truncado: o hash do trecho não é o do arquivo
                                ilegiveis += 1
                                _tick(os.path.basename(zp))
                                continue
                            bytes_lidos += int(row["contentor_tamanho"] or 0)
                            lidos += 1
                            m_c = h_md5.hexdigest().upper() if h_md5 is not None else None
                            por_fisico[chave_f] = (h_sha.hexdigest().upper(), m_c, formatos.do_cabecalho(cab))
                        _registrar(row, *por_fisico[chave_f])
                        _tick(os.path.basename(zp))
            except OSError:
                ilegiveis += restam + (restam < len(itens))

        # 3. Zips internos Google (contentor_membro) — abre cada zip interno uma única vez
        for cid in sorted(zips_membro):
            itens = zips_membro[cid]
            linha_fa = conn.execute("SELECT * FROM fonte_arquivos WHERE id = ?", (cid,)).fetchone()
            if pasta_caso is None or linha_fa is None:
                ilegiveis += len(itens)
                continue
            vistos = 0
            try:
                with acesso.zip_do_interno(linha_fa, pasta_caso) as z:
                    infos = {i.filename: i for i in z.infolist() if not i.is_dir()}
                    itens_ord = sorted(
                        itens,
                        key=lambda r: (
                            infos[r["contentor_membro"]].header_offset if r["contentor_membro"] in infos else 0,
                            r["id"],
                        ),
                    )
                    for row in itens_ord:
                        vistos += 1
                        if _propagavel(row):
                            _registrar(row, None, sha_para_md5[row["sha256"]], None)
                            _tick(linha_fa["zip_nome"])
                            continue
                        chave_f = ("membro", cid, row["contentor_membro"])
                        if chave_f not in por_fisico:
                            info = infos.get(row["contentor_membro"])
                            try:
                                if info is None:
                                    raise KeyError(row["contentor_membro"])
                                with z.open(info) as f:
                                    s_c, m_c, cab = _calcular_stream(f, quer_sha=True, quer_md5=quer_md5, ler_cab=True)
                            except _ERROS_DE_LEITURA:
                                ilegiveis += 1
                                _tick(linha_fa["zip_nome"])
                                continue
                            bytes_lidos += int(info.file_size or 0)
                            lidos += 1
                            por_fisico[chave_f] = (s_c, m_c, formatos.do_cabecalho(cab))
                        _registrar(row, *por_fisico[chave_f])
                        _tick(linha_fa["zip_nome"])
            except _ERROS_DE_LEITURA as e:
                ilegiveis += len(itens) - vistos
                if log:
                    log(f"Zip interno não abriu: {linha_fa['zip_nome']} ({type(e).__name__})", "aviso")

        # 4. Partes MIME de .eml (Apple / Gmail) — parse do .eml uma única vez por e-mail
        for (_cid, _off, _tam), itens in sorted(partes_eml.items()):
            pendentes_eml = []
            for row in itens:
                if _propagavel(row):
                    _registrar(row, None, sha_para_md5[row["sha256"]], None)
                    _tick("Propagando MD5 (e-mail)")
                else:
                    pendentes_eml.append(row)
            if not pendentes_eml:
                continue
            try:
                origem_eml = anexos_io.referencia(conn, pendentes_eml[0]["id"], "anexos")
                if origem_eml is None:
                    ilegiveis += len(pendentes_eml)
                    continue
                # Abre o .eml inteiro removendo parte para reutilizar o mesmo parse
                origem_sem_parte = anexos_io.Origem(
                    arquivo=origem_eml.arquivo,
                    zip=origem_eml.zip,
                    offset=origem_eml.offset,
                    tamanho=origem_eml.tamanho,
                    tamanho_zip=origem_eml.tamanho_zip,
                    cache=origem_eml.cache,
                    aninhado=origem_eml.aninhado,
                )
                with origem_sem_parte.abrir() as f:
                    eml_bytes = f.read()
            except _ERROS_DE_LEITURA:
                ilegiveis += len(pendentes_eml)
                continue
            bytes_lidos += len(eml_bytes)
            for row in pendentes_eml:
                try:
                    dados = apple_mime.conteudo_da_parte(eml_bytes, int(row["contentor_parte"] or 0))
                except _ERROS_DE_LEITURA:
                    dados = None
                if dados is None:
                    ilegiveis += 1
                    _tick("Anexo de e-mail")
                    continue
                s_c = hashlib.sha256(dados).hexdigest().upper()
                m_c = hashlib.md5(dados, usedforsecurity=False).hexdigest().upper() if quer_md5 else None
                lidos += 1
                _registrar(row, s_c, m_c, formatos.do_cabecalho(dados[:16]))
                _tick("Anexo de e-mail")
    finally:  # cancelar (ou um erro inesperado) não joga fora o que já foi calculado
        _flush()

    # Pós-passe: propaga md5 recém-calculados e atualiza ocorrências/duplicatas se novos sha256.
    propagados += _propagar_sql(conn, fontes, quer_sha, quer_md5)
    duplicatas_novas = 0
    if sha_calc_total > 0:
        with transaction(conn):
            atualizar_ocorrencias(conn)
            n_fontes = conn.execute(f"SELECT count(*) FROM fontes f WHERE {ativa('f.id')}").fetchone()[0]
            if n_fontes > 1:
                dups = marcar_duplicatas(conn)
                duplicatas_novas = dups.por_sha + dups.por_uid + dups.por_horario + dups.por_entrega

    return {
        "total": total,
        "propagados": propagados,
        "lidos": lidos,
        "sha256_calculados": sha_calc_total,
        "md5_calculados": md5_calc_total,
        "bytes_lidos": bytes_lidos,
        "ilegiveis": ilegiveis,
        "divergentes": divergentes,
        "duplicatas_novas": duplicatas_novas,
    }
