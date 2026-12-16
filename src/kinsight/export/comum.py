"""O que as entregas geradas em pasta (relatório, pacote do leitor e Caso portátil) têm em comum: achar as já
geradas no caso, localizar uma pelo nome e zipá-la."""

from __future__ import annotations

import contextlib
import json
import shutil
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

from kinsight.ingest import sha256_arquivo


def copiar_arquivo(origem: str | Path, destino: str | Path) -> None:
    """Como o ``shutil.copy2``, mas a data e as permissões são só tentadas: num disco montado com outro dono (drive do
    Windows no WSL sem ``uid=``) dá para gravar e o ``utime`` é negado, o que derrubava a entrega no meio. A integridade
    é conferida pelo SHA-256, não pela data. Erro ao copiar o conteúdo continua subindo."""
    shutil.copyfile(origem, destino)
    with contextlib.suppress(OSError):
        shutil.copystat(origem, destino)


def copiar_arvore(origem: Path, destino: Path) -> None:
    """``shutil.copytree`` com ``copiar_arquivo``; o copytree ajusta também a data das pastas, sem como desligar."""
    destino.mkdir(parents=True)
    for p in sorted(origem.iterdir()):
        if p.is_dir():
            copiar_arvore(p, destino / p.name)
        else:
            copiar_arquivo(p, destino / p.name)


def entregas_geradas(base: Path, prefixo: str) -> Iterator[tuple[Path, dict, dict]]:
    """Mais recentes primeiro: ``(pasta, manifesto, campos que as três listas mostram)``. Pasta sem manifesto
    legível não é entrega."""
    if not base.is_dir():
        return
    for p in sorted(base.glob(f"{prefixo}*"), reverse=True):
        man = p / "manifesto.json"
        if not p.is_dir() or not man.is_file():
            continue
        try:
            m = json.loads(man.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        yield (
            p,
            m,
            {
                "nome": p.name,
                "gerado_em": m.get("gerado_em"),
                "gerado_por": m.get("gerado_por"),
                "conteudo": m.get("conteudo"),
                "manifesto_sha256": sha256_arquivo(man),
            },
        )


def localizar_entrega(base: Path, nome: str, prefixo: str) -> Path:
    """A pasta de uma entrega pelo nome, sem aceitar caminho: nada fora da pasta de saída do caso."""
    if not nome.startswith(prefixo) or "/" in nome or "\\" in nome or ".." in nome:
        raise KeyError("Pacote não encontrado.")
    pasta = (base / nome).resolve()
    if base.resolve() not in pasta.parents or not (pasta / "manifesto.json").is_file():
        raise KeyError("Pacote não encontrado.")
    return pasta


def zipar_pasta(pasta: Path, destino: Path, ordem: Callable[[Path], object] | None = None) -> Path:
    """ZIP (sem compressão: as mídias já são comprimidas) com a pasta do pacote dentro."""
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_STORED) as z:
        for p in sorted(pasta.rglob("*"), key=ordem):
            if p.is_file():
                z.write(p, f"{pasta.name}/{p.relative_to(pasta).as_posix()}")
    return destino
