"""Ataque por dicionário ou por máscara a um arquivo protegido por senha (PDF, Office, zip): tenta cada candidato
de uma fonte qualquer (palavras de listas, ou datas/números gerados), abrindo o arquivo de verdade a cada
tentativa (``protecao.abrir``, a mesma função do catálogo e da senha manual — nunca confia só na saída de uma
ferramenta de quebra). Em threads: pikepdf solta o GIL durante a tentativa (~190/s num núcleo, ~1300/s em 12,
medido nesta máquina); Office, mais lento por si (PBKDF2), escala menos.

Sem hashcat/GPU por ora: o formato do hash de quebra varia por revisão do PDF e versão do Office e tem que
bater byte a byte, senão o hashcat nunca acha a senha certa sem nenhum aviso — risco maior do que vale a pena
sem uma validação cuidadosa (fase futura, separada desta)."""

from __future__ import annotations

import datetime
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from itertools import islice
from pathlib import Path

from kinsight.midia import protecao

LOTE = 50  # senhas por tarefa: baixo para o prazo/cancelamento não esperarem um lote grande acabar


def palavras(listas: list[Path]) -> Iterator[str]:
    """Uma palavra por linha das listas dadas. Pode repetir entre elas (sem deduplicar: um ``set`` com todas as
    palavras já vistas custaria ~1 GB de RAM só com o rockyou.txt, de 14 milhões de linhas, antes da 1ª tentativa
    — testar de novo uma senha repetida custa nada perto disso). Lista ausente é pulada, sem erro (outra pode ter
    sumido do disco entre a prévia e a execução)."""
    for lst in listas:
        try:
            with open(lst, encoding="utf-8", errors="ignore") as f:
                for linha in f:
                    p = linha.rstrip("\n\r")
                    if p:
                        yield p
        except OSError:
            continue


def datas(ano_inicio: int, ano_fim: int) -> Iterator[str]:
    """ddmmaaaa, ddmmaa e aaaammdd de cada dia entre os dois anos (inclusive), pulando datas inválidas (ex.:
    31/02). Senha = data de nascimento/aniversário é comum o bastante para valer um gerador à parte do dicionário
    (a lista MrP4p3r.txt do analista, por exemplo, é sobretudo isso — mas nem toda data cabe numa lista pronta)."""
    for ano in range(ano_inicio, ano_fim + 1):
        for mes in range(1, 13):
            dia = 1
            while True:
                try:
                    d = datetime.date(ano, mes, dia)
                except ValueError:
                    break
                yield f"{d.day:02d}{d.month:02d}{d.year:04d}"
                yield f"{d.day:02d}{d.month:02d}{d.year % 100:02d}"
                yield f"{d.year:04d}{d.month:02d}{d.day:02d}"
                dia += 1


def numeros(minimo: int, maximo: int) -> Iterator[str]:
    """Todos os números de ``minimo`` a ``maximo`` dígitos, com zeros à esquerda (PIN, força bruta pura — cresce
    10x por dígito a mais, então o prazo por arquivo é quem decide até onde a busca realmente vai)."""
    for n in range(minimo, maximo + 1):
        for i in range(10**n):
            yield f"{i:0{n}d}"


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
    candidatos: Iterable[str],
    prazo_s: float,
    processos: int,
    cancelado: Callable[[], None] | None = None,
) -> tuple[str | None, int, bool]:
    """Tenta os candidatos (uma palavra de dicionário, uma data ou um número — qualquer iterável de strings), em
    até ``processos`` threads, até achar um que abre o arquivo, até ``prazo_s`` se esgotar ou até acabarem.
    Devolve (senha achada ou None, tentativas feitas, se esgotou o prazo sem terminar)."""
    inicio = time.monotonic()
    tentativas = 0
    gerador = _em_lotes(candidatos, LOTE)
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
        # wait=True: quem chama costuma ler o arquivo de dentro de um "with" que apaga o temporário (origem
        # extraída de zip, ex. backup do iCloud) ao sair; sem esperar as threads em voo terminarem de verdade
        # (cancel_futures só tira as que ainda nem começaram), elas continuariam lendo um arquivo já apagado.
        ex.shutdown(wait=True, cancel_futures=True)
