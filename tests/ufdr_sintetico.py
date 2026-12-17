# ruff: noqa: E501  (as linhas largas ficam nos blocos "fmt: skip" dos dados sintéticos)
"""Gera um relatório UFDR SINTÉTICO (Cellebrite) para os testes — nenhum dado real de caso.

Reproduz as particularidades vistas em relatórios reais: decodificador nativo e "Genie" do mesmo
aplicativo, anexos sem ``file_id`` (ligados pelo msgstore.db), Messenger só pelo Genie em dois
agrupamentos com mensagens repetidas, anexos que são só URL, ligações, SMS e contatos.
"""

from __future__ import annotations

import hashlib
import sqlite3
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

TITULAR = "5527900000001"
CONTATO = "5527911111111"
GRUPO = "120363000000000001@g.us"
MEMBRO_SO_BANCO = "5527966666666"  # membro atual que só o banco do WhatsApp lista
EX_SAIU = "5527988888801"  # saiu do grupo antes da extração
EX_REMOVIDO = "5527922222222"  # removido do grupo; o relatório ainda o lista como participante
EX_LID = "900000000000010@lid"  # removido, sem telefone no banco
MSG_TITULAR = "100000000000001"
MSG_AMIGO = "100000000000002"

AUDIO_1 = b"OggS-audio-sintetico-1"
AUDIO_2 = b"OggS-audio-sintetico-2"
IMAGEM = b"\xff\xd8jpeg-sintetico"
PDF = b"%PDF-sintetico"
FOTO_CONTATO = b"\xff\xd8foto-contato"
FOTO_GRUPO = b"\xff\xd8foto-grupo"
FOTO_TITULAR = b"\xff\xd8foto-titular"


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


def _f(nome: str, valor, tipo: str = "String") -> str:
    if valor is None:
        return f'<field name="{nome}" type="{tipo}"><empty /></field>'
    if tipo == "TimeStamp":
        return (
            f'<field name="{nome}" type="TimeStamp"><value type="TimeStamp" format="TimeStampKnown">'
            f"{valor}</value></field>"
        )
    if isinstance(valor, bool):
        valor, tipo = ("True" if valor else "False"), "Boolean"
    return f'<field name="{nome}" type="{tipo}"><value type="{tipo}"><![CDATA[{valor}]]></value></field>'


_n = 0


def _id(prefixo: str) -> str:
    global _n
    _n += 1
    return f"{prefixo}-{_n:08d}"


def parte(ident: str, nome: str | None = None, dono: bool = False, admin: bool | None = None) -> str:
    return (
        f'<model type="Party" id="{_id("p")}" deleted_state="Unknown">{_f("Identifier", ident)}'
        f"{_f('Name', nome)}{_f('IsPhoneOwner', dono)}{_f('IsGroupAdmin', admin)}</model>"
    )


def anexo(nome: str | None, mime: str | None, file_id: str | None = None, url: str | None = None) -> str:
    fid = f' file_id="{file_id}"' if file_id else ""
    return (
        f'<model type="Attachment" id="{_id("at")}" deleted_state="Intact"{fid}>{_f("Filename", nome)}'
        f"{_f('ContentType', mime)}{_f('URL', url)}</model>"
    )


def msg(
    source: str,
    de: str,
    corpo: str | None,
    ts: str | None,
    *,
    uid: str | None = None,
    anexos: tuple[str, ...] = (),
    extras: tuple[str, ...] = (),
    estado: str = "Intact",
    model_id: str | None = None,
    para: tuple[str, ...] = (),
) -> str:
    return (
        f'<model type="InstantMessage" id="{model_id or _id("m")}" deleted_state="{estado}">'
        f'{_f("Source", source)}<modelField name="From" type="Party">{de}</modelField>'
        f'<multiModelField name="To" type="Party">{"".join(para)}</multiModelField>'
        f"{_f('Body', escape(corpo) if corpo else None)}{_f('Identifier', uid)}{_f('TimeStamp', ts, 'TimeStamp')}"
        f'<multiModelField name="Attachments" type="Attachment">{"".join(anexos)}</multiModelField>'
        f'<multiModelField name="MessageExtraData" type="InstantMessageExtraData">{"".join(extras)}'
        f"</multiModelField>{_f('Status', 'Read')}{_f('Type', 'AppMessage')}</model>"
    )


def chat(
    source: str,
    ident: str | None,
    participantes: tuple[str, ...],
    mensagens: tuple[str, ...],
    nome: str | None = None,
    model_id: str | None = None,
) -> str:
    return (
        f'<model type="Chat" id="{model_id or _id("c")}" deleted_state="Intact">{_f("Source", source)}'
        f"{_f('Id', ident)}{_f('Name', nome)}"
        f'<multiModelField name="Participants" type="Party">{"".join(participantes)}</multiModelField>'
        f'<multiModelField name="Messages" type="InstantMessage">{"".join(mensagens)}</multiModelField></model>'
    )


