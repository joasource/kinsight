"""Vídeos para o navegador: cópia H.264 dos vídeos que o navegador não toca (HEVC do iPhone, MPEG-4 antigo, 10 bits…).

O original não muda: hash, download, relatório e pacote do caso seguem com ele. A cópia fica em ``midia/exibicao``
da pasta do caso (refeita se apagada) e só serve para assistir. O exame de cada conteúdo (mesmo SHA-256 = mesmo
exame) fica em ``videos_exibicao``; a cópia é feita quando alguém abre o vídeo ou pela tarefa da Central.
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from kinsight.anexos_io import caminho_real, existe, tem_arquivo_sql
from kinsight.db import connect, now_iso
from kinsight.midia import motores
from kinsight.midia.arquivos import pasta_do_caso
from kinsight.query import SQL_ANEXO_LIVE, SQL_GOOGLE_FOTOS

PASTA_EXIBICAO = Path("midia") / "exibicao"
LADO_EXIBICAO = 1920  # lado maior da cópia (4K do iPhone vira 1080p)

# O que o Chrome, o Edge, o Firefox e o Safari tocam sem depender da placa de vídeo.
_FORMATOS_OK = ("mov,mp4", "matroska,webm", "ogg")
_VIDEO_OK = {"h264", "vp8", "vp9", "av1"}
_PIXEL_OK = {"yuv420p", "yuvj420p"}
_AUDIO_OK = {"aac", "mp3", "opus", "vorbis", "flac"}
_HDR = {"arib-std-b67", "smpte2084"}  # HLG (iPhone) e PQ
_TONEMAP = "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv"

# Situações em videos_exibicao
COMPATIVEL, CONVERTER, CONVERTIDO, FALHOU, NAO_VIDEO = "compativel", "converter", "convertido", "falhou", "nao_video"


@dataclass
class Exame:
    situacao: str  # compativel | converter | nao_video
    codec: str | None = None
    detalhe: str | None = None  # o que pede a cópia (codec, 10 bits, HDR…)
    video: int | None = None  # índice da trilha de vídeo
    audio: int | None = None  # índice da primeira trilha de áudio que o ffmpeg decodifica
    hdr: bool = False
    duracao: float | None = None


def examinar(caminho: str) -> Exame:
    """O navegador toca este arquivo como está? Decide pelo contêiner, pelo codec e pelo formato dos pixels."""
    try:
        out = motores._rodar(
            [
                motores._programa("ffprobe", "ffmpeg"),
                "-v",
                "error",
                "-show_entries",
                "stream=index,codec_type,codec_name,pix_fmt,color_transfer:stream_disposition=attached_pic"
                ":format=format_name,duration",
                "-of",
                "json",
                caminho,
            ],
            timeout=60,
        )
    except RuntimeError:
        return Exame(NAO_VIDEO, detalhe="o ffprobe não leu o arquivo")
    d = json.loads(out or "{}")
    streams = d.get("streams") or []
    fmt = (d.get("format") or {}).get("format_name") or ""
    dur = (d.get("format") or {}).get("duration")
    dur = float(dur) if dur not in (None, "N/A") else None
    videos = [
        s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")
    ]
    audios = [s for s in streams if s.get("codec_type") == "audio" and s.get("codec_name") not in (None, "unknown")]
    if not videos:
        return Exame(NAO_VIDEO, detalhe="sem imagem")  # só áudio: o navegador toca como está
    v = videos[0]
    codec, pixel = v.get("codec_name"), v.get("pix_fmt")
    if codec in motores.CODECS_IMAGEM and not audios and (dur is None or dur <= 1.0):
        return Exame(NAO_VIDEO, codec, "um quadro só (miniatura)")
    hdr = v.get("color_transfer") in _HDR
    motivos = []
    if not fmt.startswith(_FORMATOS_OK):
        motivos.append(f"contêiner {fmt.split(',')[0]}")
    if codec not in _VIDEO_OK:
        motivos.append(f"vídeo {codec}")
    if pixel not in _PIXEL_OK:
        motivos.append("10 bits" if pixel and "10" in pixel else f"pixels {pixel}")
    if hdr:
        motivos.append("HDR")
    if audios and audios[0].get("codec_name") not in _AUDIO_OK:
        motivos.append(f"áudio {audios[0].get('codec_name')}")
    return Exame(
        CONVERTER if motivos else COMPATIVEL,
        codec,
        ", ".join(motivos) or None,
        v.get("index"),
        audios[0].get("index") if audios else None,
        hdr,
        dur,
    )


# ─── Exame guardado e cópia ──────────────────────────────────────────────────


def _chave(sha256: str | None, anexo_id: int) -> str:
    return re.sub(r"[^0-9a-f]", "", (sha256 or "").lower())[:32] or f"anexo{anexo_id}"


def _destino(conn: sqlite3.Connection, chave: str) -> Path:
    return pasta_do_caso(conn) / PASTA_EXIBICAO / chave[:2] / f"{chave}.mp4"


def _anexo(conn: sqlite3.Connection, anexo_id: int) -> tuple[str, int] | None:
    """(chave, anexo) do vídeo; None se não for vídeo ou o arquivo não estiver disponível."""
    r = conn.execute("SELECT sha256, tipo FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
    if r is None or r["tipo"] != "video" or not existe(conn, anexo_id):
        return None
    return _chave(r["sha256"], anexo_id), anexo_id


def _gravar(conn: sqlite3.Connection, chave: str, situacao: str, codec: str | None, detalhe: str | None) -> None:
    conn.execute(
        "INSERT INTO videos_exibicao(chave, situacao, codec, detalhe, em) VALUES (?,?,?,?,?) "
        "ON CONFLICT(chave) DO UPDATE SET situacao = excluded.situacao, codec = coalesce(excluded.codec, codec), "
        "detalhe = excluded.detalhe, em = excluded.em",
        (chave, situacao, codec, detalhe, now_iso()),
    )
    conn.commit()


def _guardado(conn: sqlite3.Connection, chave: str, anexo_id: int) -> sqlite3.Row:
    """O exame guardado; examina na hora o que ainda não foi examinado."""
    r = conn.execute("SELECT situacao, codec, detalhe FROM videos_exibicao WHERE chave = ?", (chave,)).fetchone()
    if r is None:
        with caminho_real(conn, anexo_id) as arquivo:
            e = examinar(str(arquivo))
        _gravar(conn, chave, e.situacao, e.codec, e.detalhe)
        r = conn.execute("SELECT situacao, codec, detalhe FROM videos_exibicao WHERE chave = ?", (chave,)).fetchone()
    return r


_lock = threading.Lock()
_em_andamento: set[str] = set()  # chaves sendo convertidas neste processo
_vagas = threading.Semaphore(2)  # cópias ao mesmo tempo pedidas pela interface (a GPU divide o codificador)
_nvenc: bool | None = None  # o ffmpeg conseguiu usar o codificador da NVIDIA? (None: ainda não tentou)


def estado(conn: sqlite3.Connection, anexo_id: int) -> dict:
    """O que a tela deve tocar: ``original`` (o navegador toca), ``pronto`` (a cópia existe), ``pendente`` (precisa
    da cópia), ``preparando`` (sendo feita agora), ``falhou`` ou ``sem_arquivo``."""
    a = _anexo(conn, anexo_id)
    if a is None:
        return {"situacao": "sem_arquivo"}
    chave, _ = a
    r = _guardado(conn, chave, anexo_id)
    if r["situacao"] in (COMPATIVEL, NAO_VIDEO):
        return {"situacao": "original"}
    base = {"codec": r["codec"], "detalhe": r["detalhe"]}
    if _destino(conn, chave).is_file():
        return {"situacao": "pronto"} | base
    with _lock:
        if chave in _em_andamento:
            return {"situacao": "preparando"} | base
    return {"situacao": "falhou" if r["situacao"] == FALHOU else "pendente"} | base


def copia(conn: sqlite3.Connection, anexo_id: int) -> Path | None:
    """A cópia já feita (None: não precisa ou ainda não foi feita)."""
    a = _anexo(conn, anexo_id)
    if a is None:
        return None
    destino = _destino(conn, a[0])
    return destino if destino.is_file() else None


def _codificar(arquivo: str, e: Exame, temp: Path) -> str:
    """Grava a cópia em ``temp``; devolve o codificador usado. NVENC na GPU, se houver; senão x264 na CPU."""
    global _nvenc
    filtro = (
        f"scale='min({LADO_EXIBICAO},iw)':'min({LADO_EXIBICAO},ih)':force_original_aspect_ratio=decrease"
        ":force_divisible_by=2"
    )
    if e.hdr:
        filtro += f",{_TONEMAP}"  # HDR → cores normais (sem isso a cópia sai lavada)
    filtro += ",format=yuv420p"
    mapas = ["-map", f"0:{e.video}"]
    if e.audio is not None:
        mapas += ["-map", f"0:{e.audio}", "-c:a", "aac", "-b:a", "128k"]
    comum = ["-maxrate", "8M", "-bufsize", "16M", "-profile:v", "high"]
    tentativas = [
        ("h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "26", "-b:v", "0", *comum]),
        ("libx264", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", *comum]),
    ]
    if _nvenc is False:
        tentativas = tentativas[1:]
    timeout = max(600.0, (e.duracao or 0) * 8)
    erro: Exception | None = None
    for nome, codificador in tentativas:
        try:
            motores._rodar(
                [
                    motores._programa("ffmpeg", "ffmpeg"),
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    arquivo,
                    *mapas,
                    "-vf",
                    filtro,
                    *codificador,
                    "-movflags",
                    "+faststart",
                    "-f",
                    "mp4",
                    str(temp),
                ],
                timeout=timeout,
            )
        except (RuntimeError, subprocess.TimeoutExpired) as ex:
            erro = ex
            if nome == "h264_nvenc":
                _nvenc = False  # sem GPU (ou ocupada demais): daqui em diante, direto na CPU
            continue
        if nome == "h264_nvenc":
            _nvenc = True
        return nome
    raise RuntimeError(str(erro))


def preparar(conn: sqlite3.Connection, anexo_id: int, *, refazer: bool = False) -> dict:
    """Examina o vídeo e, se o navegador não o toca, faz a cópia H.264 (já feita: devolve a existente; ``refazer``:
    tenta de novo o que falhou). Devolve ``{"situacao": original|pronto|falhou|sem_arquivo, …}``."""
    a = _anexo(conn, anexo_id)
    if a is None:
        return {"situacao": "sem_arquivo"}
    chave, _ = a
    r = _guardado(conn, chave, anexo_id)
    if r["situacao"] in (COMPATIVEL, NAO_VIDEO):
        return {"situacao": "original"}
    destino = _destino(conn, chave)
    if destino.is_file():
        return {"situacao": "pronto"}
    if r["situacao"] == FALHOU and not refazer:
        return {"situacao": "falhou", "detalhe": r["detalhe"]}
    with caminho_real(conn, anexo_id) as arquivo:
        e = examinar(str(arquivo))
        destino.parent.mkdir(parents=True, exist_ok=True)
        temp = destino.with_name(f".{chave}-{time.monotonic_ns()}.mp4")  # nome único: dois pedidos ao mesmo tempo
        with _lock:
            _em_andamento.add(chave)
        t0 = time.monotonic()
        try:
            codificador = _codificar(str(arquivo), e, temp)
            if not temp.is_file() or temp.stat().st_size == 0:
                raise RuntimeError("o ffmpeg não gerou a cópia")
            temp.replace(destino)
        except (RuntimeError, OSError, motores.FaltaPrograma) as ex:
            temp.unlink(missing_ok=True)
            _gravar(conn, chave, FALHOU, e.codec, str(ex)[:300])
            return {"situacao": "falhou", "detalhe": str(ex)[:300]}
        finally:
            with _lock:
                _em_andamento.discard(chave)
    _gravar(conn, chave, CONVERTIDO, e.codec, e.detalhe)
    return {"situacao": "pronto", "codificador": codificador, "segundos": round(time.monotonic() - t0, 1)}


def preparar_ao_fundo(conn: sqlite3.Connection, anexo_id: int) -> dict:
    """Começa a cópia numa linha de execução do servidor (a tela acompanha por ``estado``)."""
    st = estado(conn, anexo_id)
    if st["situacao"] not in ("pendente", "falhou"):
        return st
    a = _anexo(conn, anexo_id)
    banco = conn.execute("PRAGMA database_list").fetchone()[2]
    with _lock:
        if a[0] in _em_andamento:
            return st | {"situacao": "preparando"}
        _em_andamento.add(a[0])  # já conta como preparando antes de a linha começar

    def rodar() -> None:
        try:
            with _vagas:
                c = connect(banco)
                try:
                    preparar(c, anexo_id, refazer=True)
                finally:
                    c.close()
        finally:
            with _lock:
                _em_andamento.discard(a[0])

    threading.Thread(target=rodar, name=f"video-{anexo_id}", daemon=True).start()
    return st | {"situacao": "preparando"}


# ─── Central de processamento ────────────────────────────────────────────────


def _videos(nuvem: bool) -> str:
    # Em lote, o Google Fotos e o vídeo de Live Photo só entram a pedido: são dezenas de milhares numa conta, e a cópia
    # deles é feita quando alguém abre. A pedido, servem para o Caso portátil não converter no meio da exportação.
    fora = "" if nuvem else f"AND NOT {SQL_ANEXO_LIVE} AND NOT {SQL_GOOGLE_FOTOS}"
    return f"""SELECT x.id, x.sha256 FROM anexos x JOIN audios a ON a.id = x.audio_id
    WHERE x.tipo = 'video' AND {tem_arquivo_sql("x")} {fora}
    ORDER BY x.id"""


def _por_conteudo(conn: sqlite3.Connection, nuvem: bool = False) -> dict[str, int]:
    """Um anexo por conteúdo (chave → anexo)."""
    out: dict[str, int] = {}
    for r in conn.execute(_videos(nuvem)):
        out.setdefault(_chave(r["sha256"], r["id"]), r["id"])
    return out


def situacao(conn: sqlite3.Connection) -> dict:
    """Contagens por conteúdo (o mesmo vídeo em várias conversas conta uma vez)."""
    chaves = _por_conteudo(conn)
    guardados = dict(conn.execute("SELECT chave, situacao FROM videos_exibicao").fetchall())
    pasta = pasta_do_caso(conn) / PASTA_EXIBICAO
    out = {"videos": len(chaves), "nao_examinados": 0, "compativeis": 0, "prontos": 0, "pendentes": 0, "falhas": 0}
    for chave in chaves:
        s = guardados.get(chave)
        if s is None:
            out["nao_examinados"] += 1
        elif s in (COMPATIVEL, NAO_VIDEO):
            out["compativeis"] += 1
        elif (pasta / chave[:2] / f"{chave}.mp4").is_file():
            out["prontos"] += 1
        elif s == FALHOU:
            out["falhas"] += 1
        else:
            out["pendentes"] += 1
    return out


def a_preparar(conn: sqlite3.Connection, *, refazer: bool = False, nuvem: bool = False) -> list[int]:
    """Anexos (um por conteúdo) ainda não examinados ou sem a cópia de que precisam (``refazer``: com as falhas)."""
    guardados = dict(conn.execute("SELECT chave, situacao FROM videos_exibicao").fetchall())
    pasta = pasta_do_caso(conn) / PASTA_EXIBICAO
    out = []
    for chave, anexo_id in _por_conteudo(conn, nuvem).items():
        s = guardados.get(chave)
        if s in (COMPATIVEL, NAO_VIDEO) or (s == FALHOU and not refazer):
            continue
        if s is not None and (pasta / chave[:2] / f"{chave}.mp4").is_file():
            continue
        out.append(anexo_id)
    return out
