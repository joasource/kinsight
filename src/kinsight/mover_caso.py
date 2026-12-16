"""Mover a pasta de um caso para outro disco (ex.: do HD externo para o SSD).

O caso continua o mesmo (identificador, acessos, histórico): a pasta é copiada para o destino com cada
arquivo conferido por SHA-256 depois de gravado, os bancos são copiados de forma consistente (API de
backup do SQLite), os caminhos gravados no banco são ajustados para a pasta nova e o registro do caso
passa a apontar para ela. A pasta antiga só é apagada se pedido, e só depois de tudo conferido.

Durante a cópia o caso fica bloqueado neste processo (``caso_bloqueado``: ``abrir_caso`` recusa), para nada
ser gravado na pasta antiga depois de copiada.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path

from kinsight.casos import ARQUIVO_DB, Caso, CasoErro, ler_config, salvar_config
from kinsight.db import connect

ADMIN_DB = "admin.db"
BANCOS = (ARQUIVO_DB, ADMIN_DB)
BLOCO = 4 * 1024 * 1024
FOLGA = 200 * 1024 * 1024  # espaço livre que sobra no destino depois da cópia


def _e_banco(p: Path, origem: Path) -> bool:
    """Bancos (e os -wal/-shm/-journal deles) na raiz do caso: vão pela API de backup, não por cópia."""
    return p.parent == origem and any(p.name == b or p.name.startswith(b + "-") for b in BANCOS)


def _arquivos(origem: Path) -> list[Path]:
    return sorted(p for p in origem.rglob("*") if (p.is_file() or p.is_symlink()) and not _e_banco(p, origem))


def destino_de(caso: Caso, pasta_mae: str | Path) -> Path:
    mae = Path(pasta_mae).expanduser()
    if not mae.is_absolute():
        raise CasoErro("Escolha a pasta de destino pelo caminho completo (ex.: /dados/casos).")
    return mae.resolve() / caso.pasta.name


def conferir(inst: sqlite3.Connection, caso: Caso, destino: Path) -> list[str]:
    """Motivos que impedem mover o caso para ``destino`` (vazio = pode)."""
    origem = caso.pasta.resolve()
    if not origem.is_dir():
        return [f"A pasta atual do caso não está acessível: {origem}"]
    if destino == origem:
        return ["O caso já está nesta pasta."]
    if destino.is_relative_to(origem) or origem.is_relative_to(destino):
        return ["A pasta nova não pode ficar dentro da atual (nem o contrário)."]
    if not destino.parent.is_dir():
        return [f"Pasta inexistente: {destino.parent}"]
    if destino.exists() and (not destino.is_dir() or any(destino.iterdir())):
        return [f"Já existe {destino} e não está vazia. Escolha outra pasta."]
    if inst.execute("SELECT 1 FROM casos WHERE pasta = ? AND id <> ?", (str(destino), caso.id)).fetchone():
        return [f"Esta pasta já pertence a outro caso: {destino}"]
    if not os.access(destino.parent, os.W_OK):
        return [f"O servidor não tem permissão para gravar em {destino.parent}"]
    return []


def previa(inst: sqlite3.Connection, caso: Caso, destino: Path) -> dict:
    """Tamanho do caso, espaço livre no destino e o que impede a mudança."""
    problemas = conferir(inst, caso, destino)
    arquivos, total = 0, 0
    if caso.pasta.is_dir():
        for p in [*_arquivos(caso.pasta), *(caso.pasta / b for b in BANCOS)]:
            if p.is_file() and not p.is_symlink():
                arquivos += 1
                total += p.stat().st_size
    livre = shutil.disk_usage(destino.parent).free if destino.parent.is_dir() else 0
    if destino.parent.is_dir() and livre < total + FOLGA:
        problemas.append(
            f"Espaço insuficiente no destino: o caso ocupa {total / 1e9:.1f} GB e há {livre / 1e9:.1f} GB livres."
        )
    return {
        "origem": str(caso.pasta),
        "destino": str(destino),
        "arquivos": arquivos,
        "bytes": total,
        "livre": livre,
        "problemas": problemas,
    }


def _copiar_conferindo(de: Path, para: Path, progresso: Callable[[int], None]) -> str:
    """Copia com SHA-256 da origem e relê o destino do disco (sem o cache) para conferir. Devolve o SHA-256."""
    h = hashlib.sha256()
    with open(de, "rb") as f, open(para, "xb") as g:
        while bloco := f.read(BLOCO):
            h.update(bloco)
            g.write(bloco)
            progresso(len(bloco))
        g.flush()
        os.fsync(g.fileno())
        with contextlib.suppress(AttributeError, OSError):
            os.posix_fadvise(g.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    h2 = hashlib.sha256()
    with open(para, "rb") as g:
        while bloco := g.read(BLOCO):
            h2.update(bloco)
    if h.digest() != h2.digest():
        raise OSError(f"A cópia de {de.name} não confere com o original (SHA-256 diferente).")
    with contextlib.suppress(OSError):  # disco de outro dono nega o utime; o conteúdo já foi conferido
        shutil.copystat(de, para)
    return h.hexdigest()


def _copiar_banco(de: Path, para: Path) -> None:
    src = sqlite3.connect(f"file:{de}?mode=ro", uri=True)
    dst = sqlite3.connect(para)
    try:
        src.backup(dst)
        if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise OSError(f"A cópia de {de.name} não passou na verificação do SQLite.")
    finally:
        dst.close()
        src.close()


def mover(
    inst: sqlite3.Connection,
    conn: sqlite3.Connection,
    caso: Caso,
    destino: Path,
    *,
    etapa: Callable[..., None],
    progresso: Callable[[int, int, str], None],
    cancelado: Callable[[], None],
) -> dict:
    """Copia a pasta, confere, ajusta os caminhos e troca o registro do caso. Não apaga a pasta antiga.

    ``conn``: conexão do caso (a da tarefa); recebe commit antes da cópia dos bancos. Em falha ou
    cancelamento, o que foi criado no destino é apagado e o caso continua na pasta antiga."""
    from kinsight.export.pacote_caso import ajustar_pasta

    origem = caso.pasta.resolve()
    if problemas := previa(inst, caso, destino)["problemas"]:
        raise CasoErro(" ".join(problemas))
    arquivos = _arquivos(origem)
    total = sum(p.stat().st_size for p in arquivos if not p.is_symlink())
    criou = not destino.exists()
    destino.mkdir(mode=0o700, exist_ok=True)
    try:
        mb = max(1, total // 1_000_000)
        etapa("Copiando e conferindo os arquivos (MB)", mb)
        feito = 0

        def andou(n: int) -> None:
            nonlocal feito
            feito += n
            progresso(min(mb, feito // 1_000_000), mb, f"{feito / 1e9:.2f} de {total / 1e9:.2f} GB")

        for p in arquivos:
            cancelado()
            alvo = destino / p.relative_to(origem)
            alvo.parent.mkdir(parents=True, exist_ok=True)
            if p.is_symlink():
                alvo.symlink_to(os.readlink(p))
            else:
                _copiar_conferindo(p, alvo, andou)
        for d in sorted(x for x in origem.rglob("*") if x.is_dir() and not x.is_symlink()):
            with contextlib.suppress(OSError):
                shutil.copystat(d, destino / d.relative_to(origem))

        etapa("Copiando os bancos")
        cancelado()
        if conn.in_transaction:
            conn.commit()
        for b in BANCOS:
            if (origem / b).is_file():
                _copiar_banco(origem / b, destino / b)

        etapa("Ajustando os caminhos")
        nova = connect(destino / ARQUIVO_DB)
        try:
            n = ajustar_pasta(nova, destino)
            cc = ler_config(nova, caso.nome)
            if cc.pasta_saida and Path(cc.pasta_saida).is_relative_to(origem):
                cc.pasta_saida = str(destino / Path(cc.pasta_saida).relative_to(origem))
                salvar_config(nova, cc)
        finally:
            nova.close()
    except BaseException:
        if criou:
            shutil.rmtree(destino, ignore_errors=True)
        else:
            for p in list(destino.iterdir()):
                if p.is_dir() and not p.is_symlink():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    p.unlink(missing_ok=True)
        raise
    inst.execute("UPDATE casos SET pasta = ? WHERE id = ?", (str(destino), caso.id))
    inst.commit()
    copiados = len(arquivos) + sum((destino / b).is_file() for b in BANCOS)
    return {"origem": str(origem), "destino": str(destino), "arquivos": copiados, "bytes": total, "caminhos": n}
