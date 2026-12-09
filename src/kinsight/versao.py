"""Versão completa do código em execução: número + commit (ex.: "0.2.0 (fdf6b11)").

Vai em tudo que fica registrado (relatório, manifestos, execuções), para saber exatamente
qual código gerou cada produto. "+modificado" indica mudanças em src/ ainda não commitadas.
Sem git (instalação a partir de pacote), fica só o número — ou o commit gravado na imagem Docker (KINSIGHT_COMMIT).

Calculada uma vez, ao importar: é o código carregado neste processo, mesmo que o
repositório mude depois (um `git pull` com o servidor rodando não muda o que ele executa).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from kinsight import DESENVOLVEDOR, EMAIL_DESENVOLVEDOR, __version__

_PACOTE = Path(__file__).resolve().parent


def _git(*args: str, cwd: Path | None = None) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=cwd or _PACOTE, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def commit() -> str | None:
    """Commit curto do código, com "+modificado" se src/ tiver mudanças não commitadas. Fora de um repositório
    (contêiner Docker), o gravado na imagem por docker/construir.sh em KINSIGHT_COMMIT."""
    raiz = _git("rev-parse", "--show-toplevel")
    if not raiz or (Path(raiz) / "src" / "kinsight").resolve() != _PACOTE:
        return os.environ.get("KINSIGHT_COMMIT") or None  # pacote instalado fora de um repositório do kinsight
    sha = _git("rev-parse", "--short=7", "HEAD")
    if not sha:
        return None
    sujo = _git("status", "--porcelain", "--", "src", "pyproject.toml", cwd=Path(raiz))
    return f"{sha}+modificado" if sujo else sha


COMMIT = commit()
VERSAO_COMPLETA = f"{__version__} ({COMMIT})" if COMMIT else __version__
CREDITO = f"kinsight {VERSAO_COMPLETA} · desenvolvido por {DESENVOLVEDOR} <{EMAIL_DESENVOLVEDOR}>"