def arquivo_xml(
    fid: str, caminho: str, local: str, conteudo: bytes, sha: str | None = None, apagado: bool = False
) -> str:
    estado = ' deleted="deleted"' if apagado else ""
    return (
        f'<file fs="Dump" fsid="fs1" path="{caminho}" size="{len(conteudo)}" id="{fid}" extractionId="1"{estado}>'
        f'<accessInfo><timestamp name="ModifyTime" format="TimeStampKnown">2024-03-01T10:00:00+00:00'
        f'</timestamp></accessInfo><metadata section="File">'
        f'<item name="Local Path"><![CDATA[{local.replace("/", chr(92))}]]></item>'
        f'<item name="SHA256"><![CDATA[{sha or _sha(conteudo)}]]></item>'
        f'<item name="MD5"><![CDATA[{_md5(conteudo)}]]></item></metadata></file>'
    )


def _msgstore(caminho: Path) -> bytes:
    c = sqlite3.connect(caminho)
    c.executescript("""
        CREATE TABLE message (_id INTEGER PRIMARY KEY, key_id TEXT, chat_row_id INTEGER, from_me INTEGER);
        CREATE TABLE message_media (message_row_id INTEGER, file_path TEXT, mime_type TEXT);
        INSERT INTO message VALUES (1, 'KEYAUDIO1', 1, 0), (2, 'KEYAUDIO2', 1, 1);
        INSERT INTO message_media VALUES (1, 'Media/WhatsApp Voice Notes/202410/PTT-20240310-WA0001.opus', 'audio/ogg'),
                                         (2, 'Media/WhatsApp Audio/AUD-20240310-WA0002.opus', 'audio/ogg');
        -- membros dos grupos (ingest.membros_whatsapp): participantes pelo LID, telefone pela jid_map
        CREATE TABLE jid (_id INTEGER PRIMARY KEY, user TEXT NOT NULL, server TEXT NOT NULL, agent INTEGER,
                          device INTEGER, type INTEGER, raw_string TEXT);
        CREATE TABLE jid_map (lid_row_id INTEGER PRIMARY KEY, jid_row_id INTEGER NOT NULL);
        CREATE TABLE group_participant_user (_id INTEGER PRIMARY KEY, group_jid_row_id INTEGER NOT NULL,
                          user_jid_row_id INTEGER NOT NULL, rank INTEGER, pending INTEGER, add_timestamp INTEGER);
        CREATE TABLE group_past_participant_user (_id INTEGER PRIMARY KEY, group_jid_row_id INTEGER NOT NULL,
                          user_jid_row_id INTEGER NOT NULL, is_leave INTEGER NOT NULL, timestamp INTEGER);
    """)
    jids = [
        (1, GRUPO.split("@")[0], "g.us"),
        (2, "", "lid_me"),  # o titular
        (3, "900000000000003", "lid"),  # CONTATO (dono do grupo)
        (4, CONTATO, "s.whatsapp.net"),
        (5, "900000000000005", "lid"),  # EX_REMOVIDO
        (6, EX_REMOVIDO, "s.whatsapp.net"),
        (7, "900000000000007", "lid"),  # membro atual que o relatório não lista
        (8, MEMBRO_SO_BANCO, "s.whatsapp.net"),
        (9, EX_SAIU, "s.whatsapp.net"),
        (10, EX_LID.split("@")[0], "lid"),  # removido, sem telefone no banco
        (11, "status", "broadcast"),
        (12, "900000000000012", "lid"),  # convite pendente: não é membro
    ]
    c.executemany(
        "INSERT INTO jid(_id, user, server, raw_string) VALUES (?,?,?,?)",
        [(i, u, sv, f"{u}@{sv}" if u else None) for i, u, sv in jids],
    )
    c.executemany("INSERT INTO jid_map VALUES (?,?)", [(3, 4), (5, 6), (7, 8)])
    c.executemany(
        "INSERT INTO group_participant_user(group_jid_row_id, user_jid_row_id, rank, pending, add_timestamp) "
        "VALUES (?,?,?,?,?)",
        [
            (1, 2, 1, 0, 1709000000000),
            (1, 3, 2, 0, 1708000000000),
            (1, 7, 0, 0, 1710000000000),
            (1, 12, 0, 1, 0),
            (11, 2, 2, 0, 0),
        ],
    )
    c.executemany(
        "INSERT INTO group_past_participant_user(group_jid_row_id, user_jid_row_id, is_leave, timestamp) "
        "VALUES (?,?,?,?)",
        [
            (1, 9, 1, 1709500000000),
            (1, 10, 0, 1709600000000),
            (1, 3, 1, 1708500000000),  # CONTATO saiu e voltou: é membro atual
            (1, 5, 0, 1709700000000),
        ],
    )
    c.commit()
    c.close()
    return caminho.read_bytes()


