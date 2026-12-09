"""Gera um relatório UFDR SINTÉTICO de iPhone para os testes — nenhum dado real de caso.

Reproduz o que se vê em extrações lógicas de iPhone: o WhatsApp liga mensagem → arquivo pelo ``ChatStorage.sqlite``
(``ZWAMESSAGE.ZSTANZAID`` → ``ZWAMEDIAITEM.ZMEDIALOCALPATH``, relativo à pasta ``Message``); o backup do WhatsApp no
iCloud vem em ``Media.tar``, listado arquivo a arquivo no relatório (``…/Media.tar/Media/<jid>/…``), muitas vezes sem
o arquivo solto no UFDR e sem hash, com conteúdo repetido gravado como hard link (destino sem a "/" inicial); ligações
do WhatsApp trazem o titular sem identificador e a conta no campo ``Account``; SMS marcam o titular pelo UUID do chip;
o "Recents" do iOS traz registros vazios; fotos de perfil em ``Media/Profile/<número>-<data>.thumb|jpg``.
Com ``completa=True``, os caminhos ficam como na extração completa: ``/root/private/var/mobile/…`` e a pasta do
WhatsApp pelo identificador (``AppGroup/<UUID>``), com o arquivo de metadados que diz o nome do grupo (ou sem ele,
``metadados=False``). ``grupo=GRUPO_WA_BUSINESS`` faz o aparelho só com o WhatsApp Business; ``segundo_banco=True``
acrescenta o ChatStorage do Business ao lado do WhatsApp comum (os dois aplicativos no aparelho).
"""

from __future__ import annotations

import io
import plistlib
import sqlite3
import tarfile
import zipfile
from pathlib import Path

from tests.ufdr_sintetico import _f, _md5, _sha, anexo, chat, msg, parte

TITULAR = "5527900000071"
CONTATO = "5527911111171"
GRUPO = "5527911111171-1600000000@g.us"
UUID_CHIP = "AAAAAAAA-0000-4000-8000-00000000AAAA"
IMEI = "350000000000071"

CT = f"{CONTATO}@s.whatsapp.net"
GRUPO_WA = "group.net.whatsapp.WhatsApp.shared"
GRUPO_WA_BUSINESS = "group.net.whatsapp.WhatsAppSMB.shared"
UUID_GRUPO = "8868183F-0000-4000-8000-00000000AAAA"


def _u(n: int) -> str:
    return f"{n:08x}-0000-4000-8000-000000000000"


# Conteúdos
A_DIRETO = b"OggS-ios-file-id"  # anexo com file_id
A_CS = b"OggS-ios-chatstorage"  # ligado pelo ChatStorage, solto no UFDR
IMG_TAR = b"\xff\xd8ios-so-no-tar"  # ligado pelo ChatStorage, só dentro do Media.tar (com hash no relatório)
A_LINK = b"OggS-ios-conteudo-repetido"  # no tar como arquivo comum (uuid 5) e como hard link (uuid 4)
IMG_SOLTA = b"\xff\xd8ios-midia-sem-mensagem"
IMG_BACKUP = b"\xff\xd8ios-so-no-backup"
FOTO_VELHA = b"\xff\xd8perfil-antiga"
FOTO_NOVA = b"\xff\xd8perfil-nova"
FOTO_GRUPO = b"\xff\xd8perfil-grupo"
CAMERA = b"\xff\xd8camera-iphone"

# Formato novo da Cellebrite: a resposta só traz um GUID que não bate com nenhum id do relatório.
CITACAO = (
    f'<model type="MessageLabel" id="l-r">{_f("Label", "Reply")}</model>'
    '<model type="QuotedMessageData" id="q-1">'
    f"{_f('Label', 'Reply')}{_f('ReferenceId', '8e89370a-6ca0-459e-abef-f3629ea85736', 'Guid')}</model>"
)
# Apagada pelo remetente: também traz QuotedMessageData, mas não é resposta.
APAGADA = (
    f'<model type="MessageLabel" id="l-a">{_f("Label", "Recalled")}</model>'
    '<model type="QuotedMessageData" id="q-2">'
    f"{_f('Label', 'Recalled')}{_f('ReferenceId', '1e89370a-6ca0-459e-abef-f3629ea85736', 'Guid')}</model>"
)

REL_CS = f"Media/{CT}/a/b/{_u(2)}.opus"
REL_TAR = f"Media/{CT}/c/d/{_u(3)}.jpg"
REL_LINK = f"Media/{CT}/e/f/{_u(4)}.opus"
REL_ALVO = f"Media/{CT}/0/1/{_u(5)}.opus"
REL_BACKUP = f"Media/{CT}/9/9/{_u(7)}.jpg"


