"""Impressão de voz de cada áudio: detecção de fala (Silero VAD) + ECAPA-TDNN (SpeechBrain), local.

Fala longa é dividida em janelas (``janela_s``) e os vetores são somados: o resultado não depende de
caber o áudio inteiro na GPU. Conteúdo repetido (mesmo SHA-256) é processado uma vez.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from kinsight.anexos_io import referencia
from kinsight.config import Vozes
from kinsight.db import now_iso
from kinsight.log import falha_item, logger

log = logger(__name__)

TAXA = 16000
LOTE_COMMIT = 50


@dataclass
class Vetor:
    vetor: np.ndarray | None
    fala_s: float
    situacao: str  # ok | pouca_fala | ilegivel


def fala(audio: np.ndarray) -> np.ndarray:
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    ts = get_speech_timestamps(audio, VadOptions())
    return np.concatenate([audio[t["start"] : t["end"]] for t in ts]) if ts else audio[:0]


class Extrator:
    def __init__(self, cfg: Vozes, dir_modelos: Path):
        from speechbrain.inference.speaker import EncoderClassifier

        self.cfg = cfg
        self.modelo = cfg.modelo
        destino = dir_modelos / cfg.modelo.replace("/", "--")
        self.enc = EncoderClassifier.from_hparams(
            source=cfg.modelo, savedir=str(destino), run_opts={"device": cfg.device}
        )

    def vetor(self, caminho: str) -> Vetor:
        import torch
        from faster_whisper.audio import decode_audio

        try:
            audio = decode_audio(caminho, sampling_rate=TAXA)
        except Exception:
            return Vetor(None, 0.0, "ilegivel")
        f = fala(audio)
        seg = len(f) / TAXA
        if seg < self.cfg.min_fala_s:
            return Vetor(None, round(seg, 2), "pouca_fala")
        passo = int(self.cfg.janela_s * TAXA)
        soma = None
        with torch.no_grad():
            for i in range(0, len(f), passo):
                parte = f[i : i + passo]
                if len(parte) < TAXA and soma is not None:
                    break
                e = self.enc.encode_batch(torch.from_numpy(parte).unsqueeze(0).to(self.cfg.device))
                e = e.squeeze().cpu().numpy().astype(np.float64) * len(parte)
                soma = e if soma is None else soma + e
        v = (soma / np.linalg.norm(soma)).astype(np.float32)
        return Vetor(v, round(seg, 2), "ok")

    def fechar(self) -> None:
        import torch

        del self.enc
        torch.cuda.empty_cache()


@dataclass
class Estatisticas:
    processados: int = 0
    herdados: int = 0
    ok: int = 0
    pouca_fala: int = 0
    ilegiveis: int = 0
    sem_arquivo: int = 0
    erros: list[str] = field(default_factory=list)


def pendentes(
    conn: sqlite3.Connection, modelo: str, refazer: bool = False, fontes: list[int] | None = None
) -> list[int]:
    """Áudios sem impressão de voz deste modelo (``refazer``: todos; ``fontes``: só os delas)."""
    cond = "" if refazer else "AND NOT EXISTS (SELECT 1 FROM voz_vetores v WHERE v.audio_id = a.id AND v.modelo = ?)"
    p: list = [] if refazer else [modelo]
    if fontes:
        cond += f" AND a.fonte_id IN ({','.join('?' * len(fontes))})"
        p += list(fontes)
    return [
        r[0]
        for r in conn.execute(
            f"SELECT a.id FROM audios a WHERE a.tipo = 'audio' {cond} "
            "ORDER BY a.conta_id, a.conversa_id, a.ts_epoch, a.id",
            p,
        )
    ]


def _gravar(conn: sqlite3.Connection, aid: int, modelo: str, v: Vetor) -> None:
    conn.execute(
        "INSERT INTO voz_vetores(audio_id, modelo, vetor, fala_s, situacao, criado_em) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(audio_id) DO UPDATE SET modelo=excluded.modelo, vetor=excluded.vetor, "
        "fala_s=excluded.fala_s, situacao=excluded.situacao, criado_em=excluded.criado_em",
        (aid, modelo, v.vetor.tobytes() if v.vetor is not None else None, v.fala_s, v.situacao, now_iso()),
    )


def extrair(
    conn: sqlite3.Connection,
    ext,
    ids: list[int],
    *,
    progresso: Callable[[int, int], None] | None = None,
    cancelado: Callable[[], None] | None = None,
) -> Estatisticas:
    """``ext``: Extrator ou simulado com ``modelo`` e ``vetor(caminho)``."""
    st = Estatisticas()
    info = {}
    for i in range(0, len(ids), 900):
        parte = ids[i : i + 900]
        info |= {
            r[0]: r
            for r in conn.execute(
                f"SELECT id, sha256, arquivo_local FROM audios WHERE id IN ({','.join('?' * len(parte))})", parte
            )
        }
    feitos: dict[str, Vetor] = {}
    for r in conn.execute(
        "SELECT a.sha256, v.vetor, v.fala_s, v.situacao FROM voz_vetores v JOIN audios a ON "
        "a.id = v.audio_id WHERE v.modelo = ? AND a.sha256 IS NOT NULL",
        (ext.modelo,),
    ):
        feitos.setdefault(r[0], Vetor(np.frombuffer(r[1], np.float32) if r[1] else None, r[2], r[3]))
    for n, aid in enumerate(ids):
        if cancelado:
            cancelado()
        if progresso and n % 10 == 0:
            progresso(n, len(ids))
        a = info.get(aid)
        if a is None:
            continue
        v = feitos.get(a[1]) if a[1] else None
        if v is not None:
            st.herdados += 1
        elif not (ref := referencia(conn, aid, "audios")) or not ref.disponivel():
            st.sem_arquivo += 1
            continue
        else:
            try:
                with ref.caminho_real() as arquivo:
                    v = ext.vetor(str(arquivo))
            except Exception as e:  # erro de GPU ou de modelo num áudio específico
                falha_item(log, e, "Áudio %s: falha no vetor de voz", aid)
                if len(st.erros) < 20:
                    st.erros.append(f"áudio {aid}: {type(e).__name__}: {e}")
                continue
            st.processados += 1
            if a[1]:
                feitos[a[1]] = v
        _gravar(conn, aid, ext.modelo, v)
        st.ok += v.situacao == "ok"
        st.pouca_fala += v.situacao == "pouca_fala"
        st.ilegiveis += v.situacao == "ilegivel"
        if (n + 1) % LOTE_COMMIT == 0:
            conn.commit()
    conn.commit()
    if progresso:
        progresso(len(ids), len(ids))
    return st
