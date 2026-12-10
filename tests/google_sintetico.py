"""Retorno do Google sintético: zips externos deflate com zips internos deflate e um PDF de hashes (o texto dele)."""

from __future__ import annotations

import base64
import email.policy
import hashlib
import io
import ipaddress
import json
import random
import zipfile
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path

EMAIL = "fulano.sintetico@gmail.com"
OUTRO = "beltrana.sintetica@gmail.com"
GAIA, GAIA_OUTRO, ANDROID = "123456789012", "210987654321", "1234567890123456789"
APARELHO = "AndroidDeviceConfigurationService.DeviceAndUserProfile"
PROTOCOLO = "108000000-20260101"


def zip_bytes(membros: dict[str, bytes], compressao: int = zipfile.ZIP_DEFLATED) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dados in membros.items():
            z.writestr(zipfile.ZipInfo(nome, (2026, 1, 1, 0, 0, 0)), dados, compressao)
    return b.getvalue()


def texto_grande(semente: int, tamanho: int = 600_000) -> bytes:
    """Compressível mas não repetitivo: gera muitos blocos deflate, com fronteiras no meio do byte."""
    r = random.Random(semente)
    palavras = [bytes(r.choices(b"abcdefghij", k=r.randint(2, 9))) for _ in range(500)]
    return b" ".join(r.choices(palavras, k=tamanho // 5))[:tamanho]


def internos() -> tuple[dict[str, bytes], dict[str, bytes]]:
    """(externo 1: de tudo um pouco; externo 2: só Fotos)."""
    pre, outro = f"{EMAIL}.{GAIA}", f"{OUTRO}.{GAIA_OUTRO}"
    mail = zip_bytes({"Mail/All mail.mbox": texto_grande(1), "Mail.Messages.ExportSummary.txt": b"x"})
    um = {
        f"{pre}.Mail.Messages_001.zip": mail,
        f"{pre}.Mail.Messages_001.001.zip": mail,
        f"{pre}.Keep.Content_001.zip": zip_bytes({"Keep.Content.NoRecords.txt": b""}),
        f"{EMAIL}.{ANDROID}.{APARELHO}_001.zip": zip_bytes({"a.html": b"<p>"}),
        f"{outro}.GoogleAccount.SubscriberInfo_001.zip": zip_bytes({"s.html": b"<p>"}),
        f"{EMAIL}.WazeAccountInfo.csv": b"a,b\n1,2\n",
    }
    dois = {
        f"{pre}.GooglePhotos.PhotoResourceLegal_001.zip": zip_bytes({"Google Photos/Photos/a.jpg": texto_grande(2)})
    }
    return um, dois


def texto_pdf(arquivos: dict[str, bytes]) -> str:
    """Como o pdftotext entrega: nomes e hashes quebrados, cabeçalhos no meio, hífen que às vezes some."""
    linhas = [
        "Google LLC1600 Amphitheatre",
        "ParkwMountain View, California",
        "94043",
        "",
        "Valores de Hash dos Arquivos",
    ]
    for i, nome in enumerate(sorted(arquivos)):
        sha = hashlib.sha512(arquivos[nome]).hexdigest()
        marca = "SHA512-" if i % 3 else "SHA512"
        linhas += [nome[:30], nome[30:] + ":", marca + sha[:80], sha[80:]]
        if i % 2 == 0:
            linhas[-1:-1] = ["", "www.google.com", "2", "\fGoogle LLC1600 Amphitheatre"]
    return "\n".join(linhas) + "\n"


def gerar_retorno(pasta: Path, *, errados: set[str] = frozenset()) -> dict[str, bytes]:
    """Grava os dois externos e um PDF de mentira; ``errados``: nomes cujo hash no "PDF" não confere."""
    pasta.mkdir(parents=True, exist_ok=True)
    um, dois = internos()
    for n, membros in ((1, um), (2, dois)):
        (pasta / f"{PROTOCOLO}-{n}.zip").write_bytes(zip_bytes(membros))
    todos = um | dois
    (pasta / "Valores de Hash 108000000.pdf").write_text(
        texto_pdf({n: (d + b"!" if n in errados else d) for n, d in todos.items()}), encoding="utf-8"
    )
    return todos


# ─── dados cadastrais e agenda (etapa 2) ─────────────────────────────────────

ANDROID_OUTRO = "2222222222222222222"
IMEI = "356938035643809"  # o verificador (último dígito) pode diferir do que o UFDR registra


def subscriber(
    *, nome: str = "Fulano Sintético", atualizado: str = "2026-01-01 10:00:00 Z", acessos: list[tuple] | None = None
) -> bytes:
    """``acessos``: (data, IP, tipo, Android ID em hex, IDFV, user agent)."""
    itens = {
        "Google Account ID": GAIA,
        "Name": nome,
        "e-Mail": EMAIL,
        "Alternate e-Mails": "",
        "Created on": "2019-03-04 05:06:07 Z",
        "Terms of Service IP": "203.0.113.9",
        "Birthday (Month Day, Year)": "April 17, 1990",
        "Services": "Gmail, Android",
        "Status": "Enabled",
        "Last Updated Date": atualizado,
        "Campo Que Não Existia": "valor novo",
        "Recovery SMS": "+5527999990000 [BR]",
    }
    linhas = "".join(f"<li>{k}: {v}</li>" for k, v in itens.items())
    tabela = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in a) + "</tr>" for a in acessos or [])
    cab = "".join(
        f"<th>{c}</th>"
        for c in ("Timestamp", "IP Address", "Activity Type", "Android ID", "Apple iOS IDFV", "Raw User Agents")
    )
    telefone = (
        "<table><tr><th>Phone Number</th><th>Country</th><th>Last Updated</th></tr>"
        "<tr><td>+5527999990000</td><td>BR</td><td>2025-05-05 05:05:05 Z</td></tr></table>"
    )
    return (
        '<head><meta charset="UTF-8"><style>li {color: red}</style></head>'
        f'<h2>GOOGLE SUBSCRIBER INFORMATION</h2><div class="section"><ul>{linhas}</ul></div>'
        f"<b>DEVICE INFORMATION</b><br>{telefone}<h3>IP ACTIVITY</h3>"
        + (f"<table><tr>{cab}</tr>{tabela}</table>" if acessos else "No Activity")
        + "<h3>MADISON INFORMATION</h3><b>No Madison Invitees.</b>"
        "<h4>#### * Google Confidential and Proprietary * ####</h4>"
    ).encode()


def acessos_padrao() -> list[tuple]:
    hexa = f"{int(ANDROID):016x}"
    return [
        ("2025-08-24 21:24:09 Z", "203.0.113.9", "Login", hexa, "", "App/1.0 (Linux; Android 14)"),
        ("2025-08-24 21:24:09 Z", "203.0.113.9", "Login", hexa, "", "App/1.0 (Linux; Android 14)"),
        ("2025-08-25 10:00:00 Z", "2001:db8:1:2:aaaa::1", "Logout", "", "", ""),
        ("2025-08-26 11:00:00 Z", "198.51.100.7", "Failed Login", "", "ABCD-IDFV", "Mozilla/5.0 (Windows NT 10.0)"),
    ]


