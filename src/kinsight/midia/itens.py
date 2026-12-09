"""Itens de interesse que a IA de visão aponta: categorias, itens negados e o texto sem eles."""

from __future__ import annotations

import re

from kinsight.midia.arquivos import mmss

CATEGORIAS = (
    "documento_pessoal",
    "comprovante_financeiro",
    "dinheiro",
    "arma",
    "droga",
    "veiculo",
    "placa",
    "pessoa",
    "local",
    "conversa",
    "outro",
)


# O modelo às vezes preenche uma categoria dizendo que ela não está na imagem ("arma: não visível", "veículo: não
# identificado", detalhe vazio). Esses itens ficam gravados como vieram, mas não valem: saem da busca, da gaveta,
# dos relatórios e dos filtros. Só conta o começo do detalhe ("homem sem camisa", "objeto não identificado envolto
# em papel alumínio" continuam valendo).
ITEM_NEGADO = re.compile(r"^\W*$|^\W*(n[aã]o|nenhuma?|ausentes?|inexistentes?|n/?a)\b", re.IGNORECASE)


# Marca e modelo de arma que o modelo de visão diz ver. Ele erra pelo formato (uma marca descrita como outra) e chega a
# "ler" inscrição que não existe (marca e modelo onde só havia o número de série, e outros na segunda tentativa); o
# OCR não lê gravação em arma, então não há como conferir: quando a resposta tem arma, o nome sai e o analista lê na
# imagem.
MARCA_ARMA = re.compile(
    r"(?<![\w&])("
    r"glock|taurus|imbel|beretta|sig\W?sauer|smith\s*(?:&|and|e)\s*wesson|s\s?&\s?w|m\s?&\s?p|colt|rossi|cbc|"
    r"desert\s+eagle|walther|ruger|heckler(?:\s*(?:&|and|e)\s*koch)?|h\s?&\s?k|canik|bersa|tanfoglio|springfield|"
    r"kimber|kalashnikov|ak\W?47|ak\W?74|\bak\b|ar\W?15|\bm4a?1?\b|mp\W?5|uzi|g2c|th\W?9|pt\W?\d{2,3}|gen\s?\d"
    r")(?:\s*[\w.-]*\d[\w.-]*)?(?![\w&])",
    re.IGNORECASE,
)
SEM_MARCA = "[marca: conferir na imagem]"


def sem_marca_de_arma(d: dict, campos: tuple[str, ...]) -> list[str]:
    """Tira marca e modelo de arma dos ``campos`` de texto e do detalhe dos itens, quando a resposta da IA de visão
    tem arma. Devolve o que foi tirado (fica gravado nos dados, para conferência)."""
    itens = [i for i in d.get("itens") or [] if isinstance(i, dict)]
    if not any(i.get("categoria") == "arma" for i in itens):
        return []
    tirados: list[str] = []

    def limpar(t):
        if not isinstance(t, str):
            return t
        tirados.extend(m.group(0) for m in MARCA_ARMA.finditer(t))
        return MARCA_ARMA.sub(SEM_MARCA, t)

    for c in campos:
        d[c] = limpar(d.get(c))
    for i in itens:
        i["detalhe"] = limpar(i.get("detalhe"))
    return tirados


def itens_validos(itens: list[dict] | None) -> list[dict]:
    """Itens de interesse que a IA afirma ver (sem os negados e sem os de categoria desconhecida)."""
    return [
        i for i in itens or [] if i.get("categoria") in CATEGORIAS and not ITEM_NEGADO.search(i.get("detalhe") or "")
    ]


def _linha_itens(itens: list[dict]) -> str:
    out = []
    for i in itens:
        quando = ", ".join(mmss(t) for t in i.get("instantes") or [])
        item = f"{i['categoria'].replace('_', ' ')}: {i['detalhe']}".strip(": ")
        out.append(item + (f" ({quando})" if quando else ""))
    return "Itens: " + "; ".join(out) if out else ""


def texto_limpo(texto: str | None, dados: dict | None) -> str | None:
    """Texto da descrição sem os itens negados (a linha "Itens:" é refeita a partir dos itens válidos)."""
    if not texto or not dados or "itens" not in dados:
        return texto
    linha = _linha_itens(itens_validos(dados["itens"]))
    linhas = [(linha if x.startswith("Itens: ") else x) for x in texto.split("\n")]
    return "\n".join(x for x in linhas if x)