def _chatstorage(caminho: Path) -> bytes:
    c = sqlite3.connect(caminho)
    c.executescript(f"""
        CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY, ZSTANZAID TEXT);
        CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY, ZMESSAGE INTEGER, ZMEDIALOCALPATH TEXT, ZMETADATA BLOB);
        INSERT INTO ZWAMESSAGE VALUES (1, 'IOSCS'), (2, 'IOSTAR'), (3, 'IOSLINK'), (4, 'IOSURL'), (5, 'IOSRESP');
        INSERT INTO ZWAMEDIAITEM VALUES (1, 1, '{REL_CS}', NULL), (2, 2, '{REL_TAR}', X'ff'),
                                        (3, 3, '{REL_LINK}', NULL), (4, 4, NULL, NULL);
    """)
    # Resposta: a citada fica no protobuf ZMETADATA, campo 5 (o relatório só traz um GUID aleatório).
    meta = b"\x08\x01" + b"\x2a" + bytes([len(b"IOSCS")]) + b"IOSCS" + b"\x32\x02ok"
    c.execute("INSERT INTO ZWAMEDIAITEM VALUES (5, 5, NULL, ?)", (meta,))
    c.commit()
    c.close()
    return caminho.read_bytes()


def _tar() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as t:
        for rel, dados in ((REL_CS, A_CS), (REL_TAR, IMG_TAR), (REL_ALVO, A_LINK), (REL_BACKUP, IMG_BACKUP)):
            info = tarfile.TarInfo("/" + rel)
            info.size = len(dados)
            t.addfile(info, io.BytesIO(dados))
        link = tarfile.TarInfo("/" + REL_LINK)
        link.type, link.linkname = tarfile.LNKTYPE, REL_ALVO
        t.addfile(link)
    return buf.getvalue()


def _arquivo(fid: str, caminho: str, local: str, tamanho: int, sha: str | None, md5: str | None) -> str:
    meta = f'<item name="Local Path"><![CDATA[{local.replace("/", chr(92))}]]></item>'
    if sha:
        meta += f'<item name="SHA256"><![CDATA[{sha}]]></item><item name="MD5"><![CDATA[{md5}]]></item>'
    return (
        f'<file fs="iPhone" fsid="fs1" path="{caminho}" size="{tamanho}" id="{fid}" extractionId="1">'
        f'<accessInfo><timestamp name="ModifyTime" format="TimeStampKnown">2024-03-01T10:00:00+00:00'
        f'</timestamp></accessInfo><metadata section="File">{meta}</metadata></file>'
    )


def _chatstorage_business(caminho: Path) -> bytes:
    """Banco do WhatsApp Business ao lado do comum: só a resposta IOSBIZ, que cita IOSFID."""
    c = sqlite3.connect(caminho)
    c.executescript("""
        CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY, ZSTANZAID TEXT);
        CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY, ZMESSAGE INTEGER, ZMEDIALOCALPATH TEXT, ZMETADATA BLOB);
        INSERT INTO ZWAMESSAGE VALUES (1, 'IOSBIZ');
    """)
    c.execute("INSERT INTO ZWAMEDIAITEM VALUES (1, 1, NULL, ?)", (b"\x2a" + bytes([len(b"IOSFID")]) + b"IOSFID",))
    c.commit()
    c.close()
    return caminho.read_bytes()


