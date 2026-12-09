"""HEIC/HEIF do iPhone e do iCloud em JPEG, sob demanda.

Todo o pipeline de imagem (ffprobe, OCR, visão, rostos, miniatura) passa pelo ffmpeg, e o ffmpeg 6 do Ubuntu 24.04 não
abre o HEIC do iPhone (imagem em grade de blocos HEVC; só o ffmpeg 7.1 em diante). O ``pillow-heif`` traz a libheif
dentro da roda. O original nunca é tocado: o JPEG é uma cópia de leitura, guardada em ``<caso>/cache_anexos/heic/``
pelo SHA-256 do conteúdo (a mesma foto em duas fontes converte uma vez), recriável a qualquer momento e fora do pacote
do caso, do backup e da custódia. A prova é o HEIC."""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

# Marcas da caixa ``ftyp`` que identificam uma imagem HEIF/HEIC (a extensão não vale: o iCloud às vezes entrega o
# HEIC como .jpg e o .heic às vezes é JPEG).
MARCAS_HEIF = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
LADO_MAX = 4096  # o suficiente para OCR e rostos, bem abaixo do tamanho original
QUALIDADE = 90
LIMITE_BYTES = 256 * 1024 * 1024  # HEIC maior que isso não é foto: não se carrega inteiro na memória
PASTA = "heic"


class HeicIlegivel(OSError):
    """O HEIC não pôde ser convertido (corrompido, grande demais ou sem o decodificador)."""


def limite_cache_bytes() -> int:
    try:
        return int(os.environ.get("KINSIGHT_HEIC_CACHE_MB", "2048")) * 1024 * 1024
    except ValueError:
        return 2048 * 1024 * 1024


def decodificador_disponivel() -> bool:
    try:
        import pillow_heif  # noqa: F401
    except ImportError:
        return False
    return True


def eh_heif(cabeca: bytes) -> bool:
    """``cabeca``: os primeiros 12 bytes do arquivo."""
    return len(cabeca) >= 12 and cabeca[4:8] == b"ftyp" and cabeca[8:12] in MARCAS_HEIF


def _jpeg(dados: bytes) -> bytes:
    try:
        import pillow_heif
        from PIL import Image, ImageOps

        pillow_heif.register_heif_opener()
        with Image.open(io.BytesIO(dados)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((LADO_MAX, LADO_MAX))
            saida = io.BytesIO()
            im.save(saida, "JPEG", quality=QUALIDADE)
            return saida.getvalue()
    except ImportError as e:
        raise HeicIlegivel("HEIC ilegível: falta o decodificador (pip install pillow-heif)") from e
    except Exception as e:
        raise HeicIlegivel(f"HEIC ilegível: {type(e).__name__}: {e}") from e


def _aparar(pasta: Path, limite: int) -> None:
    """LRU por tamanho: apaga os JPEGs mais antigos (pelo último acesso) até caber no limite."""
    try:
        arqs = [(p.stat(), p) for p in pasta.glob("*.jpg")]
    except OSError:
        return
    total = sum(s.st_size for s, _ in arqs)
    for s, p in sorted(arqs, key=lambda x: (x[0].st_mtime, x[1].name)):
        if total <= limite:
            break
        with contextlib.suppress(OSError):
            p.unlink()
            total -= s.st_size


def converter(origem: BinaryIO, cache: str | os.PathLike | None) -> tuple[bytes, Path | None] | None:
    """(bytes do JPEG, caminho dele no cache) se o conteúdo for HEIF; ``None`` se não for (quem chama segue com o
    original). Sem ``cache`` o caminho vem ``None``."""
    if not eh_heif(origem.read(12)):
        return None
    origem.seek(0)
    dados = origem.read(LIMITE_BYTES + 1)
    if len(dados) > LIMITE_BYTES:
        raise HeicIlegivel("HEIC ilegível: grande demais")
    if cache is None:
        return _jpeg(dados), None
    destino = Path(cache) / PASTA / f"{hashlib.sha256(dados).hexdigest()}.jpg"
    if destino.is_file():
        with contextlib.suppress(OSError):
            destino.touch()  # marca o uso (LRU)
        return destino.read_bytes(), destino
    jpg = _jpeg(dados)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(f".{destino.stem}-{os.getpid()}-{id(dados)}.tmp")
    try:
        tmp.write_bytes(jpg)
        os.replace(tmp, destino)
    finally:
        tmp.unlink(missing_ok=True)
    _aparar(destino.parent, limite_cache_bytes())
    return jpg, destino


@contextlib.contextmanager
def caminho_legivel(origem: BinaryIO, cache: str | os.PathLike | None) -> Iterator[Path | None]:
    """Caminho de um JPEG com o conteúdo se for HEIF (a cópia do cache fica; sem cache, é temporária e some ao
    sair); ``None`` se o conteúdo não for HEIF."""
    r = converter(origem, cache)
    if r is None:
        yield None
        return
    jpg, destino = r
    if destino is not None:
        yield destino
        return
    fd, tmp = tempfile.mkstemp(suffix=".jpg", prefix="heic-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(jpg)
        yield Path(tmp)
    finally:
        Path(tmp).unlink(missing_ok=True)
