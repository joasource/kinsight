"""Vetores dos rostos para a busca ao vivo do ``servir.py`` (Caso portátil, predefinição Equipe).

O pacote em si **nunca** leva vetor: o arquivo vai AO LADO da pasta do pacote (``<pasta>.vetores``), fora do
``SHA256SUMS`` e do manifesto, e só o servidor local o lê. Quem recebe só o pacote não consegue procurar rosto nem
reconstruir vetor; quem tem o arquivo é a equipe que gerou. Formato simples, legível só com a biblioteca padrão
(o ``servir.py`` não exige numpy):

    ``KVET1\\n`` + uma linha JSON ``{"n": N, "dim": D, "motor": M}`` (``motor``: os modelos que fizeram os
    vetores) + ``\\n`` + quatro blocos int32 little-endian de N valores
    (rosto, anexo, item, grupo; grupo -1 = sem grupo no pacote) + N×D bytes int8 (vetor float32 de norma 1 × 127).

Cada linha é um par (rosto, anexo do pacote em que ele aparece): o mesmo rosto num arquivo repetido em vários itens
tem uma linha por item, para o resultado dizer em qual item ele está.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
import struct
from pathlib import Path

import numpy as np

from kinsight.rostos.agrupamento import motor_em_uso
from kinsight.rostos.instalacao import MODELOS, situacao_modelos

MAGIA = b"KVET1\n"
ESCALA = 127


def caminho_do(pasta: Path) -> Path:
    """Onde o arquivo de vetores fica: ao lado da pasta do pacote, com o nome dela."""
    return pasta.parent / f"{pasta.name}.vetores"


def levar_modelos(pasta: Path, origem: Path) -> bool:
    """Põe os modelos de rosto em ``modelos-rostos/`` ao lado da pasta do pacote, para o servidor local procurar o rosto
    de uma foto nova. Uma cópia serve a todos os pacotes da mesma pasta. Sem os modelos conferidos em ``origem``, não
    faz nada: o pacote sai igual, só sem a busca por foto."""
    destino = pasta.parent / "modelos-rostos"
    if destino.is_dir() and set(situacao_modelos(destino).values()) == {"ok"}:
        return True
    if not origem.is_dir() or set(situacao_modelos(origem).values()) != {"ok"}:
        return False
    with contextlib.suppress(OSError):  # disco de destino cheio ou só leitura: a busca por foto é um extra
        destino.mkdir(exist_ok=True)
        for nome in MODELOS:
            shutil.copyfile(origem / nome, destino / f"{nome}.parcial")
            (destino / f"{nome}.parcial").replace(destino / nome)
        return True
    return False


def gravar(
    conn: sqlite3.Connection,
    itens: set[int],
    pasta: Path,
    copias: dict[str, dict] | None,
    grupos_no_pacote: set[int],
    recortes: dict[int, str],
) -> dict:
    """Grava o arquivo de vetores e copia o recorte de cada rosto dele (somando em ``recortes``: rosto → arquivo).
    Entram os rostos sem marca de imagens e vídeos cujo anexo está num item do pacote e foi copiado; foto de perfil
    não entra. Devolve ``{"rostos": n, "linhas": n}`` (zero linhas: nenhum arquivo é gravado)."""
    from .biometria_grupos import _anexo_copiado, _copiar_recorte  # importado aqui: o outro módulo importa este

    audio_do = {r[0]: r[1] for r in conn.execute("SELECT id, audio_id FROM anexos")}
    rows = conn.execute(
        """
        SELECT r.id, r.vetor, r.recorte_sha256, o.anexo_id, m.grupo_id
        FROM rostos r
        JOIN rosto_arquivos a ON a.id = r.arquivo_id
        JOIN rosto_origens o ON o.arquivo_id = a.id AND o.anexo_id IS NOT NULL
        LEFT JOIN rosto_membros m ON m.rosto_id = r.id
        WHERE r.marca IS NULL AND a.tipo IN ('imagem', 'video') AND a.status = 'ok'
        ORDER BY r.id, o.anexo_id"""
    ).fetchall()
    ids: list[int] = []
    anexos: list[int] = []
    audios: list[int] = []
    grupos: list[int] = []
    vetores: list[np.ndarray] = []
    com_recorte: dict[int, bool] = {}
    for r in rows:
        audio = audio_do.get(r["anexo_id"])
        if audio not in itens or not _anexo_copiado(copias, r["anexo_id"]):
            continue
        if r["id"] not in com_recorte:
            com_recorte[r["id"]] = bool(_copiar_recorte(conn, pasta, r["id"], r["recorte_sha256"] or "", recortes))
        if not com_recorte[r["id"]]:
            continue  # sem recorte conferido não há o que mostrar no resultado
        v = np.frombuffer(r["vetor"], np.float32)
        ids.append(r["id"])
        anexos.append(r["anexo_id"])
        audios.append(audio)
        grupos.append(r["grupo_id"] if r["grupo_id"] in grupos_no_pacote else -1)
        vetores.append(np.clip(np.rint(v * ESCALA), -ESCALA, ESCALA).astype(np.int8))
    destino = caminho_do(pasta)
    if not ids:
        destino.unlink(missing_ok=True)
        return {"rostos": 0, "linhas": 0}
    m = np.stack(vetores)
    corpo = b"".join(np.asarray(x, "<i4").tobytes() for x in (ids, anexos, audios, grupos)) + m.tobytes()
    destino.write_bytes(
        MAGIA
        + json.dumps({"n": len(ids), "dim": int(m.shape[1]), "motor": motor_em_uso(conn)}).encode()
        + b"\n"
        + corpo
    )
    return {"rostos": len(set(ids)), "linhas": len(ids)}


def ler(caminho: Path) -> dict:
    """Lê o arquivo (para teste e conferência): {rosto, anexo, item, grupo: listas de int; vetores: bytes; dim}."""
    b = caminho.read_bytes()
    if not b.startswith(MAGIA):
        raise ValueError("Arquivo de vetores inválido.")
    fim = b.index(b"\n", len(MAGIA))
    cab = json.loads(b[len(MAGIA) : fim])
    n, dim, pos = cab["n"], cab["dim"], fim + 1
    out: dict = {}
    for nome in ("rosto", "anexo", "item", "grupo"):
        out[nome] = list(struct.unpack(f"<{n}i", b[pos : pos + 4 * n]))
        pos += 4 * n
    out["vetores"], out["dim"] = b[pos : pos + n * dim], dim
    return out
