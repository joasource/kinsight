"""Acrescenta aos e-mails já importados (Gmail e Apple) os anexos que a leitura de antes não listava: imagem colada no
corpo, e-mail que é só um arquivo. Só insere o que falta: item, texto, fio, anexos que já existem e o que saiu deles
(texto extraído, marcadores, triagem) ficam como estão. Importar de novo não serve: os mbox lidos são pulados."""

from __future__ import annotations

import email
import email.policy
import hashlib
import json
import sqlite3
import zlib
from collections.abc import Callable

from kinsight.db import transaction
from kinsight.emails.originais import _ERROS, _Apple, _Mbox
from kinsight.ingest.apple import mime
from kinsight.ingest.apple.itens.formatos import descrever_anexo
from kinsight.ingest.apple.itens.gravador import GravadorApple
from kinsight.ingest.apple.zips import ZipIlegivel
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

_LOTE = 200
_ILEGIVEL = (*_ERROS, ZipIlegivel, zlib.error, EOFError)
_SQL = (
    "FROM emails e JOIN audios a ON a.id = e.item_id "
    "WHERE e.so_cabecalho = 0 AND a.origem IN ('google', 'apple') AND (?1 IS NULL OR a.fonte_id = ?1)"
)


def contar(conn: sqlite3.Connection, fonte_id: int | None = None) -> int:
    return conn.execute(f"SELECT count(*) {_SQL}", (fonte_id,)).fetchone()[0]


def completar_anexos(
    conn: sqlite3.Connection, fonte_id: int | None = None, progresso: Callable[[int], None] | None = None
) -> dict:
    pendentes = conn.execute(
        "SELECT e.item_id, e.contentor_id, e.contentor_offset, e.contentor_tamanho, a.origem, a.sha256, a.path, "
        f"a.origem_id {_SQL} ORDER BY e.contentor_id, e.contentor_offset, e.item_id",
        (fonte_id,),
    ).fetchall()
    res = dict.fromkeys(
        ("lidos", "emails_completados", "acrescentados", "so_listados", "divergentes", "indisponiveis"), 0
    )
    res["indices_divergentes"] = 0
    apple, mbox = _Apple(conn), _Mbox(conn)
    g = GravadorApple(conn, 0, "", {}, None)
    try:
        for inicio in range(0, len(pendentes), _LOTE):
            with transaction(conn):
                for n, r in enumerate(pendentes[inicio : inicio + _LOTE], inicio + 1):
                    _um(conn, g, apple, mbox, r, res)
                    if progresso:
                        progresso(n)
    finally:
        mbox.fechar()
        apple.fechar()
    return res


def _um(conn: sqlite3.Connection, g: GravadorApple, apple: _Apple, mbox: _Mbox, r, res: dict) -> None:
    try:
        if r["origem"] != "google":
            dados, ponteiro = apple.ler(r["item_id"])
        else:
            dados = mbox.ler(r["item_id"], r["contentor_id"], r["contentor_offset"], r["contentor_tamanho"])
            ponteiro = (r["contentor_id"], r["contentor_offset"], r["contentor_tamanho"])
    except (*_ILEGIVEL, TypeError):  # TypeError: e-mail sem o intervalo gravado
        mbox.fechar()
        res["indisponiveis"] += 1
        return
    if hashlib.sha256(dados).hexdigest().upper() != (r["sha256"] or "").upper():
        res["divergentes"] += 1
        return
    res["lidos"] += 1
    partes = mime.partes_anexas(email.message_from_bytes(dados, policy=email.policy.default))
    if not partes:
        return
    detalhes = json.loads(
        conn.execute("SELECT detalhes FROM audios WHERE id = ?", (r["item_id"],)).fetchone()[0] or "{}"
    )
    listados = {a["indice"]: a for a in detalhes.get("anexos_do_email") or []}
    gravados = {
        int(x["contentor_parte"]): x
        for x in conn.execute(
            "SELECT seq, sha256, contentor_parte FROM anexos WHERE audio_id = ? AND contentor_parte IS NOT NULL",
            (r["item_id"],),
        )
    }
    # Apple em zip com compressão (sem ponteiro) só lista o anexo, como na importação
    faltam = [i for i in range(len(partes)) if i not in listados or (ponteiro and i not in gravados)]
    if not faltam:
        return
    descritos = {i: descrever_anexo(partes[i], i, com_md5=True) for i in range(len(partes))}
    seqs = {x[0] for x in conn.execute("SELECT seq FROM anexos WHERE audio_id = ?", (r["item_id"],))}
    trocados = any(
        i not in descritos or x["sha256"] != descritos[i]["sha256"] or x["seq"] != i + 1 for i, x in gravados.items()
    )
    if trocados or any(i + 1 in seqs for i in faltam if i not in gravados):
        res["indices_divergentes"] += 1
        return
    acrescentados = 0
    for i in faltam:
        a = descritos[i]
        if ponteiro and i not in gravados:
            nome = a["nome"] or f"anexo-{i + 1}"
            g.anexo_na_parte(
                r["item_id"],
                i + 1,
                nome=nome,
                tipo=tipo_anexo(a["mime"], nome),
                mime=a["mime"],
                tamanho=a["tamanho"],
                sha256=a["sha256"],
                md5=a["md5"],
                membro=r["path"],
                contentor_id=ponteiro[0],
                eml_deslocamento=ponteiro[1],
                eml_tamanho=ponteiro[2],
                parte=i,
                origem_id=f"{r['origem_id']}#anexo{i}",
            )
            acrescentados += 1
        elif i not in listados:
            res["so_listados"] += 1
        listados.setdefault(i, a)
    detalhes["anexos_do_email"] = [listados[i] for i in sorted(listados)]
    conn.execute(
        "UPDATE audios SET detalhes = ? WHERE id = ?", (json.dumps(detalhes, ensure_ascii=False), r["item_id"])
    )
    conn.execute("UPDATE emails SET tem_anexo = 1 WHERE item_id = ?", (r["item_id"],))
    res["acrescentados"] += acrescentados
    res["emails_completados"] += 1
