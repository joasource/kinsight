"""Gravação do UFDR: e-mails (modelo ``Email`` do Cellebrite: Gmail, Outlook e Mail do iPhone).

O relatório não traz o ``.eml``, o Message-ID nem Cco: só o corpo (quase sempre HTML), o trecho, a pasta nos rótulos e
a situação. Por isso o item não tem SHA-256 de arquivo (o do corpo fica em ``emails_corpo``), o fio só pode sair do
assunto e dos participantes, e a conta é ``email:<caixa>``, separada da do provedor (Google, iCloud): o mesmo e-mail
visto pelo celular e pelo provedor são provas diferentes, nunca duplicata."""

from __future__ import annotations

import hashlib
import re
import zlib

from kinsight.emails.indice import indexar

from ..comum import _b, _ident
from .mensagens import _Mensagens

_ENDERECO = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+")
_PARECE_HTML = re.compile(r"<\s*(html|body|div|table|p|br|span|a|center|font|img|head|style)\b", re.I)


def _endereco(p: dict | None) -> str | None:
    """Endereço da parte (``Identifier`` também vem como ``feedback=<endereço>`` ou ``(unknown sender)``)."""
    m = _ENDERECO.search(_ident(p) or "")
    return m.group(0).lower() if m else None


class _Emails(_Mensagens):
    def email(self, m: dict) -> None:
        de = m.get("From") if isinstance(m.get("From"), dict) else None
        corpo = m.get("Body") if isinstance(m.get("Body"), str) else ""
        trecho = (m.get("Snippet") or "").strip() if isinstance(m.get("Snippet"), str) else ""
        assunto = (m.get("Subject") or "").strip() if isinstance(m.get("Subject"), str) else ""
        if not (de or assunto or corpo.strip() or trecho):
            self.res.vazias += 1  # ex.: "Recents" do Mail do iPhone, que são contatos recentes e não e-mails
            return
        conta_end = (m.get("Account") or "").strip().lower() or None
        conta = self.conta("email", conta_end, conta_end)
        status = str(m.get("Status") or "")
        remetente = _endereco(de)
        titular = int(
            bool((de or {}).get("IsPhoneOwner"))
            or status in ("Sent", "Unsent")
            or (remetente is not None and remetente == conta_end)
        )
        para = [a for p in m.get("To") or [] if (a := _endereco(p))]
        cc = [a for p in m.get("Cc") or [] if (a := _endereco(p))]
        if titular:
            outro = next((a for a in para + cc if a != conta_end), None) or (para + cc or [None])[0]
            nome_outro = None
        else:
            outro = remetente
            nome_outro = (de or {}).get("Name") or None
        conversa = self.conversa(
            conta, conta_end, "email", f"mail:{outro or '(sem endereço)'}", nome=nome_outro or outro
        )
        # texto do item (busca e triagem): o assunto e o corpo em texto; sem corpo (o Outlook costuma entregar só o
        # trecho), o trecho, avisado em detalhes; o HTML bruto vai para emails_corpo, nunca para o texto
        texto_corpo = ""
        if corpo.strip():
            from kinsight.ingest.apple.itens.formatos import html_para_texto

            texto_corpo = html_para_texto(corpo) if _PARECE_HTML.search(corpo) else corpo.strip()
        so_trecho = not texto_corpo and bool(trecho)
        texto_corpo = texto_corpo or trecho
        assunto = assunto or "(sem assunto)"
        texto = f"Assunto: {assunto}\n\n{texto_corpo}".strip() if texto_corpo else f"Assunto: {assunto}"
        anexos = [a for a in m.get("Attachments") or [] if a]
        ligados = []
        for an in anexos:
            # só pelo file_id: o nome ("image001.png") se repete em e-mails diferentes e ligaria o arquivo errado
            arq = self.indice.pelo_id(an["_attrs"].get("file_id"))
            ligados.append((an, arq, "file_id" if arq else None))
        item = self.item(
            tipo="texto",
            app="email",
            conta_id=conta,
            conversa_id=conversa,
            m=m,
            ts=m.get("TimeStamp"),
            nome=assunto,
            texto=texto,
            remetente={"Identifier": remetente, "Name": (de or {}).get("Name")} if (remetente or de) else None,
            de_titular=titular,
            msg_uid=None,
            detalhes={
                "para": para,
                "cc": cc,
                "anexos_do_email": [
                    {"nome": an.get("Filename") or an.get("Title"), "mime": an.get("ContentType")} for an in anexos
                ],
                "somente_cabecalho": True if not corpo.strip() else None,
                "so_trecho": True if so_trecho else None,
                "pasta_original": m.get("Folder"),
                "rotulos_origem": [r for r in m.get("Labels") or [] if r],
                "status_email": status or None,
                "prioridade": m.get("Priority") if m.get("Priority") not in (None, "Normal") else None,
                "email_ufdr": m.get("Source"),
                "para_nomes": [p.get("Name") for p in m.get("To") or [] if p.get("Name")] or None,
                "titular_da_parte": _b((de or {}).get("IsPhoneOwner")),
            },
        )
        if anexos:
            self.anexos(item, ligados)
        else:
            self.conn.execute("DELETE FROM anexos WHERE audio_id = ?", (item,))
        if corpo.strip():
            bruto = corpo.encode("utf-8")
            self.conn.execute(
                "INSERT INTO emails_corpo(item_id, html, sha256) VALUES (?,?,?) "
                "ON CONFLICT(item_id) DO UPDATE SET html = excluded.html, sha256 = excluded.sha256",
                (item, zlib.compress(bruto, 6), hashlib.sha256(bruto).hexdigest().upper()),
            )
        else:
            self.conn.execute("DELETE FROM emails_corpo WHERE item_id = ?", (item,))
        indexar(self.conn, item)
        self.res.emails += 1
        self.res.emails_sem_corpo += not corpo.strip()
