"""Arquivos derivados na pasta do caso: quadros dos vídeos, capas dos PDFs e miniaturas da galeria."""

from __future__ import annotations

import contextlib
import io
import os
import re
import sqlite3
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from kinsight.anexos_io import ArquivoIndisponivel, Origem, referencia, tem_arquivo_sql
from kinsight.midia import motores
from kinsight.midia.legivel import caminho_legivel
from kinsight.query import ativa

PASTA_QUADROS = Path("midia") / "quadros"  # dentro da pasta do caso (vai junto no pacote do caso)


def mmss(segundos: float) -> str:
    s = round(segundos)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def pasta_do_caso(conn: sqlite3.Connection) -> Path:
    from kinsight.db import caminho_do_banco

    p = caminho_do_banco(conn)
    if p is None:
        raise RuntimeError("Banco do caso sem arquivo: não há onde guardar os quadros.")
    return p.parent


def caminho_quadro(conn: sqlite3.Connection, relativo: str) -> Path | None:
    """Caminho absoluto de um quadro guardado (só dentro de midia/quadros do caso)."""
    base = (pasta_do_caso(conn) / PASTA_QUADROS).resolve()
    p = (pasta_do_caso(conn) / relativo).resolve()
    return p if p.is_relative_to(base) and p.is_file() else None


PASTA_CAPAS = Path("midia") / "capas"  # miniatura da 1ª página dos PDFs (refeita se apagada)
LADO_CAPA = 320
PASTA_MINIATURAS = Path("midia") / "miniaturas"  # miniaturas da galeria (refeitas se apagadas)
LADO_MINIATURA = 256


def chave_do_arquivo(sha256: str | None, anexo_id: int) -> str:
    """Nome do derivado: pelo conteúdo (o mesmo arquivo em vários itens vale uma vez); sem hash, pelo anexo."""
    return re.sub(r"[^0-9a-f]", "", (sha256 or "").lower())[:32] or f"anexo{anexo_id}"


def _destino(base: Path, pasta: Path, chave: str) -> Path:
    return base / pasta / chave[:2] / f"{chave}.jpg"


def _eh_pdf(origem: Origem) -> bool | None:
    """Pela assinatura; None se o arquivo não está acessível."""
    try:
        with origem.abrir() as f:
            return f.read(5).startswith(b"%PDF")
    except ArquivoIndisponivel:
        return None


@contextlib.contextmanager
def _arquivo_da_imagem(origem: Origem, guardar_heic: bool) -> Iterator[Path]:
    """Arquivo que o ffmpeg decodifica (HEIC vira JPEG). Sem ``guardar_heic``, a conversão é temporária e não ocupa o
    cache dos JPEG que o visualizador usa."""
    if not guardar_heic:
        with origem.abrir() as f, caminho_legivel(f, None) as jpg:
            if jpg is not None:
                yield jpg
                return
    with origem.caminho_real(guardar_heic) as p:
        yield p


def com_senha(base: Path, chave: str) -> bool:
    """O PDF já se mostrou protegido por senha (marcador ao lado de onde a capa ficaria; apagar faz tentar de novo)."""
    return _destino(base, PASTA_CAPAS, chave).with_suffix(".senha").is_file()


def _gerar_capa(origem: Origem, destino: Path) -> Path | None:
    marcador = destino.with_suffix(".senha")
    if marcador.is_file():  # sem a senha não há capa: não vale rodar o pdftoppm a cada vez que o item aparece
        return None
    destino.parent.mkdir(parents=True, exist_ok=True)
    base = destino.with_name(f".{destino.stem}-{time.monotonic_ns()}")  # nome único: dois pedidos ao mesmo tempo
    try:
        with origem.caminho_real() as arquivo:
            motores._rodar(
                [
                    motores._programa("pdftoppm", "poppler-utils"),
                    "-f",
                    "1",
                    "-l",
                    "1",
                    "-singlefile",
                    "-jpeg",
                    "-jpegopt",
                    "quality=80",
                    "-scale-to",
                    str(LADO_CAPA),
                    str(arquivo),
                    str(base),
                ],
                timeout=60,
            )
        Path(f"{base}.jpg").replace(destino)
    except (RuntimeError, OSError, motores.FaltaPrograma, subprocess.TimeoutExpired) as e:
        Path(f"{base}.jpg").unlink(missing_ok=True)
        if "Incorrect password" in str(e):  # mensagem do poppler; PDF só com senha de dono abre normalmente
            marcador.touch()
        return None
    return destino


