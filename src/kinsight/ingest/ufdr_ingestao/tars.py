"""Ingestão UFDR: cópia dos arquivos do relatório para o caso, inclusive de dentro dos .tar (backup do iCloud)."""

from __future__ import annotations

import hashlib
import shutil
import tarfile
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from kinsight.ingest.ufdr import (
    Arquivo,
    Relatorio,
    vincular_tars,
)


class Tars:
    """Conteúdo dos arquivos .tar do UFDR (backup do WhatsApp no iCloud, no iPhone).

    Na primeira leitura, o tar é copiado do UFDR para uma pasta temporária ao lado da pasta de mídia, conferido
    pelo SHA-256 do relatório, e os arquivos são lidos de lá. ``fechar()`` apaga a pasta temporária.
    """

    def __init__(self, zf: zipfile.ZipFile, tars: dict[str, Arquivo], pasta_midia: Path | None):
        self.zf, self.tars, self.pasta_midia = zf, tars, pasta_midia
        self.abertos: dict[str, tarfile.TarFile | None] = {}
        self.conferidos: dict[str, int | None] = {}  # membro do tar → hash do tar confere com o relatório
        self.tmp: Path | None = None

    def abrir(self, membro: str) -> tarfile.TarFile | None:
        if membro in self.abertos:
            return self.abertos[membro]
        t = None
        if self.pasta_midia is not None and membro in self.tars:
            if self.tmp is None:
                self.pasta_midia.parent.mkdir(parents=True, exist_ok=True)
                self.tmp = Path(tempfile.mkdtemp(prefix=".tar-", dir=self.pasta_midia.parent))
            destino = self.tmp / f"{len(self.abertos)}.tar"
            h = hashlib.sha256()
            with self.zf.open(membro) as src, open(destino, "wb") as dst:
                while bloco := src.read(1 << 20):
                    h.update(bloco)
                    dst.write(bloco)
            ref = self.tars[membro].sha256
            self.conferidos[membro] = int(h.hexdigest().upper() == ref) if ref else None
            try:
                t = tarfile.open(destino)  # noqa: SIM115 — fica aberto até fechar()
            except tarfile.TarError:
                t = None
        self.abertos[membro] = t
        return t

    def copiar(self, a: Arquivo, pasta: Path, *, calcular_md5: bool = False) -> tuple[str | None, int | None]:
        """(arquivo local, hash_ok). Sem hash do arquivo no relatório, vale o do tar (conferido) e o SHA-256
        calculado aqui fica em ``a.sha256``, para casar conteúdo igual."""
        t = self.abrir(a.tar) if a.tar else None
        if t is None or not a.no_tar:
            return None, None
        info = _membro_tar(t, a.no_tar)
        # O backup do WhatsApp guarda conteúdo repetido uma vez só: os outros caminhos são hard links para ele (o
        # destino vem sem a "/" inicial dos nomes, e o tarfile não o acha sozinho).
        for _ in range(5):
            if info is None or not info.islnk():
                break
            info = _membro_tar(t, info.linkname)
        src = t.extractfile(info) if info is not None and info.isfile() else None
        if src is None:
            return None, None
        destino = pasta / a.tar / a.no_tar
        if not _dentro(destino, pasta):
            return None, None
        destino.parent.mkdir(parents=True, exist_ok=True)
        h_sha = hashlib.sha256()
        h_md5 = hashlib.md5(usedforsecurity=False) if calcular_md5 and not a.md5 else None
        with src, open(destino, "wb") as dst:
            while bloco := src.read(1 << 20):
                h_sha.update(bloco)
                if h_md5 is not None:
                    h_md5.update(bloco)
                dst.write(bloco)
        calc = h_sha.hexdigest().upper()
        if h_md5 is not None:
            a.md5 = h_md5.hexdigest().upper()
        if a.sha256:
            ok = int(calc == a.sha256)
        else:
            a.sha256 = calc
            ok = self.conferidos.get(a.tar)
        return str(destino.resolve()), ok

    def fechar(self) -> None:
        for t in self.abertos.values():
            if t is not None:
                t.close()
        self.abertos.clear()
        if self.tmp is not None:
            shutil.rmtree(self.tmp, ignore_errors=True)
            self.tmp = None


def _membro_tar(t: tarfile.TarFile, nome: str) -> tarfile.TarInfo | None:
    base = nome.lstrip("./")
    for n in (base, "/" + base, "./" + base):
        try:
            return t.getmember(n)
        except KeyError:
            continue
    return None


def _dentro(destino: Path, pasta: Path) -> bool:
    """O caminho vem do relatório ou do tar, que podem ser forjados: nada se grava fora da pasta do caso."""
    return destino.resolve().is_relative_to(pasta.resolve())


def copiar_do_zip(
    zf: zipfile.ZipFile,
    a: Arquivo,
    pasta: Path,
    tars: Tars | None = None,
    *,
    calcular_md5: bool = False,
) -> tuple[str | None, int | None]:
    """Copia o membro do UFDR para ``pasta/<membro>`` conferindo o SHA-256 do relatório: (arquivo local, hash_ok).
    Quando o relatório não traz SHA-256, guarda o hash calculado em ``a.sha256`` e mantém ``hash_ok`` como ``None``.
    Com ``calcular_md5``, preenche ``a.md5`` na mesma passada quando ausente.
    Conteúdo só dentro de um tar: lido pelo ``tars``."""
    if a.tar:
        return tars.copiar(a, pasta, calcular_md5=calcular_md5) if tars is not None else (None, None)
    if not a.local:
        return None, None
    destino = pasta / a.local
    if not _dentro(destino, pasta):
        return None, None
    destino.parent.mkdir(parents=True, exist_ok=True)
    h_sha = hashlib.sha256()
    h_md5 = hashlib.md5(usedforsecurity=False) if calcular_md5 and not a.md5 else None
    try:
        with zf.open(a.local) as src, open(destino, "wb") as dst:
            while bloco := src.read(1 << 20):
                h_sha.update(bloco)
                if h_md5 is not None:
                    h_md5.update(bloco)
                dst.write(bloco)
    except KeyError:
        return None, None
    calc = h_sha.hexdigest().upper()
    if h_md5 is not None:
        a.md5 = h_md5.hexdigest().upper()
    if a.sha256:
        ok: int | None = int(calc == a.sha256)
    else:
        a.sha256 = calc
        ok = None
    return str(destino.resolve()), ok


@contextmanager
def _fechando(tars: Tars) -> Iterator[Tars]:
    try:
        yield tars
    finally:
        tars.fechar()


@contextmanager
def conteudo_tars(zf: zipfile.ZipFile, rel: Relatorio, pasta_midia: Path | None) -> Iterator[Tars]:
    """Leitor do conteúdo dos .tar do UFDR, para quem relê o relatório fora da importação (fecha ao sair)."""
    with _fechando(Tars(zf, vincular_tars(rel, set(zf.namelist())), pasta_midia)) as t:
        yield t