def ficha(android: str = ANDROID, *, imei: str = IMEI, contas: str = EMAIL, modelo: str = "SM-X000") -> bytes:
    return (
        "<html><head><title>Device Data</title><style>a{}</style></head><body>"
        '<h3 class="category-title">Device and Account Identifiers</h3>\n'
        f"Android ID: {android}<br/>\nMEID(s): <br/>\nIMEI(s): {imei}, 490154203237518<br/>\n"
        f"Serial Number(s): x:SERIE1<br/>\nUsers: {contas}<br/>\nFriendly Name: <br/>\n<hr>\n"
        f"Model: {modelo}<br/>\nBrand: samsung<br/>\nManufacturer: samsung<br/>\nTimezone: America/Sao_Paulo<br/>\n"
        "Security Patch Level: 2025-03-05<br/>\n"
        "Registration Time: May 22, 2023, 7:19:00 PM UTC<br/>\n"
        "Time of Last Data Connection: Nov 3, 2025, 12:00:15 AM UTC<br/>\n"
        "IP address from Last Data Connection: 198.51.100.7<br/>\n</body></html>"
    ).encode()


def linha_do_tempo() -> bytes:
    return json.dumps(
        {
            "gaiaId": GAIA,
            "timelineEnabled": False,
            "timelineDeletionTime": "2025-06-01T12:30:00.123Z",
            "retentionControl": {"retentionWindowDays": 90},
            "deviceSettings": [
                {"devicePrettyName": "Galaxy", "deviceSpec": {"model": "SM-X000"}, "reportingEnabled": False},
                {"devicePrettyName": "iPhone velho", "platformType": "IOS", "reportingEnabled": True},
            ],
        }
    ).encode()


def resumo_exportacao(produto: str, recurso: str, periodo: bool = True) -> dict[str, bytes]:
    datas = (
        "Start of date range: 2025-01-01 00:00:00 UTC\nEnd of date range: 2025-12-31 23:59:59 UTC\n"
        if periodo
        else "Date range not specified.\n"
    )
    texto = f"Export Summary:\n\nResolved Identifier: {GAIA} [Google Account ID]\nService: x\n{datas}"
    return {f"{produto}.{recurso}.ExportSummary.txt": texto.encode()}


def agenda() -> dict[str, bytes]:
    pasta = f"Calendar/{EMAIL} {EMAIL}"
    ics = "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "X-WR-CALNAME:Trabalho",
            "BEGIN:VEVENT",
            "UID:serie@google.com",
            "SUMMARY:Reunião semanal",
            "DTSTART:20250601T130000Z",
            "DTEND:20250601T140000Z",
            "RRULE:FREQ=WEEKLY",
            "EXDATE:20250608T130000Z",
            "ORGANIZER;CN=Fulano:mailto:fulano@x.com",
            "ATTENDEE;CN=Beltrana:mailto:beltrana@x.com",
            "X-GOOGLE-CONFERENCE:https://meet.google.com/aaa-bbbb-ccc",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "UID:serie@google.com",
            "RECURRENCE-ID:20250615T130000Z",
            "SUMMARY:Reunião adiada",
            "DTSTART:20250616T130000Z",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )
    assinantes = {"Subscribers": [{"Data": {"subscriberId": f"g:{int(g):x}"}} for g in (GAIA, GAIA_OUTRO)]}
    return {f"{pasta}/events.ics": ics.encode(), f"{pasta}/subscribers.json": json.dumps(assinantes).encode()}


def internos_dados() -> dict[str, bytes]:
    pre, outro = f"{EMAIL}.{GAIA}", f"{OUTRO}.{GAIA_OUTRO}"
    cadastro = f"{pre}.GoogleAccount.SubscriberInfo_001"
    novos = acessos_padrao()
    return {
        f"{cadastro}.zip": zip_bytes(
            {"Google Account/s.SubscriberInfo.html": subscriber(acessos=novos)}
            | resumo_exportacao("GoogleAccount", "SubscriberInfo")
        ),
        # a mesma conta exportada outro dia: mesmos acessos, cadastro mais antigo com outro nome
        f"{cadastro}.001.zip": zip_bytes(
            {
                "Google Account/s.SubscriberInfo.html": subscriber(
                    nome="Nome Antigo", atualizado="2025-12-01 10:00:00 Z", acessos=novos
                )
            }
        ),
        f"{outro}.GoogleAccount.SubscriberInfo_001.zip": zip_bytes(
            {"Google Account/s.SubscriberInfo.html": subscriber(acessos=[])}
        ),
        f"{EMAIL}.{ANDROID}.{APARELHO}_001.zip": zip_bytes({f"A/Device-{ANDROID}.html": ficha()}),
        f"{EMAIL}.{ANDROID_OUTRO}.{APARELHO}_001.001.zip": zip_bytes(
            {"A/Device-2.html": ficha(ANDROID_OUTRO, imei="", contas=f"{EMAIL}, {OUTRO}", modelo="TV")}
        ),
        f"{pre}.Timeline.Settings_001.zip": zip_bytes(
            {"Timeline/Settings.json": linha_do_tempo()} | resumo_exportacao("Timeline", "Settings", periodo=False)
        ),
        f"{pre}.Calendar.Calendars_001.zip": zip_bytes(agenda() | resumo_exportacao("Calendar", "Calendars")),
        f"{EMAIL}.WazeAccountInfo.csv": (
            b"General info,\nEmail,fulano@x.com\nEntry Date,2020-01-02 03:04:05 UTC\nFull Name,Fulano\n,\n"
            b"Connected accounts,\nGoogle,Fulano\n,\nUser Counters,\nCount,Name\n0,points\n"
        ),
    }


def gerar_dados(pasta: Path, membros: dict[str, bytes] | None = None) -> dict[str, bytes]:
    pasta.mkdir(parents=True, exist_ok=True)
    membros = membros or internos_dados()
    (pasta / f"{PROTOCOLO}-1.zip").write_bytes(zip_bytes(membros))
    (pasta / "Valores de Hash 108000000.pdf").write_text(texto_pdf(membros), encoding="utf-8")
    return membros


# ─── Gmail (etapa 3) ─────────────────────────────────────────────────────────

PDF_ANEXO = b"%PDF-1.4 comprovante sintetico " + bytes(range(256)) * 20
IMAGEM_INLINE = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4


def email_bytes(
    server_id: int,
    rotulos: str,
    *,
    de: str = "beltrana@exemplo.com",
    para: str = EMAIL,
    assunto: str = "Assunto sintético",
    corpo: str = "Corpo do e-mail sintético.",
    data: str | None = "Tue, 3 Jun 2025 10:00:00 -0300",
    message_id: str | None = "",
    anexos: bool = False,
    thread: int | None = None,
    html: str | None = None,
) -> bytes:
    """Os bytes do e-mail como no mbox do Takeout (sem a linha ``From``), em CRLF; ``html`` = parte alternativa."""
    m = EmailMessage()
    m["X-GM-THRID"] = str(thread or server_id)
    m["X-Gmail-Labels"] = rotulos
    m["From"], m["To"], m["Subject"] = de, para, assunto
    if data:
        m["Date"] = data
    if message_id is not None:
        m["Message-ID"] = message_id or f"<{server_id}@exemplo.com>"
    m.set_content(corpo)
    if html:
        m.add_alternative(html, subtype="html")
    if anexos:
        m.add_attachment(PDF_ANEXO, maintype="application", subtype="pdf", filename="comprovante.pdf")
        m.add_attachment(
            IMAGEM_INLINE, maintype="image", subtype="png", filename="logo.png", disposition="inline", cid="<logo>"
        )
        interno = EmailMessage()
        interno["From"], interno["Subject"] = "outro@exemplo.com", "Encaminhado sintético"
        interno.set_content("mensagem anexada")
        m.add_attachment(interno)
    return m.as_bytes(policy=email.policy.SMTP)


