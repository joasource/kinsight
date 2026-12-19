"""Motor de rostos: detecção (SCRFD), pontos do rosto, qualidade, recorte e vetor (ArcFace), tudo local.

Os modelos são os ONNX do pacote ``buffalo_l`` do InsightFace (``det_10g.onnx`` e ``w600k_r50.onnx``),
rodados com o onnxruntime (GPU se houver o ``onnxruntime-gpu``; senão CPU). A imagem é lida pelo ffmpeg,
como no resto do kinsight; redimensionamento e alinhamento são feitos aqui, em numpy, sem OpenCV.

Licença: os modelos pré-treinados do InsightFace são distribuídos para uso não comercial / pesquisa. O uso
em investigação por órgão público deve ser conferido pelo órgão.

Atenção: o vetor serve para **aproximar** rostos parecidos (pista para orientar a análise). Não é perícia
de comparação facial.
"""

from __future__ import annotations

import contextlib
import hashlib
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import numpy as np

from kinsight.config import Rostos as CfgRostos
from kinsight.log import logger
from kinsight.midia.motores import _programa, _rodar, com_jfif, sondar
from kinsight.rostos.nucleo import (  # noqa: F401 - reexportados: o resto do kinsight importa daqui
    ARCFACE_PONTOS,
    BOM_DET,
    BOM_NITIDEZ,
    BOM_PX,
    BOM_YAW,
    DET_LADO,
    MEDIO_DET,
    MEDIO_NITIDEZ,
    MEDIO_PX,
    MEDIO_YAW,
    NMS,
    VETOR_LADO,
    Nucleo,
    Rosto,
    _amostrar,
    _ancoras,
    _nitidez,
    _nms,
    _pose,
    _redimensionar,
    _semelhanca,
)

RECORTE_LADO = 256  # maior lado do recorte guardado
RECORTE_MARGEM = 1.6  # o recorte pega a caixa ampliada (cabelo, queixo, um pouco do fundo)

log = logger(__name__)

# None: ainda não testou CUDA neste processo; True: já decodificou; False: indisponível (vai direto na CPU).
_hwaccel_cuda: bool | None = None

# ─── Imagem ──────────────────────────────────────────────────────────────────


def _dimensoes(largura: int, altura: int, lado_max: int) -> tuple[int, int]:
    f = min(1.0, lado_max / max(largura, altura))
    return max(2, round(largura * f / 2) * 2), max(2, round(altura * f / 2) * 2)