# Arquivos do aparelho sem vínculo com mensagem (gerar_ufdr(soltos=True)): os 6 primeiros entram.
SOLTO_IMG = b"\xff\xd8solta-whatsapp"
SOLTOS_DENTRO = 6
_SD = "/data/media/0/"
_WA = _SD + "Android/media/com.whatsapp/WhatsApp/Media/"
SOLTOS = [
    # (id, caminho no aparelho, membro, conteúdo, apagado, no ZIP)
    (
        "s-wa",
        _WA + "WhatsApp Images/IMG-20240301-WA0009.jpg",
        "files/Image/IMG-20240301-WA0009.jpg",
        SOLTO_IMG,
        True,
        True,
    ),
    (
        "s-sent",
        _WA + "WhatsApp Images/Sent/IMG-20240301-WA0010.jpg",
        "files/Image/IMG-20240301-WA0010.jpg",
        b"\xff\xd8enviada",
        False,
        True,
    ),
    (
        "s-ptt",
        _WA + "WhatsApp Voice Notes/202409/PTT-20240301-WA0011.opus",
        "files/Audio/PTT-20240301-WA0011.opus",
        b"OggS-solto",
        False,
        True,
    ),
    (
        "s-cam",
        _SD + "DCIM/Camera/VID_20240302_101010.mp4",
        "files/Video/VID_20240302_101010.mp4",
        b"mp4-camera",
        False,
        True,
    ),
    (
        "s-tela",
        "/sdcard/Pictures/Screenshots/Screenshot_20240303.png",
        "files/Image/Screenshot_20240303.png",
        b"png-tela",
        False,
        True,
    ),
    ("s-pdf", _SD + "Download/boleto.pdf", "files/Document/boleto.pdf", b"%PDF-boleto", False, True),
    # de fora
    ("s-thumb", "/sdcard/Pictures/.thumbnails/123.jpg", "files/Image/123.jpg", b"thumb", False, True),
    (
        "s-app",
        "/apps/com.facebook.orca/r/app_ras_blobs/FacebookEmoji.ttf/1f600.png",
        "files/Image/1f600.png",
        b"emoji",
        False,
        True,
    ),
    ("s-dentro", _SD + "Download/boleto.pdf/img1.jpg", "files/Image/img1.jpg", b"dentro-pdf", False, True),
    ("s-stk", _WA + "WhatsApp Stickers/STK-1.webp", "files/Image/STK-1.webp", b"webp", False, True),
    ("s-apk", _SD + "Download/app.apk", "files/Other/app.apk", b"apk", False, True),
    ("s-falta", _SD + "DCIM/Camera/IMG_falta.jpg", "files/Image/IMG_falta.jpg", b"falta", False, False),
]