def mbox_bytes(emails: list[tuple[int, bytes]]) -> bytes:
    return b"".join(b"From %d@xxx Tue Jun 03 13:00:05 +0000 2025\r\n" % sid + dados + b"\r\n" for sid, dados in emails)


def _objeto(sid: int, *, datas: dict | None = None, historico: list | None = None, ip: str | None = None) -> dict:
    item: dict = {
        "item_key": {"server_id": sid},
        "creation_time_microseconds": 1748955605000000,
        "last_modification_time_us": 1748955606000000,
        "read_ts": 1748955605000000,
        "attributes": {f"//label_date/{k}": v for k, v in (datas or {}).items()},
        "parts": {},
    }
    if ip:
        item["parts"]["fusebox.mail_item.MimePart.in_item"] = {
            "smtp_extra_info": {
                "connecting_ip_string": base64.b64encode(ipaddress.ip_address(ip).packed).decode(),
                "ehlo_host": "mx.exemplo.com",
                "spf_mech_chain": ["ip4:198.51.100.0/24", "-all"],
                "is_ssl_certificate_valid": True,
            }
        }
    if historico:
        item["history"] = {"record": historico}
    return {"item": item}


def registro(tipo: str, mudanca: dict, ip: str | None = None, quando: int = 1748960000) -> dict:
    cliente = {"client_type": "sdpi"} | ({"user_ip": ip} if ip else {})
    return {
        "record_id": quando,
        "type": tipo,
        "thread_update": mudanca,
        "client_context": cliente,
        "transaction_context": {"write_timestamp_us": quando * 1_000_000},
    }


IP_USUARIO = "203.0.113.9"  # o mesmo dos acessos de ``acessos_padrao``
MSG_REPETIDA = "<nas-duas-contas@exemplo.com>"


# Com imagem remota (que a leitura nunca busca) e texto em negrito: o e-mail que o /emails abre em HTML.
HTML_OFERTA = '<p>Veja a <b>oferta</b> sintética.</p><img src="https://rastreio.exemplo.com/p.gif" alt="">'


def emails_gmail() -> list[tuple[int, bytes]]:
    """Os e-mails da conta principal (fixos: fronteiras MIME aleatórias não podem mudar entre as partes)."""
    return [
        (1001, email_bytes(1001, "Inbox,Category Personal,Unread", message_id=MSG_REPETIDA, assunto="Nas duas")),
        (
            1002,
            email_bytes(1002, "Sent,Opened", de=EMAIL, para="beltrana@exemplo.com", anexos=True, assunto="Enviado"),
        ),
        (1003, email_bytes(1003, "Drafts", de=EMAIL, assunto="Rascunho")),
        (1004, email_bytes(1004, "Trash,Category Promotions", assunto="Oferta", html=HTML_OFERTA)),
        (1005, email_bytes(1005, "Spam", assunto="Prêmio")),
        (1006, email_bytes(1006, 'Inbox,Category Updates,"Meu rótulo, com vírgula"', corpo="a\n>From x\nb")),
        (1007, email_bytes(1007, "Inbox", message_id=None, data=None, assunto="Sem data")),
    ]


APAGADO_ID = 2001


def informacoes() -> dict[str, bytes]:
    lixeira = {"label_added": {"label_id": "^k", "label_name": "^k"}}
    objetos = {
        1001: _objeto(1001, ip="198.51.100.25"),
        1002: _objeto(1002, datas={"opened": "2025-06-03T14:00:00.123456Z"}),
        1004: _objeto(
            1004,
            datas={"trash": "2025-06-04T10:00:00.000000Z"},
            historico=[
                registro("LABEL_ADDED", lixeira, IP_USUARIO),
                registro("LABEL_ADDED", lixeira, IP_USUARIO),  # duas no mesmo segundo
                registro("LABEL_REMOVED", {"label_removed": {"label_id": "^zz"}}),  # sem IP
            ],
        ),
        APAGADO_ID: _objeto(
            APAGADO_ID,
            datas={"deleted": "2025-07-01T09:00:00.000000Z"},
            historico=[registro("MESSAGE_DELETED", {"message_deleted": {}}, "2001:db8::7", 1751360400)],
        ),
    }
    pasta = "Mail/All mail Including Spam and Trash"
    # dois objetos colados no mesmo arquivo, como numa thread
    junto = (json.dumps(objetos[1001]) + "\n" + json.dumps(objetos[1002])).encode()
    return {
        f"{pasta}/1001.json": junto,
        f"{pasta}/1004.json": json.dumps(objetos[1004]).encode(),
        f"{pasta}/{APAGADO_ID}.json": json.dumps(objetos[APAGADO_ID]).encode(),
    }


def internos_gmail(*, alterado: bool = False) -> dict[str, bytes]:
    """Conta principal: mbox, ``Deleted.mbox``, MessageInformation e a parte repetida em outra ordem. A outra conta:
    um e-mail com o mesmo Message-ID, sem MessageInformation."""
    pre, outro = f"{EMAIL}.{GAIA}", f"{OUTRO}.{GAIA_OUTRO}"
    meus = emails_gmail()
    repetida = list(reversed(meus))
    if alterado:
        repetida[0] = (1007, repetida[0][1].replace(b"sint", b"SINT"))
    apagado = [(APAGADO_ID, email_bytes(APAGADO_ID, "Deleted", assunto="Apagado de vez"))]
    mbox = "Mail/All mail Including Spam and Trash.mbox"
    deles = [(3001, email_bytes(3001, "Inbox", para=OUTRO, message_id=MSG_REPETIDA, assunto="Nas duas"))]
    return {
        f"{pre}.Mail.Messages_001.zip": zip_bytes({mbox: mbox_bytes(meus), "Mail/Deleted.mbox": mbox_bytes(apagado)}),
        f"{pre}.Mail.Messages_001.001.zip": zip_bytes({mbox: mbox_bytes(repetida)}),
        f"{pre}.Mail.MessageInformation_001.zip": zip_bytes(informacoes()),
        f"{outro}.Mail.Messages_001.zip": zip_bytes({mbox: mbox_bytes(deles)}),
    }


# ─── Drive (etapa 4) ─────────────────────────────────────────────────────────

GAIA_TERCEIRO, GAIA_APAGADA = 300000000001, 300000000002
EMAIL_TERCEIRO = "ciclana@exemplo.com"
PDF_DRIVE = b"%PDF-1.4 contrato sintetico " + bytes(range(256)) * 400
PDF_ANTIGO = b"%PDF-1.4 contrato sintetico, revisao antiga " + bytes(range(256)) * 300
FOTO_DRIVE = b"\xff\xd8\xff\xe0 foto sintetica " + bytes(range(256)) * 50
EMBUTIDA = b"\x89PNG\r\n\x1a\n imagem embutida " + bytes(range(256)) * 10
MINIATURA = b"\xff\xd8\xff miniatura sintetica"
AUDIO_DRIVE = b"ID3 audio sintetico " + bytes(range(256)) * 100
ID_EMBUTIDA = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"
EARTH = b"<html><body>projeto sintetico do earth</body></html>"


