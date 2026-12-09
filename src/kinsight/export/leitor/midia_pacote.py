"""Pacote: o que se leva de cada mídia (modo) e de quais tipos (categorias) — definições compartilhadas entre o leitor
e o Caso portátil.

Dois controles independentes: o **modo** diz *como* a mídia vai (original, miniatura, os dois ou nada) e a seleção de
**tipos** diz *quais* entram. Tipo fora da seleção não leva original nem miniatura: o item fica com o texto e o anexo
aparece como "mídia não incluída neste pacote" (``fora="tipo"``).
"""

from __future__ import annotations

NENHUMA = "nenhuma"
ORIGINAIS = "originais"
MINIATURAS = "miniaturas"
AMBOS = "originais_e_miniaturas"
MODOS = (NENHUMA, ORIGINAIS, MINIATURAS, AMBOS)
PADRAO = AMBOS

# Categorias da escolha do analista (não são os tipos de mensagem do recorte).
TIPOS_MIDIA = ("imagem", "figurinha", "video", "audio", "documento", "outros")
# Só estas têm miniatura (foto, quadro do vídeo, capa de PDF); áudio nunca tem.
COM_MINIATURA = ("imagem", "figurinha", "video", "documento", "outros")

# Estimativa para a prévia: a miniatura é um JPEG de até 256 px (15–30 KB medidos).
BYTES_MINIATURA = 25 * 1024


def resolver_modo(midia: str | None, copiar: bool | None = None) -> str:
    """O modo efetivo. ``midia`` explícito vale; senão o ``copiar`` antigo (tarefas, CLI e predefinições de antes):
    ``False`` vira ``nenhuma`` e ``True`` vira ``originais``; sem nenhum dos dois, o padrão (original + miniatura)."""
    if midia is not None:
        return midia
    if copiar is None:
        return PADRAO
    return ORIGINAIS if copiar else NENHUMA


def validar(modo: str, tipos: list[str] | tuple[str, ...] | None) -> None:
    if modo not in MODOS:
        raise ValueError(f"Modo de mídia inválido: {modo} (use {', '.join(MODOS)}).")
    if tipos is None:
        return
    if faltam := [t for t in tipos if t not in TIPOS_MIDIA]:
        raise ValueError(f"Tipo de mídia inválido: {', '.join(faltam)} (use {', '.join(TIPOS_MIDIA)}).")
    if modo != NENHUMA and not tipos:
        raise ValueError("Escolha ao menos um tipo de mídia, ou o modo “nenhuma”.")


def normalizar_tipos(tipos: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """Os tipos escolhidos na ordem canônica (sem repetir); ``None``: todos."""
    return TIPOS_MIDIA if tipos is None else tuple(t for t in TIPOS_MIDIA if t in set(tipos))


def leva_original(modo: str) -> bool:
    return modo in (ORIGINAIS, AMBOS)


def leva_miniatura(modo: str) -> bool:
    return modo in (MINIATURAS, AMBOS)


def categoria(tipo_item: str | None, tipo_anexo: str | None) -> str:
    """A categoria de mídia de um anexo (ou do áudio do próprio item, ``tipo_anexo='audio'``)."""
    if tipo_item == "figurinha" or tipo_anexo == "figurinha":
        return "figurinha"
    if tipo_anexo in ("imagem", "video", "audio", "documento"):
        return tipo_anexo
    return "outros"