def gerar_ufdr(pasta: Path, *, hash_errado: bool = False, soltos: bool = False, imei: str = "350000000000001") -> Path:
    """Cria ``pasta/relatorio.ufdr`` e devolve o caminho. ``soltos``: inclui arquivos do aparelho sem mensagem.
    ``imei``: o do aparelho (o mesmo de um IMEI consultado no retorno do Google sintético, nos cruzamentos)."""
    pasta.mkdir(parents=True, exist_ok=True)
    ms_bytes = _msgstore(pasta / "msgstore.db")
    wa = f"{TITULAR}@s.whatsapp.net"
    ct = f"{CONTATO}@s.whatsapp.net"
    dono = parte(wa, "Titular", dono=True)
    contato = parte(ct, "Contato Um")
    base_wa = "/data/media/0/Android/media/com.whatsapp/WhatsApp/"
    arquivos = [
        ("f-ms", "/data/data/com.whatsapp/databases/msgstore.db", "files/Database/msgstore.db", ms_bytes, None),
        (
            "f-a1",
            base_wa + "Media/WhatsApp Voice Notes/202410/PTT-20240310-WA0001.opus",
            "files/Audio/PTT-20240310-WA0001.opus",
            AUDIO_1,
            None,
        ),
        (
            "f-a2",
            base_wa + "Media/WhatsApp Audio/AUD-20240310-WA0002.opus",
            "files/Audio/AUD-20240310-WA0002.opus",
            AUDIO_2,
            None,
        ),
        (
            "f-img",
            base_wa + "Media/WhatsApp Images/IMG-20240310-WA0003.jpg",
            "files/Image/IMG-20240310-WA0003.jpg",
            IMAGEM,
            "0" * 64 if hash_errado else None,
        ),
        ("f-pdf", base_wa + "Media/WhatsApp Documents/contrato.pdf", "files/Document/contrato.pdf", PDF, None),
        # Fotos de perfil em cache (v16): contato, grupo, titular; com o mesmo jid no Business, vale a do comum.
        ("f-av1", f"/apps/com.whatsapp/f/Avatars/{ct}.j", f"files/Image/{ct}.j", FOTO_CONTATO, None),
        ("f-av2", f"/apps/com.whatsapp/f/Avatars/{GRUPO}.j", f"files/Image/{GRUPO}.j", FOTO_GRUPO, None),
        ("f-eu", "/apps/com.whatsapp/f/me.jpg", "files/Image/me.jpg", FOTO_TITULAR, None),
        ("f-w4b", f"/apps/com.whatsapp.w4b/f/Avatars/{ct}.j", "files/Image/w4b.j", FOTO_CONTATO, None),
    ]
    rotulo = '<model type="MessageLabel" id="{}">{}</model>'
    resposta = (
        f'<model type="ReplyMessageData" id="{_id("r")}">{_f("OriginalMessageID", "KEYTXT1")}'
        f"{_f('OriginalMessageBody', 'Vou entregar amanhã')}</model>"
    )
    encaminhada = f'<model type="ForwardedMessageData" id="{_id("fw")}">{_f("Label", "Forwarded")}</model>'
    sistema = parte("System Message", "System Message")

    wa_individual = chat(
        "WhatsApp",
        ct,
        (dono, contato),
        (
            msg(
                "WhatsApp",
                sistema,
                "Mensagens protegidas com criptografia",
                "2024-03-10T12:00:00.000+00:00",
                extras=(rotulo.format(_id("l"), _f("Label", "System")),),
            ),
            msg(
                "WhatsApp",
                dono,
                "Vou entregar amanhã",
                "2024-03-10T12:01:00.000+00:00",
                uid="KEYTXT1",
                model_id="msg-txt1",
            ),
            # Áudio sem file_id e com nome interno: ligado pelo msgstore.db (key_id → caminho).
            msg(
                "WhatsApp",
                contato,
                None,
                "2024-03-10T12:02:00.000+00:00",
                uid="KEYAUDIO1",
                anexos=(anexo("84abc6eb17ae4d7fa0263e2af981fbd6.opus", "audio/ogg; codecs=opus"),),
                extras=(resposta,),
            ),
            msg(
                "WhatsApp",
                dono,
                None,
                "2024-03-10T12:03:00.000+00:00",
                uid="KEYAUDIO2",
                anexos=(anexo("interno2.opus", "audio/ogg; codecs=opus"),),
                extras=(encaminhada,),
            ),
            msg(
                "WhatsApp",
                contato,
                "foto do local",
                "2024-03-10T12:04:00.000+00:00",
                uid="KEYIMG",
                anexos=(anexo("IMG-20240310-WA0003.jpg", "image/jpeg", file_id="f-img"),),
            ),
            msg("WhatsApp", contato, "apagada", "2024-03-10T12:05:00.000+00:00", uid="KEYDEL", estado="Deleted"),
            # Anexo cujo arquivo não está no relatório (mídia não baixada).
            msg(
                "WhatsApp",
                contato,
                None,
                "2024-03-10T12:06:00.000+00:00",
                uid="KEYSEMARQ",
                anexos=(anexo("nao_baixado.opus", "audio/ogg"),),
                # Formato novo da Cellebrite: encaminhada só pelo rótulo, sem ForwardedMessageData.
                # Formato novo da Cellebrite: resposta só com o GUID (Android sem banco que diga a citada).
                extras=(
                    rotulo.format(_id("l"), _f("Label", "Forwarded")),
                    rotulo.format(_id("l"), _f("Label", "Reply")),
                    f'<model type="QuotedMessageData" id="{_id("q")}">{_f("ReferenceId", "0f0e", "Guid")}</model>',
                ),
            ),
        ),
        model_id="chat-wa-1",
    )
    wa_grupo = chat(
        "WhatsApp",
        GRUPO,
        (dono, contato, parte("5527922222222@s.whatsapp.net", "Terceiro", admin=True)),
        (
            msg("WhatsApp", contato, "reunião no galpão", "2024-03-11T09:00:00.000+00:00", uid="KEYGRP1"),
            msg(
                "WhatsApp",
                dono,
                "segue o contrato",
                "2024-03-11T09:05:00.000+00:00",
                uid="KEYGRP2",
                anexos=(anexo("contrato.pdf", "application/pdf"),),
            ),
        ),
        nome="Grupo da obra",
    )
    # Chat sem o titular marcado: fica com o titular do aplicativo.
    wa_sem_dono = chat(
        "WhatsApp",
        "5527933333333@s.whatsapp.net",
        (parte("5527933333333@s.whatsapp.net", "X"),),
        (
            msg(
                "WhatsApp",
                parte("5527933333333@s.whatsapp.net", "X"),
                "oi",
                "2024-03-12T09:00:00.000+00:00",
                uid="KEYX",
            ),
        ),
    )
    # Genie do WhatsApp: repete o conteúdo, sem horário e sem conversa → ignorado.
    genie_wa = chat(
        "Genie: com.whatsapp (grouped by table)",
        None,
        (parte("0", "JP", dono=True),),
        (
            msg("Genie: com.whatsapp", parte("0", "JP"), "Vou entregar amanhã", None),
            msg("Genie: com.whatsapp", parte("12", "Y"), "texto só no genie", None),
        ),
    )
    # Messenger só pelo Genie, em dois agrupamentos com a mesma mensagem.
    m_dono = parte(MSG_TITULAR, "Perfil Titular", dono=True)
    m_amigo = parte(MSG_AMIGO, "Amigo")
    m1 = ("Genie: Facebook Messenger", m_amigo, "Oi, tudo bem?", "2020-08-15T23:01:29.378+00:00")
    messenger_1 = chat(
        "Genie: Facebook Messenger (grouped by Thread Key)",
        MSG_AMIGO,
        (m_amigo, m_dono),
        (
            msg(*m1),
            msg(
                "Genie: Facebook Messenger",
                m_dono,
                "Linda foto",
                "2020-08-15T23:05:00.000+00:00",
                anexos=(anexo(None, None, url="https://cdn.exemplo/foto.jpg"),),
            ),
        ),
    )
    messenger_2 = chat("Genie: Facebook Messenger (grouped by Thread Pk)", "pk-1", (m_amigo,), (msg(*m1),))
    ligacoes = (
        f'<model type="Call" id="call-wa" deleted_state="Intact">{_f("Source", "WhatsApp")}'
        f"{_f('Direction', 'Outgoing')}{_f('Status', 'Established')}"
        f"{_f('TimeStamp', '2024-03-10T13:00:00.000+00:00', 'TimeStamp')}{_f('Duration', '00:02:35')}"
        f'{_f("VideoCall", False)}<multiModelField name="Parties" type="Party">'
        f"{parte(ct, 'Contato Um')}</multiModelField></model>"
        f'<model type="Call" id="call-tel" deleted_state="Intact">{_f("Source", None)}{_f("Direction", "Incoming")}'
        f"{_f('Type', 'Missed')}{_f('TimeStamp', '2024-03-10T14:00:00.000+00:00', 'TimeStamp')}"
        f'<multiModelField name="Parties" type="Party">{parte("+55 27 91111-1111", "Contato Um")}'
        f"</multiModelField></model>"
    )
    sms = msg(
        "Phone",
        parte("+5527944444444", "Banco"),
        "Seu código é 1234",
        "2024-03-09T08:00:00.000+00:00",
        model_id="sms-1",
    )
    contatos = (
        f'<model type="Contact" id="ct-1" deleted_state="Intact">{_f("Source", "Phone")}{_f("Name", "Contato Um")}'
        f'<multiModelField name="Entries" type="ContactEntry">'
        f'<model type="PhoneNumber" id="{_id("e")}">{_f("Category", "Mobile")}{_f("Value", "+55 27 91111-1111")}'
        f'</model><model type="EmailAddress" id="{_id("e")}">{_f("Value", "Contato@Exemplo.com")}</model>'
        f"</multiModelField></model>"
        f'<model type="Contact" id="ct-2" deleted_state="Intact">{_f("Source", "WhatsApp")}{_f("Name", "Contato Um")}'
        f'<multiModelField name="Entries" type="ContactEntry"><model type="UserID" id="{_id("e")}">'
        f"{_f('Category', 'WhatsApp')}{_f('Value', ct)}</model></multiModelField></model>"
        f'<model type="Contact" id="ct-g" deleted_state="Intact">{_f("Source", "Genie: com.whatsapp")}'
        f"{_f('Name', 'Repetido')}</model>"
    )
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<project id="p1" name="APARELHO SINTETICO" reportVersion="7.48" extractionType="AdvancedLogical" '
        'xmlns="http://pa.cellebrite.com/report/2.0">'
        '<sourceExtractions><extractionInfo id="0" name="Lógica" type="AdvancedLogical" /></sourceExtractions>'
        "<caseInformation>"
        '<field name="Nome do examinador" fieldType="ExaminerName">Perito Teste</field>'
        '<field name="Número do caso" fieldType="CaseNumber">0001/2024</field>'
        '<field name="Departamento" fieldType="Department">Unidade X</field>'
        '<field name="Organização" fieldType="Organization">Órgão Y</field></caseInformation>'
        '<metadata section="Additional Fields"><item name="UFED_PA_Version"><![CDATA[7.62]]></item></metadata>'
        f'<metadata section="Device Info"><item name="IMEI"><![CDATA[{imei}]]></item>'
        '<item name="DeviceInfoDetectedModel"><![CDATA[Modelo Sintético]]></item></metadata>'
        '<metadata section="Extraction Data">'
        '<item name="DeviceInfoExtractionStartDateTime"><![CDATA[01/04/2024 10:00:00]]></item></metadata>'
        "<taggedFiles>"
        + "".join(arquivo_xml(*a) for a in arquivos)
        + "".join(arquivo_xml(i, c, m, b, None, ap) for i, c, m, b, ap, _z in (SOLTOS if soltos else []))
        + "</taggedFiles>"
        "<decodedData>"
        '<modelType type="Chat">'
        + wa_individual
        + wa_grupo
        + wa_sem_dono
        + genie_wa
        + messenger_1
        + messenger_2
        + "</modelType>"
        '<modelType type="Call">' + ligacoes + "</modelType>"
        '<modelType type="InstantMessage">' + sms + "</modelType>"
        '<modelType type="Contact">' + contatos + "</modelType>"
        "</decodedData>"
        '<extraInfos><extraInfo type="node" id="msg-txt1"><sourceInfo>'
        '<nodeInfo id="f-ms" tableName="message" offset="4096" /></sourceInfo></extraInfo></extraInfos>'
        "</project>"
    )
    destino = pasta / "relatorio.ufdr"
    with zipfile.ZipFile(destino, "w") as zf:
        zf.writestr("report.xml", xml)
        for _fid, _cam, local, conteudo, _sha in arquivos:
            zf.writestr(local, conteudo)
        for _fid, _cam, local, conteudo, _ap, no_zip in SOLTOS if soltos else []:
            if no_zip:
                zf.writestr(local, conteudo)
    return destino


