"""Retorno da Apple sintético: pasta com zips no padrão ``<alvo>-<CATEGORIA>-<id>.zip``, tudo "stored"."""

from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path

import openpyxl

APPLE_ID = "fulano.sintetico@icloud.com"
ALVO = "1234567"
OUTRO_ALVO = "1234568"


def xlsx_conta(apple_id: str = APPLE_ID) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Apple Confidential"])
    ws.append(["Account Details"])
    ws.append(["DSID: 1"])
    ws.append([" "])
    ws.append(["Apple ID", "DS ID", "Account Type", "Account Status", "First Name", "Last Name", "Time Zone", "Country",
               "Day Phone", "FaceTime / iMessage Phone", "Verified Phone"])  # fmt: skip
    ws.append([apple_id, "1", "Full iCloud (iCloud+)", "Active", "Fulano", "de Tal", "America/Sao_Paulo", "Brazil",
               "1-27999990000 ", "+5527999990000", "5527988880000"])  # fmt: skip
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def zip_stored(
    caminho: Path, membros: dict[str, bytes] | list[tuple[str, bytes]], *, utf8: bool = False, comprimido: bool = False
) -> Path:
    """Zip com os membros dados. ``utf8=False`` grava nomes em CP850 sem a flag UTF-8 (como a Apple); ``utf8=True``,
    UTF-8 com a flag. O zipfile do Python sempre liga a flag quando o nome não é ASCII, então o nome vai com um
    marcador ASCII do mesmo tamanho e os bytes CP850 entram por cima depois (cabeçalho local e diretório central)."""
    trocas: list[tuple[bytes, bytes]] = []
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED if comprimido else zipfile.ZIP_STORED) as z:
        for n, (nome, dados) in enumerate(membros.items() if isinstance(membros, dict) else membros):
            gravado = nome
            if not utf8 and not nome.isascii():
                real = nome.encode("cp850")
                gravado = f"#{n:04d}".ljust(len(real), "#")[: len(real)]
                trocas.append((gravado.encode(), real))
            z.writestr(gravado, dados)
    if trocas:
        bruto = caminho.read_bytes()
        for marcador, real in trocas:
            assert bruto.count(marcador) == 2, "o marcador do nome precisa ser único"
            bruto = bruto.replace(marcador, real)
        caminho.write_bytes(bruto)
    return caminho


