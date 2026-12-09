"""Grava a linha de ``emails`` de um item. Um só caminho para a importação (Google e Apple) e para o preenchimento de
quem foi importado antes da v44: tudo sai do item e de ``detalhes``; a importação acrescenta o que só o original tem
(Cco, In-Reply-To, References) e onde ele está."""

from __future__ import annotations

import json
import re
import sqlite3

from kinsight.emails.fios import montar_fios, normalizar_assunto

# Mapa único das pastas: Google ("Enviados") e Apple ("Enviadas", "Lixeira (Deleted Messages)") na mesma caixa.
NOMES_PASTAS = {
    "entrada": "Entrada",
    "enviados": "Enviados",
    "rascunhos": "Rascunhos",
    "arquivados": "Arquivados",
    "spam": "Spam",
    "lixeira": "Lixeira",
    "apagados": "Apagados definitivamente",
    "sem_pasta": "Sem pasta na origem",  # UFDR: o aplicativo não informou a pasta (nunca se inventa "Entrada")
}
_APPLE = (
    ("inbox", "entrada"),
    ("sent", "enviados"),
    ("deleted", "lixeira"),
    ("trash", "lixeira"),
    ("draft", "rascunhos"),
    ("junk", "spam"),
    ("spam", "spam"),
    ("archive", "arquivados"),
)
# UFDR (Cellebrite): pasta e categoria vêm nos rótulos, no idioma do aplicativo (Gmail, Outlook, Mail do iPhone)
_UFDR_PASTAS = {
    "inbox": "entrada",
    "caixa de entrada": "entrada",
    "sent": "enviados",
    "sent messages": "enviados",
    "sent items": "enviados",
    "itens enviados": "enviados",
    "enviados": "enviados",
    "drafts": "rascunhos",
    "rascunhos": "rascunhos",
    "x-apple-transient-drafts": "rascunhos",
    "trash": "lixeira",
    "deleted": "lixeira",
    "deleted messages": "lixeira",
    "deleted items": "lixeira",
    "lixeira": "lixeira",
    "itens excluídos": "lixeira",
    "spam": "spam",
    "junk": "spam",
    "junk email": "spam",
    "arquivo morto": "arquivados",
    "archive": "arquivados",
}
_UFDR_CATEGORIAS = {
    "updates": "Atualizações",
    "promos": "Promoções",
    "personal": "Pessoal",
    "social": "Social",
    "purchases": "Compras",
    "forums": "Fóruns",
}
# rótulos do Gmail que são pasta ou situação de leitura: não viram rótulo
_NAO_ROTULO = {"Caixa de entrada", "Enviados", "Rascunhos", "Lixeira", "Spam", "Não lido", "Aberto", "Arquivado"}
_BYTES = re.compile(r"bytes (\d+)[–-](\d+)")


# E-mail cujo original ainda falta ler (Cco e encadeamento). O relatório do UFDR não traz o ``.eml``: não há o que
# esperar dele, e contá-lo deixava o aviso de "Montar fios" para sempre.
SQL_FALTA_LER = "(e.cabecalhos_lidos = 0 AND a.origem <> 'ufdr')"


def _rotulos_ufdr(detalhes: dict) -> list[str]:
    """Rótulos do e-mail do UFDR (``Labels``; sem eles, a ``Folder`` separada por vírgula)."""
    rotulos = [str(r).strip() for r in detalhes.get("rotulos_origem") or [] if r and str(r).strip()]
    if not rotulos:
        rotulos = [p.strip() for p in str(detalhes.get("pasta_original") or "").split(",") if p.strip()]
    return rotulos


def _pasta_ufdr(detalhes: dict) -> str:
    for r in _rotulos_ufdr(detalhes):
        if chave := _UFDR_PASTAS.get(r.casefold()):
            return chave
    situacao = str(detalhes.get("status_email") or "").casefold()
    return {"sent": "enviados", "unsent": "rascunhos"}.get(situacao, "sem_pasta")


def pasta_do_item(origem: str | None, estado_origem: str | None, detalhes: dict) -> str:
    """Chave da pasta (``NOMES_PASTAS``) ou, para pasta criada pelo usuário na Apple, o nome dela."""
    if origem == "ufdr":
        return _pasta_ufdr(detalhes)
    if origem == "google":
        rotulos = set((detalhes.get("gmail") or {}).get("rotulos") or [])
        if estado_origem == "Apagado definitivamente":
            return "apagados"
        for estado, chave in (("Lixeira", "lixeira"), ("Spam", "spam")):
            if estado_origem == estado:
                return chave
        for rotulo, chave in (("Rascunhos", "rascunhos"), ("Enviados", "enviados"), ("Caixa de entrada", "entrada")):
            if rotulo in rotulos:
                return chave
        return "arquivados"
    bruta = str(detalhes.get("pasta_original") or detalhes.get("pasta") or "")
    baixa = bruta.lower()
    return next((chave for prefixo, chave in _APPLE if baixa.startswith(prefixo)), bruta or "entrada")


def _lista(valores) -> str | None:
    return json.dumps(list(valores), ensure_ascii=False) if valores else None