TERCEIRO = "5527922222222"
SO_NO_OUTRO = "5527955555555"


def gerar_ufdr_contato(pasta: Path) -> Path:
    """O aparelho do outro lado: o do CONTATO (titular aqui), que conversa com o TITULAR do ``gerar_ufdr``.

    Tem em comum com ele: a conversa individual (mesmas mensagens KEYTXT1 e KEYIMG, vistas do outro lado), o
    grupo GRUPO (KEYGRP1/KEYGRP2), a imagem (mesmo SHA-256) e o TERCEIRO (aqui em conversa individual e na
    agenda com outro nome). Só aqui: KEYB1, KEYB2 e o número SO_NO_OUTRO."""
    pasta.mkdir(parents=True, exist_ok=True)
    ct = f"{CONTATO}@s.whatsapp.net"
    wa = f"{TITULAR}@s.whatsapp.net"
    dono = parte(ct, "Contato Um", dono=True)
    titular = parte(wa, "Patrão")
    terceiro = parte(f"{TERCEIRO}@s.whatsapp.net", "Terceiro")
    base_wa = "/private/var/mobile/Containers/Shared/AppGroup/X/Message/Media/"
    arquivos = [("g-img", base_wa + "IMG-20240310-WA0003.jpg", "files/Image/outro.jpg", IMAGEM, None)]
    individual = chat(
        "WhatsApp",
        wa,
        (dono, titular),
        (
            msg("WhatsApp", titular, "Vou entregar amanhã", "2024-03-10T12:01:00.000+00:00", uid="KEYTXT1"),
            msg(
                "WhatsApp",
                dono,
                "foto do local",
                "2024-03-10T12:04:00.000+00:00",
                uid="KEYIMG",
                anexos=(anexo("IMG-20240310-WA0003.jpg", "image/jpeg", file_id="g-img"),),
            ),
            msg("WhatsApp", titular, "só neste aparelho", "2024-03-10T12:10:00.000+00:00", uid="KEYB1"),
        ),
    )
    grupo = chat(
        "WhatsApp",
        GRUPO,
        (dono, titular, terceiro),
        (
            msg("WhatsApp", dono, "reunião no galpão", "2024-03-11T09:00:00.000+00:00", uid="KEYGRP1"),
            msg("WhatsApp", titular, "segue o contrato", "2024-03-11T09:05:00.000+00:00", uid="KEYGRP2"),
        ),
        nome="Grupo da obra",
    )
    com_terceiro = chat(
        "WhatsApp",
        f"{TERCEIRO}@s.whatsapp.net",
        (dono, terceiro),
        (msg("WhatsApp", terceiro, "passa lá", "2024-03-12T10:00:00.000+00:00", uid="KEYB2"),),
    )
    com_outro = chat(
        "WhatsApp",
        f"{SO_NO_OUTRO}@s.whatsapp.net",
        (dono, parte(f"{SO_NO_OUTRO}@s.whatsapp.net")),
        (msg("WhatsApp", dono, "oi", "2024-03-12T11:00:00.000+00:00", uid="KEYB3"),),
    )
    contatos = (
        f'<model type="Contact" id="ct-b1" deleted_state="Intact">{_f("Source", "Phone")}{_f("Name", "Terceirão")}'
        f'<multiModelField name="Entries" type="ContactEntry">'
        f'<model type="PhoneNumber" id="{_id("e")}">{_f("Value", "(27) 92222-2222")}</model>'
        f"</multiModelField></model>"
    )
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<project id="p2" name="OUTRO APARELHO" reportVersion="7.48" extractionType="AdvancedLogical" '
        'xmlns="http://pa.cellebrite.com/report/2.0">'
        '<metadata section="Device Info"><item name="IMEI"><![CDATA[350000000000002]]></item>'
        '<item name="DeviceInfoDetectedModel"><![CDATA[Outro Modelo]]></item></metadata>'
        "<taggedFiles>" + "".join(arquivo_xml(*a) for a in arquivos) + "</taggedFiles>"
        '<decodedData><modelType type="Chat">' + individual + grupo + com_terceiro + com_outro + "</modelType>"
        '<modelType type="Contact">' + contatos + "</modelType></decodedData></project>"
    )
    destino = pasta / "outro.ufdr"
    with zipfile.ZipFile(destino, "w") as zf:
        zf.writestr("report.xml", xml)
        for _fid, _cam, local, conteudo, _sha in arquivos:
            zf.writestr(local, conteudo)
    return destino


