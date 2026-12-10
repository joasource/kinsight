"""Transcrições feitas pelo IPED: a base ``transcriptions.db``.

Quando o IPED processa um UFDR (ou uma imagem) com a transcrição de áudio ligada, ele guarda o texto
num cache SQLite — tabela ``transcriptions(id, text, score)`` — em que ``id`` é o MD5 do arquivo de
áudio (hexadecimal maiúsculo). O casamento é pelo conteúdo, então vale para os áudios de qualquer
fonte do caso: o mesmo arquivo recebe a mesma transcrição em todas as ocorrências. O UFDR traz o
MD5; nas fontes que não o trazem (Apple, Google) ele é calculado ao importar.

O texto entra como a versão "iped": ``audios.transcricao``
com ``transcricao_versao`` NULL. Se o analista já adotou outra versão (Whisper, manual), ela é mantida
e o texto do IPED fica guardado em ``transcricoes`` (versão "iped") para comparação. A base nunca é
alterada (aberta somente para leitura).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from kinsight.anexos_io import abrir_anexo, tem_arquivo_sql
from kinsight.db import now_iso, transaction
from kinsight.ingest import status_transcricao
from kinsight.ingest.google.acesso import FluxoCorrompido
from kinsight.log import logger
from kinsight.query import FONTES_FORA

log = logger(__name__)

VERSAO = "iped"
LOTE_MD5 = 200
# Prévia: num retorno da Apple são ~100 mil áudios dentro dos zips, e ler tudo só para prever seria lento demais.
# Uma amostra espalhada pela fonte já mostra se a base é daquele material.
AMOSTRA_MD5 = 50


@dataclass
class ResultadoTranscricoes:
    na_base: int = 0  # linhas da base
    audios: int = 0  # itens de áudio no escopo
    casam: int = 0  # áudios com transcrição na base (pelo MD5)
    gravadas: int = 0  # passaram a usar o texto da base
    iguais: int = 0  # já tinham exatamente o mesmo texto
    mantidas: int = 0  # já tinham outro texto do IPED (sem "sobrescrever")
    guardadas: int = 0  # com outra versão em uso: texto do IPED guardado para comparação
    sem_arquivo: int = 0  # áudios sem arquivo (sem MD5): não há como casar nem transcrever
    sem_transcricao: int = 0  # com arquivo, mas ausentes da base
    md5_calculados: int = 0  # MD5 calculado do arquivo (a importação da fonte não o trazia)
    md5_a_calcular: int = 0  # só na simulação: ainda sem MD5, só se sabe se casam depois de lidos
    ilegiveis: int = 0  # o arquivo não abriu (disco desligado, zip alterado)
    amostra: int = 0  # só na simulação: MD5 calculados na amostra (os que abriram)
    amostra_casam: int = 0  # só na simulação: dos da amostra, os que estão na base
    nao_usadas: int = 0  # linhas da base que não casaram com nenhum áudio do escopo
    por_status: dict[str, int] = field(default_factory=dict)
    por_fonte: list[dict] = field(default_factory=list)


def _abrir(caminho: str | Path) -> sqlite3.Connection:
    p = Path(caminho)
    if not p.is_file():
        raise ValueError(f"Arquivo não encontrado: {p}")
    try:
        c = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True)
        cols = {r[1] for r in c.execute("PRAGMA table_info(transcriptions)")}
    except sqlite3.DatabaseError as e:
        raise ValueError("O arquivo não é um banco SQLite válido.") from e
    if not {"id", "text", "score"} <= cols:
        c.close()
        raise ValueError(
            "O arquivo não parece a base de transcrições do IPED: falta a tabela transcriptions(id, text, score)."
        )
    return c


def validar_base(caminho: str | Path) -> None:
    _abrir(caminho).close()


def ler_base(caminho: str | Path) -> dict[str, tuple[str, float | None]]:
    """MD5 (maiúsculo) → (texto, confiança)."""
    c = _abrir(caminho)
    try:
        return {
            str(i).strip().upper(): ((t or "").strip(), float(s) if s is not None else None)
            for i, t, s in c.execute("SELECT id, text, score FROM transcriptions")
            if i
        }
    finally:
        c.close()


def _md5(conn: sqlite3.Connection, audio_id: int) -> str | None:
    """MD5 dos bytes do áudio, solto na pasta do caso ou dentro do zip (Apple e Google); None se não abrir."""
    h = hashlib.md5(usedforsecurity=False)  # identificador de conteúdo usado pelo IPED, não segurança
    try:
        with abrir_anexo(conn, audio_id, "audios") as f:
            for bloco in iter(lambda: f.read(1 << 20), b""):
                h.update(bloco)
    except (OSError, zipfile.BadZipFile, zlib.error, FluxoCorrompido) as e:
        # um arquivo corrompido não pode derrubar a tarefa: ela falharia nele a cada nova tentativa
        log.warning("Áudio #%s não abriu para o MD5 (%s)", audio_id, type(e).__name__)
        return None
    return h.hexdigest().upper()


def _alvo(conn: sqlite3.Connection, fonte_id: int | None) -> list[sqlite3.Row]:
    """Os áudios da fonte, ou de todas as fontes que estão no caso. O backup do Google já calcula o MD5 na importação,
    mas só o guarda em ``detalhes``."""
    w, p = ["tipo = 'audio'"], []
    if fonte_id is not None:
        w.append("fonte_id = ?")
        p.append(fonte_id)
    else:
        w.append(f"fonte_id NOT IN {FONTES_FORA}")
    return conn.execute(
        f"SELECT id, fonte_id, coalesce(md5, json_extract(detalhes, '$.backup_google.md5')) AS md5, "
        f"md5 IS NULL AS md5_a_gravar, {tem_arquivo_sql('audios', 'audios')} AS tem_arquivo, transcricao, confianca, "
        f"status_transcricao, transcricao_versao FROM audios WHERE {' AND '.join(w)} ORDER BY fonte_id, id",
        p,
    ).fetchall()


def _calcular_md5(
    conn: sqlite3.Connection,
    alvo: list[sqlite3.Row],
    ao_calcular: Callable[[int], Callable[[int], None]] | None,
) -> tuple[int, set[int]]:
    """Calcula e grava o MD5 que falta, em lotes e fora da transação das transcrições: num retorno da Apple são mais de
    cem mil áudios lidos de dentro dos zips, e o banco do caso não pode ficar travado esse tempo todo."""
    faltam = [a["id"] for a in alvo if not a["md5"] and a["tem_arquivo"]]
    ilegiveis: set[int] = set()
    if not faltam:
        return 0, ilegiveis
    contar = ao_calcular(len(faltam)) if ao_calcular else None
    for i in range(0, len(faltam), LOTE_MD5):
        lidos = []
        for audio_id in faltam[i : i + LOTE_MD5]:
            if md5 := _md5(conn, audio_id):
                lidos.append((md5, audio_id))
            else:
                ilegiveis.add(audio_id)
        with transaction(conn):
            conn.executemany("UPDATE audios SET md5 = ? WHERE id = ?", lidos)
        if contar:
            contar(min(i + LOTE_MD5, len(faltam)))
    return len(faltam) - len(ilegiveis), ilegiveis


def importar_transcricoes(
    conn: sqlite3.Connection,
    caminho: str | Path,
    *,
    limiar_confianca: float,
    fonte_id: int | None = None,
    sobrescrever: bool = False,
    simular: bool = False,
    progresso: Callable[[int], None] | None = None,
    ao_calcular_md5: Callable[[int], Callable[[int], None]] | None = None,
    ao_aplicar: Callable[[int], None] | None = None,
) -> ResultadoTranscricoes:
    """Aplica as transcrições da base do IPED aos áudios das fontes do caso (ou só da ``fonte_id``).

    - áudio sem transcrição (ou "aguardando"): recebe o texto e a confiança da base;
    - áudio com outro texto do IPED: só é trocado com ``sobrescrever``;
    - áudio com outra versão em uso: fica como está; o texto do IPED é guardado como versão "iped";
    - áudio sem arquivo: marcado como ``sem_arquivo`` (não há o que transcrever).

    ``simular`` não grava nada e só lê uma amostra de até ``AMOSTRA_MD5`` áudios por fonte (os sem MD5 e com arquivo),
    para dizer quantos casam: quem não tem MD5 fica em ``md5_a_calcular``. Ao gravar, o MD5 que falta é calculado
    antes; as transcrições entram numa transação só.
    """
    base = ler_base(caminho)
    res = ResultadoTranscricoes(na_base=len(base))
    usados: set[str] = set()
    alvo = _alvo(conn, fonte_id)
    res.audios = len(alvo)
    ilegiveis: set[int] = set()
    if not simular:
        res.md5_calculados, ilegiveis = _calcular_md5(conn, alvo, ao_calcular_md5)
        alvo = _alvo(conn, fonte_id)
    if ao_aplicar:
        ao_aplicar(len(alvo))
    fontes: dict[int, dict] = {}
    amostras: dict[int, list[int]] = {}
    if simular:
        por_fonte_cands: dict[int, list[int]] = {}
        for a in alvo:
            if not a["md5"] and a["tem_arquivo"]:
                por_fonte_cands.setdefault(a["fonte_id"], []).append(a["id"])
        for fid, cands in por_fonte_cands.items():
            n = min(AMOSTRA_MD5, len(cands))
            amostras[fid] = [cands[i * len(cands) // n] for i in range(n)]
    with transaction(conn):
        for n, a in enumerate(alvo, 1):
            pf = fontes.setdefault(
                a["fonte_id"],
                {
                    "fonte_id": a["fonte_id"],
                    "audios": 0,
                    "casam": 0,
                    "gravadas": 0,
                    "md5_a_calcular": 0,
                    "amostra": 0,
                    "amostra_casam": 0,
                },
            )
            pf["audios"] += 1
            md5 = (a["md5"] or "").upper() or None
            if md5 is None and a["id"] in ilegiveis:
                res.ilegiveis += 1
                continue
            if md5 is None and a["tem_arquivo"]:
                res.md5_a_calcular += 1
                pf["md5_a_calcular"] += 1
                continue
            if md5 is None:
                res.sem_arquivo += 1
                if not simular and a["transcricao"] is None and a["status_transcricao"] in (None, "pendente"):
                    conn.execute("UPDATE audios SET status_transcricao = 'sem_arquivo' WHERE id = ?", (a["id"],))
                continue
            if a["md5_a_gravar"] and not simular:
                conn.execute("UPDATE audios SET md5 = ? WHERE id = ?", (md5, a["id"]))
            if md5 not in base:
                res.sem_transcricao += 1
                continue
            usados.add(md5)
            res.casam += 1
            pf["casam"] += 1
            texto, conf = base[md5]
            status = status_transcricao(texto, conf, limiar_confianca)
            if a["transcricao_versao"] is not None:
                # Outra versão em uso: guarda (ou atualiza) a do IPED para comparação, sem trocar.
                res.guardadas += 1
                if not simular:
                    conn.execute(
                        "INSERT INTO transcricoes(audio_id, versao, texto, confianca, parametros, criado_em) "
                        "VALUES (?,?,?,?,?,?) ON CONFLICT(audio_id, versao) DO UPDATE SET texto = excluded.texto, "
                        "confianca = excluded.confianca, parametros = excluded.parametros",
                        (
                            a["id"],
                            VERSAO,
                            texto,
                            conf,
                            json.dumps({"status_transcricao": status, "origem": str(caminho)}),
                            now_iso(),
                        ),
                    )
                continue
            atual = a["transcricao"]
            if atual is not None and atual.strip() == texto and a["confianca"] == conf:
                res.iguais += 1
                res.por_status[a["status_transcricao"]] = res.por_status.get(a["status_transcricao"], 0) + 1
                continue
            if atual and atual.strip() and not sobrescrever:
                res.mantidas += 1
                continue
            res.gravadas += 1
            pf["gravadas"] += 1
            res.por_status[status] = res.por_status.get(status, 0) + 1
            if not simular:
                conn.execute(
                    "UPDATE audios SET transcricao = ?, confianca = ?, status_transcricao = ? WHERE id = ?",
                    (texto, conf, status, a["id"]),
                )
            if progresso and n % 200 == 0:
                progresso(n)
        for fid, ids in amostras.items():
            for audio_id in ids:
                if md5 := _md5(conn, audio_id):
                    res.amostra += 1
                    fontes[fid]["amostra"] += 1
                    if md5 in base:
                        res.amostra_casam += 1
                        fontes[fid]["amostra_casam"] += 1
        res.nao_usadas = len(set(base) - usados)
        rotulos = dict(conn.execute("SELECT id, rotulo FROM fontes").fetchall())
        res.por_fonte = [pf | {"rotulo": rotulos.get(i)} for i, pf in fontes.items()]
        if simular:
            conn.rollback()
    if progresso:
        progresso(len(alvo))
    return res
