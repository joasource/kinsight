"""``Mail.MessageInformation``: um JSON por thread com **vários objetos colados** (não é um JSON válido), um por e-mail.

Cada objeto traz datas (aberto, arquivado, lixeira…), nos recebidos o servidor que entregou ao Gmail, e o histórico de
ações, com o IP do usuário que as fez. Junta com o mbox pelo ``server_id`` (o número da linha ``From``). Rótulos,
clientes e ações sem tradução conferida aparecem como vieram."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import json
from datetime import UTC, datetime

from kinsight.ingest.google import datas

_DATAS = {
    "opened": "aberto",
    "archived": "arquivado",
    "replied": "respondido",
    "starred": "estrela",
    "trash": "lixeira",
    "deleted": "apagado",
}
ROTULOS_INTERNOS = {
    "^i": "Caixa de entrada",
    "^k": "Lixeira",
    "^s": "Spam",
    "^u": "Não lido",
    "^t": "Com estrela",
    "^f": "Enviados",
    "^r": "Rascunhos",
    "^io_im": "Importante",
}
CLIENTES = {
    "imap": "IMAP",
    "api-server": "API do Gmail",
    "satellite:CLEAR_OLD_SPAM_TRASH": "limpeza automática do Gmail (spam e lixeira antigos)",
}


def objetos(texto: str) -> list[dict]:
    """Os objetos JSON colados um no outro. Resto ilegível levanta ``ValueError``."""
    leitor = json.JSONDecoder()
    saida, i = [], 0
    while True:
        while i < len(texto) and texto[i].isspace():
            i += 1
        if i >= len(texto):
            return saida
        o, i = leitor.raw_decode(texto, i)
        saida.append(o)


def _microssegundos(v) -> str | None:
    try:
        v = int(v)
        return datetime.fromtimestamp(v / 1_000_000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if v > 0 else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def ip_de_conexao(v: str | None) -> str | None:
    """``connecting_ip_string``: os 4 ou 16 bytes do endereço em base64. O que não for isso volta como veio."""
    if not v:
        return None
    try:
        b = base64.b64decode(v, validate=True)
    except (binascii.Error, ValueError):
        return v
    return str(ipaddress.ip_address(b)) if len(b) in (4, 16) else v


def rotulo_interno(r: str) -> str:
    return ROTULOS_INTERNOS.get(r) or f"rótulo interno {r}"


def _acao(tipo: str | None, mudanca: dict) -> tuple[str, str | None]:
    """(ação em português, rótulo ou atributo interno como veio)."""
    if tipo in ("LABEL_ADDED", "LABEL_REMOVED"):
        entrou = tipo == "LABEL_ADDED"
        x = mudanca.get("label_added" if entrou else "label_removed") or {}
        r = x.get("label_name") or x.get("label_id") or ""
        frase = {
            (True, "^k"): "moveu para a Lixeira",
            (False, "^k"): "tirou da Lixeira",
            (True, "^i"): "pôs na Caixa de entrada",
            (False, "^i"): "tirou da Caixa de entrada",
            (True, "^u"): "marcou como não lido",
            (False, "^u"): "marcou como lido",
            (True, "^s"): "marcou como spam",
            (False, "^s"): "tirou do spam",
        }.get((entrou, r))
        return frase or f"{'adicionou' if entrou else 'removeu'}: {rotulo_interno(r)}", r or None
    if tipo == "MESSAGE_DELETED":
        return "apagou definitivamente", None
    if tipo in ("ATTRIBUTE_SET", "ATTRIBUTE_REMOVED"):
        x = mudanca.get("attribute_set" if tipo == "ATTRIBUTE_SET" else "attribute_removed") or {}
        a = x.get("attribute_id") or ""
        verbo = "gravou" if tipo == "ATTRIBUTE_SET" else "removeu"
        return f"{verbo} o atributo {a}".strip(), a or None
    return (f"registro {tipo}" if tipo else "registro sem tipo"), None


def _historico(item: dict) -> list[dict]:
    saida = []
    for r in (item.get("history") or {}).get("record") or []:
        mudanca = r.get("thread_update") or {}
        cliente = r.get("client_context") or {}
        ip = cliente.get("user_ip")
        if not r.get("type") and not ip:
            continue
        acao, rotulo = _acao(r.get("type"), mudanca)
        tipo_cliente = cliente.get("client_type")
        saida.append(
            {
                "data": _microssegundos((r.get("transaction_context") or {}).get("write_timestamp_us")),
                "tipo": r.get("type"),
                "acao": acao,
                "rotulo": rotulo,
                "cliente": CLIENTES.get(tipo_cliente, tipo_cliente),
                "ip": ip,
            }
        )
    return saida


def _entrega(item: dict) -> dict:
    parte = (item.get("parts") or {}).get("fusebox.mail_item.MimePart.in_item") or {}
    s = parte.get("smtp_extra_info") or {}
    arc = s.get("arc_override_result_tracker") or {}
    saida = {
        "ip_conexao": ip_de_conexao(s.get("connecting_ip_string")),
        "ehlo": s.get("ehlo_host"),
        "host": s.get("client_hostname"),
        "spf": " ".join(s.get("spf_mech_chain") or []) or None,
        "spf_resultado": arc.get("arc_inferred_spf_result_code"),
        "spf_alinhado": s.get("is_spf_domain_aligned_with_from_domain"),
        "dmarc_resultado": arc.get("arc_inferred_dmarc_result_code"),
        "tls_certificado_valido": s.get("is_ssl_certificate_valid"),
    }
    return {k: v for k, v in saida.items() if v not in (None, "")}


def interpretar(objeto: dict) -> tuple[str, dict] | None:
    """(server_id, dados do e-mail), ou ``None`` se o objeto não tem a identificação."""
    item = objeto.get("item") or {}
    sid = (item.get("item_key") or {}).get("server_id")
    if sid is None:
        return None
    atributos = item.get("attributes") or {}
    marcas = {}
    for k, v in atributos.items():
        if k.startswith("//label_date/") and (nome := _DATAS.get(k.rsplit("/", 1)[1])):
            marcas[nome] = datas.iso(v) or v
    d = {
        "datas": marcas,
        "criado": _microssegundos(item.get("creation_time_microseconds")),
        "modificado": _microssegundos(item.get("last_modification_time_us")),
        # não é "lido em": existe também nas não lidas. Guardado cru
        "read_ts": item.get("read_ts"),
        "entrega": _entrega(item),
        "historico": _historico(item),
    }
    return str(sid), d
