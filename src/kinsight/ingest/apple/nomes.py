"""Nome dos zips do retorno da Apple: ``<alvo>-<CATEGORIA>-<id>.zip`` (a categoria pode ter hífen)."""

from __future__ import annotations

import re
from typing import NamedTuple

# categoria → (rótulo para o analista, o que o kinsight fará com ela nas próximas etapas)
CATEGORIAS: dict[str, tuple[str, str]] = {
    "ACCOUNT": ("Dados da conta", "Apple ID e titular: viram a conta iCloud do caso"),
    "CONTACTS": ("Contatos", "agenda do titular: vira contatos e nomes"),
    "MAIL": ("E-mails", "um item por mensagem, na conversa de cada correspondente"),
    "MAILHEADER": ("Cabeçalhos de e-mail", "só quando o alvo não tem o e-mail completo"),
    "MAIL-LOG": ("Registro de e-mail", "tabela de registro (ainda não lida)"),
    "NOTES": ("Notas", "um item por nota, com as imagens da nota"),
    "CLOUDPHOTOLIBRARY": ("Fotos do iCloud", "fotos e vídeos lidos no zip; Deleted/ e Expunged/ viram apagados"),
    "ICLOUDDRIVE": ("iCloud Drive", "arquivos do aparelho e mídias do WhatsApp (etapa 6)"),
    "BACKUP": ("Backup do iCloud", "acervo de mídia sem conversa nem caminho de origem (etapa 5)"),
    "FACETIME-LOG": ("Registro do FaceTime", "convites de FaceTime como ligações"),
    "IMESSAGE-LOG": ("Registro do iMessage", "tabela de registro (ainda não lida)"),
    "ICLOUD-LOG": ("Registro do iCloud", "tabela de registro (ainda não lida)"),
    "MESSAGESINICLOUD": ("Mensagens no iCloud", "resumo (ainda não lido)"),
    "SAFARIBROWSINGHISTORY": ("Histórico do Safari", "tabela de registro (ainda não lida)"),
    "BOOKMARKS": ("Favoritos", "tabela de registro (ainda não lida)"),
    "CALENDARS": ("Calendários", "um item por evento"),
    "FMF": ("Buscar Amigos", "pontos de localização (ainda não lidos)"),
    "MAPS": ("Mapas", "pontos de localização (ainda não lidos)"),
    "ICLOUDREMINDERS": ("Lembretes", "tabela de registro (ainda não lida)"),
    "SIGNINWITHAPPLE": ("Entrar com a Apple", "tabela de registro (ainda não lida)"),
}

# Os grupos grandes (a maior parte dos GB do retorno): podem ser importados depois, de outra pasta, e trocados de
# lugar. Por tipo de fonte, porque a mesma peça serve ao Google.
GRANDES: dict[str, dict[str, frozenset[str]]] = {
    "apple_telematico": {"fotos": frozenset({"CLOUDPHOTOLIBRARY"}), "backup": frozenset({"BACKUP"})},
}
# "Demais dados" é o complemento dos grandes (a lista de categorias da Apple pode crescer). O ACCOUNT fica fora das
# escolhas: tem poucos KB, identifica a conta e dá o rótulo da fonte, então é sempre conferido.
DEMAIS = "demais"
SEMPRE = frozenset({"ACCOUNT"})
ROTULOS_GRUPO = {"fotos": "Fotos e vídeos", "backup": "Backup do aparelho", DEMAIS: "Demais dados"}


def grupos_do_tipo(tipo: str) -> tuple[str, ...]:
    """Grupos que a fonte oferece, na ordem das telas; vazio para tipo sem grupos."""
    return (*GRANDES[tipo], DEMAIS) if tipo in GRANDES else ()


def grupo_da_categoria(tipo: str, categoria: str) -> str | None:
    if tipo not in GRANDES or categoria in SEMPRE:
        return None
    return next((g for g, cats in GRANDES[tipo].items() if categoria in cats), DEMAIS)


_PADRAO = re.compile(r"^(\d+)-([A-Za-z][A-Za-z0-9]*(?:-[A-Za-z][A-Za-z0-9]*)*)-(\d+)\.zip$", re.IGNORECASE)


class NomeApple(NamedTuple):
    alvo: str
    categoria: str
    parte: int


def analisar_nome(nome: str) -> NomeApple | None:
    """``1234567-FACETIME-LOG-900121.zip`` → (``1234567``, ``FACETIME-LOG``, ``900121``); ``None`` se não casa."""
    m = _PADRAO.match(nome)
    return NomeApple(m.group(1), m.group(2).upper(), int(m.group(3))) if m else None


def rotulo_categoria(categoria: str) -> str:
    return CATEGORIAS.get(categoria, (categoria.title(), ""))[0]