CAIXA = "titular.exemplo@gmail.com"
OUTRA_CAIXA = "titular@outlook.exemplo"
HTML_EMAIL = (
    "<html><body><p>Olá, <b>segue a proposta</b>.</p><script>alert(1)</script>"
    '<img src="http://rastreio.exemplo/p.gif"><div>KEYMAIL1 valor 1500</div></body></html>'
)
PDF_EMAIL = b"%PDF-email-sintetico"


def _lista(nome: str, valores: tuple[str | None, ...]) -> str:
    itens = "".join(
        f'<value type="String"><![CDATA[{v}]]></value>' if v is not None else '<value type="String" />' for v in valores
    )
    return f'<multiField name="{nome}" type="String">{itens}</multiField>'


def email_modelo(
    *,
    conta: str,
    de: str,
    para: tuple[str, ...],
    assunto: str | None,
    ts: str,
    corpo: str | None = None,
    trecho: str | None = None,
    pasta: str | None = None,
    rotulos: tuple[str | None, ...] = (),
    situacao: str = "Unread",
    fonte: str = "Gmail",
    de_dono: bool = False,
    estado: str = "Intact",
    anexos: tuple[str, ...] = (),
    model_id: str | None = None,
) -> str:
    return (
        f'<model type="Email" id="{model_id or _id("em")}" deleted_state="{estado}">'
        f"{_f('Source', fonte)}{_f('Account', conta)}{_f('Subject', assunto)}"
        f"{_f('Body', corpo)}{_f('Snippet', trecho)}{_f('Folder', pasta)}"
        f"{_lista('Labels', rotulos)}{_f('Status', situacao)}{_f('Priority', 'Normal')}"
        f"{_f('TimeStamp', ts, 'TimeStamp')}"
        f'<modelField name="From" type="Party">{parte(de, "Remetente " + de.split("@")[0], dono=de_dono)}</modelField>'
        f'<multiModelField name="To" type="Party">{"".join(parte(a, dono=a == conta) for a in para)}</multiModelField>'
        f'<multiModelField name="Attachments" type="Attachment">{"".join(anexos)}</multiModelField></model>'
    )


