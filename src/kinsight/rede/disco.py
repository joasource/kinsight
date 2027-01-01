"""A rede montada guardada em disco: reabrir a página, mesmo depois de reiniciar, não monta de novo.

Fica em ``<dir_dados>/cache_rede/`` e **nunca na pasta do caso**: o formato é o ``pickle``, que executa código ao ser
lido, e a pasta de um caso pode vir de um pacote feito por terceiro. Vale enquanto o selo do caso (``rede_revisao``), o
recorte e a versão do programa forem os mesmos. É só um atalho: qualquer falha aqui faz montar de novo.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import pickle
import shutil
import tempfile
from pathlib import Path

from kinsight import versao
from kinsight.config import get_config

MAX_POR_CASO = 4
_log = logging.getLogger("kinsight.rede")


def _versao_do_codigo() -> str | None:
    """None quando não dá para saber qual código montou (sem commit ou com mudança não commitada): não guarda."""
    return versao.VERSAO_COMPLETA if versao.COMMIT and not versao.COMMIT.endswith("+modificado") else None


def _base() -> Path:
    return get_config().dir_dados / "cache_rede"


def _pasta(db_path: str | Path) -> Path:
    return _base() / hashlib.sha256(str(Path(db_path).resolve()).encode()).hexdigest()[:16]


def _arquivo(marca: tuple, recorte: tuple) -> Path | None:
    if not (codigo := _versao_do_codigo()):
        return None
    resumo = hashlib.sha256(repr((codigo, recorte)).encode()).hexdigest()[:20]
    return _pasta(marca[1]) / f"{marca[2]}-{resumo}.rede"


def ler(marca: tuple, recorte: tuple):
    """A rede guardada deste recorte com este selo, ou None."""
    try:
        arquivo = _arquivo(marca, recorte)
        if arquivo is None or not arquivo.is_file():
            return None
        with arquivo.open("rb") as f:
            r = pickle.load(f)
        r.guardar = (marca, recorte)
        return r
    except Exception:  # arquivo cortado, de outra versão das classes, sem permissão…
        _log.warning("rede guardada ilegível; montando de novo", exc_info=True)
        return None


def gravar(r, marca: tuple, recorte: tuple) -> None:
    """Guarda a rede, descarta as de selos antigos (o conteúdo delas não vale mais) e as de bancos que sumiram."""
    try:
        arquivo = _arquivo(marca, recorte)
        if arquivo is None:
            return
        pasta = arquivo.parent
        pasta.mkdir(parents=True, exist_ok=True, mode=0o700)
        (pasta / "origem").write_text(marca[1], encoding="utf-8")
        fd, temporario = tempfile.mkstemp(dir=pasta, suffix=".parte")  # nasce legível só pelo dono
        try:
            with os.fdopen(fd, "wb") as f:
                pickle.dump(r, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(temporario, arquivo)
        finally:
            Path(temporario).unlink(missing_ok=True)
        _limpar(pasta, marca[2])
    except Exception:
        _log.warning("não foi possível guardar a rede", exc_info=True)


def _limpar(pasta: Path, selo: str) -> None:
    redes = sorted(pasta.glob("*.rede"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    atuais = [p for p in redes if p.name.startswith(f"{selo}-")]
    for p in [p for p in redes if p not in atuais] + atuais[MAX_POR_CASO:]:
        p.unlink(missing_ok=True)
    for outra in _base().iterdir():
        with contextlib.suppress(OSError):
            if outra != pasta and not Path((outra / "origem").read_text(encoding="utf-8")).exists():
                shutil.rmtree(outra)


def apagar(db_path: str | Path) -> None:
    """O que foi guardado de um caso (ele vai ser apagado)."""
    shutil.rmtree(_pasta(db_path), ignore_errors=True)
