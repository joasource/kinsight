"""De onde um item do Google veio, para as entregas: conta, produto e a cadeia de zips com os hashes.

A cadeia é externo (o que o Google entregou) → interno (um por conta e produto; o PDF "Valores de Hash" é sobre ele)
→ mbox, no Gmail → arquivo. Sai de ``fonte_arquivos`` pelo ``container`` do item (o nome do zip interno), e não do
texto de ``detalhes.origem``, que nem sempre traz o externo."""

from __future__ import annotations

import json
import re
import sqlite3

from kinsight.ingest.google.nomes import ROTULOS

_PRODUTOS = {
    "email": "Gmail",
    "google_fotos": "Google Fotos",
    "google_atividade": "Minha Atividade",
    "google_drive": "Drive",
    "calendario": "Agenda",
    "google_one": "Backup de celular no Drive",
}
_BACKUP = "DriveMobileBackups"


def rotulo_produto(chave: str) -> str:
    """Nome em português de um produto, a partir de ``Produto`` ou ``Produto.Recurso``."""
    produto = chave.split(".", 1)[0]
    return ROTULOS.get(produto, produto)


def posicao_legivel(posicao: str) -> str:
    """O Gmail grava “bytes A–B” com B já fora do e-mail: no relatório vai o tamanho, que não deixa dúvida."""
    if m := re.fullmatch(r"bytes (\d+)–(\d+)", posicao):
        inicio, fim = int(m[1]), int(m[2])
        return f"{fim - inicio} bytes a partir do byte {inicio}"
    return posicao


def comparacao_pdf(sha512: str | None, sha512_google: str | None) -> str:
    if not sha512:
        return "não conferido (não importado)"
    if not sha512_google:
        return "o PDF do Google não traz este arquivo"
    return "confere" if sha512 == sha512_google else "NÃO CONFERE"


def contagens_internos(conn: sqlite3.Connection, fonte_id: int) -> dict:
    """Zips internos da fonte comparados com o PDF do Google (os mbox são derivados deles e não entram)."""
    r = conn.execute(
        "SELECT count(*) AS arquivos, coalesce(sum(sha512 = sha512_google), 0) AS iguais_pdf, "
        "coalesce(sum(sha512 <> sha512_google), 0) AS divergentes, coalesce(sum(sha512 IS NULL), 0) AS pendentes, "
        "coalesce(sum(sha512 IS NOT NULL AND sha512_google IS NULL), 0) AS sem_hash_pdf "
        "FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NOT NULL AND coalesce(categoria, '') <> 'mbox'",
        (fonte_id,),
    ).fetchone()
    return dict(r)


class Citador:
    """Monta a origem de muitos itens lendo ``fonte_arquivos`` uma vez por fonte."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self._fontes: dict[int, tuple[dict[str, dict], dict[int, dict], str]] = {}

    def _fonte(self, fonte_id: int) -> tuple[dict[str, dict], dict[int, dict], str]:
        if fonte_id not in self._fontes:
            linhas = [
                dict(r)
                for r in self.conn.execute(
                    "SELECT id, zip_nome, sha256, sha512, sha512_google, categoria, contentor_pai_id "
                    "FROM fonte_arquivos WHERE fonte_id = ?",
                    (fonte_id,),
                )
            ]
            r = self.conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
            par = json.loads((r and r[0]) or "{}")
            email = par.get("email")
            nome = (par.get("conta") or {}).get("nome")
            if email:
                c = self.conn.execute("SELECT nome FROM contas WHERE numero = ?", (f"google:{email}",)).fetchone()
                nome = (c and c[0]) or nome
            conta = f"{nome} <{email}>" if nome and email else (email or "—")
            self._fontes[fonte_id] = ({x["zip_nome"]: x for x in linhas}, {x["id"]: x for x in linhas}, conta)
        return self._fontes[fonte_id]

    def origem(self, item: dict) -> dict:
        """``item``: linha de ``audios`` (fonte_id, app, container, path, detalhes)."""
        nomes, ids, conta = self._fonte(item["fonte_id"])
        try:
            det = json.loads(item.get("detalhes") or "{}") or {}
        except ValueError:
            det = {}
        local = (det.get("origem") or [{}])[0]
        container = item.get("container")
        interno = nomes.get(container) if container else None
        externo = ids.get(interno["contentor_pai_id"]) if interno else None
        # o texto gravado é "externo › interno › membro" ou "interno › membro"
        partes = (local.get("arquivo") or "").split(" › ")
        depois = partes[partes.index(container) + 1 :] if container in partes else []
        membro = " › ".join(depois) or item.get("path") or ""
        mbox = nomes.get(f"{container}/{membro}") if container and membro else None
        app = item.get("app")
        if app == "whatsapp" and interno and interno["categoria"] == _BACKUP:
            produto = "Backup do WhatsApp no Google Drive"
        else:
            produto = _PRODUTOS.get(app) or (rotulo_produto(interno["categoria"]) if interno else app or "—")
        return {
            "conta": conta,
            "produto": produto,
            "externo": externo,
            "interno": interno,
            "mbox": mbox if mbox and mbox["categoria"] == "mbox" else None,
            "membro": membro or None,
            "posicao": local.get("offset"),
        }


def pares(origem: dict) -> list[tuple[str, str]]:
    """A origem em pares (campo, valor), do mais geral ao mais específico, como no relatório."""
    externo, interno, mbox = origem["externo"] or {}, origem["interno"] or {}, origem["mbox"]
    pdf = comparacao_pdf(interno.get("sha512"), interno.get("sha512_google"))
    out = [
        ("Conta Google", origem["conta"]),
        ("Produto do Google", origem["produto"]),
        ("Zip entregue pelo Google", externo.get("zip_nome") or "—"),
        ("SHA-256 do zip entregue", externo.get("sha256") or "—"),
        ("Zip de origem (dentro da entrega do Google)", interno.get("zip_nome") or "—"),
        ("SHA-256 do zip", interno.get("sha256") or "—"),
        ("SHA-512 do zip (calculado)", interno.get("sha512") or "—"),
        ("SHA-512 do zip (PDF do Google)", f"{interno.get('sha512_google') or '—'} — {pdf}"),
        ("Arquivo no zip", origem["membro"] or "—"),
    ]
    if mbox:
        out.append(("SHA-256 do arquivo de e-mails (mbox)", mbox.get("sha256") or "—"))
    if origem["posicao"]:
        out.append(("Posição no arquivo", posicao_legivel(str(origem["posicao"]))))
    return out


def contagens_atividade(conn: sqlite3.Connection, fonte_id: int) -> tuple[int, int, int]:
    """Quantos acessos à conta, ações em e-mails e ações no Drive a fonte registrou (cartão e Integridade)."""
    return tuple(
        conn.execute(
            "SELECT coalesce(sum(tipo NOT IN ('email', 'drive', 'fotos')), 0), coalesce(sum(tipo = 'email'), 0), "
            "coalesce(sum(tipo = 'drive'), 0) FROM acessos_conta WHERE fonte_id = ?",
            (fonte_id,),
        ).fetchone()
    )