def gerar_ufdr_emails(pasta: Path) -> Path:
    """Aparelho só com e-mails (Gmail e Outlook do Android): HTML com script e imagem remota, resposta no mesmo
    assunto, trecho sem corpo, rascunho vazio, sem pasta, apagado, anexo localizado e anexo só listado, e um
    registro "Recents" (contato recente do iPhone, que não é e-mail)."""
    pasta.mkdir(parents=True, exist_ok=True)
    local = "files/Document/proposta.pdf"
    arquivos = [("e-pdf", "/data/media/0/Download/proposta.pdf", local, PDF_EMAIL, None)]
    emails = "".join(
        [
            email_modelo(
                conta=CAIXA,
                de="loja@exemplo.com.br",
                para=(CAIXA,),
                assunto="Proposta comercial",
                ts="2024-04-01T10:00:00.000+00:00",
                corpo=HTML_EMAIL,
                pasta="Inbox, Updates, Important",
                rotulos=("Inbox", "Updates", "Important"),
                anexos=(anexo("proposta.pdf", "application/pdf", file_id="e-pdf"), anexo("logo.png", "image/png")),
                model_id="em-1",
            ),
            email_modelo(
                conta=CAIXA,
                de=CAIXA,
                para=("loja@exemplo.com.br",),
                assunto="Re: Proposta comercial",
                ts="2024-04-01T11:00:00.000+00:00",
                corpo="<p>Obrigado, vou analisar</p>",
                pasta="Sent",
                rotulos=("Sent",),
                situacao="Sent",
                de_dono=True,
                model_id="em-2",
            ),
            email_modelo(
                conta=OUTRA_CAIXA,
                de="rh@empresa.exemplo",
                para=(OUTRA_CAIXA,),
                assunto="Comunicado interno",
                ts="2024-04-02T09:00:00.000+00:00",
                trecho="Prezados, segue o comunicado KEYTRECHO",
                rotulos=(None,),
                fonte="Outlook",
                model_id="em-3",
            ),
            email_modelo(
                conta=OUTRA_CAIXA,
                de=OUTRA_CAIXA,
                para=("alguem@exemplo.com",),
                assunto=None,
                ts="2024-04-03T09:00:00.000+00:00",
                pasta="Rascunhos",
                rotulos=("Rascunhos",),
                situacao="Unsent",
                fonte="Outlook",
                de_dono=True,
                model_id="em-4",
            ),
            email_modelo(
                conta=CAIXA,
                de="promo@exemplo.com.br",
                para=(CAIXA,),
                assunto="Oferta",
                ts="2024-04-04T09:00:00.000+00:00",
                corpo="<p>Oferta imperdível</p>",
                pasta="Trash, Promos",
                rotulos=("Trash", "Promos"),
                estado="Deleted",
                model_id="em-5",
            ),
            '<model type="Email" id="em-recentes" deleted_state="Intact">'
            f"{_f('Source', 'Recents')}{_f('Account', CAIXA)}{_f('Folder', 'Recents')}"
            f"{_f('Status', 'Default')}{_f('TimeStamp', '2024-04-05T09:00:00.000+00:00', 'TimeStamp')}</model>",
        ]
    )
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<project id="p3" name="APARELHO DE E-MAILS" reportVersion="7.48" extractionType="AdvancedLogical" '
        'xmlns="http://pa.cellebrite.com/report/2.0">'
        '<metadata section="Device Info"><item name="IMEI"><![CDATA[350000000000003]]></item>'
        '<item name="DeviceInfoDetectedModel"><![CDATA[Modelo E-mail]]></item></metadata>'
        "<taggedFiles>" + "".join(arquivo_xml(*a) for a in arquivos) + "</taggedFiles>"
        '<decodedData><modelType type="Email">' + emails + "</modelType></decodedData></project>"
    )
    destino = pasta / "emails.ufdr"
    with zipfile.ZipFile(destino, "w") as zf:
        zf.writestr("report.xml", xml)
        for _fid, _cam, loc, conteudo, _sha in arquivos:
            zf.writestr(loc, conteudo)
    return destino


