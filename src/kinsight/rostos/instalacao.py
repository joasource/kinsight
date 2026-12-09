"""Preparo do exame de rostos: baixa os modelos (conferidos pelo SHA-256) e, se pedido, troca o onnxruntime da CPU
pelo da GPU.

Os modelos vêm do pacote ``buffalo_l`` do InsightFace (v0.7). Só o detector e o vetor são guardados; o modelo de idade e
gênero e os de pontos do rosto ficam de fora (o kinsight não estima idade, gênero nem etnia).

A troca do onnxruntime precisa de um passo explícito: o faster-whisper depende do ``onnxruntime`` (CPU), e o
``onnxruntime-gpu`` ocupa o mesmo módulo — os dois não podem ficar instalados juntos. O da GPU também roda na CPU, então
o Whisper continua funcionando.
"""

from __future__ import annotations

import contextlib
import hashlib
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Callable
from importlib import metadata
from pathlib import Path

URL_BUFFALO_L = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
# SHA-256 dos arquivos do buffalo_l v0.7 (conferidos na primeira instalação, 2026-10-02).
MODELOS = {
    "det_10g.onnx": "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
    "w600k_r50.onnx": "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43",
}


def _sha(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def situacao_modelos(pasta: Path) -> dict[str, str]:
    """Para cada modelo: ok | ausente | divergente (SHA-256 diferente do esperado)."""
    out = {}
    for nome, sha in MODELOS.items():
        p = pasta / nome
        out[nome] = "ausente" if not p.is_file() else ("ok" if _sha(p) == sha else "divergente")
    return out


def baixar_modelos(
    pasta: Path,
    *,
    url: str = URL_BUFFALO_L,
    forcar: bool = False,
    progresso: Callable[[int, int | None], None] | None = None,
) -> dict[str, str]:
    """Baixa o buffalo_l, extrai só o detector e o vetor para ``pasta`` e confere o SHA-256 de cada um. Modelos que
    já estão lá e conferem não são baixados de novo (salvo ``forcar``). Devolve a situação final."""
    import httpx

    pasta.mkdir(parents=True, exist_ok=True)
    antes = situacao_modelos(pasta)
    if not forcar and all(v == "ok" for v in antes.values()):
        return antes
    with tempfile.TemporaryDirectory(dir=pasta) as tmp:
        zip_path = Path(tmp) / "buffalo_l.zip"
        with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0) or None
            feito = 0
            with open(zip_path, "wb") as f:
                for parte in r.iter_bytes(1 << 20):
                    f.write(parte)
                    feito += len(parte)
                    if progresso:
                        progresso(feito, total)
        with zipfile.ZipFile(zip_path) as z:
            membros = {Path(n).name: n for n in z.namelist()}
            for nome, sha in MODELOS.items():
                if nome not in membros:
                    raise RuntimeError(f"{nome} não está no pacote baixado de {url}.")
                destino_tmp = Path(tmp) / nome
                with z.open(membros[nome]) as src, open(destino_tmp, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                if _sha(destino_tmp) != sha:
                    raise RuntimeError(f"{nome}: o SHA-256 não confere com o esperado ({sha}). Nada foi trocado.")
                destino_tmp.replace(pasta / nome)
    return situacao_modelos(pasta)


# ─── onnxruntime: CPU → GPU ──────────────────────────────────────────────────


def onnxruntime_instalado() -> dict:
    """Qual pacote do onnxruntime está instalado e se o motor de rostos enxerga a GPU."""
    from importlib import metadata

    pacotes = {}
    for nome in ("onnxruntime", "onnxruntime-gpu"):
        with contextlib.suppress(metadata.PackageNotFoundError):
            pacotes[nome] = metadata.version(nome)
    provedores: list[str] = []
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            "import kinsight.rostos.motor as m; m._carregar_cuda(); "
            "import onnxruntime as o; print(','.join(o.get_available_providers()))",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if r.returncode == 0:
        provedores = r.stdout.strip().splitlines()[-1].split(",") if r.stdout.strip() else []
    return {"pacotes": pacotes, "provedores": provedores, "gpu": "CUDAExecutionProvider" in provedores}


def servidor_no_ar(host: str, porta: int) -> bool:
    alvo = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((alvo, porta)) == 0


def curand_instalado() -> bool:
    """Algum pacote ``nvidia-curand*`` do pip (o nome varia com a versão do CUDA)."""
    return any((d.metadata["Name"] or "").lower().startswith("nvidia-curand") for d in metadata.distributions())


def trocar_para_gpu(versao: str | None = None, *, pip: Callable[[list[str]], None] | None = None) -> None:
    """Troca o ``onnxruntime`` pelo ``onnxruntime-gpu`` (mesma versão do instalado, se não for dada). Só deve rodar
    com o ``kinsight servir`` parado (o Whisper usa o onnxruntime para detectar a fala)."""

    def _pip(args: list[str]) -> None:
        subprocess.run([sys.executable, "-m", "pip", *args], check=True)

    rodar = pip or _pip
    # O provedor CUDA do onnxruntime precisa da libcurand, que o PyTorch com CUDA 13 deixou de instalar
    # (máquina nova, T1000: rostos caíam para a CPU com "libcurand.so.10: cannot open shared object file").
    if not curand_instalado():
        rodar(["install", "nvidia-curand"])
    inst = onnxruntime_instalado()["pacotes"]
    if "onnxruntime-gpu" in inst and "onnxruntime" not in inst:
        return
    alvo = versao or inst.get("onnxruntime") or inst.get("onnxruntime-gpu")
    if "onnxruntime" in inst:
        rodar(["uninstall", "-y", "onnxruntime"])
    # com os dois instalados, a desinstalação do de CPU apaga arquivos do módulo comum: reinstala o da GPU inteiro
    extra = ["--force-reinstall", "--no-deps"] if "onnxruntime-gpu" in inst else []
    rodar(["install", *extra, f"onnxruntime-gpu=={alvo}" if alvo else "onnxruntime-gpu"])


# ─── Avisos (Central de processamento e início do servir) ────────────────────


def ha_gpu_nvidia() -> bool:
    """A máquina tem placa NVIDIA com driver carregado (sem carregar o PyTorch nem o CUDA)."""
    return Path("/proc/driver/nvidia/version").exists() or bool(shutil.which("nvidia-smi"))


def pacotes_onnxruntime() -> dict[str, str]:
    """Pacotes do onnxruntime instalados (só os metadados: rápido)."""
    from importlib import metadata

    out = {}
    for nome in ("onnxruntime", "onnxruntime-gpu"):
        with contextlib.suppress(metadata.PackageNotFoundError):
            out[nome] = metadata.version(nome)
    return out


def avisos(cfg) -> list[dict]:
    """O que impede ou atrasa o exame de rostos, com o comando que resolve. ``cfg``: Config do kinsight."""
    out = []
    pasta = cfg.resolve(cfg.rostos.dir_modelos)
    faltam = [n for n in (cfg.rostos.detector, cfg.rostos.vetor) if not (pasta / n).is_file()]
    if faltam:
        out.append(
            {
                "tipo": "modelos",
                "mensagem": f"Modelos de rosto não baixados ({', '.join(faltam)}): a detecção de rostos não roda.",
                "comando": "kinsight rostos preparar --gpu",
            }
        )
    pac = pacotes_onnxruntime()
    if cfg.rostos.device.startswith("cuda") and ha_gpu_nvidia():
        if not pac:
            out.append(
                {
                    "tipo": "onnxruntime",
                    "mensagem": "onnxruntime não instalado: a detecção de rostos não roda.",
                    "comando": "kinsight rostos preparar --gpu",
                }
            )
        elif "onnxruntime-gpu" not in pac or "onnxruntime" in pac:
            out.append(
                {
                    "tipo": "gpu",
                    "mensagem": "Há GPU, mas o onnxruntime instalado é o da CPU (o pip o põe de "
                    "volta ao atualizar as dependências): os rostos são examinados ~25× mais devagar.",
                    "comando": "kinsight rostos preparar --gpu  (com o kinsight servir parado)",
                }
            )
    return out