def _webp_no_pillow(origem: Origem, destino: Path) -> bool:
    """O ffmpeg 6 do Ubuntu 24.04 não decodifica WebP animado (figurinha): o Pillow reduz o primeiro quadro."""
    try:
        from PIL import Image

        with origem.abrir() as f:
            cabeca = f.read(12)
            if cabeca[:4] != b"RIFF" or cabeca[8:] != b"WEBP":
                return False
            dados = cabeca + f.read()
        with Image.open(io.BytesIO(dados)) as im:
            quadro = im.convert("RGBA")
        fundo = Image.new("RGB", quadro.size, "white")
        fundo.paste(quadro, mask=quadro)
        fundo.thumbnail((LADO_MINIATURA, LADO_MINIATURA))
        fundo.save(destino, "JPEG", quality=85)
    except Exception:  # como em ``legivel``: o Pillow tem muitas formas de recusar um arquivo
        return False
    return True


def gerar_miniatura(origem: Origem, tipo: str, chave: str, base: Path, *, guardar_heic: bool = True) -> Path | None:
    """A parte que não toca no banco (pode rodar numa thread): ``origem`` já resolvida, ``base`` = pasta do caso."""
    pdf = _eh_pdf(origem)
    if pdf is None:
        return None
    destino = _destino(base, PASTA_CAPAS if pdf else PASTA_MINIATURAS, chave)
    if destino.is_file():
        return destino
    if pdf:
        return _gerar_capa(origem, destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temp = destino.with_name(f".{chave}-{time.monotonic_ns()}.jpg")  # nome único: dois pedidos ao mesmo tempo
    lado = LADO_MINIATURA
    filtro = f"scale='min({lado},iw)':'min({lado},ih)':force_original_aspect_ratio=decrease"
    if tipo == "video":
        filtro = f"thumbnail=30,{filtro}"  # quadro mais típico do começo (evita a tela preta do 1º quadro)
    try:
        with _arquivo_da_imagem(origem, guardar_heic) as arquivo:
            motores._rodar(
                [
                    motores._programa("ffmpeg", "ffmpeg"),
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    str(arquivo),
                    "-an",
                    "-vf",
                    f"{filtro},format=yuvj420p",
                    "-frames:v",
                    "1",
                    "-q:v",
                    "5",
                    str(temp),
                ],
                timeout=60,
            )
        if not temp.is_file() or temp.stat().st_size == 0:
            raise OSError("ffmpeg não gerou a miniatura")
        temp.replace(destino)
    except (RuntimeError, OSError, motores.FaltaPrograma, subprocess.TimeoutExpired):
        if not _webp_no_pillow(origem, temp):
            temp.unlink(missing_ok=True)
            return None
        temp.replace(destino)
    return destino


def capa_pdf(conn: sqlite3.Connection, anexo_id: int) -> Path | None:
    """Miniatura JPEG da primeira página do PDF do anexo (gerada uma vez e guardada); None se não for PDF."""
    r = conn.execute("SELECT sha256 FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
    if r is None:
        return None
    origem = referencia(conn, anexo_id)
    if not _eh_pdf(origem):
        return None
    destino = _destino(pasta_do_caso(conn), PASTA_CAPAS, chave_do_arquivo(r["sha256"], anexo_id))
    return destino if destino.is_file() else _gerar_capa(origem, destino)


def miniatura(conn: sqlite3.Connection, anexo_id: int) -> Path | None:
    """JPEG pequeno (lado maior até ``LADO_MINIATURA``) para a galeria: a foto reduzida, um quadro representativo do
    vídeo ou a capa do PDF. Gerado uma vez e guardado; None se não houver arquivo ou o ffmpeg não decodificar."""
    r = conn.execute("SELECT sha256, tipo FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
    if r is None:
        return None
    chave = chave_do_arquivo(r["sha256"], anexo_id)
    return gerar_miniatura(referencia(conn, anexo_id), r["tipo"], chave, pasta_do_caso(conn))


# ─── Miniaturas feitas antes (tarefa "preparar_miniaturas") ─────────────────


@dataclass(frozen=True)
class Pedido:
    anexo_id: int
    tipo: str
    chave: str
    fonte_id: int


def _midias_da_galeria(conn: sqlite3.Connection, fonte_id: int | None) -> list[tuple[Pedido, bool]]:
    """(pedido, é PDF) de cada anexo que a galeria mostra por miniatura, um por fonte e conteúdo, na ordem das partes
    (cada zip é lido em sequência). Ficam de fora o vídeo da Live Photo e as figurinhas (a galeria usa o arquivo)."""
    pdf = "(x.mime = 'application/pdf' OR lower(x.nome) LIKE '%.pdf')"
    linhas = conn.execute(
        f"SELECT x.id, x.tipo, x.sha256, a.fonte_id, coalesce({pdf}, 0) AS pdf "
        "FROM anexos x JOIN audios a ON a.id = x.audio_id "
        f"WHERE {ativa()} AND (? IS NULL OR a.fonte_id = ?) AND {tem_arquivo_sql('x')} "
        "AND x.tipo <> 'figurinha' AND a.tipo <> 'figurinha' AND coalesce(x.vinculo, '') <> 'live' "
        f"AND (x.tipo IN ('imagem', 'video') OR x.mime LIKE 'image/%' OR x.mime LIKE 'video/%' OR {pdf}) "
        "ORDER BY x.contentor_id, x.contentor_membro, x.contentor_offset, x.id",
        (fonte_id, fonte_id),
    )
    vistos: set[tuple[int, str]] = set()
    saida = []
    for r in linhas:
        p = Pedido(r["id"], r["tipo"], chave_do_arquivo(r["sha256"], r["id"]), r["fonte_id"])
        if (p.fonte_id, p.chave) not in vistos:
            vistos.add((p.fonte_id, p.chave))
            saida.append((p, bool(r["pdf"])))
    return saida


def _guardadas(base: Path, sufixo: str = ".jpg") -> set[str]:
    """Chaves que já têm arquivo na pasta (uma varredura, não um ``stat`` por anexo)."""
    out: set[str] = set()
    with contextlib.suppress(FileNotFoundError), os.scandir(base) as sub:
        for d in sub:
            if d.is_dir():
                with os.scandir(d) as arqs:
                    out.update(
                        a.name[: -len(sufixo)] for a in arqs if a.name.endswith(sufixo) and not a.name.startswith(".")
                    )
    return out


def _situadas(conn: sqlite3.Connection, fonte_id: int | None) -> Iterator[tuple[Pedido, str]]:
    """(pedido, situação): ``pronta``, ``senha`` (PDF protegido, não tem como fazer) ou ``falta``."""
    base = pasta_do_caso(conn)
    minis, capas = _guardadas(base / PASTA_MINIATURAS), _guardadas(base / PASTA_CAPAS)
    senhas = _guardadas(base / PASTA_CAPAS, ".senha")
    for p, pdf in _midias_da_galeria(conn, fonte_id):
        if p.chave in (capas if pdf else minis):
            yield p, "pronta"
        else:
            yield p, "senha" if pdf and p.chave in senhas else "falta"


def faltam_miniaturas(
    conn: sqlite3.Connection, fonte_id: int | None = None, fontes: list[int] | None = None
) -> tuple[list[Pedido], int, int]:
    """(as que faltam, uma por conteúdo; quantas já existem; quantos PDFs com senha)."""
    faltam: dict[str, Pedido] = {}
    outras: dict[str, set[str]] = {"pronta": set(), "senha": set()}
    for p, situacao in _situadas(conn, fonte_id):
        if fontes and p.fonte_id not in fontes:
            continue
        if situacao == "falta":
            faltam.setdefault(p.chave, p)
        else:
            outras[situacao].add(p.chave)
    return list(faltam.values()), len(outras["pronta"]), len(outras["senha"])


def situacao_miniaturas(conn: sqlite3.Connection) -> tuple[dict, dict[int, dict]]:
    """Contagens por conteúdo: do caso e de cada fonte (o conteúdo em duas fontes conta em cada uma)."""
    todas: dict[str, str] = {}
    fontes: dict[int, list[str]] = {}
    for p, situacao in _situadas(conn, None):
        todas[p.chave] = situacao
        fontes.setdefault(p.fonte_id, []).append(situacao)

    def contagem(situacoes: list[str]) -> dict:
        prontas, senha = situacoes.count("pronta"), situacoes.count("senha")
        return {
            "midias": len(situacoes),
            "prontas": prontas,
            "com_senha": senha,
            "pendentes": len(situacoes) - prontas - senha,
        }

    return contagem(list(todas.values())), {f: contagem(s) for f, s in sorted(fontes.items())}
