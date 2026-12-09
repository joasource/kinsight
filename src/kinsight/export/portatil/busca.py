"""Caso portátil: índice de palavras para a busca global (sem servidor, sem SQLite no navegador).

Palavra normalizada (sem acento, minúscula) → ``[conversa, primeiro item, conversa, primeiro item, …]``, uma entrada
por conversa. As palavras ficam em fatias pelos dois primeiros caracteres (``dados/busca/<hex>.js``), carregadas
só quando alguém busca por elas. O índice sai SEMPRE das conversas já recortadas (depois de ``aplicar``), nunca do
banco: o que ficou fora do recorte não pode aparecer nele, nem como palavra solta."""

from __future__ import annotations

from itertools import pairwise

from kinsight.busca import PALAVRA, sem_acento


def palavras(texto: str) -> set[str]:
    return set(PALAVRA.findall(sem_acento(texto)))


def chave_prefixo(palavra: str) -> str:
    """Nome da fatia: os dois primeiros caracteres em hexadecimal (ASCII, igual em qualquer sistema de arquivos);
    o leitor calcula o mesmo (``chavePrefixo``)."""
    return "-".join(f"{ord(c):x}" for c in palavra[:2])


def texto_do_item(it: dict, resumo: bool = True) -> str:
    """O que a busca do leitor enxerga de um item (``conteudoTexto`` + resumo da IA, quando a camada foi mantida).
    ``resumo=False`` é a busca da interface (texto, transcrição e texto das mídias): o resumo da IA fica de fora."""
    partes = [it.get("texto") or "", it.get("transcricao") or ""]
    for a in it.get("anexos") or []:
        partes += [e.get("texto") or "" for e in a.get("extr") or []]
    if resumo:
        partes.append((it.get("ia") or {}).get("resumo") or "")
    return "\n".join(p for p in partes if p)


class Indice:
    """Acumula as palavras de uma conversa por vez (memória proporcional ao que já foi indexado, não ao caso)."""

    def __init__(self) -> None:
        self.fatias: dict[str, dict[str, list[int]]] = {}

    def conversa(self, conversa_id: int, itens: list[dict]) -> None:
        vistas: set[str] = set()
        for it in itens:
            for p in palavras(texto_do_item(it)) - vistas:
                vistas.add(p)
                self.fatias.setdefault(chave_prefixo(p), {}).setdefault(p, []).extend((conversa_id, it["id"]))

    def saida(self) -> dict[str, dict[str, list[int]]]:
        """Fatias em ordem estável (palavras ordenadas; conversas já entram na ordem em que foram processadas)."""
        return {k: dict(sorted(v.items())) for k, v in sorted(self.fatias.items())}


class IndiceItens:
    """Palavra → itens (ids ordenados, gravados em diferença: ``[primeiro, d1, d2, …]``), para a busca comum do
    Explorador e da Análise. Fatias pelos dois primeiros caracteres (``dados/busca-itens/<hex>.js``), como o índice do
    leitor, mas por item e não por conversa. Como na interface, o resumo da IA não entra; o que a camada tirada
    levaria (transcrição, texto das mídias) já saiu do item antes de chegar aqui."""

    def __init__(self) -> None:
        self.fatias: dict[str, dict[str, list[int]]] = {}

    def conversa(self, itens: list[dict]) -> None:
        for it in itens:
            for p in palavras(texto_do_item(it, resumo=False)):
                self.fatias.setdefault(chave_prefixo(p), {}).setdefault(p, []).append(it["id"])

    def saida(self) -> dict[str, dict[str, list[int]]]:
        """Fatias e palavras em ordem estável; ids em ordem crescente, em diferença (a ordem de chegada não importa)."""
        return {k: {p: _diferenca(ids) for p, ids in sorted(v.items())} for k, v in sorted(self.fatias.items())}


def _diferenca(ids: list[int]) -> list[int]:
    ordem = sorted(set(ids))
    return [ordem[0], *(b - a for a, b in pairwise(ordem))]
