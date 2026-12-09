"""Log técnico da instância: data/logs/kinsight.log, com rotação.

SIGILO: o log guarda só dados técnicos — ids, tipos de erro, rotas, caminhos e duração.
Nunca conteúdo do caso (mensagens, transcrições, respostas da IA, nomes de pessoas).
Por isso o formatador grava o rastro de uma exceção (arquivo, linha, código) e só o TIPO
do erro, nunca a mensagem dela, que pode carregar texto do caso; quem precisar da mensagem
a encontra no banco (eventos da tarefa, erro do item), como já é hoje. Pela mesma razão,
não passe texto do caso nos argumentos de log: use ids.

Nível: INFO por padrão; KINSIGHT_LOG=DEBUG (ou WARNING, ERROR) no ambiente, lido ao iniciar.
"""

from __future__ import annotations

import logging
import os
import traceback
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path

from kinsight.config import Config

ARQUIVO = "kinsight.log"
TAMANHO_MAX = 5 * 1024 * 1024
COPIAS = 5
FORMATO = "%(asctime)s %(levelname)s %(name)s: %(message)s"
NIVEIS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

# Loggers de terceiros que vão para o mesmo arquivo (o de acesso do uvicorn fica de fora: só ruído).
_EXTERNOS = ("uvicorn.error",)
_MARCA = "_kinsight_log"


class _Formatador(logging.Formatter):
    """Exceções sem a mensagem (ver SIGILO acima): rastro + tipo, incluindo as encadeadas."""

    def formatException(self, ei) -> str:
        partes: list[str] = []
        te: traceback.TracebackException | None = traceback.TracebackException(*ei)
        while te is not None:
            tipo = te.exc_type_str if hasattr(te, "exc_type_str") else te.exc_type.__qualname__  # 3.13+ / 3.11
            partes.insert(0, "Traceback (most recent call last):\n" + "".join(te.stack.format()) + tipo)
            te = te.__cause__ or (None if te.__suppress_context__ else te.__context__)
        return "\n\nque levou a:\n\n".join(partes)


def falha_item(log: logging.Logger, e: BaseException, msg: str, *args) -> None:
    """Falha num item que o banco já registra: uma linha de aviso com o tipo do erro;
    o rastro só em KINSIGHT_LOG=DEBUG (lotes grandes podem falhar em muitos itens)."""
    log.warning(msg + " (%s)", *args, type(e).__name__, exc_info=log.isEnabledFor(logging.DEBUG))


def pasta(cfg: Config) -> Path:
    return cfg.dir_dados / "logs"


def caminho(cfg: Config) -> Path:
    return pasta(cfg) / ARQUIVO


def logger(nome: str) -> logging.Logger:
    """Logger de um módulo do kinsight (use `log = logger(__name__)`)."""
    return logging.getLogger(nome)


def configurar(cfg: Config) -> Path:
    """Liga o arquivo de log da instância. Idempotente: trocar de instância troca o arquivo."""
    destino = caminho(cfg)
    raiz = logging.getLogger("kinsight")
    nivel = os.environ.get("KINSIGHT_LOG", "INFO").upper()
    raiz.setLevel(nivel if nivel in NIVEIS else "INFO")
    alvos = [raiz, *(logging.getLogger(n) for n in _EXTERNOS)]
    atual = next((h for h in raiz.handlers if getattr(h, _MARCA, False)), None)
    if atual is not None and Path(atual.baseFilename) == destino.resolve():
        return destino
    for lg in alvos:
        for h in [h for h in lg.handlers if getattr(h, _MARCA, False)]:
            lg.removeHandler(h)
            h.close()
    destino.parent.mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(destino, maxBytes=TAMANHO_MAX, backupCount=COPIAS, encoding="utf-8", delay=True)
    h.setFormatter(_Formatador(FORMATO))
    setattr(h, _MARCA, True)
    for lg in alvos:
        lg.addHandler(h)
    return destino


def ultimas(cfg: Config, linhas: int = 500, nivel_min: str = "DEBUG") -> list[dict]:
    """Últimas entradas do arquivo atual (mais recentes por último), filtradas por nível mínimo.
    Linhas de continuação (traceback) ficam junto da entrada a que pertencem."""
    arq = caminho(cfg)
    if not arq.exists():
        return []
    corte = NIVEIS.index(nivel_min) if nivel_min in NIVEIS else 0
    entradas: deque[dict] = deque(maxlen=linhas)
    atual: dict | None = None
    with arq.open(encoding="utf-8", errors="replace") as f:
        for bruta in f:
            linha = bruta.rstrip("\n")
            partes = linha.split(" ", 3)
            if len(partes) == 4 and partes[2] in NIVEIS and partes[0][:2].isdigit():
                ts, nv, resto = f"{partes[0]} {partes[1]}", partes[2], partes[3].lstrip()
                origem, _, msg = resto.partition(": ")
                atual = {"ts": ts, "nivel": nv, "origem": origem, "mensagem": msg}
                if NIVEIS.index(nv) >= corte:
                    entradas.append(atual)
            elif atual is not None:
                atual["mensagem"] += "\n" + linha
    return list(entradas)