def docx_bytes() -> bytes:
    return zip_bytes({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w:document/>"})


def _usuario(gaia: int, email: str | None) -> dict:
    return {"gaia_id": gaia} | ({"user": {"email_address": email, "gaia_id": gaia}} if email else {"error": "x"})


def _ator(gaia: int, ip: str | None = None) -> dict:
    return {"user": {"unknown_user": {"gaia_id": gaia}}} | ({"ip_address": ip} if ip else {})


def evento(quando: str, acoes: list[dict], gaia: int = int(GAIA), ip: str | None = None, item: str = "ID") -> dict:
    return {
        "time": quando,
        "actor": _ator(gaia, ip),
        "actions": acoes,
        "target": {"item_id": {"id": item}, "item": {"mime_type": "application/pdf"}},
    }


def ficha_drive(
    titulo: str,
    *,
    pai: str = "Root",
    modificado: str = "2025-03-02 10:00:00 UTC",
    entradas: list[tuple] = (),
    lixeira: bool = False,
    ip_envio: str | None = None,
    embutidas: list[str] = (),
    eventos: list[dict] = (),
    deltas: list[tuple] = (),
    dono: int = int(GAIA),
) -> bytes:
    """``entradas``: (papel numérico, escopo), além do dono. ``deltas``: (epoch, tipos, IP)."""
    pessoas = [
        _usuario(int(GAIA), EMAIL),
        _usuario(GAIA_TERCEIRO, EMAIL_TERCEIRO),
        _usuario(GAIA_APAGADA, None),
    ]
    lis = {
        "title": titulo,
        "creation_date": "2025-03-01 09:00:00 UTC",
        "modified": modificado,
        "server_creation_date": "2025-03-01 09:00:01 UTC",
        "server_modified": modificado,
        "viewed_by_me": "2025-04-01 12:00:00 UTC",
        "trashed": lixeira,
        "is_explicitly_trashed": lixeira,
        "starred": False,
        "owners": {"user_info": [_usuario(dono, EMAIL if dono == int(GAIA) else EMAIL_TERCEIRO)]},
        "creator_id": {"user_info": [_usuario(int(GAIA), EMAIL)]},
        "parents": {"drive_item": [{"title": pai}]},
        "raw_acl": {
            "protos": [
                {
                    "raw_acl": {
                        "role_decoder_ring": [
                            {"key": 4, "value": "OWNER"},
                            {"key": 3, "value": "WRITER"},
                            {"key": 2, "value": "READER"},
                        ],
                        "gaia_id_dictionary": {"user_info": pessoas},
                        "raw_acl": {
                            "Entries": [{"Role": 4, "Scope": {"GaiaId": dono}}]
                            + [{"Role": r, "Scope": e} for r, e in entradas]
                        },
                    }
                }
            ]
        },
    }
    meta: dict = {"activity_records": {"activity_event_records": list(eventos)}}
    if ip_envio:
        meta["creation_upload_ip_address"] = [ip_envio]
    if embutidas:
        meta["image_embedded_names"] = list(embutidas)
    meta["delta_log_records"] = {
        "item_deltas": [
            {"server_update_time": {"seconds": s}, "change_types": t, "request_info": {"ip_address": ip} if ip else {}}
            for s, t, ip in deltas
        ]
    }
    return json.dumps({"title": titulo, "starred": False, "lis": lis, "lis_metadata": meta}).encode()


def membros_drive() -> dict[str, bytes]:
    publico = (2, {"AllUsers": True})
    pessoa = (3, {"GaiaId": GAIA_TERCEIRO})
    apagada = (2, {"GaiaId": GAIA_APAGADA})
    eventos = [
        evento("2025-03-01 09:00:00 UTC", [{"upload": {}}, {"create": {}}], ip=IP_USUARIO),
        evento("2025-03-02 10:00:00 UTC", [{"edit": {}}]),
        evento("2025-03-03 11:00:00 UTC", [{"view": {}}], ip=IP_USUARIO),
        evento("2025-03-04 08:00:00 UTC", [{"view": {}}], gaia=GAIA_TERCEIRO, ip="198.51.100.77"),
        evento(
            "2025-03-05 08:00:00 UTC",
            [
                {"rename": {"previous_title": "rascunho.pdf"}},
                {
                    "acl_change": {
                        "permission_change": {
                            "added_permissions": [
                                {"role": "EDITOR", "user": {"unknown_user": {"gaia_id": GAIA_TERCEIRO}}}
                            ]
                        }
                    }
                },
            ],
        ),
        evento("2025-03-05 09:00:00 UTC", [{"indexable_content_change": {}}]),
    ]
    repetido = 1741078800  # 2025-03-04 09:00:00 UTC
    p = "Drive/Obra/Fotos/"
    return {
        "Drive/Drive Account-Level User Metadata.json": json.dumps(
            {"target_account_info": {"user": {"email_address": EMAIL, "gaia_id": int(GAIA)}, "gaia_id": int(GAIA)}}
        ).encode(),
        "Drive/contrato.pdf": PDF_DRIVE,
        "Drive/contrato.pdf-info.json": ficha_drive(
            "contrato.pdf",
            entradas=[publico, pessoa, apagada],
            ip_envio=IP_USUARIO,
            eventos=eventos,
            deltas=[
                (1740996000, ["MODIFY_CONTENT"], None),  # 2025-03-03 10:00, sem atividade no instante
                (1740999600, ["VIEW"], "203.0.113.200"),
                (1740906000, ["UPDATE_DRIVE_ITEM"], None),  # 2025-03-02 09:00
                (1740909600, ["VIEW"], None),
                (repetido, ["PROBABLE_FIRST_VIEW"], "198.51.100.5"),
            ],
        ),
        "Drive/contrato-at-2025-03-01T09_00_00.000Z-unpinned.pdf": PDF_ANTIGO,
        "Drive/contrato-at-2025-03-02T10_00_00.000Z-pinned.pdf": PDF_DRIVE,
        "Drive/thumbnail-1-contrato.pdf.jpg": MINIATURA,
        "Drive/contrato.pdf(1)": PDF_ANTIGO,
        "Drive/contrato.pdf-info.json(1)": ficha_drive("contrato.pdf", lixeira=True),
        "Drive/Obra-info.json": ficha_drive("Obra"),
        p + "foto.jpg": FOTO_DRIVE,
        p + "foto.jpg-info.json": ficha_drive("foto.jpg", pai="Fotos", dono=GAIA_TERCEIRO),
        p + "gravacao.mp3": AUDIO_DRIVE,
        p + "gravacao.mp3-info.json": ficha_drive("gravacao.mp3", pai="Fotos"),
        "Drive/Minuta": docx_bytes(),
        "Drive/Minuta-info.json": ficha_drive("Minuta", embutidas=[ID_EMBUTIDA]),
        f"Drive/{ID_EMBUTIDA}": EMBUTIDA,
        "Drive/Terreno": EARTH,
        "Drive/Terreno-info.json": ficha_drive("Terreno"),
        "Drive/thumbnail-1-Terreno.png": EMBUTIDA + b"1",
        "Drive/thumbnail-2-Terreno.png": EMBUTIDA + b"2",
    }


def internos_drive() -> dict[str, bytes]:
    pre = f"{EMAIL}.{GAIA}"
    return {
        f"{pre}.Drive.Drive_001.zip": zip_bytes(membros_drive() | resumo_exportacao("Drive", "Drive")),
        f"{pre}.Drive.Drive_001.001.zip": zip_bytes({"Drive/foto.jpg.NoRecords.txt": b""}),
    }


# ─── backups de celular (etapa 4) ────────────────────────────────────────────

FONE_WA = "5527999990000"
FONE_BUSINESS = "5527888880000"
FOTO_WA = b"\xff\xd8\xff\xe0 foto do backup " + bytes(range(256)) * 30
VOZ_WA = b"OggS nota de voz sintetica " + bytes(range(256)) * 20
DOC_WA = b"%PDF-1.4 documento do backup " + bytes(range(256)) * 15
ONE = b"mms sintetico " + bytes(range(256))


def _wa(pasta: str, nome: str, dados: bytes, *, md5: bytes | None = None, apagado: bool = False) -> dict[str, bytes]:
    base = f"Drive Mobile Backups/{pasta}/{nome}"
    meta = {
        "md5": base64.b64encode(md5 or hashlib.md5(dados).digest()).decode(),
        "size": str(len(dados)),
        "last_update_time": "2025-05-04T15:30:00.123456Z",
        "backup_version": "7",
        "tombstoned": apagado,
        "mime_type": "application/binary",
    }
    return {base: dados, base + "_file_metadata.json": json.dumps(meta).encode()}


def _ab(pacote: str, android: str, formato: str) -> dict[str, bytes]:
    base = f"Drive Mobile Backups/ab_{pacote}_{android}"
    meta = {
        "package_name": pacote,
        "android_id": android,
        "size": "2048",
        "last_update_time": "2025-07-01T10:00:00.5Z",
        "backup_deletion_time": "",
        "internal_metadata": {"encoding": "ENCRYPTED", "format": formato},
    }
    return {f"{base}/backup_metadata.json": json.dumps(meta).encode(), f"{base}/fb": b"\x00cifrado"}


def membros_backup() -> dict[str, bytes]:
    wa = f"wa_{FONE_WA}"
    return (
        _wa(wa, "Media_WhatsApp Images_IMG-20240312-WA0001.jpg", FOTO_WA)
        | _wa(wa, "Media_WhatsApp Images_copia da foto.jpg", FOTO_WA)
        | _wa(wa, "Media_WhatsApp Voice Notes_202411_PTT-20240315-WA0002.opus", VOZ_WA)
        | _wa(wa, "v2_Media_WhatsApp Documents_contrato.pdf", DOC_WA)
        | _wa(wa, "Media_WhatsApp Images_IMG-20240101-WA0009.jpg", b"alterada", md5=hashlib.md5(b"x").digest())
        | _wa(wa, "Media_WhatsApp Stickers_STK-20240101-WA0001.webp", b"RIFF apagada", apagado=True)
        | _wa(wa, "Backups_Stickers_abc.crypt14", b"cifrado")
        | _wa(wa, "Databases_commerce.db.crypt14", b"cifrado 2")
        | _wa(f"wa_{FONE_BUSINESS}", "Media_WhatsApp Business Images_IMG-20240312-WA0001.jpg", FOTO_WA)
        | _wa(f"g1_{ANDROID}", "mms_foto.jpg", ONE)
        | _ab("com.exemplo.app", ANDROID, "FULL_BACKUP")
        | _ab("com.exemplo.outro", ANDROID, "KEY_VALUE")
    )


def internos_backup() -> dict[str, bytes]:
    pre = f"{EMAIL}.{GAIA}"
    dados = zip_bytes(membros_backup() | resumo_exportacao("DriveMobileBackups", "Backup"))
    return {
        f"{pre}.DriveMobileBackups.Backup_001.zip": dados,
        f"{pre}.DriveMobileBackups.Backup_001.001.zip": dados,  # a parte repetida, idêntica
    }


# ─── Minha Atividade (etapa 5) ───────────────────────────────────────────────

GRAVACAO = b"ID3" + bytes(range(256)) * 8
IMAGEM_GEMINI = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 6
MP3 = "2025-01-22_19_16_09_518_UTC.mp3"
FINO = " "  # o Google põe um espaço estreito antes de AM/PM


def link(url: str, texto: str) -> str:
    return f'<a href="{url}">{texto}</a>'


def bloco(
    produto: str,
    linhas: list[str],
    quando: str = "Sep 3, 2025, 2:48:59 AM",
    *,
    direita: str = "",
    detalhe: str | None = None,
    porque: bool = False,
    resposta: str = "",
) -> str:
    rodape = f"<b>Products:</b><br>&emsp;{produto}<br>"
    if detalhe:
        rodape += f"<b>Details:</b><br>&emsp;{detalhe}<br>"
    if porque:
        rodape += "<b>Why is this here?</b><br>&emsp;Porque a configuração estava ligada.<br>"
    corpo = "<br>".join([*linhas, quando.replace(" AM", f"{FINO}AM").replace(" PM", f"{FINO}PM") + " UTC"])
    cel = '<div class="content-cell mdl-cell mdl-cell--'
    return (
        '<div class="outer-cell mdl-cell mdl-cell--12-col mdl-shadow--2dp"><div class="mdl-grid">'
        f'<div class="header-cell mdl-cell mdl-cell--12-col"><p class="mdl-typography--title">{produto}<br></p></div>'
        f'{cel}6-col mdl-typography--body-1">{corpo}<br>{resposta}</div>'
        f'{cel}6-col mdl-typography--body-1 mdl-typography--text-right">{direita}</div>'
        f'{cel}12-col mdl-typography--caption">{rodape}</div></div></div>'
    )


def pagina(*blocos: str) -> bytes:
    return ("<html><head><style>a{}</style></head><body><div>" + "".join(blocos) + "</div></body></html>").encode()


def paginas_atividade() -> dict[str, list[str]]:
    mapa = "https://www.google.com/maps/@-20.2254584,-40.2703133,1637m"
    rota = "https://www.google.com.br/maps/dir//Rua+B/@-20.3001,-40.2901,17z"
    usado = bloco("Google Play Store", ["Used " + link("https://play.google.com/store/apps/details?id=x", "Zap")])
    return {
        "Search": [
            bloco("Search", ["Searched for " + link("https://www.google.com/search?q=a", "placa ABC1D23")]),
            bloco("Search", ["1 notification"], "Sep 2, 2025, 1:00:00 PM"),
            bloco(
                "Search",
                ["Visited " + link("https://www.google.com/url?q=https://www.exemplo.com/p%3Fa%3D1&usg=x", "Pág")],
            ),
        ],
        "Chrome": [
            bloco("Chrome", ["Visited " + link("https://www.google.com/url?q=https://tribunal.jus.br/x", "Consulta")]),
            # o mesmo registro com e sem o "Why is this here?" conta como um; o primeiro tem outro endereço no link
            bloco("Chrome", ["Visited " + link("https://tribunal.jus.br/x", "Consulta")], porque=False),
            bloco("Chrome", ["Visited " + link("https://tribunal.jus.br/x", "Consulta")], porque=True),
        ],
        "Ads": [bloco("Ads", ["Visited " + link("https://loja.com.br", "Loja")], detalhe="From Google Ads")],
        "Google Play Store": [usado, usado, usado],
        "YouTube": [
            bloco(
                "YouTube",
                [
                    "Watched " + link("https://www.youtube.com/watch?v=1", "Vídeo"),
                    link("https://www.youtube.com/channel/c", "Canal X"),
                ],
            )
        ],
        "Maps": [
            bloco("Maps", [link(mapa, "Viewed area around Rua A")]),
            bloco("Maps", ["Directions to " + link(rota, "Rua B"), "Current location", "Rua B"]),
        ],
        "Discover": [bloco("Discover", ["3 cards in your feed"], "Aug 1, 2025, 8:00:00 AM")],
        "Gemini Apps": [
            bloco(
                "Gemini Apps", ["Prompted Como se chama"], resposta="<h2>Vejamos</h2><p><strong>Depende</strong>.</p>"
            )
        ],
        "Voice Match": [
            bloco(
                "Voice Match",
                ["Trained voice model"],
                "Jan 22, 2025, 7:16:09 PM",
                direita=f'<audio controls><source src="{MP3}" type="audio/mpeg">Audio file: {MP3}</audio><br>',
                detalhe="Started by hotword",
            )
        ],
    }


def exclusoes_csv() -> dict[str, bytes]:
    def usec(texto: str) -> int:
        return int(datetime.fromisoformat(texto).replace(tzinfo=UTC).timestamp() * 1_000_000)

    cabecalho = "Timestamp,Potentially Impacted Products,Deletion Marker Info\n"
    primaria = cabecalho
    # exclusão automática: três vezes, tudo com mais de 18 meses
    for quando, ate in (("2025-08-01", "2024-02-01"), ("2025-08-05", "2024-02-05"), ("2025-08-09", "2024-02-09")):
        primaria += (
            f'{quando} 10:00:00 Z,ADS;YOUTUBE,"corpus_group_delete \t {{ corpus_group: 64 min_timestamp_usec: 0 '
            f'max_timestamp_usec: {usec(ate)} }}"\n'
        )
    primaria += (
        f'2025-06-20 12:00:00 Z,GOOGLE_SEARCH,"corpus_delete \t {{ corpus: 2 min_timestamp_usec: {usec("2025-06-19")} '
        f'max_timestamp_usec: {usec("2025-06-20")} }}"\n'
        '2025-06-20 12:30:00 Z,GOOGLE_MAPS,"primary_footprint_delete \t { event_id { time_usec: 1750377975931483 } }"\n'
    )
    secundaria = "Processed Timestamp,Original Event Timestamp,Product\n"
    for i in range(1100):
        secundaria += (
            f"2025-06-20 13:00:00 Z,2019-01-01 {i // 3600:02d}:{i // 60 % 60:02d}:{i % 60:02d} Z,GOOGLE_SEARCH\n"
        )
    secundaria += "2025-06-20 13:00:00 Z,2019-01-01 00:00:00 Z,GOOGLE_SEARCH\n" * 5  # linha repetida no arquivo
    secundaria += "2025-06-21 01:00:00 Z,2024-05-05 05:05:05 Z,GOOGLE_MAPS\n" * 3
    pasta = "My Activity/Deletion Markers"
    return {
        f"{pasta}/PRIMARY.csv": primaria.encode(),
        f"{pasta}/SECONDARY.csv": secundaria.encode(),
        "My Activity/Settings/BARD_DATA_COLLECTION.csv": (
            b"Setting,Timestamp,Status\nBARD_DATA_COLLECTION,2024-10-31 21:08:13 Z,On\n"
        ),
    }


def internos_atividade() -> dict[str, bytes]:
    def membros(extra: list[str]) -> dict[str, bytes]:
        paginas = paginas_atividade()
        paginas["Search"] = paginas["Search"] + extra
        saida = {f"My Activity/{p}/MyActivity.html": pagina(*b) for p, b in paginas.items()}
        saida[f"My Activity/Voice Match/{MP3}"] = GRAVACAO
        saida["My Activity/Gemini Apps/image-1.gtraw"] = IMAGEM_GEMINI
        saida["My Activity/Gemini Apps/123-1.gtraw"] = IMAGEM_GEMINI
        return saida | exclusoes_csv() | resumo_exportacao("MyActivity", "MyActivity")

    pre = f"{EMAIL}.{GAIA}.MyActivity.MyActivity"
    a_mais = bloco("Search", ["Searched for " + link("https://www.google.com/search?q=b", "só na parte repetida")])
    cadastro = f"{EMAIL}.{GAIA}.GoogleAccount.SubscriberInfo_001.zip"
    return {
        cadastro: zip_bytes({"Google Account/s.SubscriberInfo.html": subscriber()}),
        f"{pre}_001.zip": zip_bytes(membros([])),
        f"{pre}_001.001.zip": zip_bytes(membros([a_mais])),
    }


# ─── Google Fotos (etapa 6) ──────────────────────────────────────────────────

FOTO_GPS = b"\xff\xd8\xff foto com local " + bytes(range(256)) * 30
FOTO_APARELHO = b"\xff\xd8\xff foto do aparelho " + bytes(range(256)) * 20
HEIC_LIVE = b"\x00\x00\x00\x18ftypheic parada " + bytes(range(256)) * 10
VIDEO_LIVE = b"\x00\x00\x00\x14ftypqt   vivo " + bytes(range(256)) * 12
VIDEO_FOTOS = b"\x00\x00\x00\x14ftypmp42 filme " + bytes(range(256)) * 14
FOTO_EXCLUIDA = b"\xff\xd8\xff excluida " + bytes(range(256)) * 5
FOTO_SEM_FICHA = b"\x89PNG\r\n\x1a\n sem ficha " + bytes(range(256)) * 4
IP_FOTOS = "203.0.113.9"
ENVIO = "2025-05-10T12:00:05.123Z"
CAPTURA = int(datetime(2024, 3, 12, 15, 30, tzinfo=UTC).timestamp())


def marca_exclusao(photo_id: int, expurgo: str | None) -> dict:
    n, b = photo_id, bytearray([0x08])
    while True:
        b.append((n & 127) | (128 if n > 127 else 0))
        n >>= 7
        if not n:
            break
    r = {"entityDeletionRecord": {"entityType": "PHOTO", "entityId": base64.b64encode(bytes(b)).decode()}}
    return r | ({"purgeTime": expurgo} if expurgo else {})


def ficha_foto(
    titulo: str,
    photo_id: int,
    *,
    fonte: str = "EXIF",
    ajuste: str = "TZ_FROM_EXIF_OFFSET_TIME",
    local: tuple[float, float] | None = None,
    landmark: str | None = None,
    envio: str = ENVIO,
    copia: bool = False,
    excluida: dict | None = None,
) -> bytes:
    geo = {}
    if local:
        geo = {"exifLocation": {"geoLocation": {"latitudeDegrees": local[0], "longitudeDegrees": local[1]}}}
    if landmark:
        geo["body"] = {"geo": {"landmark": [{"name": landmark, "score": 0.3}]}}
    d = {
        "photoTextFields": {"photo": {"header": {"title": titulo, "description": ""}}},
        "photosIdentifiers": {"photo": {"header": {"photoId": str(photo_id), "streamIdList": ["camera_sync"]}}},
        "photoTimestamps": {
            "photo": {
                "header": {
                    "timeStamp": str(CAPTURA),
                    "timeZoneOffsetSec": "-10800",
                    "timeStampInfoList": [{"source": fonte}, {"source": fonte, "adjustment": ajuste}],
                }
            }
        },
        "photoMetadata": {
            "photo": {
                "header": {"heritage": "COPY" if copia else "ORIGINAL_UPLOAD", "uploadIpAddress": IP_FOTOS},
                "body": {"uploadDeviceInfo": {"manufacturer": "samsung", "model": "SM-X000"}},
                "origin": {"uploadTime": envio},
            }
        },
        "photoExif": {"photo": {"body": {"exifCameraMake": "samsung", "exifCameraModel": "SM-X000"}}},
        "photoLocationInformation": {"photo": geo},
        "deletedPhotos": {"photo": {"deleted": excluida} if excluida else {}},
    }
    return json.dumps(d).encode()


def membros_fotos() -> list[dict[str, bytes]]:
    """Duas partes: a ficha da foto com local e o vídeo da Live Photo estão na parte que não tem a foto."""
    p, a = "Google Photos/Photos/", "Google Photos/Albums/Viagem (111)/"
    um = {
        p + "IMG_0001-111.jpg": FOTO_GPS,
        p + "IMG_0002-222.jpg": FOTO_APARELHO,
        p + "IMG_0002-222.jpg.json": ficha_foto(
            "IMG_0002.jpg", 222, fonte="CLIENT", ajuste="TZ_FROM_REQUEST_IP", copia=True
        ),
        p + "IMG_0003-333.heic": HEIC_LIVE,
        p + "IMG_0003-333.heic.json": ficha_foto("IMG_0003.heic", 333, landmark="Ponte Sintética"),
        p + "IMG_0005-555.jpg": FOTO_EXCLUIDA,
        p + "IMG_0005-555.jpg.json": ficha_foto(
            "IMG_0005.jpg",
            555,
            excluida={"tombstoneSourceInfo": {"deleteSource": "SYSTEM_DELETE", "deleteTimeMs": "1761495841925"}},
        ),
        p + "semficha.png": FOTO_SEM_FICHA,
    }
    dois = {
        # JSON inválido como o do Google: "{ ,"
        p + "IMG_0001-111.jpg.json": b"{ ,"
        + ficha_foto("IMG_0001.jpg", 111, local=(-20.3, -40.29), envio="2025-05-10T12:00:40Z")[1:],
        p + "IMG_0003-333.heic(1)": VIDEO_LIVE,
        p + "VID_0004-444.mp4": VIDEO_FOTOS,
        p + "VID_0004-444.mp4.json": ficha_foto("VID_0004.mp4", 444, local=(0, 0), envio="2025-05-11T08:00:00Z"),
        a + "IMG_0002.jpg": FOTO_APARELHO,
        a + "metadata.json": b"{}",
        "Google Photos/Deletion Markers.json(1)": json.dumps(
            {
                "defaultContent": {
                    "entityDeletionRecord": [
                        marca_exclusao(555, "2025-10-26T10:00:00Z"),
                        marca_exclusao(99999, "2025-10-26T11:00:00Z"),
                        marca_exclusao(88888, None),
                    ]
                }
            }
        ).encode(),
        "Google Photos/User/Device Identifier.json": json.dumps(
            {"defaultContent": {"userDevice": [{"dusi": "AAA", "firstActiveTimestamp": "2024-01-01T00:00:00Z"}]}}
        ).encode(),
        "Google Photos/User/User Information.json": json.dumps(
            {"usersMetadata": {"user": {"userColumn": {"numPhotos": "105000", "numVideos": "4500"}}}}
        ).encode(),
    }
    return [um, dois]


def internos_fotos() -> dict[str, bytes]:
    pre = f"{EMAIL}.{GAIA}.GooglePhotos.PhotoResourceLegal"
    return {f"{pre}_{n:03}.zip": zip_bytes(m) for n, m in enumerate(membros_fotos(), 1)}


def gerar_entrega_fotos(pasta: Path) -> dict[str, bytes]:
    """Externo 1 misto (cadastro e a parte 1 das Fotos); externo 2 só de Fotos, de duas contas."""
    um_f, dois_f = (zip_bytes(m) for m in membros_fotos())
    pre = f"{EMAIL}.{GAIA}.GooglePhotos.PhotoResourceLegal"
    outro = f"{OUTRO}.{GAIA_OUTRO}.GooglePhotos.PhotoResourceLegal_001.zip"
    um = internos_dados() | {f"{pre}_001.zip": um_f}
    dois = {f"{pre}_002.zip": dois_f, outro: zip_bytes({"Google Photos/Photos/outra.jpg": FOTO_SEM_FICHA})}
    pasta.mkdir(parents=True, exist_ok=True)
    for n, membros in ((1, um), (2, dois)):
        (pasta / f"{PROTOCOLO}-{n}.zip").write_bytes(zip_bytes(membros))
    todos = um | dois
    (pasta / "Valores de Hash 108000000.pdf").write_text(texto_pdf(todos), encoding="utf-8")
    return todos


# ─── dados cadastrais: um ofício por subpasta, carta com os hashes ────────────

CAD_EMAIL = "fulano-de-tal@exemplo.com"  # o hífen cai no fim da linha da carta
CAD_GAIA = "100000000001"
CAD_REDUZIDA = "ciclano@exemplo.com"  # conta antiga: cadastro reduzido
CAD_GAIA_REDUZIDA = "100000000002"
CAD_ANDROID = "3000000000000000011"  # aparelho da conta pedida no ofício 2 e alvo do IMEI A no ofício 1
CAD_ANDROID_DUPLO = "3000000000000000029"  # dual SIM: dois IMEIs chegam a ele
IMEI_A, IMEI_B, IMEI_C = "351111110000017", "352222220000025", "353333330000033"
IMEI_SEM, IMEI_SEM_2 = "355555550000059", "356666660000067"
CAD_SEM_CONTA = "inexistente@exemplo.com"
OFICIOS = {
    "imei": ("OF-001-2026 - Google 100000001", "100000001", "200000001"),
    "conta": ("OF-002-2026 - Google 100000002", "100000002", "200000002"),
    "repetido": ("OF-003-2026 - Google 100000003", "100000003", "200000003"),
}
ANEXO_CARTA = b"%PDF-1.4 anexo padrao sintetico " + bytes(range(256)) * 4


def resumo_cadastral(origem: str, tipo: str, caminho: list[tuple[str, str]], servico: str, inicio: str) -> bytes:
    """ExportSummary como o do retorno de dados cadastrais (rótulos do Google, valores inventados)."""
    via = " -> ".join(f"{v} [{t}]" for v, t in caminho)
    resolvido = caminho[-1]
    extra = (
        f"Email Address Associated with Google Account ID: {origem}\n"
        if tipo == "Email Address" and servico == "Google Account"
        else ""
    )
    return (
        "****All information contained alongside this file within the ZIP container is Google Confidential and "
        "Proprietary****\n\nExport Summary\n\n"
        f"Originating Identifier: {origem} [{tipo}]\nResolved Identifier: {resolvido[0]} [{resolvido[1]}]\n"
        f"Resolution Path: {via}\n{extra}Service: {servico}\nResource: x\n\n"
        f"Start of date range: {inicio} 03:00:00 UTC\nEnd of date range: 2026-01-01 02:59:59 UTC\n\n" + "-" * 96 + "\n"
    ).encode()


def _sem_registros(resumo: bytes) -> bytes:
    return zip_bytes(
        {
            f"{APARELHO}.ExportSummary.txt": resumo,
            "NoRecords.txt": b"There are no responsive records.\n",
        }
    )


def _imei(imei: str, android: str, inicio: str = "2020-01-01") -> bytes:
    resumo = resumo_cadastral(
        imei, "IMEI", [(imei, "IMEI"), (android, "Android ID")], "Android Device Configuration Service", inicio
    )
    return _sem_registros(resumo)


def subscriber_cadastral(*, reduzida: bool = False, recuperacao_cruzada: bool = False) -> bytes:
    """Cadastro sem a tabela de IPs; ``Last Logins`` é uma linha com datas. A conta antiga vem reduzida.
    ``recuperacao_cruzada`` (só na reduzida): o mesmo telefone de recuperação da outra conta e, como e-mail de
    recuperação, o e-mail dela (os cruzamentos entre contas da etapa 4)."""
    if reduzida:
        itens = {
            "Google Account ID": CAD_GAIA_REDUZIDA,
            "e-Mail": CAD_REDUZIDA,
            "Created on": "2012-02-03 10:00:00 Z",
            "Deletion Date": "2025-10-14 12:00:00 Z",
            "Last Logins": "2025-10-01 08:00:00 Z",
        }
        if recuperacao_cruzada:
            itens |= {"Recovery e-Mail": CAD_EMAIL.upper(), "Recovery SMS": "+55 27 90000-0001 [BR]"}
    else:
        itens = {
            "Google Account ID": CAD_GAIA,
            "Name": "Fulano de Tal",
            "e-Mail": CAD_EMAIL,
            "Created on": "2005-09-14 11:00:00 Z",
            "Services": "Gmail, Android",
            "Last Updated Date": "2025-12-01 10:00:00 Z",
            "Last Logins": "2025-08-07 10:00:00 Z, 2025-08-06 09:00:00 Z, 2025-08-04 08:00:00 Z",
            "Recovery e-Mail": "beltrano@exemplo.net",
            "Recovery SMS": "+5527900000001 [BR]",
        }
    linhas = "".join(f"<li>{k}: {v}</li>" for k, v in itens.items())
    return (
        f'<h2>GOOGLE SUBSCRIBER INFORMATION</h2><div class="section"><ul>{linhas}</ul></div>'
        "<h4>#### * Google Confidential and Proprietary * ####</h4>"
    ).encode()


def internos_oficios(*, recuperacao_cruzada: bool = False) -> dict[str, dict[str, bytes]]:
    """Os três ofícios: só IMEI (com preservado e dual SIM), por conta (com IMEI do ofício 1 chegando ao aparelho dela)
    e um que repete o nome de um zip do ofício 1 com outro conteúdo. ``recuperacao_cruzada``: ver
    ``subscriber_cadastral``."""
    ap = "AndroidDeviceConfigurationService.DeviceAndUserProfile"
    imei = {
        f"{IMEI_A}.{CAD_ANDROID}.{ap}_001.zip": _imei(IMEI_A, CAD_ANDROID),
        f"{IMEI_A}.{CAD_ANDROID}.Preserved_002.{ap}_001.zip": _imei(IMEI_A, CAD_ANDROID, "2019-06-01"),
        f"{IMEI_B}.{CAD_ANDROID_DUPLO}.{ap}_001.zip": _imei(IMEI_B, CAD_ANDROID_DUPLO),
        f"{IMEI_C}.{CAD_ANDROID_DUPLO}.{ap}_001.001.zip": _imei(IMEI_C, CAD_ANDROID_DUPLO),
    }
    via_conta = [(CAD_EMAIL, "Email Address"), (CAD_GAIA, "Google Account ID"), (CAD_ANDROID, "Android ID")]
    conta = {
        f"{CAD_EMAIL}.{CAD_GAIA}.GoogleAccount.SubscriberInfo_001.zip": zip_bytes(
            {
                "GoogleAccount.SubscriberInfo.ExportSummary.txt": resumo_cadastral(
                    CAD_EMAIL,
                    "Email Address",
                    [(CAD_EMAIL, "Email Address"), (CAD_GAIA, "Google Account ID")],
                    "Google Account",
                    "2020-01-01",
                ),
                "Google Account/fulano.SubscriberInfo.html": subscriber_cadastral(),
            }
        ),
        f"{CAD_REDUZIDA}.{CAD_GAIA_REDUZIDA}.GoogleAccount.SubscriberInfo_001.001.zip": zip_bytes(
            {
                "Google Account/ciclano.SubscriberInfo.html": subscriber_cadastral(
                    reduzida=True, recuperacao_cruzada=recuperacao_cruzada
                )
            }
        ),
        f"{CAD_EMAIL}.{CAD_ANDROID}.{ap}_001.zip": _sem_registros(
            resumo_cadastral(
                CAD_EMAIL, "Email Address", via_conta, "Android Device Configuration Service", "2020-01-01"
            )
        ),
        f"{CAD_EMAIL}.{CAD_ANDROID}.Preserved_001.{ap}_001.zip": _sem_registros(
            resumo_cadastral(
                CAD_EMAIL, "Email Address", via_conta, "Android Device Configuration Service", "2019-01-01"
            )
        ),
    }
    repetido = {f"{IMEI_A}.{CAD_ANDROID}.{ap}_001.zip": _imei(IMEI_A, CAD_ANDROID, "2021-01-01")}
    return {"imei": imei, "conta": conta, "repetido": repetido}


def _quebrar(texto: str, largura: int) -> list[str]:
    return [texto[i : i + largura] for i in range(0, len(texto), largura)]


def texto_carta(
    ref: str,
    arquivos: dict[str, bytes],
    *,
    nao_localizados: list[str] = (),
    data: str = "12/25/2026",
    autos: str = "000/2026",
) -> str:
    """Como o ``pdftotext -raw`` entrega a carta: cabeçalho em linhas soltas, a lista dos não localizados quebrada, e na
    seção de hashes nome e hash cortados em qualquer ponto (o e-mail com hífen, logo depois dele), com o cabeçalho
    da página no meio."""
    cab = ["Google LLC", "1600 Amphitheatre Parkway", "Mountain View, California 94043", "www.google.com"]
    linhas = [*cab, f"Mountain View, {data} (MM/DD/AAAA)", f"Autos n. {autos}", "", "Excelentíssima Autoridade,"]
    if nao_localizados:
        linhas += [
            "Não pudemos localizar nenhum registro ou atividade para as conta(s) Google " + nao_localizados[0] + ",",
            *(f"{x}," for x in nao_localizados[1:]),
            "dentro",
            "do período estabelecido em",
            "seu pedido.",
        ]
    linhas += ["1. Esclarecimentos gerais:", "texto padrão", f"Ref. Interna: {ref}", "\f" + cab[0], *cab[1:]]
    linhas += [f"Mountain View, {data} (MM/DD/AAAA)", f"Autos n. {autos}", f"Ref. Interna: {ref}"]
    linhas += ["Valores de Hash dos Arquivos Produzidos", ""]
    for i, nome in enumerate(sorted(arquivos)):
        sha = hashlib.sha512(arquivos[nome]).hexdigest()
        if "-" in nome.split("@")[0]:
            corte = nome.index("-") + 1
            partes = [nome[:corte], nome[corte:]]
        else:
            partes = _quebrar(nome, 71)
        partes[-1] += ":"
        linhas += [*partes, sha[:68], sha[68:]]
        if i == 1:
            linhas += ["", "\f" + cab[0], *cab[1:], ""]
    return "\n".join(linhas) + "\n"


def gerar_oficios(
    pasta_mae: Path,
    *,
    errados: set[str] = frozenset(),
    sem_carta: str | None = None,
    recuperacao_cruzada: bool = False,
) -> dict[str, dict[str, bytes]]:
    """Pasta-mãe com os três ofícios, cada um com externo, carta (texto), anexo e ``Dados extraidos/`` (cópia do
    analista, a ignorar). ``errados``: nomes cujo hash na carta não confere. ``recuperacao_cruzada``: ver
    ``subscriber_cadastral``."""
    todos = internos_oficios(recuperacao_cruzada=recuperacao_cruzada)
    nao_loc = {"imei": [IMEI_SEM, IMEI_SEM_2], "conta": [CAD_SEM_CONTA], "repetido": [IMEI_SEM]}
    for chave, (pasta, ref, protocolo) in OFICIOS.items():
        d = pasta_mae / pasta
        (d / "Dados extraidos").mkdir(parents=True, exist_ok=True)
        (d / "Dados extraidos" / "copia.txt").write_text("desempacotado pelo analista")
        membros = todos[chave]
        (d / f"{protocolo}-20261225-1.zip").write_bytes(zip_bytes(membros))
        (d / f"Anexo {ref}.pdf").write_bytes(ANEXO_CARTA)
        if chave != sem_carta:
            na_carta = {n: (b + b"!" if n in errados else b) for n, b in membros.items()}
            (d / f"Carta {ref}.pdf").write_text(
                texto_carta(ref, na_carta, nao_localizados=nao_loc[chave]), encoding="utf-8"
            )
    return todos