def gerar_ufdr_ios(
    pasta: Path,
    *,
    tar_corrompido: bool = False,
    completa: bool = False,
    metadados: bool = True,
    grupo: str = GRUPO_WA,
    segundo_banco: bool = False,
) -> Path:
    """Cria ``pasta/iphone.ufdr`` e devolve o caminho."""
    pasta.mkdir(parents=True, exist_ok=True)
    raiz = "/root/private/var/mobile" if completa else "/mobile"
    ag = f"{raiz}/Containers/Shared/AppGroup/{UUID_GRUPO if completa else grupo}"
    bk = f"{raiz}/Library/Mobile Documents/57T9237FN3~net~whatsapp~{grupo.split('.')[3]}/Accounts/{TITULAR}/backup"
    cs = _chatstorage(pasta / "ChatStorage.sqlite")
    tar = _tar()
    sha_tar = "0" * 64 if tar_corrompido else _sha(tar).upper()
    # (id, caminho no aparelho, membro no ZIP, conteúdo, solto no ZIP, hash no relatório)
    arquivos = [
        ("i-cs", f"{ag}/ChatStorage.sqlite", "files/Database/ChatStorage.sqlite", cs, True, True),
        ("i-a1", f"{ag}/Message/Media/{CT}/1/1/{_u(1)}.opus", f"files/Audio/{_u(1)}.opus", A_DIRETO, True, True),
        ("i-a2", f"{ag}/Message/{REL_CS}", f"files/Audio/{_u(2)}.opus", A_CS, True, True),
        ("i-solta", f"{ag}/Message/Media/{CT}/2/2/{_u(6)}.jpg", f"files/Image/{_u(6)}.jpg", IMG_SOLTA, True, True),
        ("i-tar", f"{bk}/Media.tar", "files/Archives/Media.tar", tar, True, True),
        # conteúdo do tar listado pelo relatório; nenhum está solto no ZIP
        ("t-cs", f"{bk}/Media.tar/{REL_CS}", f"files/Audio/{_u(2)}.opus", A_CS, False, False),
        ("t-img", f"{bk}/Media.tar/{REL_TAR}", f"files/Image/{_u(3)}.jpg", IMG_TAR, False, True),
        ("t-link", f"{bk}/Media.tar/{REL_LINK}", f"files/Audio/{_u(4)}.opus", b"", False, False),
        ("t-alvo", f"{bk}/Media.tar/{REL_ALVO}", f"files/Audio/{_u(5)}.opus", A_LINK, False, False),
        ("t-bk", f"{bk}/Media.tar/{REL_BACKUP}", f"files/Image/{_u(7)}.jpg", IMG_BACKUP, False, False),
        (
            "i-p1",
            f"{ag}/Media/Profile/{CONTATO}-1700000000.thumb",
            f"files/Image/{CONTATO}-1700000000.thumb",
            FOTO_VELHA,
            True,
            True,
        ),
        (
            "i-p2",
            f"{ag}/Media/Profile/{CONTATO}-1710000000.jpg",
            f"files/Image/{CONTATO}-1710000000.jpg",
            FOTO_NOVA,
            True,
            True,
        ),
        (
            "i-pg",
            f"{ag}/Media/Profile/{GRUPO.split('@')[0]}-1650000000.thumb",
            "files/Image/grupo.thumb",
            FOTO_GRUPO,
            True,
            True,
        ),
        ("i-cam", f"{raiz}/Media/DCIM/100APPLE/IMG_0001.JPG", "files/Image/IMG_0001.JPG", CAMERA, True, True),
        (
            "i-mini",
            f"{raiz}/Media/PhotoData/Thumbnails/V2/DCIM/100APPLE/IMG_0001.JPG/5005.JPG",
            "files/Image/5005.JPG",
            b"mini",
            True,
            True,
        ),
    ]
    if completa and metadados:
        meta = plistlib.dumps({"MCMMetadataIdentifier": grupo, "MCMMetadataContentClass": 7})
        nome = ".com.apple.mobile_container_manager.metadata.plist"
        arquivos.append(("i-meta", f"{ag}/{nome}", "files/Uncategorized/metadata.plist", meta, True, True))
    if segundo_banco:
        cs_biz = _chatstorage_business(pasta / "ChatStorage-business.sqlite")
        ag_biz = f"{raiz}/Containers/Shared/AppGroup/{GRUPO_WA_BUSINESS}"
        arquivos.append(
            ("i-cs-biz", f"{ag_biz}/ChatStorage.sqlite", "files/Database/ChatStorage-1.sqlite", cs_biz, True, True)
        )
    dono = parte(f"{TITULAR}@s.whatsapp.net", "Titular", dono=True)
    contato = parte(CT, "Contato iPhone")
    wa = chat(
        "WhatsApp",
        CT,
        (dono, contato),
        (
            msg(
                "WhatsApp",
                contato,
                None,
                "2024-03-10T12:00:00.000+00:00",
                uid="IOSFID",
                anexos=(anexo(f"{_u(1)}.opus", "audio/ogg; codecs=opus", file_id="i-a1"),),
            ),
            msg(
                "WhatsApp",
                contato,
                None,
                "2024-03-10T12:01:00.000+00:00",
                uid="IOSCS",
                anexos=(anexo(f"{_u(2)}.opus", "audio/ogg; codecs=opus"),),
            ),
            msg(
                "WhatsApp",
                dono,
                "olha",
                "2024-03-10T12:02:00.000+00:00",
                uid="IOSTAR",
                anexos=(anexo(f"{_u(3)}.jpg", "image/jpeg"),),
            ),
            msg(
                "WhatsApp",
                contato,
                None,
                "2024-03-10T12:03:00.000+00:00",
                uid="IOSLINK",
                anexos=(anexo(f"{_u(4)}.opus", "audio/ogg; codecs=opus"),),
            ),
            msg(
                "WhatsApp",
                contato,
                None,
                "2024-03-10T12:04:00.000+00:00",
                uid="IOSURL",
                anexos=(anexo(None, "audio/ogg", url="https://mmg.whatsapp.net/v/t62/x.enc"),),
            ),
            msg(
                "WhatsApp",
                dono,
                "recebi o áudio",
                "2024-03-10T12:05:00.000+00:00",
                uid="IOSRESP",
                extras=(CITACAO,),
            ),
            # Citação que o ChatStorage não resolve: fica a marca de resposta sem a mensagem citada.
            msg("WhatsApp", contato, "isso aí", "2024-03-10T12:06:00.000+00:00", uid="IOSSEMALVO", extras=(CITACAO,)),
            msg(
                "WhatsApp",
                contato,
                "Deleted by the sender",
                "2024-03-10T12:07:00.000+00:00",
                uid="IOSRECALL",
                extras=(APAGADA,),
            ),
            msg("WhatsApp", contato, "apagada sem data", None, uid="IOSTRASH", estado="Trash"),
        )
        + (
            (msg("WhatsApp", dono, "do Business", "2024-03-10T12:08:00.000+00:00", uid="IOSBIZ", extras=(CITACAO,)),)
            if segundo_banco
            else ()
        ),
    )
    sms_dono = parte(f"+{TITULAR}", "Titular", dono=True)
    sms_chat = chat(
        "Native Messages",
        None,
        (sms_dono, parte("+5527955555571", "Amigo")),
        (msg("Native Messages", sms_dono, "chego às 8", "2024-03-09T07:00:00.000+00:00"),),
    )
    recents = chat(
        "Recents",
        None,
        (),
        (
            f'<model type="InstantMessage" id="rec-1" deleted_state="Intact">'
            f"{_f('TimeStamp', '2024-03-13T13:10:35.600+00:00', 'TimeStamp')}{_f('Type', 'IMessage')}</model>",
        ),
    )
    ligacao = (
        f'<model type="Call" id="call-ios" deleted_state="Intact">{_f("Source", "WhatsApp")}'
        f"{_f('Direction', 'Incoming')}{_f('Status', 'Missed')}"
        f"{_f('TimeStamp', '2024-03-18T00:14:41.000+00:00', 'TimeStamp')}{_f('Duration', '00:00:00')}"
        f'<multiModelField name="Parties" type="Party">'
        f'<model type="Party" id="p-sem-id" deleted_state="Unknown">{_f("Role", "To")}{_f("IsPhoneOwner", True)}'
        f"</model>{parte(CT, 'Contato iPhone')}</multiModelField>{_f('VideoCall', False)}"
        f"{_f('Account', f'{TITULAR}@s.whatsapp.net')}</model>"
    )
    sms = msg(
        "Native Messages",
        parte("CLARO", "CLARO"),
        "cadastre sua linha",
        "2024-03-08T08:00:00.000+00:00",
        model_id="sms-ios",
        para=(parte(UUID_CHIP, None, dono=True),),
    )
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<project id="p2" name="IPHONE SINTETICO" reportVersion="7.48" extractionType="Logical" '
        'xmlns="http://pa.cellebrite.com/report/2.0">'
        '<caseInformation><field name="Número do caso" fieldType="CaseNumber">0002/2024</field></caseInformation>'
        f'<metadata section="Device Info"><item name="IMEI"><![CDATA[{IMEI}]]></item>'
        '<item name="DeviceInfoDetectedModel"><![CDATA[iPhone]]></item></metadata>'
        "<taggedFiles>"
        + "".join(
            _arquivo(i, c, m, len(b), _sha(b).upper() if h else None, _md5(b).upper() if h else None)
            if i != "i-tar"
            else _arquivo(i, c, m, len(b), sha_tar, _md5(b).upper())
            for i, c, m, b, _z, h in arquivos
        )
        + "</taggedFiles><decodedData>"
        '<modelType type="Chat">' + wa + sms_chat + recents + "</modelType>"
        '<modelType type="Call">' + ligacao + "</modelType>"
        '<modelType type="InstantMessage">' + sms + "</modelType>"
        "</decodedData></project>"
    )
    destino = pasta / "iphone.ufdr"
    with zipfile.ZipFile(destino, "w") as zf:
        zf.writestr("report.xml", xml)
        for _i, _c, local, conteudo, solto, _h in arquivos:
            if solto:
                zf.writestr(local, conteudo)
    return destino