def _modelo(tipo: str, ident: str, **campos) -> str:
    """Modelo do relatório com os campos dados: ``("ts", "2024-…")`` = TimeStamp, tupla/lista = multiField."""
    xml = ""
    for nome, v in campos.items():
        if isinstance(v, tuple) and v and v[0] == "ts":
            xml += _f(nome, v[1], "TimeStamp")
        elif isinstance(v, (tuple, list)):
            xml += _lista(nome, tuple(v))
        else:
            xml += _f(nome, v)
    return f'<model type="{tipo}" id="{ident}" deleted_state="Intact">{xml}</model>'


def gerar_ufdr_atividade(pasta: Path) -> Path:
    """Aparelho só com registros de atividade (sem mensagens): o desligamento vem repetido como ``PoweringEvent`` e
    ``DeviceEvent``; usos de app em dois dias com um intervalo de mais de seis horas; notificação, Bluetooth, redes
    Wi-Fi e janelas de tráfego (uma em roaming). Datas em UTC (fuso do caso: -03:00)."""
    pasta.mkdir(parents=True, exist_ok=True)

    def ts(dia: str, hora: str) -> tuple[str, str]:
        return ("ts", f"2024-05-{dia}T{hora}.000+00:00")

    bem_estar = "Digital Wellbeing"
    usos = [("chat", "06", "10:00:00"), ("chat", "06", "10:05:00"), ("mapa", "06", "10:30:00")]
    usos += [("chat", "06", "23:00:00"), ("chat", "07", "23:30:00")]
    rede = {"Source": "Network Stats", "NetworkConnectionType": "Wireless"}
    modelos = {
        "PoweringEvent": [
            _modelo("PoweringEvent", "pw-1", Element="Device", TimeStamp=ts("06", "12:00:00"), Event="Off"),
            _modelo("PoweringEvent", "pw-2", Element="Device", TimeStamp=ts("06", "14:00:00"), Event="On"),
        ],
        "DeviceEvent": [
            _modelo("DeviceEvent", "de-1", Source=bem_estar, StartTime=ts("06", "12:00:00"), EventType="PowerEvent", Value="Power off"),
            _modelo("DeviceEvent", "de-2", Source=bem_estar, StartTime=ts("06", "15:00:00"), EventType="ScreenEvent", Value="Unlock"),
        ],
        "AppsUsageLog": [
            _modelo("AppsUsageLog", f"ap-{i}", Source=bem_estar, Identifier=f"com.exemplo.{app}", StartTime=ts(dia, hora), Action="BringToFocus")
            for i, (app, dia, hora) in enumerate(usos)
        ],
        "Notification": [
            _modelo("Notification", "no-1", Source=bem_estar, TimeStamp=ts("06", "10:01:00"), Notes=["Notification From: com.exemplo.chat"])
        ],
        "DeviceConnectivity": [
            _modelo("DeviceConnectivity", "dc-1", Source="Bluetooth Devices", DeviceName="Fone Teste", StartTime=ts("06", "09:00:00"), ConnectivityMethod="Bluetooth", ConnectivityNature="Paired")
        ],
        "NetworkUsage": [
            _modelo("NetworkUsage", "nu-1", **rede, SSId="RedeCasa", DateStarted=ts("06", "10:00:00"), DateEnded=ts("06", "12:00:00"), NumberOfBytesReceived="1000", NumberOfBytesSent="200", IsRoaming=False, UsageMode="Foreground", ApplicationId="com.exemplo.chat"),
            _modelo("NetworkUsage", "nu-2", **rede, SSId="Movel", DateStarted=ts("06", "16:00:00"), DateEnded=ts("06", "18:00:00"), NumberOfBytesReceived="50", NumberOfBytesSent="5", IsRoaming=True, UsageMode="Background", ApplicationId="com.exemplo.mapa"),
        ],
        "WirelessNetwork": [_modelo("WirelessNetwork", "wn-1", Source="WiFi", SSId="RedeCasa", SecurityMode="WPA_PSK")],
    }  # fmt: skip
    corpo = "".join(f'<modelType type="{t}">{"".join(ms)}</modelType>' for t, ms in modelos.items())
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<project id="p4" name="APARELHO DE ATIVIDADE" reportVersion="7.48" extractionType="FileSystem" '
        'xmlns="http://pa.cellebrite.com/report/2.0">'
        '<metadata section="Device Info"><item name="IMEI"><![CDATA[350000000000004]]></item>'
        '<item name="DeviceInfoDetectedModel"><![CDATA[Modelo Atividade]]></item></metadata>'
        "<taggedFiles></taggedFiles><decodedData>" + corpo + "</decodedData></project>"
    )
    destino = pasta / "atividade.ufdr"
    with zipfile.ZipFile(destino, "w") as zf:
        zf.writestr("report.xml", xml)
    return destino
