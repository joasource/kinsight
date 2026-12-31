"""Ingestão UFDR: resultado, classificação dos anexos e formatadores comuns."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

Progresso = Callable[[int], None]
TIPOS_MODELO = {"Chat", "InstantMessage", "Call", "Contact", "UserAccount", "Email"}
SISTEMA = "System Message"


@dataclass
class ResultadoUfdr:
    mensagens: int = 0
    ligacoes: int = 0
    conversas: int = 0
    contas: int = 0
    contatos: int = 0
    emails: int = 0
    emails_sem_corpo: int = 0  # só cabeçalho ou trecho: o aplicativo não guardou o corpo
    anexos: int = 0
    anexos_localizados: int = 0
    anexos_hash_divergente: int = 0
    por_tipo: dict[str, int] = field(default_factory=dict)
    por_app: dict[str, int] = field(default_factory=dict)
    por_vinculo: dict[str, int] = field(default_factory=dict)
    genie_ignoradas: dict[str, int] = field(default_factory=dict)  # app → mensagens do Genie não importadas
    genie_repetidas: int = 0
    vazias: int = 0  # mensagens sem texto, remetente, destinatário nem anexo
    titular_atribuido: int = 0  # itens movidos da conta provisória para a do titular
    sem_horario: int = 0
    apagadas: int = 0
    fotos_perfil: int = 0
    fotos_hash_divergente: int = 0
    arquivos_aparelho: dict | None = None  # só com a opção: ver ingest.arquivos_aparelho
    atividade_aparelho: dict[str, int] = field(default_factory=dict)  # tipo → linhas em atividade_aparelho (v47)
    membros_banco: dict | None = None  # ex-membros, entrada e dono pelo banco do WhatsApp (ingest.membros_whatsapp)


# ─── classificação ───────────────────────────────────────────────────────────


def tipo_anexo(mime: str | None, nome: str | None, url: str | None = None, com_arquivo: bool = True) -> str:
    m, n = (mime or "").lower(), (nome or "").lower()
    if m == "url":
        return "link"  # prévia de link do WhatsApp (o arquivo, quando há, é a miniatura)
    if not com_arquivo and not m:
        # sem arquivo e sem tipo: só um endereço (ex.: CDN do Messenger) ou um anexo vazio
        return "link" if url or "/" in n else "outro"
    ext = PurePosixPath(n).suffix
    if n.startswith("stk-") or (m == "image/webp" and ext == ".webp" and "stk" in n):
        return "figurinha"
    if m.startswith("audio") or m == "audio" or ext in (".opus", ".m4a", ".aac", ".mp3", ".ogg", ".amr", ".wav"):
        return "audio"
    if m.startswith("image") or m == "image" or ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"):
        return "imagem"
    if m.startswith("video") or ext in (".mp4", ".3gp", ".mov", ".mkv", ".webm"):
        return "video"
    return "documento"


def resposta_do_modelo(extras: list[dict]) -> dict | None:
    """Modelo que identifica a mensagem respondida em ``MessageExtraData`` (formato antigo e 2025+).

    No Cellebrite 2025+, ``QuotedMessageData`` também é usado para mensagens apagadas (``Recalled``) e
    encaminhadas (``Forwarded``) com ``OriginalMessageID`` — por isso só vale quando ``Label == "Reply"``.
    """
    cands = [
        e
        for e in extras
        if e.get("_tipo") == "ReplyMessageData" or (e.get("_tipo") == "QuotedMessageData" and e.get("Label") == "Reply")
    ]
    if not cands:
        return None
    return next((e for e in cands if e.get("OriginalMessageID")), cands[0])


def _iso(d: datetime | None) -> str | None:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def _j(obj: Any) -> str | None:
    if not obj:
        return None
    return json.dumps(obj, ensure_ascii=False, default=str)


def _ident(p: dict | None) -> str | None:
    return (p or {}).get("Identifier") or None


def _b(v: Any) -> int | None:
    return None if v is None else int(bool(v))


def _texto_ligacao(direcao: str | None, situacao: str | None, duracao: Any, video: bool) -> str:
    tipo = "Chamada de vídeo" if video else "Ligação"
    dirs = {"Incoming": "recebida", "Outgoing": "feita", "Missed": "perdida"}
    sits = {
        "Missed": "perdida",
        "Rejected": "recusada",
        "Established": "atendida",
        "NotEstablishedUnknownReason": "não completada",
        "Canceled": "cancelada",
    }
    partes = [tipo, dirs.get(direcao or "", (direcao or "").lower())]
    if situacao and situacao in sits and sits[situacao] not in partes:
        partes.append(f"({sits[situacao]})")
    seg = _segundos(duracao)
    if seg:
        partes.append(f"— {seg // 60} min {seg % 60:02d} s")
    return " ".join(p for p in partes if p)


def _segundos(duracao: Any) -> int | None:
    """ "00:02:35" / "155" → segundos."""
    if duracao is None:
        return None
    s = str(duracao).strip()
    try:
        if ":" in s:
            h, m, sec = ([0, 0] + [float(x) for x in s.split(":")])[-3:]
            return int(h * 3600 + m * 60 + sec)
        return int(float(s))
    except ValueError:
        return None


# O item citado pela resposta. O mesmo msg_uid pode estar em várias conversas (lista de transmissão): vale o da própria
# conversa e, sem ele, o primeiro gravado (resposta a um status, por exemplo). A conversa da resposta fica no WHERE:
# nem todo SQLite a enxerga no ORDER BY da subconsulta. O + em fonte_id deixa a busca no índice do msg_uid.
_ALVO = (
    "(SELECT r.id FROM audios r WHERE +r.fonte_id = audios.fonte_id "
    "AND coalesce(r.app, '') = coalesce(audios.app, '') AND r.msg_uid = audios.resposta_uid"
)
SQL_ALVO_RESPOSTA = (
    f"coalesce({_ALVO} AND r.conversa_id IS audios.conversa_id ORDER BY r.id LIMIT 1), {_ALVO} ORDER BY r.id LIMIT 1))"
)
