"""Motores locais de extração: sondagem do arquivo, OCR (tesseract), texto de PDF (poppler) e preparo de
imagem para o modelo de visão. Todos rodam como programas externos, sem enviar nada para fora da máquina."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

MINIATURA_PX = 200  # maior lado abaixo disso: só a prévia que o WhatsApp guarda (não dá para ler)
AMPLIAR_ABAIXO_PX = 1500  # imagens menores são ampliadas 2× antes do OCR
MIN_CONF_PALAVRA = 40  # tesseract: palavras com confiança menor são ruído (foto sem texto)
MIN_CARACTERES = 4  # menos letras/dígitos que isso: sem texto
PDF_MIN_CARACTERES = 20  # página de PDF com menos que isso é tratada como escaneada (OCR)
PDF_DPI = 200
CODECS_IMAGEM = {"mjpeg", "png", "webp", "bmp", "tiff", "gif", "jpeg2000"}
_ALNUM = re.compile(r"\w", re.U)


class FaltaPrograma(RuntimeError):
    """Programa externo ausente (mensagem com a instalação)."""


def _programa(nome: str, pacote: str) -> str:
    caminho = shutil.which(nome)
    if not caminho:
        raise FaltaPrograma(f"{nome} não encontrado. Instale com: sudo apt install {pacote}")
    return caminho


def _rodar(
    args: list[str], *, timeout: float = 300, env: dict | None = None, texto: bool = True, entrada: bytes | None = None
):
    r = subprocess.run(
        args,
        capture_output=True,
        timeout=timeout,
        env=env,
        text=texto,
        input=entrada,
        **({"encoding": "utf-8", "errors": "replace"} if texto else {}),
    )
    if r.returncode != 0:
        err = r.stderr if texto else r.stderr.decode("utf-8", "replace")
        raise RuntimeError(f"{Path(args[0]).name} falhou ({r.returncode}): {err.strip()[:300]}")
    return r.stdout


# ─── Versões (proveniência) ──────────────────────────────────────────────────


@cache
def versao_tesseract() -> str:
    out = _rodar([_programa("tesseract", "tesseract-ocr"), "--version"])
    m = re.search(r"tesseract\s+v?([\d.]+)", out)
    return f"tesseract:{m.group(1) if m else '?'}"


@cache
def versao_pdftotext() -> str:
    r = subprocess.run([_programa("pdftotext", "poppler-utils"), "-v"], capture_output=True, text=True)
    m = re.search(r"version\s+([\d.]+)", r.stderr + r.stdout)
    return f"pdftotext:{m.group(1) if m else '?'}"


@cache
def idiomas_tesseract() -> tuple[str, ...]:
    out = _rodar([_programa("tesseract", "tesseract-ocr"), "--list-langs"])
    return tuple(linha.strip() for linha in out.splitlines()[1:] if linha.strip())


def idiomas_ocr(pedidos: str = "por+eng") -> str:
    """Idiomas pedidos que estão instalados; exige o português."""
    disp = idiomas_tesseract()
    if "por" in pedidos.split("+") and "por" not in disp:
        raise FaltaPrograma("O OCR não tem o idioma português. Instale com: sudo apt install tesseract-ocr-por")
    return "+".join(i for i in pedidos.split("+") if i in disp) or "eng"


# ─── Sondagem ────────────────────────────────────────────────────────────────


@dataclass
class Sonda:
    tipo: str  # imagem | video | pdf | outro
    largura: int | None = None
    altura: int | None = None
    duracao: float | None = None
    tem_audio: bool = False
    codec: str | None = None

    @property
    def miniatura(self) -> bool:
        # Sem dimensões (o ffprobe 8 dá 0×0 para PNG truncado) não é miniatura: segue para o OCR, que falha e o
        # arquivo fica ilegível, em vez de "só a miniatura".
        if self.tipo != "imagem" or not self.largura or not self.altura:
            return False
        return max(self.largura, self.altura) < MINIATURA_PX

    def publico(self) -> dict:
        return {k: v for k, v in vars(self).items() if v not in (None, False)}


def sondar(caminho: str) -> Sonda:
    """O que o arquivo é de fato, pelo conteúdo (a extração pode trazer só a miniatura JPEG de um vídeo ou de
    um documento)."""
    with open(caminho, "rb") as f:
        if f.read(5) == b"%PDF-":
            return Sonda("pdf")
    try:
        out = _rodar(
            [
                _programa("ffprobe", "ffmpeg"),
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,codec_name,width,height:format=duration",
                "-of",
                "json",
                caminho,
            ],
            timeout=60,
        )
    except RuntimeError:
        return Sonda("outro")
    d = json.loads(out or "{}")
    streams = d.get("streams") or []
    video = [s for s in streams if s.get("codec_type") == "video"]
    tem_audio = any(s.get("codec_type") == "audio" for s in streams)
    dur = (d.get("format") or {}).get("duration")
    dur = float(dur) if dur not in (None, "N/A") else None
    if video:
        v = video[0]
        codec = v.get("codec_name")
        imagem = codec in CODECS_IMAGEM and not tem_audio and (dur is None or dur <= 1.0)  # 1 quadro
        return Sonda("imagem" if imagem else "video", v.get("width"), v.get("height"), dur, tem_audio, codec)
    if tem_audio:
        return Sonda("video", duracao=dur, tem_audio=True)  # só a trilha de áudio: transcreve igual
    return Sonda("outro")


def decodifica(caminho: str) -> bool:
    """O ffmpeg decodifica o primeiro quadro? Falso: arquivo corrompido ou truncado (nenhum motor vai ler)."""
    try:
        _rodar(
            [_programa("ffmpeg", "ffmpeg"), "-v", "error", "-i", caminho, "-frames:v", "1", "-f", "null", "-"],
            timeout=60,
        )
    except RuntimeError:
        return False
    return True


# ─── OCR ─────────────────────────────────────────────────────────────────────


@dataclass
class Leitura:
    texto: str
    confianca: float | None
    dados: dict = field(default_factory=dict)
    duracao_proc: float = 0.0


def _png_para_ocr(caminho: str, sonda: Sonda, destino: str) -> float:
    """Converte para PNG em tons de cinza (ampliado 2× se pequeno). Devolve o fator de escala."""
    escala = 2.0 if max(sonda.largura or 0, sonda.altura or 0) < AMPLIAR_ABAIXO_PX else 1.0
    filtro = (f"scale=iw*{escala:g}:ih*{escala:g}:flags=lanczos," if escala != 1 else "") + "format=gray"
    _rodar(
        [_programa("ffmpeg", "ffmpeg"), "-v", "error", "-y", "-i", caminho, "-vf", filtro, "-frames:v", "1", destino],
        timeout=120,
    )
    return escala


def _tsv(tsv: str) -> tuple[str, float | None, str, int]:
    """Texto (palavras confiáveis), confiança média ponderada, texto bruto e total de palavras lidas."""
    linhas: dict[tuple, list[tuple[str, float]]] = {}
    for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r.get("level") != "5" or not (r.get("text") or "").strip():
            continue
        chave = (int(r["page_num"]), int(r["block_num"]), int(r["par_num"]), int(r["line_num"]))
        linhas.setdefault(chave, []).append((r["text"].strip(), float(r["conf"])))
    bruto, bom, peso, soma, n = [], [], 0, 0.0, 0
    ultimo_bloco = None
    for chave in sorted(linhas):
        palavras = linhas[chave]
        n += len(palavras)
        sep = "\n\n" if ultimo_bloco is not None and chave[:2] != ultimo_bloco else "\n"
        ultimo_bloco = chave[:2]
        bruto.append(sep + " ".join(p for p, _ in palavras))
        boas = [(p, c) for p, c in palavras if c >= MIN_CONF_PALAVRA]
        if boas:
            bom.append(sep + " ".join(p for p, _ in boas))
            for p, c in boas:
                k = len(_ALNUM.findall(p)) or 1
                peso += k
                soma += c * k
    texto = "".join(bom).strip()
    conf = round(soma / peso / 100, 4) if peso else None
    return texto, conf, "".join(bruto).strip(), n


def ocr(caminho: str, sonda: Sonda, idiomas: str, *, threads_unica: bool = False) -> Leitura:
    t0 = time.monotonic()
    env = dict(os.environ, OMP_THREAD_LIMIT="1") if threads_unica else None
    with tempfile.TemporaryDirectory(prefix="kinsight-ocr-") as tmp:
        png = str(Path(tmp) / "ocr.png")
        escala = _png_para_ocr(caminho, sonda, png)
        tsv = _rodar(
            [_programa("tesseract", "tesseract-ocr"), png, "stdout", "-l", idiomas, "--psm", "3", "tsv"], env=env
        )
    texto, conf, bruto, n = _tsv(tsv)
    if len(_ALNUM.findall(texto)) < MIN_CARACTERES:
        texto, conf = "", None
    dados = {"largura": sonda.largura, "altura": sonda.altura, "escala": escala, "palavras": n}
    if bruto and bruto != texto:
        dados["texto_bruto"] = bruto[:20000]
    return Leitura(texto, conf, dados, round(time.monotonic() - t0, 2))


# ─── PDF ─────────────────────────────────────────────────────────────────────


def paginas_pdf(caminho: str) -> int | None:
    try:
        out = _rodar([_programa("pdfinfo", "poppler-utils"), caminho], timeout=60)
    except RuntimeError:
        return None
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    return int(m.group(1)) if m else None


def texto_pdf(
    caminho: str, idiomas: str, *, max_paginas_ocr: int = 20, threads_unica: bool = False, senha: str | None = None
) -> Leitura:
    """Texto de cada página (pdftotext -layout); páginas sem texto (escaneadas) passam pelo OCR. ``senha``: a senha
    de usuário, quando o PDF é protegido e ela já é conhecida (midia.protecao) — sem ela, um PDF protegido levanta
    ``RuntimeError`` com "Incorrect password" na mensagem (do poppler)."""
    t0 = time.monotonic()
    # A senha achada pode ser a de dono (muito boleto usa o CPF como uma e outra coisa como a outra): o poppler só a
    # aceita em -opw. Vai nas duas; ele tenta a de dono e depois a de usuário.
    upw = ["-opw", senha, "-upw", senha] if senha else []
    bruto = _rodar(
        [_programa("pdftotext", "poppler-utils"), "-layout", "-enc", "UTF-8", *upw, caminho, "-"], timeout=300
    )
    paginas = bruto.split("\f")
    if paginas and not paginas[-1].strip():
        paginas.pop()
    ocr_pags, sem_ocr, confs = [], [], []
    for i, pag in enumerate(paginas):
        if len(_ALNUM.findall(pag)) >= PDF_MIN_CARACTERES:
            continue
        if len(ocr_pags) >= max_paginas_ocr:
            sem_ocr.append(i + 1)
            continue
        with tempfile.TemporaryDirectory(prefix="kinsight-pdf-") as tmp:
            base = str(Path(tmp) / "p")
            _rodar(
                [
                    _programa("pdftoppm", "poppler-utils"),
                    "-r",
                    str(PDF_DPI),
                    "-gray",
                    "-png",
                    *upw,
                    "-f",
                    str(i + 1),
                    "-l",
                    str(i + 1),
                    "-singlefile",
                    caminho,
                    base,
                ],
                timeout=300,
            )
            lido = ocr(base + ".png", Sonda("imagem", 10_000, 10_000), idiomas, threads_unica=threads_unica)
        paginas[i] = lido.texto
        ocr_pags.append(i + 1)
        if lido.confianca is not None:
            confs.append(lido.confianca)
    partes = [
        f"[página {i + 1}]\n{p.strip()}" if len(paginas) > 1 else p.strip() for i, p in enumerate(paginas) if p.strip()
    ]
    texto = "\n\n".join(partes).strip()
    if len(_ALNUM.findall(texto)) < MIN_CARACTERES:
        texto = ""
    dados: dict = {"paginas": len(paginas)}
    if ocr_pags:
        dados["paginas_ocr"] = ocr_pags
    if sem_ocr:
        dados["paginas_sem_ocr"] = sem_ocr
    conf = round(sum(confs) / len(confs), 4) if confs and len(ocr_pags) == len(paginas) else None
    return Leitura(texto, conf, dados, round(time.monotonic() - t0, 2))


# ─── Imagem para o modelo de visão ───────────────────────────────────────────


def jpeg_reduzido(caminho: str, lado_max: int = 1280) -> bytes:
    """JPEG com o maior lado limitado (o modelo não ganha nada com mais; a GPU agradece)."""
    filtro = (
        f"scale='if(gt(iw,ih),min(iw,{lado_max}),-2)':'if(gt(iw,ih),-2,min(ih,{lado_max}))':flags=lanczos,"
        "format=yuvj420p"
    )
    return _rodar(
        [
            _programa("ffmpeg", "ffmpeg"),
            "-v",
            "error",
            "-i",
            caminho,
            "-vf",
            filtro,
            "-frames:v",
            "1",
            "-q:v",
            "3",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-",
        ],
        timeout=120,
        texto=False,
    )


# ─── Quadros de vídeo (para o modelo de visão) ───────────────────────────────

QUADROS_MAX = 6  # quadros por vídeo enviados ao modelo
QUADROS_AMOSTRAS = 240  # quadros decodificados (baixa resolução) para escolher os que vão ao modelo
QUADROS_FPS_MAX = 4.0
QUADROS_REPETIDO = 0.25  # distância (8×8 normalizado) abaixo da qual o quadro repete um já escolhido
QUADROS_LADO = 1280  # maior lado do quadro guardado
_AMOSTRA = 160  # amostras em 160×160 cinza


@dataclass
class Quadro:
    tempo: float  # segundos desde o início do vídeo
    caminho: Path
    sha256: str
    nitidez: float


def _amostras(caminho: str, duracao: float | None) -> tuple[list, float]:
    """Quadros do vídeo em 160×160 cinza (numpy), a ``fps`` fixos; devolve (quadros, fps)."""
    import numpy as np

    fps = min(QUADROS_FPS_MAX, max(0.2, QUADROS_AMOSTRAS / max(duracao or 1.0, 1.0)))
    raw = _rodar(
        [
            _programa("ffmpeg", "ffmpeg"),
            "-v",
            "error",
            "-i",
            caminho,
            "-an",
            "-vf",
            f"fps={fps:.4f},scale={_AMOSTRA}:{_AMOSTRA},format=gray",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=600,
        texto=False,
    )
    tam = _AMOSTRA * _AMOSTRA
    n = len(raw) // tam
    arr = np.frombuffer(raw[: n * tam], dtype=np.uint8).reshape(n, _AMOSTRA, _AMOSTRA)
    return list(arr), fps


def _nitidez(q) -> float:
    """Variância do laplaciano: quadro tremido ou fora de foco dá valor baixo."""
    import numpy as np

    f = q.astype(np.float32)
    lap = f[1:-1, :-2] + f[1:-1, 2:] + f[:-2, 1:-1] + f[2:, 1:-1] - 4 * f[1:-1, 1:-1]
    return float(lap.var())


def _assinatura(q):
    """8×8 com brilho e contraste normalizados (a exposição automática do celular não conta como mudança)."""
    k = _AMOSTRA // 8
    m = q.reshape(8, k, 8, k).astype("float32").mean(axis=(1, 3))
    return (m - m.mean()) / (m.std() + 1e-6)


def escolher_quadros(amostras: list, fps: float, maximo: int = QUADROS_MAX) -> list[tuple[float, float]]:
    """(tempo, nitidez) dos quadros escolhidos. O vídeo é dividido em ``maximo`` trechos iguais e de cada um
    fica o quadro mais nítido (vídeo de celular na mão quase nunca tem corte de cena limpo); quadros quase
    idênticos a um já escolhido são descartados."""
    import numpy as np

    n = len(amostras)
    if not n:
        return []
    out, assin = [], []
    for k in range(min(maximo, n)):
        trecho = range(round(k * n / min(maximo, n)), round((k + 1) * n / min(maximo, n)))
        nota, i = max((_nitidez(amostras[j]), j) for j in trecho)
        a = _assinatura(amostras[i])
        if any(float(np.abs(a - b).mean()) < QUADROS_REPETIDO for b in assin):
            continue
        assin.append(a)
        out.append((round(i / fps, 2), round(nota, 1)))
    return out


_JFIF = b"\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"


def com_jfif(jpeg: bytes) -> bytes:
    """JPEG com o cabeçalho JFIF logo após o SOI (o ffmpeg não grava; o Word e o python-docx exigem)."""
    if jpeg[:2] != b"\xff\xd8" or jpeg[2:4] in (b"\xff\xe0", b"\xff\xe1"):
        return jpeg
    return jpeg[:2] + _JFIF + jpeg[2:]


def quadros_video(caminho: str, sonda: Sonda, destino: Path, maximo: int = QUADROS_MAX) -> list[Quadro]:
    """Escolhe os quadros e grava cada um em JPEG (maior lado ≤ 1280) em ``destino`` (q_<segundos>.jpg)."""
    from kinsight.ingest import sha256_arquivo

    amostras, fps = _amostras(caminho, sonda.duracao)
    escolha = escolher_quadros(amostras, fps, maximo)
    destino.mkdir(parents=True, exist_ok=True)
    filtro = (
        f"scale='if(gt(iw,ih),min(iw,{QUADROS_LADO}),-2)':'if(gt(iw,ih),-2,min(ih,{QUADROS_LADO}))'"
        ":flags=lanczos,format=yuvj420p"
    )
    out = []
    for tempo, nota in escolha:
        p = destino / f"q_{tempo:09.2f}.jpg"
        _rodar(
            [
                _programa("ffmpeg", "ffmpeg"),
                "-v",
                "error",
                "-y",
                "-ss",
                f"{tempo:.2f}",
                "-i",
                caminho,
                "-frames:v",
                "1",
                "-vf",
                filtro,
                "-flags",
                "+bitexact",
                "-q:v",
                "3",
                str(p),
            ],
            timeout=120,
        )
        if p.is_file():
            p.write_bytes(com_jfif(p.read_bytes()))
            out.append(Quadro(tempo, p, sha256_arquivo(p).lower(), nota))
    return out