def indexar(
    conn: sqlite3.Connection,
    item_id: int,
    *,
    cabecalhos=None,
    ponteiro: tuple[int, int, int] | None = None,
) -> None:
    """``cabecalhos``: o ``Email`` lido do original (None no preenchimento: Cco e fio ficam por ler).
    ``ponteiro``: (linha de ``fonte_arquivos``, deslocamento, tamanho) do e-mail inteiro."""
    a = conn.execute(
        "SELECT conta_id, nome, remetente, origem, estado_origem, detalhes FROM audios WHERE id = ?", (item_id,)
    ).fetchone()
    d = json.loads(a["detalhes"] or "{}")
    gmail = d.get("gmail") or {}
    rotulos = gmail.get("rotulos") or []
    categoria = gmail.get("categoria")
    so_cabecalho = bool(d.get("somente_cabecalho"))
    lido = 0 if "Não lido" in rotulos else 1 if "Aberto" in rotulos or gmail.get("read_ts") else None
    if a["origem"] == "ufdr":
        # categoria e rótulo do Gmail/Outlook vêm misturados com a pasta: o que não é pasta nem categoria é rótulo
        todos = _rotulos_ufdr(d)
        categoria = next((_UFDR_CATEGORIAS[r.casefold()] for r in todos if r.casefold() in _UFDR_CATEGORIAS), None)
        rotulos = [r for r in todos if r.casefold() not in _UFDR_PASTAS and r.casefold() not in _UFDR_CATEGORIAS]
        lido = {"unread": 0, "read": 1}.get(str(d.get("status_email") or "").casefold())
    # antes de montar_fios o e-mail fica sozinho; o do Gmail já nasce no fio dele
    fio = f"g{a['conta_id']}-{gmail['thread']}" if gmail.get("thread") else f"i{item_id}"
    cid, desl, tam = ponteiro if ponteiro and not so_cabecalho else (None, None, None)
    vals = {
        "item_id": item_id,
        "conta_id": a["conta_id"],
        "fio": fio,
        "in_reply_to": cabecalhos.in_reply_to if cabecalhos else None,
        "refs": _lista(cabecalhos.references) if cabecalhos else None,
        "assunto_norm": normalizar_assunto(a["nome"]),
        "de": (a["remetente"] or "").lower() or None,
        "para": _lista(d.get("para")),
        "cc": _lista(d.get("cc")),
        "cco": _lista(cabecalhos.cco) if cabecalhos else None,
        "pasta": pasta_do_item(a["origem"], a["estado_origem"], d),
        "categoria": categoria,
        "rotulos": _lista(r for r in rotulos if r not in _NAO_ROTULO),
        "lido": lido,
        "tem_anexo": int(bool(d.get("anexos_do_email"))),
        "so_cabecalho": int(so_cabecalho),
        "cabecalhos_lidos": int(cabecalhos is not None),
        "contentor_id": cid,
        "contentor_offset": desl,
        "contentor_tamanho": tam,
    }
    upd = ", ".join(f"{c} = excluded.{c}" for c in vals if c not in ("item_id", "fio"))
    conn.execute(
        f"INSERT INTO emails({', '.join(vals)}) VALUES ({', '.join('?' * len(vals))}) "
        f"ON CONFLICT(item_id) DO UPDATE SET {upd}",
        tuple(vals.values()),
    )


def _ponteiro_gravado(conn: sqlite3.Connection, item_id: int) -> tuple[int, int, int] | None:
    """O que o banco já sabe sobre onde está o original, sem abrir nenhum zip (o disco pode estar desligado)."""
    x = conn.execute(
        "SELECT contentor_id, contentor_offset, contentor_tamanho FROM anexos WHERE audio_id = ? "
        "AND contentor_id IS NOT NULL AND contentor_parte IS NOT NULL ORDER BY seq LIMIT 1",
        (item_id,),
    ).fetchone()
    if x:
        return tuple(x)
    a = conn.execute(
        "SELECT fonte_id, origem, container, path, detalhes FROM audios WHERE id = ?", (item_id,)
    ).fetchone()
    if a["origem"] != "google":
        return None  # Apple sem anexo: montar_fios_email acha o deslocamento no diretório do zip
    mbox = conn.execute(
        "SELECT id FROM fonte_arquivos WHERE fonte_id = ? AND categoria = 'mbox' AND zip_nome = ?",
        (a["fonte_id"], f"{a['container']}/{a['path']}"),
    ).fetchone()
    origens = json.loads(a["detalhes"] or "{}").get("origem") or []
    m = _BYTES.search(str(origens[0].get("offset") or "")) if origens else None
    if not mbox or not m:
        return None
    return mbox[0], int(m[1]), int(m[2]) - int(m[1])


def preencher(conn: sqlite3.Connection) -> None:
    """v44: os e-mails importados antes da tabela."""
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE app = 'email' AND tipo = 'texto' ORDER BY id")]
    for item_id in ids:
        indexar(conn, item_id, ponteiro=_ponteiro_gravado(conn, item_id))
    montar_fios(conn)
