"""O HTML do retorno do Google reduzido ao que se lê: linhas de texto e tabelas, na ordem do documento."""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser

_QUEBRAM = {"br", "p", "div", "li", "ul", "ol", "hr", "h1", "h2", "h3", "h4", "title", "body"}


@dataclass
class Linha:
    texto: str
    item: bool = False  # veio de um <li>


@dataclass
class Tabela:
    linhas: list[list[str]]  # a primeira é o cabeçalho


class _Leitor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocos: list[Linha | Tabela] = []
        self._texto: list[str] = []
        self._item = False
        self._tabela: list[list[str]] | None = None
        self._celula: list[str] | None = None
        self._pular = 0

    def fechar_linha(self):
        t = " ".join("".join(self._texto).split())
        if t:
            self.blocos.append(Linha(t, self._item))
        self._texto = []

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self._pular += 1
        elif tag == "table":
            self.fechar_linha()
            self._tabela = []
        elif tag == "tr" and self._tabela is not None:
            self._tabela.append([])
        elif tag in ("td", "th") and self._tabela:
            self._celula = []
        elif tag in _QUEBRAM and self._tabela is None:
            self.fechar_linha()
            self._item = tag == "li"

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self._pular = max(0, self._pular - 1)
        elif tag == "table" and self._tabela is not None:
            self.blocos.append(Tabela([ln for ln in self._tabela if ln]))
            self._tabela = None
        elif tag in ("td", "th") and self._celula is not None:
            self._tabela[-1].append(" ".join("".join(self._celula).split()))
            self._celula = None
        elif tag in _QUEBRAM and self._tabela is None:
            self.fechar_linha()
            self._item = False

    def handle_data(self, data):
        if self._pular:
            return
        if self._celula is not None:
            self._celula.append(data)
        elif self._tabela is None:
            # no HTML do Google a quebra de linha do arquivo não separa campos, só as marcas
            self._texto.append(data)


def blocos(dados: bytes) -> list[Linha | Tabela]:
    p = _Leitor()
    p.feed(dados.decode("utf-8-sig", errors="replace"))
    p.close()
    p.fechar_linha()
    return p.blocos
