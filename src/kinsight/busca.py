"""Gramática única da busca por texto: o mesmo que o analista digita vale no FTS5 do servidor, no Explorador/Análise do
pacote portátil e no leitor exportado.

Três implementações (esta, ``web/src/lib/busca.ts`` e, na etapa 3, o ``leitor/js``) leem a MESMA tabela de casos,
``web/src/lib/busca.casos.json`` (conferida por ``tests/test_busca.py`` e ``web/src/lib/busca.test.ts``). Mudou a regra:
muda a tabela e as três acompanham.

Regras:
- texto sem acento nem caixa; pontuação separa palavras (``joão.silva`` = ``joao`` e ``silva``, ambas exigidas);
- palavras soltas: todas devem aparecer, cada uma por começo de palavra; palavra de 1 caractere não é buscada (o índice
  do pacote não a guarda) e vai para ``ignorados``;
- ``"entre aspas"``: as palavras juntas e em ordem, inteiras (uma só palavra entre aspas vale como palavra solta);
- ``OU`` separa alternativas (cada uma com seus próprios termos); ``E`` é só leitura (não é termo);
- ``NÃO termo`` (maiúsculas) ou ``-termo``: o item não pode ter o termo. ``não`` minúsculo é a palavra comum. Termo
  negado com várias palavras (``-joão.silva``) vale como frase. Alternativa só com negações não busca nada e é avisada
  em ``ignorados`` (``-termo``); ``NÃO`` sem termo depois (no fim ou antes de ``OU``) também, como ``NÃO``."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Palavras como o índice do pacote as grava (export/portatil/busca.py): de 2 a 40 letras/números, sem "_".
PALAVRA = re.compile(r"[^\W_]{2,40}")
_SEGMENTO = re.compile(r"[^\W_]+")
_TOKEN = re.compile(r'(-)?(?:"([^"]*)"|(\S+))')


def sem_acento(texto: str) -> str:
    """Mesma normalização do leitor (``semAcento``): decompõe, tira as marcas, minúscula."""
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if not unicodedata.category(c).startswith("M")
    ).lower()


@dataclass(frozen=True)
class Termo:
    palavras: tuple[str, ...]  # uma palavra (por começo) ou as da frase (inteiras, em ordem)
    frase: bool


@dataclass
class Grupo:
    """Uma alternativa do OU: tudo de ``mais`` e nada de ``menos``."""

    mais: list[Termo] = field(default_factory=list)
    menos: list[Termo] = field(default_factory=list)


@dataclass
class Consulta:
    grupos: list[Grupo] = field(default_factory=list)  # alternativas (OU); vazio = busca vazia
    ignorados: list[str] = field(default_factory=list)  # o que a busca descartou, para avisar


def _pedacos(bruto: str) -> tuple[list[str], list[str]]:
    """Palavras buscáveis do trecho e os pedaços curtos demais (1 caractere)."""
    palavras: list[str] = []
    curtas: list[str] = []
    for seg in _SEGMENTO.findall(sem_acento(bruto)):
        if len(seg) < 2:
            curtas.append(seg)
        else:
            palavras += PALAVRA.findall(seg)
    return palavras, curtas


def _eh_nao(solta: str) -> bool:
    return solta == solta.upper() and sem_acento(solta) == "nao"


def analisar(texto: str) -> Consulta:
    grupos = [Grupo()]
    ignorados: list[str] = []
    negar = False
    for m in _TOKEN.finditer(texto):
        sinal, frase, solta = m.group(1) is not None, m.group(2), m.group(3)
        if solta is not None and not sinal:
            if solta.upper() == "OU":
                if negar:  # NÃO sem termo antes do OU
                    ignorados.append("NÃO")
                if grupos[-1].mais or grupos[-1].menos:
                    grupos.append(Grupo())
                negar = False
                continue
            if solta.upper() == "E":
                continue
            if _eh_nao(solta):
                negar = True
                continue
        neg, negar = sinal or negar, False
        palavras, curtas = _pedacos(frase if frase is not None else solta)
        ignorados += curtas
        if not palavras:
            continue
        g = grupos[-1]
        if neg:  # a negação de várias palavras é a frase (não existe "nem uma nem outra" dentro de um termo só)
            g.menos.append(Termo(tuple(palavras), len(palavras) > 1))
        elif frase is not None and len(palavras) > 1:
            g.mais.append(Termo(tuple(palavras), True))
        else:
            g.mais += [Termo((p,), False) for p in palavras]
    if negar:  # NÃO no fim da busca, sem termo depois
        ignorados.append("NÃO")
    saida: list[Grupo] = []
    for g in grupos:
        if g.mais:
            saida.append(g)
        elif g.menos:
            ignorados += ["-" + " ".join(t.palavras) for t in g.menos]
    return Consulta(saida, ignorados)


def _fts_termo(t: Termo) -> str:
    return '"' + " ".join(t.palavras) + '"' + ("" if t.frase else "*")


def fts(consulta: Consulta) -> str | None:
    """Consulta FTS5 da busca (None se não há o que buscar). Os termos só têm letras e números, então não há o que
    escapar; o tokenizador do banco (``unicode61 remove_diacritics 2``) iguala acento e caixa."""
    partes: list[str] = []
    for g in consulta.grupos:
        mais = " ".join(_fts_termo(t) for t in g.mais)
        if g.menos:
            mais = f"({mais})" + "".join(f" NOT {_fts_termo(t)}" for t in g.menos)
        partes.append(mais)
    return " OR ".join(partes) or None


def fts_query(texto: str) -> str | None:
    return fts(analisar(texto))
