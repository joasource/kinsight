"""Gravação do UFDR: mensagens, chats, SMS, ligações e contatos."""

from __future__ import annotations

from pathlib import PurePosixPath

from kinsight.ingest.ufdr import (
    app_da_fonte,
    decodificador,
    telefone_do_id,
)

from ..comum import SISTEMA, _b, _ident, _iso, _j, _texto_ligacao, resposta_do_modelo, tipo_anexo
from .itens import _Itens


class _Mensagens(_Itens):
    # modelos ──────────────────────────────────────────────────────────────────
    def mensagem(self, m: dict, app: str, conta_id: int, conversa_id: int, titular: str | None) -> None:
        dec = decodificador(m.get("Source"))
        de = m.get("From") if isinstance(m.get("From"), dict) else None
        uid = m.get("Identifier")
        anexos_xml = [a for a in (m.get("Attachments") or []) if a]
        if isinstance(m.get("Attachment"), dict) and not anexos_xml:
            anexos_xml = [m["Attachment"]]
        if not (m.get("Body") or anexos_xml or de or m.get("To")):
            self.res.vazias += 1  # registro sem conteúdo (ex.: "Recents" do iPhone): nada a mostrar
            return
        ligados = [(an, *self.localizar(an, uid, app)) for an in anexos_xml]
        extras = m.get("MessageExtraData") or []
        rotulos = [e.get("Label") for e in extras if e.get("_tipo") == "MessageLabel" and e.get("Label")]
        resposta = resposta_do_modelo(extras)
        # Formato antigo: ReplyMessageData. Formato 2025+: QuotedMessageData(Label="Reply") traz OriginalMessageID
        # na maioria dos casos; quando não traz, o fallback usa o banco do WhatsApp (msgstore/ChatStorage).
        resposta_uid = (resposta or {}).get("OriginalMessageID") or (
            self.citacoes_wa.get(uid or "") if app == "whatsapp" else None
        )
        # QuotedMessageData também aparece em apagadas e encaminhadas; resposta é só a de rótulo "Reply".
        citada = resposta_uid is None and "Reply" in rotulos
        # UFDR mais novo (Cellebrite 2025+) só tem o rótulo "Forwarded"; o antigo traz os dois.
        encaminhada = int("Forwarded" in rotulos or any(e.get("_tipo") == "ForwardedMessageData" for e in extras))
        sistema = _ident(de) == SISTEMA or "System" in rotulos
        if sistema:
            tipo = "sistema"
        elif ligados:
            an, a, _v = next(((x, y, v) for x, y, v in ligados if y), ligados[0])
            tipo = tipo_anexo(
                an.get("ContentType"),
                (PurePosixPath(a.caminho).name if a else an.get("Filename")),
                an.get("URL"),
                a is not None,
            )
            if tipo == "link" or (tipo == "outro" and not a):
                tipo = "texto"  # link compartilhado ou anexo vazio: vale o texto da mensagem
        else:
            tipo = "texto"
        principal = next(((an, a, v) for an, a, v in ligados if a), ligados[0] if ligados else None)
        a = principal[1] if principal else None
        local = self.extrair(a)[0] if a else None
        nome = (
            (PurePosixPath(a.caminho).name if a else None)
            or (principal[0].get("Filename") if principal else None)
            or f"mensagem-{uid or m['_id'][:8]}"
        )
        de_titular = _b(de.get("IsPhoneOwner")) if de and not sistema else None
        if de_titular is None and titular and de and not sistema:
            de_titular = int(_ident(de) == titular)
        detalhes = {
            "para": [{"id": _ident(p), "nome": p.get("Name")} for p in (m.get("To") or []) if _ident(p)],
            "rotulos": [r for r in rotulos if r != "System"],
            "resposta_texto": (resposta or {}).get("OriginalMessageBody"),
            "resposta_sem_alvo": 1 if citada else None,  # responde a uma mensagem que o relatório não identifica
            "tipo_fonte": m.get("Type"),
            "plataforma": m.get("Platform"),
            "fonte": m.get("Source"),
            "anexos_sem_arquivo": sum(1 for _an, x, _v in ligados if x is None) or None,
        }
        item_id = self.item(
            tipo=tipo,
            app=app,
            conta_id=conta_id,
            conversa_id=conversa_id,
            m=m,
            ts=m.get("TimeStamp"),
            nome=nome,
            texto=m.get("Body"),
            remetente=de,
            de_titular=de_titular,
            msg_uid=uid,
            detalhes=detalhes,
            arquivo=(a, local, principal[2] if principal else None),
            resposta_uid=resposta_uid,
            encaminhada=encaminhada or None,
            status_msg=m.get("Status"),
            dec=dec,
        )
        self.anexos(item_id, ligados)
        self.res.mensagens += 1

    @staticmethod
    def dono(ch: dict) -> dict | None:
        """Participante titular do chat (IsPhoneOwner), pela lista de participantes ou pelas mensagens."""
        dono = next((p for p in ch.get("Participants") or [] if p.get("IsPhoneOwner")), None)
        if dono is None:
            dono = next(
                (
                    m.get("From")
                    for m in ch.get("Messages") or []
                    if isinstance(m.get("From"), dict) and m["From"].get("IsPhoneOwner")
                ),
                None,
            )
        return dono

    def chat(self, ch: dict, dono_app: dict | None = None) -> None:
        """``dono_app``: titular do aplicativo, para chats em que a fonte não marca o titular."""
        app = app_da_fonte(ch.get("Source"))
        partes = ch.get("Participants") or []
        dono = self.dono(ch)
        inferido = dono is None and dono_app is not None
        dono = dono or dono_app
        mensagens = []
        genie = decodificador(ch.get("Source")) == "genie"
        for m in ch.get("Messages") or []:
            if genie:
                chave = (
                    app,
                    _iso(m.get("TimeStamp")),
                    _ident(m.get("From")),
                    m.get("Body"),
                    tuple(a.get("Filename") for a in m.get("Attachments") or []),
                )
                if chave in self.vistos:
                    self.res.genie_repetidas += 1
                    continue
                self.vistos.add(chave)
            mensagens.append(m)
        vazias = [
            m
            for m in mensagens
            if not (m.get("Body") or m.get("Attachments") or m.get("Attachment") or m.get("From") or m.get("To"))
        ]
        if vazias and len(vazias) == len(mensagens) and not partes:
            self.res.vazias += len(vazias)
            return  # só registros sem conteúdo (ex.: "Recents" do iPhone): não cria conversa
        if not mensagens:
            return  # chat vazio (ou só repetições do Genie): não cria conversa
        conta_id = self.conta(app, _ident(dono), (dono or {}).get("Name"))
        conta_num = telefone_do_id(_ident(dono))
        jid = ch.get("Id") or f"{decodificador(ch.get('Source'))}:{ch['_id']}"
        conversa_id = self.conversa(
            conta_id,
            conta_num,
            app,
            jid,
            nome=ch.get("Name"),
            n_participantes=len(partes),
            notas="Titular não indicado no relatório: atribuído ao titular do aplicativo" if inferido else None,
        )
        self.membros(conversa_id, partes)
        for m in mensagens:
            self.mensagem(m, app, conta_id, conversa_id, _ident(dono))

    def sms(self, m: dict) -> None:
        """Mensagem fora de chat (SMS/MMS do aparelho): conversa pelo número da outra parte."""
        de = m.get("From") if isinstance(m.get("From"), dict) else None
        para = m.get("To") or []
        titular = next((p for p in [de, *para] if p and p.get("IsPhoneOwner")), None)
        outro = next((p for p in [de, *para] if p and not p.get("IsPhoneOwner") and _ident(p)), None)
        conta_id = self.conta("sms", _ident(titular), (titular or {}).get("Name"))
        ident = _ident(outro) or "desconhecido"
        tel = telefone_do_id(ident)
        conversa_id = self.conversa(
            conta_id, None, "sms", f"tel:{tel}" if tel else ident, nome=(outro or {}).get("Name")
        )
        self.mensagem(m, "sms", conta_id, conversa_id, _ident(titular))

    def ligacao(self, c: dict, dono_app: dict | None = None) -> None:
        app = app_da_fonte(c.get("Source")) if c.get("Source") else "telefone"
        partes = c.get("Parties") or []
        titular = next((p for p in partes if p.get("IsPhoneOwner") and _ident(p)), None)
        if titular is None and c.get("Account"):
            titular = {"Identifier": c["Account"]}  # o iPhone traz o titular sem identificador; a conta vem à parte
        titular = titular or dono_app
        outros = [p for p in partes if not p.get("IsPhoneOwner") and _ident(p)]
        conta_id = self.conta(app, _ident(titular), (titular or {}).get("Name"))
        if app == "whatsapp":
            jid = _ident(outros[0]) if len(outros) == 1 else f"ligacao-grupo:{c['_id']}"
            if jid and "@" not in jid and telefone_do_id(jid):
                jid = f"{telefone_do_id(jid)}@s.whatsapp.net"
        else:
            tel = telefone_do_id(_ident(outros[0])) if outros else None
            jid = f"tel:{tel}" if tel else (_ident(outros[0]) if outros else "desconhecido")
        conversa_id = self.conversa(
            conta_id,
            telefone_do_id(_ident(titular)),
            app,
            jid,
            nome=outros[0].get("Name") if len(outros) == 1 else None,
            n_participantes=len(partes),
        )
        direcao = c.get("Direction") or c.get("Type")
        video = bool(c.get("VideoCall"))
        dur = c.get("Duration")
        texto = _texto_ligacao(direcao, c.get("Status") or c.get("Type"), dur, video)
        de_titular = {"Outgoing": 1, "Incoming": 0}.get(direcao or "")
        remetente = titular if de_titular == 1 else (outros[0] if outros else None)
        detalhes = {
            "direcao": direcao,
            "situacao": c.get("Status") or c.get("Type"),
            "duracao": dur,
            "video": video or None,
            "partes": [{"id": _ident(p), "nome": p.get("Name")} for p in outros],
            "fonte": c.get("Source") or "Phone",
        }
        self.item(
            tipo="ligacao",
            app=app,
            conta_id=conta_id,
            conversa_id=conversa_id,
            m=c,
            ts=c.get("TimeStamp"),
            nome=f"ligacao-{c['_id'][:8]}",
            texto=texto,
            remetente=remetente,
            de_titular=de_titular,
            msg_uid=None,
            detalhes=detalhes,
            dec=decodificador(c.get("Source")),
        )
        self.res.ligacoes += 1

    def contato(self, c: dict) -> None:
        app = app_da_fonte(c.get("Source")) if c.get("Source") else "telefone"
        grupo = c.get("Group")
        cid = self.conn.execute(
            "INSERT INTO contatos(fonte_id, origem_id, app, decodificador, nome, grupo, estado_origem, detalhes) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(fonte_id, origem_id) DO UPDATE SET nome = excluded.nome, "
            "app = excluded.app, grupo = excluded.grupo, detalhes = excluded.detalhes RETURNING id",
            (
                self.fonte_id,
                c["_id"],
                app,
                decodificador(c.get("Source")),
                (c.get("Name") or "").strip() or None,
                grupo if isinstance(grupo, str) else None,
                c["_attrs"].get("deleted_state"),
                _j({"fonte": c.get("Source"), "notas": c.get("Notes"), "origem": self.origem(c["_id"])}),
            ),
        ).fetchone()[0]
        self.conn.execute("DELETE FROM contato_ids WHERE contato_id = ?", (cid,))
        for e in c.get("Entries") or []:
            tipo = {"PhoneNumber": "telefone", "UserID": "usuario", "EmailAddress": "email", "WebAddress": "site"}.get(
                e.get("_tipo") or ""
            )
            valor = (e.get("Value") or "").strip()
            if not tipo or not valor:
                continue
            norm = telefone_do_id(valor) if tipo in ("telefone", "usuario") else None
            if tipo == "usuario" and norm:
                tipo = "telefone"  # JID de telefone (WhatsApp) → telefone
            norm = norm or valor.lower()
            self.conn.execute(
                "INSERT OR IGNORE INTO contato_ids(contato_id, tipo, valor, valor_norm, categoria) VALUES (?,?,?,?,?)",
                (cid, tipo, valor, norm, e.get("Category") or e.get("Domain")),
            )
        self.res.contatos += 1
