"""O que o cartão de um grupo de zips (Apple e Google) diz sobre o disco. Só olha tamanhos, sem SHA-256."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterable, Mapping


def pasta_mais_comum(pastas: list[str]) -> str | None:
    return max(sorted(set(pastas)), key=pastas.count) if pastas else None


def indisponiveis(zips: Iterable[Mapping]) -> int:
    """Zips ausentes ou com tamanho diferente do cadastrado."""
    n = 0
    for z in zips:
        try:
            n += z["tamanho"] is not None and os.path.getsize(z["zip_caminho"]) != z["tamanho"]
        except OSError:
            n += 1
    return int(n)


def livre(pasta: str | None) -> int | None:
    try:
        return shutil.disk_usage(pasta).free if pasta else None
    except OSError:
        return None
