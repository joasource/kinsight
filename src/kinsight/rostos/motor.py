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
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import numpy as np

from kinsight.config import Rostos as CfgRostos
from kinsight.midia.motores import _programa, _rodar, com_jfif, sondar

DET_LADO = 640
NMS = 0.4
VETOR_LADO = 112
RECORTE_LADO = 256  # maior lado do recorte guardado
RECORTE_MARGEM = 1.6  # o recorte pega a caixa ampliada (cabelo, queixo, um pouco do fundo)

# Posição dos 5 pontos (olho direito, olho esquerdo, nariz, canto direito e esquerdo da boca, do ponto de vista
# de quem olha a foto) no rosto alinhado 112×112 do ArcFace.
ARCFACE_PONTOS = np.array(
    [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]],
    dtype=np.float32,
)

# Qualidade (calibrável): rosto "bom" é grande, nítido, de frente; "ruim" não entra no agrupamento.
BOM_PX, MEDIO_PX = 80, 40
BOM_DET, MEDIO_DET = 0.7, 0.55
BOM_NITIDEZ, MEDIO_NITIDEZ = 60.0, 20.0
BOM_YAW, MEDIO_YAW = 0.25, 0.5  # desvio do nariz em relação ao meio dos olhos (÷ distância entre olhos)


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


