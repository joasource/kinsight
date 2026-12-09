"""Monta os fios (conversas de e-mail), por conta.

A chave diz como o fio foi montado: ``g`` = fio do Gmail (X-GM-THRID); ``h`` = Message-ID/In-Reply-To/References;
``s`` = assunto e participantes (a tela avisa); ``i`` = e-mail sozinho."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict

_PREFIXOS = re.compile(r"^\s*((re|res|enc|fwd|fw|encaminhad[ao]|encaminhar)\s*(\[\d+\])?\s*:\s*)+", re.IGNORECASE)
_ID = re.compile(r"<[^<>\s]+>")


def normalizar_assunto(assunto: str | None) -> str | None:
    s = " ".join(_PREFIXOS.sub("", assunto or "").split()).casefold()
    return None if s in ("", "(sem assunto)") else s


def ids_de_mensagem(texto: str | None) -> list[str]:
    return _ID.findall(texto or "")


def _id_proprio(msg_uid: str | None) -> str | None:
    if not msg_uid or msg_uid.startswith("gmail:"):  # identificador do kinsight, não do e-mail
        return None
    return next(iter(ids_de_mensagem(msg_uid)), msg_uid.strip())


def _chave(prefixo: str, conta: int, texto: str) -> str:
    return f"{prefixo}{conta}-{hashlib.sha1(texto.encode()).hexdigest()[:16]}"


def _fios_da_conta(conta: int, linhas: list[sqlite3.Row]) -> dict[int, str]:
    pai: dict[str, str] = {}

    def raiz(x: str) -> str:
        while pai.setdefault(x, x) != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    saida: dict[int, str] = {}
    nos: dict[int, tuple[str, bool]] = {}  # item → (nó, tem ligação nos cabeçalhos)
    for r in linhas:
        if r["thread"]:
            saida[r["item_id"]] = f"g{conta}-{r['thread']}"
            continue
        no = _id_proprio(r["msg_uid"]) or f"item:{r['item_id']}"
        ligados = ids_de_mensagem(r["in_reply_to"]) + json.loads(r["refs"] or "[]")
        for outro in ligados:
            a, b = sorted((raiz(no), raiz(outro)))
            pai[b] = a
        nos[r["item_id"]] = (no, bool(ligados))

    grupos: dict[str, list[int]] = defaultdict(list)
    for item, (no, _) in nos.items():
        grupos[raiz(no)].append(item)
    por_item = {r["item_id"]: r for r in linhas}
    soltos: dict[str, list[int]] = defaultdict(list)
    for no, itens in grupos.items():
        if len(itens) > 1 or nos[itens[0]][1]:
            # a menor identificação do grupo, que não depende da ordem de leitura
            for item in itens:
                saida[item] = _chave("h", conta, no)
            continue
        r = por_item[itens[0]]
        pessoas = {r["de"] or ""} | set(json.loads(r["para"] or "[]")) | set(json.loads(r["cc"] or "[]"))
        pessoas.discard("")
        if r["assunto_norm"] and pessoas:
            soltos[json.dumps([r["assunto_norm"], sorted(pessoas)])].append(itens[0])
        else:
            saida[itens[0]] = f"i{itens[0]}"
    for texto, itens in soltos.items():
        for item in itens:
            saida[item] = _chave("s", conta, texto) if len(itens) > 1 else f"i{item}"
    return saida


def montar_fios(conn: sqlite3.Connection) -> int:
    """Refaz os fios de todas as contas e grava só o que mudou. Devolve quantos e-mails mudaram de fio."""
    por_conta: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for r in conn.execute(
        "SELECT e.item_id, a.conta_id, a.msg_uid, e.in_reply_to, e.refs, e.assunto_norm, e.de, e.para, e.cc, e.fio, "
        "json_extract(a.detalhes, '$.gmail.thread') AS thread FROM emails e JOIN audios a ON a.id = e.item_id "
        "ORDER BY e.item_id"
    ):
        por_conta[r["conta_id"]].append(r)
    mudam = []
    for conta, linhas in por_conta.items():
        fios = _fios_da_conta(conta, linhas)
        mudam += [(fios[r["item_id"]], r["item_id"]) for r in linhas if fios[r["item_id"]] != r["fio"]]
    conn.executemany("UPDATE emails SET fio = ? WHERE item_id = ?", mudam)
    return len(mudam)
