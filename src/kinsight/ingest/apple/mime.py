"""Partes anexas de um e-mail (.eml): a lista e o conteúdo decodificado de cada uma.

A lista é a de ``iter_attachments()``, na ordem do e-mail, e o **índice** nela é o que o banco guarda
(``anexos.contentor_parte``) para achar a parte de novo: o mesmo e-mail dá sempre a mesma lista, então abrir o anexo é
ler o ``.eml`` do zip e decodificar a parte de número N, sem copiar nada para o disco. Quem grava (etapa 3b da Apple)
e quem abre (``anexos_io.Origem``) usam estas duas funções, para nunca divergirem."""

from __future__ import annotations

import email
import email.policy
import mimetypes
from email.message import EmailMessage, Message

# MIME que a Apple/os clientes de e-mail gravam errado ou genérico demais: corrigido pela extensão do nome.
_MIME_CORRIGIDO = {"image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg"}
_GENERICOS = {"", "application/octet-stream", "binary/octet-stream"}


def _mime(p: Message, nome: str | None) -> str:
    m = (p.get_content_type() or "").lower()
    if m.startswith("aplication/"):  # erro de digitação visto em e-mails de verdade
        m = "application/" + m.split("/", 1)[1]
    m = _MIME_CORRIGIDO.get(m, m)
    if m in _GENERICOS and nome:
        return mimetypes.guess_type(nome)[0] or m or "application/octet-stream"
    return m or "application/octet-stream"


def partes_anexas(msg: Message) -> list[Message]:
    try:
        partes = list(msg.iter_attachments())  # type: ignore[attr-defined]
    except Exception:  # e-mail malformado: sem anexos, o texto continua valendo
        partes = []
    try:
        # As que ficam de fora (imagem colada no corpo, e-mail que é só um arquivo) entram no FIM: o índice das de
        # cima é o que os bancos já gravaram.
        return partes + _outras_partes(msg, partes)
    except Exception:
        return partes


def _outras_partes(msg: Message, listadas: list[Message]) -> list[Message]:
    corpos = []
    for tipo in ("plain", "html"):
        corpo = msg.get_body(preferencelist=(tipo,))  # type: ignore[attr-defined]
        if corpo is not None:
            corpos.append(corpo)
    fora = {id(p) for p in (*listadas, *corpos)}
    achadas: list[Message] = []
    pilha = [msg]
    while pilha:
        p = pilha.pop()
        if id(p) in fora:
            continue
        if p.get_content_maintype() == "multipart":
            pilha += reversed([x for x in p.get_payload() if isinstance(x, Message)])
        elif p.get_content_maintype() != "text" or p.get_filename() or p.get_content_disposition() == "attachment":
            achadas.append(p)
    return achadas


def conteudo(p: Message) -> bytes:
    """Bytes decodificados da parte. E-mail anexado (``message/rfc822``) e parte multipart não têm "payload" de bytes:
    valem a mensagem inteira, que o analista abre como ``.eml``."""
    tipo = p.get_content_type()
    try:
        if tipo == "message/rfc822":
            interno = p.get_payload()
            alvo = interno[0] if isinstance(interno, list) and interno else p
            return alvo.as_bytes(policy=email.policy.default)
        if p.is_multipart():
            return p.as_bytes(policy=email.policy.default)
        carga = p.get_payload(decode=True)
    except Exception:
        return b""
    return carga if isinstance(carga, bytes) else b""


def nome_da_parte(p: Message, indice: int) -> str | None:
    try:
        nome = p.get_filename()
    except Exception:
        nome = None
    if nome:
        return nome
    if p.get_content_type() == "message/rfc822":
        try:
            interno = p.get_payload()
            assunto = str(interno[0]["Subject"] or "") if isinstance(interno, list) and interno else ""
        except Exception:
            assunto = ""
        return f"{assunto.strip()[:60] or 'e-mail anexado'}.eml"
    return None


def descrever(p: Message, indice: int, dados: bytes) -> dict:
    nome = nome_da_parte(p, indice)
    try:
        disposicao = (p.get_content_disposition() or "").lower()
    except Exception:
        disposicao = ""
    return {
        "indice": indice,
        "nome": nome,
        "mime": _mime(p, nome),
        "tamanho": len(dados),
        "inline": disposicao == "inline" or bool(p.get("Content-ID")),
    }


def conteudo_da_parte(eml: bytes, indice: int) -> bytes | None:
    """Conteúdo decodificado da parte ``indice`` do e-mail, ou ``None`` se o e-mail já não tem essa parte."""
    msg: EmailMessage = email.message_from_bytes(eml, policy=email.policy.default)  # type: ignore[assignment]
    partes = partes_anexas(msg)
    return conteudo(partes[indice]) if 0 <= indice < len(partes) else None