def ler_quadros(caminho: str | Path, cfg: CfgRostos):
    """Quadros RGB do vídeo a ``cfg.video_fps`` (menos, se passar de ``cfg.video_max_quadros``): gera
    (segundos, imagem)."""
    s = sondar(str(caminho))
    if s.tipo != "video" or not s.largura or not s.altura:
        return
    fps = cfg.video_fps
    if s.duracao and s.duracao * fps > cfg.video_max_quadros:
        fps = cfg.video_max_quadros / s.duracao
    w, h = _dimensoes(s.largura, s.altura, min(cfg.lado_max, 1280))
    proc = subprocess.Popen(
        [
            _programa("ffmpeg", "ffmpeg"),
            "-v",
            "error",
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
    tam, i = w * h * 3, 0
    try:
        while True:
            raw = proc.stdout.read(tam)
            if len(raw) < tam:
                break
            # o filtro fps põe o quadro n no instante n/fps (arredondado ao quadro de origem mais próximo)
            yield round(i / fps, 2), np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3)
            i += 1
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


def _amostrar(img: np.ndarray, m: np.ndarray, largura: int, altura: int) -> np.ndarray:
    """Aplica a transformação afim ``m`` (2×3, da imagem de origem para a de saída) com interpolação bilinear;
    fora da imagem, preto."""
    a = np.vstack([m, [0, 0, 1]]).astype(np.float64)
    inv = np.linalg.inv(a)[:2]
    ys, xs = np.mgrid[0:altura, 0:largura].astype(np.float64)
    sx = inv[0, 0] * xs + inv[0, 1] * ys + inv[0, 2]
    sy = inv[1, 0] * xs + inv[1, 1] * ys + inv[1, 2]
    h, w = img.shape[:2]
    x0, y0 = np.floor(sx).astype(np.int64), np.floor(sy).astype(np.int64)
    fx, fy = (sx - x0)[..., None], (sy - y0)[..., None]
    dentro = (sx >= 0) & (sy >= 0) & (sx <= w - 1) & (sy <= h - 1)
    x0c, y0c = np.clip(x0, 0, w - 1), np.clip(y0, 0, h - 1)
    x1c, y1c = np.clip(x0 + 1, 0, w - 1), np.clip(y0 + 1, 0, h - 1)
    fx, fy = fx.astype(np.float32), fy.astype(np.float32)
    # só os pixels amostrados viram float (a imagem inteira pode ter milhões)
    out = (
        img[y0c, x0c] * ((1 - fx) * (1 - fy))
        + img[y0c, x1c] * (fx * (1 - fy))
        + img[y1c, x0c] * ((1 - fx) * fy)
        + img[y1c, x1c] * (fx * fy)
    )
    out[~dentro] = 0
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def _redimensionar(img: np.ndarray, f: float, largura: int, altura: int) -> np.ndarray:
    """Escala ``f`` a partir do canto (linhas, depois colunas; bilinear, como ``_amostrar`` com matriz de escala),
    numa tela ``largura`` × ``altura`` com o resto preto. Bem mais barato que ``_amostrar`` em imagem grande."""
    h, w = img.shape[:2]
    nh, nw = min(altura, round(h * f)), min(largura, round(w * f))

    def eixo(n: int, tam: int):
        s = np.arange(n, dtype=np.float64) / f
        i0 = np.clip(np.floor(s).astype(np.int64), 0, tam - 1)
        return i0, np.clip(i0 + 1, 0, tam - 1), (s - np.floor(s)).astype(np.float32)

    y0, y1, fy = eixo(nh, h)
    x0, x1, fx = eixo(nw, w)
    linhas = img[y0] * (1 - fy)[:, None, None] + img[y1] * fy[:, None, None]
    tela = np.zeros((altura, largura, img.shape[2]), dtype=np.uint8)
    tela[:nh, :nw] = np.clip(
        linhas[:, x0] * (1 - fx)[None, :, None] + linhas[:, x1] * fx[None, :, None] + 0.5, 0, 255
    ).astype(np.uint8)
    return tela


def _semelhanca(origem: np.ndarray, destino: np.ndarray) -> np.ndarray:
    """Transformação de semelhança (escala, rotação, translação) que leva ``origem`` a ``destino`` (Umeyama)."""
    n = origem.shape[0]
    mo, md = origem.mean(0), destino.mean(0)
    o, d = origem - mo, destino - md
    cov = d.T @ o / n
    u, s, vt = np.linalg.svd(cov)
    sinal = np.eye(2)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        sinal[1, 1] = -1
    r = u @ sinal @ vt
    escala = np.trace(np.diag(s) @ sinal) / max((o**2).sum() / n, 1e-12)
    t = md - escala * r @ mo
    return np.hstack([escala * r, t[:, None]])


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


@dataclass
class Rosto:
    caixa: tuple[float, float, float, float]  # x1, y1, x2, y2 em pixels da imagem lida
    pontos: np.ndarray  # 5×2
    det: float  # confiança da detecção
    largura_img: int
    altura_img: int
    vetor: np.ndarray | None = None  # float32, norma 1
    nitidez: float | None = None
    yaw: float | None = None
    pitch: float | None = None
    alinhado: np.ndarray | None = field(default=None, repr=False)  # 112×112 RGB

    @property
    def lado_px(self) -> float:
        x1, y1, x2, y2 = self.caixa
        return min(x2 - x1, y2 - y1)

    @property
    def caixa_rel(self) -> list[float]:
        """Caixa em fração da imagem (independe da resolução lida)."""
        x1, y1, x2, y2 = self.caixa
        return [
            round(max(0.0, x1) / self.largura_img, 4),
            round(max(0.0, y1) / self.altura_img, 4),
            round(min(self.largura_img, x2) / self.largura_img, 4),
            round(min(self.altura_img, y2) / self.altura_img, 4),
        ]

    @property
    def qualidade(self) -> str:
        """boa | media | ruim (ver as constantes ``BOM_*``/``MEDIO_*``)."""
        nit, yaw = self.nitidez or 0.0, abs(self.yaw or 0.0)
        if self.lado_px >= BOM_PX and self.det >= BOM_DET and nit >= BOM_NITIDEZ and yaw <= BOM_YAW:
            return "boa"
        if self.lado_px >= MEDIO_PX and self.det >= MEDIO_DET and nit >= MEDIO_NITIDEZ and yaw <= MEDIO_YAW:
            return "media"
        return "ruim"

    @property
    def nota(self) -> float:
        """Para escolher o melhor quadro de uma trilha ou a capa de um grupo."""
        return (
            self.det
            * min(self.lado_px, 160)
            / 160
            * min(self.nitidez or 0, 150)
            / 150
            * max(0.0, 1 - abs(self.yaw or 0))
        )

    def motivos(self) -> list[str]:
        """Por que a qualidade não é boa (para mostrar ao analista)."""
        m = []
        if self.lado_px < BOM_PX:
            m.append("pequeno")
        if (self.nitidez or 0) < BOM_NITIDEZ:
            m.append("borrado")
        if abs(self.yaw or 0) > BOM_YAW:
            m.append("de lado")
        if self.det < BOM_DET:
            m.append("pouco nítido como rosto")
        return m


def _pose(p: np.ndarray) -> tuple[float, float]:
    """Desvio aproximado do rosto pelos pontos: yaw (−esquerda, +direita) e pitch, em fração da distância entre
    os olhos. Não é ângulo; serve para separar rosto de frente de rosto de lado."""
    olho = (p[0] + p[1]) / 2
    dist = max(float(np.linalg.norm(p[1] - p[0])), 1e-6)
    eixo = (p[1] - p[0]) / dist
    normal = np.array([-eixo[1], eixo[0]])
    v = p[2] - olho
    yaw = float(v @ eixo) / dist
    boca = (p[3] + p[4]) / 2
    pitch = float((v @ normal) / max(float((boca - olho) @ normal), 1e-6)) - 0.55
    return round(yaw, 3), round(pitch, 3)


def _nitidez(img: np.ndarray) -> float:
    g = img.astype(np.float32).mean(axis=2)
    lap = g[1:-1, :-2] + g[1:-1, 2:] + g[:-2, 1:-1] + g[2:, 1:-1] - 4 * g[1:-1, 1:-1]
    return round(float(lap.var()), 1)


def _nms(caixas: np.ndarray, notas: np.ndarray, limiar: float) -> list[int]:
    ordem = notas.argsort()[::-1]
    fica = []
    area = (caixas[:, 2] - caixas[:, 0]) * (caixas[:, 3] - caixas[:, 1])
    while ordem.size:
        i = ordem[0]
        fica.append(int(i))
        xx1 = np.maximum(caixas[i, 0], caixas[ordem[1:], 0])
        yy1 = np.maximum(caixas[i, 1], caixas[ordem[1:], 1])
        xx2 = np.minimum(caixas[i, 2], caixas[ordem[1:], 2])
        yy2 = np.minimum(caixas[i, 3], caixas[ordem[1:], 3])
        inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
        iou = inter / (area[i] + area[ordem[1:]] - inter + 1e-9)
        ordem = ordem[1:][iou <= limiar]
    return fica


@cache
def _ancoras(altura: int, largura: int, passo: int) -> np.ndarray:
    ys, xs = np.mgrid[0:altura, 0:largura]
    c = (np.stack([xs, ys], axis=-1).reshape(-1, 2) * passo).astype(np.float32)
    return np.repeat(c, 2, axis=0)  # 2 âncoras por posição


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


class Motor:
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

    # detecção

    def detectar(self, img: np.ndarray) -> list[Rosto]:
        h, w = img.shape[:2]
        f = DET_LADO / max(h, w)
        entrada = _redimensionar(img, f, DET_LADO, DET_LADO) if f != 1 or h != w else img
        blob = ((entrada.astype(np.float32) - 127.5) / 128.0).transpose(2, 0, 1)[None]
        saidas = self.det.run(None, {self._det_in: blob})
        caixas, notas, pontos = [], [], []
        for k, passo in enumerate((8, 16, 32)):
            nota = saidas[k][:, 0]
            dist = saidas[k + 3] * passo
            kps = saidas[k + 6] * passo
            anc = _ancoras(DET_LADO // passo, DET_LADO // passo, passo)
            sel = np.where(nota >= self.cfg.det_limiar)[0]
            if not sel.size:
                continue
            a, d, kp = anc[sel], dist[sel], kps[sel].reshape(-1, 5, 2)
            caixas.append(np.stack([a[:, 0] - d[:, 0], a[:, 1] - d[:, 1], a[:, 0] + d[:, 2], a[:, 1] + d[:, 3]], 1))
            pontos.append(a[:, None, :] + kp)
            notas.append(nota[sel])
        if not caixas:
            return []
        cx, nt, pt = np.concatenate(caixas) / f, np.concatenate(notas), np.concatenate(pontos) / f
        out = []
        for i in _nms(cx, nt, NMS):
            r = Rosto(tuple(float(v) for v in cx[i]), pt[i].astype(np.float32), round(float(nt[i]), 4), w, h)
            if r.lado_px < self.cfg.min_px:
                continue
            r.yaw, r.pitch = _pose(r.pontos)
            out.append(r)
        return sorted(out, key=lambda r: (r.caixa[0], r.caixa[1]))

    # vetor

    def alinhar(self, img: np.ndarray, r: Rosto) -> np.ndarray:
        return _amostrar(
            img, _semelhanca(r.pontos.astype(np.float64), ARCFACE_PONTOS.astype(np.float64)), VETOR_LADO, VETOR_LADO
        )

    def vetorizar(self, img: np.ndarray, rostos: list[Rosto]) -> list[Rosto]:
        if not rostos:
            return rostos
        for r in rostos:
            r.alinhado = self.alinhar(img, r)
            r.nitidez = _nitidez(r.alinhado)
        lote = np.stack([(r.alinhado.astype(np.float32) - 127.5) / 127.5 for r in rostos]).transpose(0, 3, 1, 2)
        vets = []
        for i in range(len(rostos)):  # o modelo exportado aceita lote, mas a saída declarada é [1, 512]
            vets.append(self.vet.run(None, {self._vet_in: lote[i : i + 1]})[0][0])
        v = np.asarray(vets, dtype=np.float32)
        v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
        for r, x in zip(rostos, v, strict=True):
            r.vetor = x
        return rostos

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


def trilhas_video(motor: Motor, caminho: str | Path, *, max_lacuna_s: float = 3.0) -> tuple[list[Trilha], int]:
    """Rostos de um vídeo agrupados em trilhas: cada rosto de um quadro continua a trilha mais parecida que
    apareceu há até ``max_lacuna_s`` segundos (semelhança ≥ ``trilha_limiar``), ou abre outra. Devolve
    (trilhas, quadros examinados)."""
    trilhas: list[Trilha] = []
    n = 0
    for t, img in ler_quadros(caminho, motor.cfg):
        n += 1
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
    return trilhas, n