def ler_imagem(caminho: str | Path, lado_max: int = 1920) -> np.ndarray:
    """Imagem RGB (altura × largura × 3, uint8) com o maior lado limitado a ``lado_max``."""
    s = sondar(str(caminho))
    if s.tipo != "imagem" or not s.largura or not s.altura:
        raise ValueError(f"não é imagem legível ({s.tipo})")
    w, h = _dimensoes(s.largura, s.altura, lado_max)
    raw = _rodar(
        [
            _programa("ffmpeg", "ffmpeg"),
            "-v",
            "error",
            "-i",
            str(caminho),
            "-frames:v",
            "1",
            "-vf",
            f"scale={w}:{h}:flags=area,format=rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=120,
        texto=False,
    )
    if len(raw) < w * h * 3:
        raise ValueError("imagem truncada")
    return np.frombuffer(raw[: w * h * 3], dtype=np.uint8).reshape(h, w, 3)


def _ler_quadros_ffmpeg(
    caminho: str | Path,
    fps: float,
    w: int,
    h: int,
    *,
    hwaccel: tuple[str, ...] | list[str] = (),
    pular: int = 0,
    estado: dict[str, int | None] | None = None,
):
    """Lê quadros RGB de ``caminho`` via ffmpeg; preenche ``estado`` com ``lidos`` e ``rc`` ao encerrar."""
    proc = subprocess.Popen(
        [
            _programa("ffmpeg", "ffmpeg"),
            "-v",
            "error",
            *hwaccel,
            "-i",
            str(caminho),
            "-an",
            "-vf",
            f"fps={fps:.5f},scale={w}:{h}:flags=area,format=rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    tam, i, eof = w * h * 3, 0, False
    try:
        while True:
            raw = proc.stdout.read(tam)
            if len(raw) < tam:
                eof = True
                break
            if i >= pular:
                # o filtro fps põe o quadro n no instante n/fps (arredondado ao quadro de origem mais próximo)
                yield round(i / fps, 2), np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3)
            i += 1
    finally:
        proc.stdout.close()
        if eof:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        else:
            proc.kill()
            proc.wait()
        if estado is not None:
            estado["lidos"] = i
            estado["rc"] = proc.returncode


def ler_quadros(caminho: str | Path, cfg: CfgRostos):
    """Quadros RGB do vídeo a ``cfg.video_fps`` (menos, se passar de ``cfg.video_max_quadros``): gera
    (segundos, imagem). Tenta decodificar via ``-hwaccel cuda`` quando ``cfg.device`` é CUDA, com recuo
    automático para CPU sem duplicar nem perder quadros."""
    global _hwaccel_cuda
    s = sondar(str(caminho))
    if s.tipo != "video" or not s.largura or not s.altura:
        return
    fps = cfg.video_fps
    if s.duracao and s.duracao * fps > cfg.video_max_quadros:
        fps = cfg.video_max_quadros / s.duracao
    w, h = _dimensoes(s.largura, s.altura, min(cfg.lado_max, 1280))
    if cfg.device.startswith("cuda") and _hwaccel_cuda is not False:
        dev = cfg.device.split(":")[1] if ":" in cfg.device else "0"
        st: dict[str, int | None] = {"lidos": 0, "rc": None}
        yield from _ler_quadros_ffmpeg(
            caminho, fps, w, h, hwaccel=("-hwaccel", "cuda", "-hwaccel_device", dev), estado=st
        )
        lidos = st["lidos"] or 0
        if st["rc"] == 0:
            if lidos > 0:
                _hwaccel_cuda = True
            return
        st_cpu: dict[str, int | None] = {"lidos": 0, "rc": None}
        yield from _ler_quadros_ffmpeg(caminho, fps, w, h, pular=lidos, estado=st_cpu)
        lidos_cpu = st_cpu["lidos"] or 0
        if lidos == 0 and lidos_cpu > 0 and _hwaccel_cuda is None:
            _hwaccel_cuda = False
            log.info("Decodificação de vídeo por hardware (CUDA) indisponível; usando CPU.")
        if lidos == 0 and lidos_cpu == 0 and st_cpu["rc"] != 0:
            raise ValueError("vídeo ilegível")
        return
    st_cpu = {"lidos": 0, "rc": None}
    yield from _ler_quadros_ffmpeg(caminho, fps, w, h, estado=st_cpu)
    if (st_cpu["lidos"] or 0) == 0 and st_cpu["rc"] != 0:
        raise ValueError("vídeo ilegível")


def jpeg(img: np.ndarray, destino: Path) -> str:
    """Grava a imagem RGB em JPEG (com JFIF, para o Word) e devolve o SHA-256 (minúsculas, como nas extrações)."""
    h, w = img.shape[:2]
    dados = _rodar(
        [
            _programa("ffmpeg", "ffmpeg"),
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{w}x{h}",
            "-i",
            "-",
            "-vf",
            "format=yuvj420p",
            "-flags",
            "+bitexact",
            "-q:v",
            "3",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-",
        ],
        timeout=60,
        texto=False,
        entrada=np.ascontiguousarray(img).tobytes(),
    )
    dados = com_jfif(dados)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(dados)
    return hashlib.sha256(dados).hexdigest()


# ─── Rosto ───────────────────────────────────────────────────────────────────


def similaridade(a: np.ndarray, b: np.ndarray) -> np.ndarray | float:
    """Cosseno entre vetores de norma 1 (aceita matrizes)."""
    return a @ b.T


# ─── Motor ───────────────────────────────────────────────────────────────────


class FaltaModelo(RuntimeError):
    """Arquivo de modelo ausente (mensagem com onde baixar)."""


@cache
def _sha_modelo(caminho: str) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def _carregar_cuda() -> None:
    """O onnxruntime-gpu procura as bibliotecas do CUDA no sistema; as que vêm com o PyTorch (pacotes nvidia-* do
    pip) só ficam visíveis depois que o PyTorch é carregado. As que o PyTorch não usa (libcurand, com o CUDA 13) o
    próprio onnxruntime carrega dos pacotes nvidia-* (``preload_dlls``)."""
    with contextlib.suppress(ImportError):
        import torch  # noqa: F401
    with contextlib.suppress(Exception):  # onnxruntime antigo (sem preload_dlls) ou só o da CPU: segue como antes
        import onnxruntime as ort

        ort.preload_dlls(directory="")


class Motor(Nucleo):
    """Detector + vetor. Carregar é caro (centenas de MB): crie um e reaproveite."""

    def __init__(self, cfg: CfgRostos, base: Path = Path(".")):
        import onnxruntime as ort

        self.cfg = cfg
        d = cfg.dir_modelos if cfg.dir_modelos.is_absolute() else (base / cfg.dir_modelos)
        self.arq_det, self.arq_vet = d / cfg.detector, d / cfg.vetor
        for p in (self.arq_det, self.arq_vet):
            if not p.is_file():
                raise FaltaModelo(
                    f"modelo {p} não encontrado. Baixe o buffalo_l do InsightFace "
                    "(github.com/deepinsight/insightface/releases, v0.7) e deixe nesta pasta só "
                    f"{cfg.detector} e {cfg.vetor}."
                )
        # O onnxruntime 1.23+ avisa "No registered plugin EP device found for 'CUDAExecutionProvider'" ao procurar
        # um EP de plugin antes do CUDA embutido, que é o usado: aviso sem efeito, que parecia dizer "sem GPU".
        ort.set_default_logger_severity(3)
        disp = ort.get_available_providers()
        if cfg.device.startswith("cuda") and "CUDAExecutionProvider" in disp:
            _carregar_cuda()
            dev = cfg.device.split(":")[1] if ":" in cfg.device else "0"
            prov = [("CUDAExecutionProvider", {"device_id": int(dev)}), "CPUExecutionProvider"]
            self.dispositivo = cfg.device
        else:
            prov = ["CPUExecutionProvider"]
            self.dispositivo = "cpu"
        opc = ort.SessionOptions()
        opc.log_severity_level = 3
        if cfg.threads:
            opc.intra_op_num_threads = cfg.threads
            opc.inter_op_num_threads = 1
        self.det = ort.InferenceSession(str(self.arq_det), opc, providers=prov)
        self.vet = ort.InferenceSession(str(self.arq_vet), opc, providers=prov)
        if "CUDAExecutionProvider" not in self.det.get_providers():
            self.dispositivo = "cpu"  # o CUDA não subiu (driver, bibliotecas): o log diz onde rodou de fato
        self._det_in = self.det.get_inputs()[0].name
        self._vet_in = self.vet.get_inputs()[0].name

    @property
    def versao(self) -> str:
        """Proveniência: motor, modelos (SHA-256 abreviado) e onde rodou não muda o vetor."""
        return (
            f"insightface:{self.cfg.detector.removesuffix('.onnx')}@{_sha_modelo(str(self.arq_det))[:8]}"
            f"+{self.cfg.vetor.removesuffix('.onnx')}@{_sha_modelo(str(self.arq_vet))[:8]}"
        )

    def rostos(self, img: np.ndarray) -> list[Rosto]:
        return self.vetorizar(img, self.detectar(img))

    @staticmethod
    def recorte(img: np.ndarray, r: Rosto) -> np.ndarray:
        """Recorte quadrado em volta do rosto (caixa ampliada), maior lado ≤ 256."""
        x1, y1, x2, y2 = r.caixa
        cx, cy, lado = (x1 + x2) / 2, (y1 + y2) / 2, max(x2 - x1, y2 - y1) * RECORTE_MARGEM
        saida = int(min(RECORTE_LADO, max(32, round(lado))))
        f = saida / lado
        m = np.array([[f, 0, saida / 2 - f * cx], [0, f, saida / 2 - f * cy]], dtype=np.float64)
        return _amostrar(img, m, saida, saida)


# ─── Vídeo: trilhas ──────────────────────────────────────────────────────────


@dataclass
class Trilha:
    """O mesmo rosto em quadros seguidos do vídeo. Fica o melhor quadro (``rosto``, ``tempo``, ``imagem``)."""

    rosto: Rosto
    tempo: float
    imagem: np.ndarray = field(repr=False)
    inicio: float = 0.0
    fim: float = 0.0
    n_quadros: int = 1
    _soma: np.ndarray | None = field(default=None, repr=False)
    _ultimo: np.ndarray | None = field(default=None, repr=False)

    def centro(self) -> np.ndarray:
        v = self._soma if self._soma is not None else self.rosto.vetor
        return v / max(float(np.linalg.norm(v)), 1e-12)


def trilhas_video(
    motor: Motor,
    caminho: str | Path,
    *,
    max_lacuna_s: float = 3.0,
    ao_quadro: Callable[[int], None] | None = None,
) -> tuple[list[Trilha], int]:
    """Rostos de um vídeo agrupados em trilhas: cada rosto de um quadro continua a trilha mais parecida que
    apareceu há até ``max_lacuna_s`` segundos (semelhança ≥ ``trilha_limiar``), ou abre outra. Devolve
    (trilhas, quadros examinados)."""
    trilhas: list[Trilha] = []
    n = 0
    quadros = ler_quadros(caminho, motor.cfg)
    try:
        for t, img in quadros:
            n += 1
            if ao_quadro:
                ao_quadro(n)
            ativos = [tr for tr in trilhas if t - tr.fim <= max_lacuna_s]
            usados: set[int] = set()
            for r in motor.rostos(img):
                melhor, sim = None, motor.cfg.trilha_limiar
                for i, tr in enumerate(ativos):
                    if i in usados:
                        continue
                    s = float(r.vetor @ tr._ultimo)
                    if s >= sim:
                        melhor, sim = i, s
                if melhor is None:
                    soma = r.vetor.copy() if r.qualidade != "ruim" else None
                    trilhas.append(Trilha(r, t, img.copy(), t, t, 1, soma, r.vetor))
                    continue
                usados.add(melhor)
                tr = ativos[melhor]
                tr.fim, tr.n_quadros, tr._ultimo = t, tr.n_quadros + 1, r.vetor
                if r.qualidade != "ruim":
                    tr._soma = r.vetor.copy() if tr._soma is None else tr._soma + r.vetor
                if r.nota > tr.rosto.nota:
                    tr.rosto, tr.tempo, tr.imagem = r, t, img.copy()
    finally:
        if hasattr(quadros, "close"):
            quadros.close()
    return trilhas, n
