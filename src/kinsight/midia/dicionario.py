"""Ataque por dicionário a um arquivo protegido por senha (PDF, Office): tenta cada palavra de uma ou mais
listas, abrindo o arquivo de verdade a cada tentativa (``protecao.abrir``, a mesma função do catálogo e da
senha manual — nunca confia só na saída de uma ferramenta de quebra). Em threads: pikepdf solta o GIL durante
a tentativa (~190/s num núcleo, ~1300/s em 12, medido nesta máquina); Office, mais lento por si (PBKDF2),
escala menos.

Sem hashcat/GPU por ora: o formato do hash de quebra varia por revisão do PDF e versão do Office e tem que
bater byte a byte, senão o hashcat nunca acha a senha certa sem nenhum aviso — risco maior do que vale a pena
sem uma validação cuidadosa (fase futura, separada desta)."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from itertools import islice
from pathlib import Path

from kinsight.midia import protecao

LOTE = 50  # senhas por tarefa: baixo para o prazo/cancelamento não esperarem um lote grande acabar


def palavras(listas: list[Path]) -> Iterator[str]:
    """Uma palavra por linha das listas dadas, sem repetir entre elas. Lista ausente é pulada, sem erro (outra
    pode ter sumido do disco entre a prévia e a execução)."""
    vistas: set[str] = set()
    for lst in listas:
        try:
            with open(lst, encoding="utf-8", errors="ignore") as f:
                for linha in f:
                    p = linha.rstrip("\n\r")
                    if p and p not in vistas:
                        vistas.add(p)
                        yield p
        except OSError:
            continue


def _em_lotes(it: Iterable[str], tamanho: int) -> Iterator[list[str]]:
    it = iter(it)
    while lote := list(islice(it, tamanho)):
        yield lote


def _testar_lote(caminho: str, formato: str, senhas: list[str]) -> tuple[str | None, int]:
    for i, senha in enumerate(senhas, 1):
        if protecao.abrir(caminho, senha, formato):
            return senha, i
    return None, len(senhas)


def atacar(
    caminho: str | Path,
    formato: str,
    listas: list[Path],
    prazo_s: float,
    processos: int,
    cancelado: Callable[[], None] | None = None,
) -> tuple[str | None, int, bool]:
    """Tenta as palavras de ``listas`` (concatenadas, sem repetir), em até ``processos`` threads, até achar uma
    que abre o arquivo, até ``prazo_s`` se esgotar ou até as listas acabarem. Devolve (senha achada ou None,
    tentativas feitas, se esgotou o prazo sem terminar)."""
    inicio = time.monotonic()
    tentativas = 0
    gerador = _em_lotes(palavras(listas), LOTE)
    ex = ThreadPoolExecutor(max(1, processos), thread_name_prefix="kinsight-dicionario")
    em_voo: set[Future] = set()
    try:
        while True:
            while len(em_voo) < processos * 2:
                lote = next(gerador, None)
                if lote is None:
                    break
                em_voo.add(ex.submit(_testar_lote, str(caminho), formato, lote))
            if not em_voo:
                return None, tentativas, False
            if cancelado:
                cancelado()
            if time.monotonic() - inicio > prazo_s:
                return None, tentativas, True
            prontos, em_voo = wait(em_voo, timeout=1.0, return_when=FIRST_COMPLETED)
            for fut in prontos:
                senha, n = fut.result()
                tentativas += n
                if senha:
                    return senha, tentativas, False
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