def tar_media(membros: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as t:
        for nome, dados in membros.items():
            i = tarfile.TarInfo(nome)
            i.size = len(dados)
            t.addfile(i, io.BytesIO(dados))
    return b.getvalue()


def gerar_retorno(pasta: Path, *, alvo: str = ALVO, apple_id: str = APPLE_ID, com_account: bool = True) -> Path:
    """Um alvo com ACCOUNT, CONTACTS, BACKUP (2 partes), ICLOUDDRIVE (um .tar que não vira item), FACETIME-LOG."""
    pasta.mkdir(parents=True, exist_ok=True)
    pref = f"{alvo}/{apple_id}-{alvo}"
    if com_account:
        zip_stored(
            pasta / f"{alvo}-ACCOUNT-100.zip", {f"1/{pref}//Account/1_AccountDetails.xlsx": xlsx_conta(apple_id)}
        )
    zip_stored(pasta / f"{alvo}-CONTACTS-101.zip", {f"{pref}/Contacts/mãe.vcf": b"BEGIN:VCARD\nFN:Mae\nEND:VCARD\n"})
    for parte in (102, 103):
        zip_stored(
            pasta / f"{alvo}-BACKUP-{parte}.zip",
            {f"{pref}/F_{parte}{i}_aa_10_x": bytes([i]) * (50 + i) for i in range(4)},
        )
    zip_stored(
        pasta / f"{alvo}-ICLOUDDRIVE-104.zip",
        {
            f"{pref}/iclouddrive/Accounts/5527/backup/Outro.tar": tar_media(
                {"Media/5527@s.whatsapp.net/a/b/x.opus": b"OggS" * 30}
            )
        },
    )
    zip_stored(pasta / f"{alvo}-FACETIME-LOG-105.zip", {f"{pref}/log.xlsx": b"PK-fake"}, utf8=True)
    return pasta


# ─── backup do aparelho (etapa 5) ────────────────────────────────────────────

EPOCA_APPLE = 978_307_200  # 2001-01-01T00:00:00Z em segundos desde 1970


def ficha_backup(
    snapshot: str,
    hash_: str,
    tam: int,
    suf: str,
    caminho: str,
    *,
    modified: int | None = 788_091_098,
    size: int | None = None,
    cdata: bool = False,
) -> str:
    """Um registro do FileInfoList como o da Apple: o plist cru dentro de uma string (as aspas do ``<?xml …?>`` e as
    quebras de linha cruas fazem do arquivo um JSON inválido) e, em ``___recordID``, o mesmo ``{"id":"F:…`` do início
    do registro. ``hash_`` aceita ``/`` (vira ``__`` no nome do membro)."""
    rid = f"F:{snapshot}:{hash_}:{tam}:{suf}"
    cam = f"<![CDATA[{caminho}]]>" if cdata else caminho
    mod = f"<key>modified</key>\n<string>{modified}</string>\n" if modified is not None else ""
    return (
        f'[{{"id":"{rid}","recordType":"File","fields":{{"___recordID":{{"id":"{rid}","type":"WEAK"}},'
        '"encryptedAttributes":"<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0">\n<dict>\n'
        f"<key>relativePath</key>\n<string>{cam}</string>\n<key>birth</key>\n<string>746878083</string>\n"
        f'{mod}<key>size</key>\n<string>{size if size is not None else tam}</string>\n</dict>\n</plist>",'
        '"contents":{"size":64,"wrapping_key":"SEGREDO"}}}]'
    )


def nome_do_membro(snapshot: str, hash_: str, tam: int, suf: str) -> str:
    return f"F_{snapshot}_{hash_.replace('/', '__')}_{tam}_{suf}"


def gerar_backup(
    pasta: Path,
    arquivos: list[tuple[str, bytes]],
    *,
    alvo: str = ALVO,
    apple_id: str = APPLE_ID,
    modified: dict[str, int | None] | None = None,
    snapshot: str = "C81F8767-A27B-46F7-BD0B-A651EF304202",
    zips: int = 2,
    sem_ficha: list[tuple[str, bytes]] | None = None,
    ficha_orfa: str | None = None,
    com_manifesto: bool = True,
) -> list[str]:
    """BACKUP sintético: ``arquivos`` = (caminho original, bytes); cada um vira ``F_<snapshot>_<hash>_<tam>_<suf>`` num
    de ``zips`` zips; o último traz ``FileInfoList.zip`` (zip *deflate* dentro do zip *stored*) e ``keyBag.txt``.
    Devolve os nomes dos membros na ordem de ``arquivos``."""
    pref = f"1758584954/{alvo}/{apple_id}-{alvo}/backup/D_dev/S_{snapshot}"
    modified = modified or {}
    membros: list[list[tuple[str, bytes]]] = [[] for _ in range(zips)]
    fichas, nomes = [], []
    for i, (cam, dados) in enumerate(arquivos):
        hash_ = f"h{i:03d}/ab=" if i % 2 else f"h{i:03d}ab="
        nome = nome_do_membro(snapshot, hash_, len(dados) + 1, "sfx_")
        nomes.append(nome)
        membros[i % zips].append((f"{pref}/{nome}", dados))
        fichas.append(
            ficha_backup(
                snapshot,
                hash_,
                len(dados) + 1,
                "sfx_",
                cam,
                modified=modified.get(cam, 788_091_098),
                size=len(dados),
                cdata=" " in cam,
            )
        )
    for j, (_cam, dados) in enumerate(sem_ficha or []):
        membros[0].append((f"{pref}/{nome_do_membro(snapshot, f'sf{j}', 1, 'x')}", dados))
    if ficha_orfa:
        fichas.append(ficha_backup(snapshot, "orfa", 1, "x", ficha_orfa))
    if com_manifesto:
        cabecalho = ('All colons (":") ... replaced.\n\n{"zoneID":{"zoneName":"mbksync"},"pcs":{"bytes":"SEGREDO"},'
                     '"atomic":true}\n\n')  # fmt: skip
        interno = io.BytesIO()
        with zipfile.ZipFile(interno, "w", zipfile.ZIP_DEFLATED) as zi:
            zi.writestr("FileInfoList.txt", (cabecalho + "".join(fichas)).encode())
        membros[-1].append((f"{pref}/../FileInfoList.zip".replace("/S_" + snapshot + "/..", ""), interno.getvalue()))
        import json as _json

        dispositivo = {
            "deviceName": "iPhone do Fulano",
            "marketingName": "iPhone 11",
            "productType": "iPhone12,1",
            "serialNumber": "SERIE1",
            "snapshotCommittedDates": [1766522652833],
        }
        snap = {
            "___createTime": 1776164784196,
            "productVersion": "17.5.1",
            "buildVersion": "21F90",
            "backupType": 1,
            "wrapping_key": "SEGREDO",
        }
        kb = {
            "results": [
                {"id": "BackupAccount", "recordType": "BackupAccount", "fields": {"HMACKey": "SEGREDO"}},
                {"id": "M:1", "recordType": "Manifest", "fields": {"domainName": "AppDomain-com.exemplo.app"}},
                {"id": "M:2", "recordType": "Manifest", "fields": {"domainName": "AppDomain-net.whatsapp.WhatsApp"}},
                {"id": "D:x", "recordType": "Device", "fields": dispositivo},
                {"id": f"S:{snapshot}", "recordType": "Snapshot", "fields": snap},
            ]
        }
        membros[-1].append((f"{pref}/../keyBag.txt".replace("/S_" + snapshot + "/..", ""),
                            ("cabecalho\n\n" + _json.dumps(kb)).encode()))  # fmt: skip
    for n, ms in enumerate(membros):
        zip_stored(pasta / f"{alvo}-BACKUP-{200 + n}.zip", ms)
    return nomes


# ─── itens (etapa 3) ─────────────────────────────────────────────────────────

EML_ENTRADA = (
    "From: =?utf-8?q?Jo=C3=A3o_Silva?= <Joao@Exemplo.com>\r\nTo: {apple_id}\r\nSubject: Reunião de sexta\r\n"
    "Date: Fri, 19 Sep 2025 10:00:00 -0300\r\nMessage-ID: <abc-1@exemplo.com>\r\nMIME-Version: 1.0\r\n"
    "Content-Type: multipart/mixed; boundary=XX\r\n\r\n--XX\r\nContent-Type: text/plain; charset=utf-8\r\n"
    "Content-Transfer-Encoding: 8bit\r\n\r\nOlá, confirmo a reunião de sexta.\r\n--XX\r\n"
    'Content-Type: application/pdf; name="contrato.pdf"\r\nContent-Disposition: attachment; filename="contrato.pdf"\r\n'
    "Content-Transfer-Encoding: base64\r\n\r\n{pdf}\r\n--XX--\r\n"
)
EML_ENVIADA = (
    "From: Fulano <{apple_id}>\r\nTo: Maria <maria@exemplo.com>, outro@exemplo.com\r\nSubject: Re: Reunião\r\n"
    "Date: Sat, 20 Sep 2025 09:30:00 +0000\r\nMessage-ID: <abc-2@exemplo.com>\r\nContent-Type: text/html; "
    "charset=utf-8\r\n\r\n<html><head><style>x{{}}</style></head><body><p>Combinado.</p><div>At.</div></body></html>\r\n"
)
EML_LIXEIRA = (
    "From: promo@loja.com\r\nTo: {apple_id}\r\nSubject: Oferta\r\nDate: Mon, 1 Sep 2025 12:00:00 GMT\r\n"
    "Message-ID: <abc-3@loja.com>\r\n\r\nCompre já.\r\n"
)
VCF = (
    "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Souza;Ana Maria;;;\r\nFN:Ana Souza\r\nORG:Padaria;Matriz\r\n"
    "TEL;type=CELL;type=VOICE;type=pref:(27) 99999-1234\r\nitem1.TEL:+55 27 3333-4444\r\n"
    "item1.X-ABLabel:casa\r\nEMAIL;type=INTERNET:Ana@Exemplo.com\r\nNOTE:linha um\\ncontinua\r\n"
    " dobrada\r\nEND:VCARD\r\nBEGIN:VCARD\r\nVERSION:3.0\r\nN:;;;;\r\nORG:Só Empresa\r\nTEL:27988887777\r\n"
    "END:VCARD\r\n"
)
ICS_UTC_E_TZID = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:ev-1\r\nSUMMARY:Reunião com o cliente\r\n"
    "DTSTART;TZID=America/Sao_Paulo:20210419T200000\r\nDTEND;TZID=America/Sao_Paulo:20210419T203000\r\n"
    "LOCATION:Sala 3\r\nDESCRIPTION:Pauta\\, contrato\\nlinha 2 que se dobra\r\n  aqui\r\n"
    "ORGANIZER;CN=Chefe:mailto:chefe@exemplo.com\r\nATTENDEE;CN=Ana:mailto:ana@exemplo.com\r\n"
    "BEGIN:VALARM\r\nTRIGGER:-PT15M\r\nEND:VALARM\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:ev-2\r\n"
    "SUMMARY:Lembrete UTC\r\nDTSTART:20210420T110000Z\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:ev-3\r\n"
    "SUMMARY:Feriado\r\nDTSTART;VALUE=DATE:20210421\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)
JPG = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 3 + b"\xff\xd9"


def xlsx_facetime(linhas: list[list], *, com_ids: int = 3) -> bytes:
    """Duas abas, como as da Apple: consultas de capacidade (IDS) e convites do FaceTime."""
    wb = openpyxl.Workbook()
    ids = wb.active
    ids.title = "100_FT-IDS_QueryLogs"
    ids.append(["Apple Confidential"])
    ids.append(["Timezone: PST/PDT"])
    ids.append(["IDS FaceTime Capability Query", "FaceTime call type", "_time", "cip", "source handle"])
    for i in range(com_ids):
        ids.append(["*", "Video", f"2026-05-02 04:11:{i:02d}.13", "::1", "[tel:+5527999990103]"])
    ft = wb.create_sheet("100_FaceTime")
    ft.append(["Apple Confidential"])
    ft.append(["FaceTime Call Invitation Logs*"])
    ft.append(["Timezone: PST/PDT"])
    ft.append(["logs", "time", "natip", "source handle", "recipient handle", "req", "hwv", "osv",
               "IP address country code", "Linked User"])  # fmt: skip
    for r in linhas:
        ft.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


LINHAS_FACETIME = [
    ["IR", "2026-01-15 10:00:00.5", "1.2.3.4", "P:+5527999990000", "tel:+5511988887777", "II", "iPhone16,1", "iOS 18",
     "BR", "D:1"],
    ["IR", "2026-07-15 10:00:00", "1.2.3.4", "mailto:Fulano.Sintetico@iCloud.com", "tel:+5511988887777", "IC", "", "",
     "BR", ""],
    ["IR", "2026-07-16 08:00:00", "", "tel:+5511977776666", "P:+5527999990000", "IA", "", "", "", ""],
]  # fmt: skip


def gerar_itens(pasta: Path, *, alvo: str = ALVO, apple_id: str = APPLE_ID, so_cabecalho: bool = False) -> Path:
    """Acrescenta ao retorno os zips de itens: MAIL (ou só MAILHEADER), NOTES, CALENDARS, CONTACTS e FACETIME-LOG."""
    import base64

    pref = f"{alvo}/{apple_id}-{alvo}"
    pdf = base64.encodebytes(b"%PDF-1.4 sintetico" * 5).decode().replace("\n", "\r\n")
    emails = {
        f"{pref}/mail/MAIL/INBOX/2025-09-19T13:24:02-732.eml": EML_ENTRADA.format(apple_id=apple_id, pdf=pdf),
        f"{pref}/mail/MAIL/Sent Messages/2025-09-20T09:30:00-733.eml": EML_ENVIADA.format(apple_id=apple_id),
        f"{pref}/mail/MAIL/Deleted Messages/2025-09-01T12:00:00-734.eml": EML_LIXEIRA.format(apple_id=apple_id),
    }
    if so_cabecalho:
        emails = {k.replace("/mail/MAIL/", "/mailheader/MAILHEADERONLY/"): v for k, v in emails.items()}
    emails = {k: v.encode() for k, v in emails.items()} | {f"{pref}/mail/MAIL/Notes/": b""}
    zip_stored(pasta / f"{alvo}-{'MAILHEADER' if so_cabecalho else 'MAIL'}-200.zip", emails)
    notas = f"{pref}/Notes/Notes"
    zip_stored(
        pasta / f"{alvo}-NOTES-201.zip",
        {
            f"{notas}/AAAA-1/AAAA-1.txt": "Lista de compras\nleite e pão\n".encode(),
            f"{notas}/AAAA-1/foto.jpg": JPG,
            f"{notas}/BBBB-2/BBBB-2.txt": b"",
        },
    )
    zip_stored(
        pasta / f"{alvo}-CALENDARS-202.zip",
        {
            f"{pref}//iCloud Calendars and Reminders/Calendars/Trabalho/ev.ics": ICS_UTC_E_TZID.encode(),
            f"{pref}//iCloud Calendars and Reminders/Preferences.csv": b"a,b\n",
        },
    )
    zip_stored(pasta / f"{alvo}-CONTACTS-203.zip", {f"{pref}/Contacts/vCards/Ana Souza.vcf": VCF.encode()}, utf8=True)
    zip_stored(
        pasta / f"{alvo}-FACETIME-LOG-204.zip",
        {f"{pref}//LOG/100_FaceTime.xlsx": xlsx_facetime(LINHAS_FACETIME)},
        utf8=True,
    )
    return pasta


# ─── CLOUDPHOTOLIBRARY (etapa 4) ─────────────────────────────────────────────

# 2021-01-31 15:28:39 UTC (o relógio do zip, de propósito, diz outra hora)
MS_FOTO = 1612106919518


def heic_sintetico() -> bytes:
    """HEIC de verdade (2 blocos de cores), para a conversão; ``None`` se o pillow-heif faltar."""
    import pillow_heif
    from PIL import Image

    pillow_heif.register_heif_opener()
    im = Image.new("RGB", (96, 64), (200, 30, 30))
    im.paste((30, 30, 200), (48, 0, 96, 64))
    saida = io.BytesIO()
    im.save(saida, "HEIF", quality=80)
    return saida.getvalue()


def ficha(nome: str, tamanho: int, *, ms: int | None = MS_FOTO, apagada=False, expurgada=False, favorita=False) -> list:
    """Registros CloudKit (CPLMaster + CPLAsset) de uma foto, como vêm no Metadata.txt."""
    import base64

    rec = f"M-{nome}-{tamanho}"
    return [
        {
            "recordName": rec,
            "recordType": "CPLMaster",
            "fields": {
                "isDeleted": {"value": 1 if apagada or expurgada else 0},
                "isExpunged": {"value": 1 if expurgada else 0},
                "filenameEnc": {"value": base64.b64encode(nome.encode()).decode()},
                "resOriginalFileSize": {"value": tamanho},
                "resOriginalRes": {"value": {"fileChecksum": f"CK-{rec}", "size": tamanho}},
                "originalCreationDate": {"value": ms} if ms else None,
                "expunged": expurgada,
            },
            "deleted": False,
        },
        {
            "recordName": f"A-{rec}",
            "recordType": "CPLAsset",
            "fields": {
                "masterRef": {"value": {"recordName": rec, "referenceType": "OWNING"}},
                "isFavorite": {"value": 1 if favorita else 0},
                "isHidden": {"value": 0},
                "viewCount": {"value": 3},
                "mostRecentAddedDate": {"value": MS_FOTO + 1000},
            },
        },
    ]


def gerar_fotos(pasta: Path, *, alvo: str = ALVO, apple_id: str = APPLE_ID, com_heic: bool = True) -> dict:
    """Dois zips CLOUDPHOTOLIBRARY: PersonalLibrary, Deleted/, Expunged/, Live Photo (HEIC + MOV), o mesmo nome de
    arquivo em pastas com tamanhos diferentes, uma ficha sem arquivo e um arquivo sem ficha. Devolve os bytes."""
    import json

    raiz = f"123/{alvo}/{apple_id}-{alvo}/cloudphotolibrary"
    heic = heic_sintetico() if com_heic else JPG + b"heic"
    b = {
        "heic": heic,
        "mov": b"\x00\x00\x00\x14ftypqt  " + b"m" * 300,
        "jpg": JPG + b"1",
        "apagada": JPG + b"22",
        "repetida": JPG + b"333",
        "expurgada": b"\x89PNG\r\n\x1a\n" + b"p" * 50,
        "solta": JPG + b"4444",
        # versões editadas: arquivos diferentes com o mesmo caminho dentro do zip (ex.: vários FullSizeRender.heic)
        "editada1": JPG + b"ed1",
        "editada2": JPG + b"editada-2",
    }
    fichas = (
        ficha("IMG_0001.HEIC", len(b["heic"]), favorita=True)
        + ficha("IMG_0001.MOV", len(b["mov"]))
        + ficha("foto.jpg", len(b["jpg"]))
        + ficha("IMG_0002.JPG", len(b["apagada"]), apagada=True)
        + ficha("IMG_0002.JPG", len(b["repetida"]))
        + ficha("IMG_0003.PNG", len(b["expurgada"]), expurgada=True)
        + ficha("FullSizeRender.heic", len(b["editada1"]))
        + ficha("FullSizeRender.heic", len(b["editada2"]))
        + ficha("sumiu.jpg", 999)
        + [{"recordName": "ALB", "recordType": "CPLAlbum", "fields": {"albumNameEnc": {"value": "UGljIENvbGxhZ2U="}}}]
    )
    meta = json.dumps([{"zoneID": {"zoneName": "PrimarySync"}}, *fichas]).encode()
    zip_stored(
        pasta / f"{alvo}-CLOUDPHOTOLIBRARY-300.zip",
        [
            (f"{raiz}//PersonalLibrary/IMG_0001.HEIC", b["heic"]),
            (f"{raiz}//PersonalLibrary/IMG_0001.MOV", b["mov"]),
            (f"{raiz}//PersonalLibrary/foto.jpg", b["jpg"]),
            (f"{raiz}//PersonalLibrary/FullSizeRender.heic", b["editada1"]),
            (f"{raiz}//PersonalLibrary/FullSizeRender.heic", b["editada2"]),
            (f"{raiz}//PersonalLibrary/Deleted/IMG_0002.JPG", b["apagada"]),
            (f"{raiz}//PersonalLibrary/Metadata.txt", meta),
            (f"{raiz}//Summary.txt", b"8 photos records found"),
        ],
    )
    zip_stored(
        pasta / f"{alvo}-CLOUDPHOTOLIBRARY-301.zip",
        {
            f"{raiz}//PersonalLibrary/IMG_0002.JPG": b["repetida"],
            f"{raiz}//PersonalLibrary/Expunged/IMG_0003.PNG": b["expurgada"],
            f"{raiz}//PersonalLibrary/solta.jpg": b["solta"],
            f"{raiz}//PersonalLibrary/Metadata.txt": meta,
        },
    )
    return b
