"""Leitura de relatórios UFDR (Cellebrite Physical Analyzer / Reader).

Um .ufdr é um ZIP com o ``report.xml`` (modelos decodificados: chats, mensagens, ligações, contatos…),
os arquivos extraídos do aparelho (``files/…``) e, conforme a extração, os bancos dos aplicativos.
Nada é extraído para o disco aqui: tudo é lido direto do ZIP, em fluxo (o XML pode ter gigabytes).

Particularidades tratadas:
- namespace ``http://pa.cellebrite.com/report/2.0``;
- o mesmo conteúdo aparece por mais de um decodificador (o nativo e o "Genie" do Cellebrite):
  quem lê os modelos decide pela chave (app, identificador) — ver ``decodificador()``;
- os anexos nem sempre apontam para o arquivo extraído (atributo ``file_id``): para o WhatsApp, o banco do
  próprio aplicativo no UFDR liga a mensagem (key_id) ao caminho da mídia — ``msgstore.db`` no Android,
  ``ChatStorage.sqlite`` no iPhone;
- no iPhone, o backup do WhatsApp no iCloud vem em arquivos ``.tar`` (``…/backup/Media.tar``): o relatório lista o
  conteúdo de cada tar como arquivos (``…/Media.tar/Media/<jid>/…``), mas muitos não estão soltos no UFDR — o
  conteúdo só existe dentro do tar (``Arquivo.tar`` / ``Arquivo.no_tar``);
- na extração completa do iPhone, os caminhos vêm como ``/root/private/var/mobile/…`` e as pastas compartilhadas
  dos aplicativos pelo identificador (``…/AppGroup/<UUID>/…``) em vez do nome (``group.net.whatsapp.WhatsApp.shared``,
  como na extração lógica): ``Relatorio.caminho_logico()`` dá o caminho na forma da extração lógica, com o nome
  tirado do arquivo de metadados que o iPhone deixa em cada pasta (``grupos_ios()``);
- o report.xml pode trazer referências a caracteres de controle que o XML 1.0 proíbe (``&#x1;``) — visto no nome de
  um ícone do sistema num iPhone: o parser recusava o relatório inteiro; ``_xml()`` as troca por ``�``.
"""

from __future__ import annotations

import plistlib
import re
import shutil
import sqlite3
import tempfile
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any
from xml.etree import ElementTree as ET

NS = "{http://pa.cellebrite.com/report/2.0}"
XML = "report.xml"


# Referências a caracteres que o XML 1.0 proíbe: controles de 0x00 a 0x1F, menos tab (9), LF (10) e CR (13).
_REF_PROIBIDA = re.compile(rb"&#(?:[xX]0*(?:[0-8bBcCeEfF]|1[0-9a-fA-F])|0*(?:[0-8]|1[124-9]|2[0-9]|3[01]));")
_SUBSTITUTO = b"&#xFFFD;"
_REF_MAX = 16  # referência mais longa que ainda pode estar cortada no fim de um bloco


class _XmlTolerante:
    """Fluxo do report.xml com as referências proibidas trocadas por ``�`` (o parser lê por ``read(n)``).

    Um bloco pode terminar no meio de uma referência: o pedaço depois do último ``&`` sem ``;`` fica para o
    bloco seguinte."""

    def __init__(self, f: IO[bytes]) -> None:
        self._f, self._resto = f, b""

    def read(self, n: int = -1) -> bytes:
        bloco = self._f.read(n if n and n > 0 else -1)
        dados = self._resto + bloco
        self._resto = b""
        if bloco:
            amp = dados.rfind(b"&", max(0, len(dados) - _REF_MAX))
            if amp >= 0 and b";" not in dados[amp:]:
                dados, self._resto = dados[:amp], dados[amp:]
            if not dados:  # bloco só com o começo de uma referência: lê mais
                return self.read(n)
        return _REF_PROIBIDA.sub(_SUBSTITUTO, dados)


def _xml(zf: zipfile.ZipFile) -> Iterator[tuple[str, ET.Element]]:
    """Eventos start/end do report.xml; XML inválido vira ``ValueError`` com a posição (a prévia mostra ao analista
    em vez de um erro interno)."""
    with zf.open(XML) as f:
        try:
            yield from ET.iterparse(_XmlTolerante(f), events=("start", "end"))
        except ET.ParseError as e:
            linha, coluna = getattr(e, "position", (None, None))
            raise ValueError(
                f"O report.xml do UFDR é XML inválido (linha {linha}, coluna {coluna}: {e}). "
                "Gere o relatório de novo no Cellebrite ou informe o desenvolvedor."
            ) from e


def _t(tag: str) -> str:
    return tag[len(NS) :] if tag.startswith(NS) else tag


# ─── valores ──────────────────────────────────────────────────────────────────


def _valor(v: ET.Element) -> Any:
    tipo, texto = v.get("type"), v.text
    if texto is None:
        return None
    if tipo == "TimeStamp":
        return _data(texto)
    if tipo == "Boolean":
        return texto.strip().lower() == "true"
    return texto


def _data(texto: str | None) -> datetime | None:
    """ "2023-05-08T19:10:43.931+00:00" → datetime em UTC (None se inválida)."""
    if not texto:
        return None
    try:
        d = datetime.fromisoformat(texto.strip())
    except ValueError:
        return None
    if d.tzinfo is None:
        return None  # sem fuso não dá para situar no tempo com segurança
    return d.astimezone(UTC)


def modelo(el: ET.Element) -> dict[str, Any]:
    """Converte um ``<model>`` em dicionário: campos pelo nome, submodelos recursivos.

    Chaves especiais: ``_tipo``, ``_id``, ``_attrs`` (atributos do elemento: deleted_state,
    source_index, file_id…).
    """
    d: dict[str, Any] = {"_tipo": el.get("type"), "_id": el.get("id"), "_attrs": dict(el.attrib)}
    for ch in el:
        tag, nome = _t(ch.tag), ch.get("name")
        if not nome:
            continue
        if tag == "field":
            v = ch.find(f"{NS}value")
            d[nome] = _valor(v) if v is not None else None
        elif tag == "multiField":
            d[nome] = [_valor(v) for v in ch.findall(f"{NS}value")]
        elif tag == "modelField":
            m = ch.find(f"{NS}model")
            d[nome] = modelo(m) if m is not None else None
        elif tag == "multiModelField":
            d[nome] = [modelo(m) for m in ch.findall(f"{NS}model")]
        elif tag == "nodeField":
            d[nome] = {"_no": ch.get("id") or None}
    return d


# ─── arquivos, origem dos modelos e dados do relatório ───────────────────────


@dataclass(slots=True)
class Arquivo:
    id: str
    caminho: str  # caminho no aparelho
    local: str | None  # membro do ZIP (ex.: files/Audio/AUD-….opus)
    tamanho: int | None
    sha256: str | None
    md5: str | None
    apagado: bool
    sistema: str | None  # fs (partição / contêiner de origem)
    modificado: datetime | None = None
    criado: datetime | None = None
    tar: str | None = None  # conteúdo só dentro de um .tar do UFDR: membro do ZIP do tar…
    no_tar: str | None = None  # …e caminho dentro dele (ex.: Media/55…@s.whatsapp.net/a/b/….opus)

    @property
    def membro(self) -> str | None:
        """Onde o conteúdo está no UFDR (membro do ZIP, ou o tar seguido do caminho dentro dele)."""
        return f"{self.tar}/{self.no_tar}" if self.tar else self.local


@dataclass
class Relatorio:
    """O que vem antes/depois dos modelos no report.xml (lido numa passada, sem os modelos)."""

    projeto: dict[str, str] = field(default_factory=dict)  # atributos de <project>
    caso: dict[str, str] = field(default_factory=dict)  # caseInformation (fieldType → valor)
    caso_rotulos: dict[str, str] = field(default_factory=dict)  # fieldType → nome exibido
    metadados: dict[str, dict[str, str]] = field(default_factory=dict)  # seção → item → valor
    extracoes: list[dict[str, str]] = field(default_factory=list)
    arquivos: dict[str, Arquivo] = field(default_factory=dict)  # id → Arquivo
    origens: dict[str, list[dict[str, str]]] = field(default_factory=dict)  # id do modelo → nodeInfo(s)
    modelos_por_tipo: dict[str, int] = field(default_factory=dict)
    chats_por_fonte: dict[str, list[int]] = field(default_factory=dict)  # Source → [chats, mensagens]
    grupos_ios: dict[str, str] = field(default_factory=dict)  # UUID da pasta AppGroup → nome do grupo

    def caminho_logico(self, caminho: str) -> str:
        """Caminho no aparelho como na extração lógica do iPhone (``/mobile/…`` e a pasta compartilhada pelo nome,
        quando conhecido); outros caminhos voltam só com ``/`` no lugar de ``\\``."""
        c = _RE_RAIZ_IOS.sub("/mobile/", caminho.replace("\\", "/"), count=1)
        if self.grupos_ios and (m := _RE_APPGROUP.search(c)) and (g := self.grupos_ios.get(m.group(1).upper())):
            c = c[: m.start(1)] + g + c[m.end(1) :]
        return c

    def aparelho(self) -> dict[str, str | None]:
        """Resumo do aparelho e da extração, com os nomes de campo usados pelo Cellebrite."""
        ex = self.metadados.get("Extraction Data", {})
        dev = self.metadados.get("Device Info", {})

        def primeiro(*chaves: str) -> str | None:
            for c in chaves:
                for sec in (dev, ex):
                    if sec.get(c):
                        return sec[c]
            return None

        return {
            "nome": self.projeto.get("name"),
            "fabricante": primeiro("DeviceInfoSelectedManufacturer", "DeviceInfoDetectedManufacturer"),
            "modelo": primeiro("DeviceInfoSelectedDeviceName", "DeviceInfoDetectedModel", "Model"),
            "imei": primeiro("IMEI", "DeviceInfoIMEI"),
            "extracao_tipo": self.projeto.get("extractionType"),
            "extracao_inicio": ex.get("DeviceInfoExtractionStartDateTime"),
            "extracao_fim": ex.get("DeviceInfoExtractionEndDateTime"),
            "ferramenta": "Cellebrite",
            "ferramenta_versao": self.metadados.get("Additional Fields", {}).get("UFED_PA_Version"),
            "relatorio_versao": self.projeto.get("reportVersion"),
            "examinador": self.caso.get("ExaminerName"),
        }


def ler_relatorio(zf: zipfile.ZipFile, ao_modelo: Callable[[ET.Element], None] | None = None) -> Relatorio:
    """Primeira passada: tudo menos os modelos decodificados (que são lidos por ``modelos()``).

    ``ao_modelo`` recebe cada modelo de primeiro nível ainda completo (ex.: para colher identificadores na
    pré-visualização sem uma segunda leitura do report.xml)."""
    r = Relatorio()
    pilha: list[str] = []
    for ev, el in _xml(zf):
        tag = _t(el.tag)
        if ev == "start":
            pilha.append(tag)
            if tag == "project":
                r.projeto = {k: v for k, v in el.attrib.items()}
            continue
        pilha.pop()
        pai = pilha[-1] if pilha else None
        if tag == "field" and pai == "caseInformation":
            ft = el.get("fieldType") or el.get("name") or ""
            r.caso[ft] = (el.text or "").strip()
            r.caso_rotulos[ft] = el.get("name") or ft
        elif tag == "metadata" and pai == "project":
            sec = r.metadados.setdefault(el.get("section") or "", {})
            for it in el.findall(f"{NS}item"):
                sec[it.get("name") or ""] = (it.text or "").strip()
            el.clear()
        elif tag == "extractionInfo":
            r.extracoes.append(dict(el.attrib))
        elif tag == "file" and pai == "taggedFiles":
            a = _arquivo(el)
            r.arquivos[a.id] = a
            el.clear()
        elif tag == "extraInfo":
            nos = [dict(n.attrib) for n in el.iter(f"{NS}nodeInfo")]
            if el.get("id") and nos:
                r.origens[el.get("id")] = nos
            el.clear()
        elif tag == "model" and pai == "modelType":
            t = el.get("type") or ""
            r.modelos_por_tipo[t] = r.modelos_por_tipo.get(t, 0) + 1
            if t == "Chat":
                src = el.find(f"{NS}field[@name='Source']/{NS}value")
                msgs = el.find(f"{NS}multiModelField[@name='Messages']")
                c = r.chats_por_fonte.setdefault(src.text if src is not None and src.text else "?", [0, 0])
                c[0] += 1
                c[1] += len(msgs) if msgs is not None else 0
            if ao_modelo:
                ao_modelo(el)
            el.clear()
    membros = set(zf.namelist())
    vincular_tars(r, membros)
    r.grupos_ios = grupos_ios(zf, r, membros)
    return r


_RE_RAIZ_IOS = re.compile(r"^/(?:root/)?private/var/mobile/", re.I)
_RE_APPGROUP = re.compile(
    r"/Containers/Shared/AppGroup/([0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12})/", re.I
)
_PLIST_CONTEINER = ".com.apple.mobile_container_manager.metadata.plist"


def grupos_ios(zf: zipfile.ZipFile, r: Relatorio, membros: set[str]) -> dict[str, str]:
    """UUID de cada pasta ``AppGroup`` → nome do grupo (``MCMMetadataIdentifier`` do arquivo de metadados da
    pasta, quando está no UFDR)."""
    out: dict[str, str] = {}
    for a in r.arquivos.values():
        c = a.caminho.replace("\\", "/")
        if not c.endswith(_PLIST_CONTEINER) or a.local not in membros:
            continue
        m = _RE_APPGROUP.search(c)
        if not m or c[m.end() :] != _PLIST_CONTEINER:
            continue
        try:
            ident = plistlib.loads(zf.read(a.local)).get("MCMMetadataIdentifier")
        except (plistlib.InvalidFileException, ValueError, AttributeError, zipfile.BadZipFile):
            continue
        if isinstance(ident, str) and ident:
            out[m.group(1).upper()] = ident
    return out


def _arquivo(el: ET.Element) -> Arquivo:
    meta: dict[str, str] = {}
    for sec in el.findall(f"{NS}metadata"):
        for it in sec.findall(f"{NS}item"):
            meta.setdefault(it.get("name") or "", (it.text or "").strip())
    ts: dict[str, datetime | None] = {}
    for t in el.iter(f"{NS}timestamp"):
        # Alguns relatórios trazem o texto sem fuso ("2023-05-08T16:26:25.000") e o fuso só no atributo.
        ts[t.get("name") or ""] = _data(t.text) or _data(t.get("formattedTimestamp"))
    local = meta.get("Local Path")
    try:
        tamanho = int(el.get("size") or "")
    except ValueError:
        tamanho = None
    return Arquivo(
        id=el.get("id") or "",
        caminho=el.get("path") or "",
        local=local.replace("\\", "/") if local else None,
        tamanho=tamanho,
        sha256=(meta.get("SHA256") or "").upper() or None,
        md5=(meta.get("MD5") or "").upper() or None,
        apagado=(el.get("deleted") or "").lower() == "deleted",
        sistema=el.get("fs"),
        modificado=ts.get("ModifyTime"),
        criado=ts.get("CreationTime"),
    )


def modelos(zf: zipfile.ZipFile, tipos: set[str] | None = None) -> Iterator[dict[str, Any]]:
    """Segunda passada: cada modelo de primeiro nível (Chat, Call, Contact…), já como dicionário."""
    pilha: list[str] = []
    for ev, el in _xml(zf):
        tag = _t(el.tag)
        if ev == "start":
            pilha.append(tag)
            continue
        pilha.pop()
        if tag == "model" and pilha and pilha[-1] == "modelType":
            if tipos is None or el.get("type") in tipos:
                yield modelo(el)
            el.clear()
        elif tag == "modelType":
            el.clear()


# ─── aplicativo, decodificador e identificadores ─────────────────────────────

_APPS = (
    ("whatsapp", "whatsapp"),
    ("messenger", "messenger"),
    ("facebook", "messenger"),
    ("telegram", "telegram"),
    ("instagram", "instagram"),
    ("signal", "signal"),
)


def app_da_fonte(source: str | None) -> str:
    """ "WhatsApp" / "Genie: com.whatsapp (grouped by table)" → "whatsapp"; "Phone" → "telefone"."""
    s = (source or "").lower()
    for chave, app in _APPS:
        if chave in s:
            return app
    if s in ("phone", "native messages", "sms", "mms", ""):
        return "telefone"
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_") or "outro"


def decodificador(source: str | None) -> str:
    """Decodificador nativo do Cellebrite ou o genérico ("Genie")."""
    return "genie" if (source or "").lower().startswith("genie") else "nativo"


_RE_JID = re.compile(r"^(\d{6,})@(s\.whatsapp\.net|c\.us)$")


def telefone_do_id(identificador: str | None) -> str | None:
    """Só dígitos, com DDI, quando o identificador é um telefone (JID de telefone ou número)."""
    if not identificador:
        return None
    s = identificador.strip()
    m = _RE_JID.match(s)
    if m:
        return m.group(1)
    if "@" in s:
        return None
    dig = re.sub(r"\D", "", s)
    if len(dig) >= 8 and re.fullmatch(r"[\d\s()+.\-]+", s):
        if s.startswith("+") or s.startswith("00"):
            return dig.lstrip("0") if s.startswith("00") else dig
        return dig
    return None


# ─── ligação anexo → arquivo pelo banco do WhatsApp ─────────────────────────

# (sufixos do caminho no aparelho, nome do vínculo, consulta key_id → caminho relativo da mídia)
# O WhatsApp Business tem banco próprio (com.whatsapp.w4b/databases/msgstore.db no Android; no iPhone, a pasta
# group.net.whatsapp.WhatsAppSMB.shared): num iPhone só com o Business, o banco não era
# reconhecido e nenhuma resposta ficava ligada à mensagem citada.
_BANCOS_WA = (
    (
        ("/databases/msgstore.db",),
        "msgstore",
        "SELECT m.key_id, mm.file_path FROM message m JOIN message_media mm ON mm.message_row_id = m._id "
        "WHERE mm.file_path IS NOT NULL",
    ),
    (
        (
            "/group.net.whatsapp.whatsapp.shared/chatstorage.sqlite",
            "/group.net.whatsapp.whatsappsmb.shared/chatstorage.sqlite",
        ),
        "chatstorage",
        "SELECT m.ZSTANZAID, i.ZMEDIALOCALPATH FROM ZWAMESSAGE m JOIN ZWAMEDIAITEM i ON i.ZMESSAGE = m.Z_PK "
        "WHERE i.ZMEDIALOCALPATH IS NOT NULL AND m.ZSTANZAID IS NOT NULL",
    ),
)

# iPhone: quando o relatório não traz OriginalMessageID, a mensagem citada fica no protobuf
# ZWAMEDIAITEM.ZMETADATA (campo 5 = ZSTANZAID da citada).
_SQL_CITACOES = (
    "SELECT m.ZSTANZAID, i.ZMETADATA FROM ZWAMESSAGE m JOIN ZWAMEDIAITEM i ON i.ZMESSAGE = m.Z_PK "
    "WHERE i.ZMETADATA IS NOT NULL AND m.ZSTANZAID IS NOT NULL"
)

# Android: fallback pela tabela message_quoted do msgstore.db (m.key_id da resposta -> mq.key_id da citada).
_SQL_CITACOES_ANDROID = (
    "SELECT m.key_id, mq.key_id FROM message m JOIN message_quoted mq ON mq.message_row_id = m._id "
    "WHERE m.key_id IS NOT NULL AND mq.key_id IS NOT NULL"
)


@dataclass
class BancoWhatsApp:
    """O que o banco do WhatsApp no UFDR acrescenta ao relatório."""

    midias: dict[str, list[str]] = field(default_factory=dict)  # key_id → caminhos relativos de mídia
    citacoes: dict[str, str] = field(default_factory=dict)  # key_id da resposta → key_id da citada
    nome: str | None = None  # msgstore | chatstorage | None (sem banco legível)


def _varint(b: bytes, i: int) -> tuple[int, int]:
    n = desl = 0
    while True:
        if i >= len(b) or desl > 63:
            raise ValueError("varint truncado")
        x = b[i]
        i += 1
        n |= (x & 0x7F) << desl
        if x < 0x80:
            return n, i
        desl += 7


def campo_protobuf(b: bytes, numero: int) -> bytes | None:
    """Primeiro campo ``numero`` (tipo comprimento) no nível de cima de uma mensagem protobuf; None se não houver."""
    i = 0
    try:
        while i < len(b):
            chave, i = _varint(b, i)
            num, tipo = chave >> 3, chave & 7
            if tipo == 0:
                _v, i = _varint(b, i)
            elif tipo == 1:
                i += 8
            elif tipo == 5:
                i += 4
            elif tipo == 2:
                n, i = _varint(b, i)
                if num == numero:
                    return b[i : i + n] if i + n <= len(b) else None
                i += n
            else:
                return None  # grupos (3/4) não aparecem nesses metadados
    except ValueError:
        return None
    return None


def _citacoes(c: sqlite3.Connection) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        linhas = c.execute(_SQL_CITACOES).fetchall()
    except sqlite3.DatabaseError:
        return out  # esquema antigo sem ZMETADATA
    for key, meta in linhas:
        if not isinstance(meta, bytes):
            continue
        alvo = campo_protobuf(meta, 5)
        if not alvo:
            continue
        try:
            alvo_s = alvo.decode("ascii")
        except UnicodeDecodeError:
            continue
        if alvo_s and alvo_s != key and alvo_s.isprintable():
            out[key] = alvo_s
    return out


def _citacoes_android(c: sqlite3.Connection) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        linhas = c.execute(_SQL_CITACOES_ANDROID).fetchall()
    except sqlite3.DatabaseError:
        return out  # esquema antigo sem message_quoted
    for key, alvo in linhas:
        if isinstance(key, str) and isinstance(alvo, str) and alvo and alvo != key:
            out[key] = alvo
    return out


def banco_whatsapp(zf: zipfile.ZipFile, rel: Relatorio) -> BancoWhatsApp:
    """Mídias (key_id → caminhos) e citações das respostas pelo banco do WhatsApp no UFDR.

    Android: ``msgstore.db`` (``Media/WhatsApp Audio/AUD-….opus`` e ``message_quoted``); iPhone:
    ``ChatStorage.sqlite`` (``Media/<jid>/a/b/<uuid>.opus``, relativo à pasta ``Message`` do contêiner do
    WhatsApp, e ``ZMETADATA``). Copia o ``-wal`` ao lado quando existe. Com o WhatsApp e o WhatsApp Business
    no aparelho, junta os dois bancos (o banco ativo do aplicativo antes de cópias ``.crypt`` de backup; num
    empate vale o primeiro, na ordem do relatório). Sem banco legível, devolve vazio (fica só o que o XML liga).
    """
    membros = set(zf.namelist())
    por_logico = {rel.caminho_logico(a.caminho).lower(): a for a in rel.arquivos.values() if a.local in membros}
    for sufixos, nome, sql in _BANCOS_WA:
        cand = [
            a
            for a in rel.arquivos.values()
            if a.local in membros and rel.caminho_logico(a.caminho).lower().endswith(sufixos)
        ]
        if nome == "msgstore":
            cand += [
                a
                for a in rel.arquivos.values()
                if a.local in membros and a.local.endswith("/msgstore.db") and a not in cand
            ]
            cand.sort(key=lambda a: 1 if ".crypt" in rel.caminho_logico(a.caminho).lower() else 0)
        else:
            # Pasta AppGroup sem o arquivo de metadados no UFDR: o banco do aparelho (não o backup do iCloud).
            cand += [
                a
                for a in rel.arquivos.values()
                if a.local in membros
                and a not in cand
                and _RE_APPGROUP.search(c := rel.caminho_logico(a.caminho))
                and c.lower().endswith("/chatstorage.sqlite")
            ]
        out = BancoWhatsApp()
        for a in cand:
            logico = rel.caminho_logico(a.caminho).lower()
            wal = por_logico.get(logico + "-wal")
            with tempfile.TemporaryDirectory() as d:
                alvo = Path(d) / "banco.db"
                for origem, destino in ((a, alvo), (wal, Path(f"{alvo}-wal"))):
                    if origem is not None:
                        with zf.open(origem.local) as src, open(destino, "wb") as dst:
                            shutil.copyfileobj(src, dst, 1 << 20)
                try:
                    # cópia temporária: aberta para escrita, para o -wal valer
                    c = sqlite3.connect(alvo) if wal is not None else sqlite3.connect(f"file:{alvo}?mode=ro", uri=True)
                    try:
                        midias: dict[str, list[str]] = {}
                        for key, caminho in c.execute(sql):
                            midias.setdefault(key, []).append(caminho)
                        citacoes = _citacoes(c) if nome == "chatstorage" else _citacoes_android(c)
                    finally:
                        c.close()
                except sqlite3.DatabaseError:
                    continue  # esquema antigo ou banco cifrado
                out.nome = nome
                for key, caminhos in midias.items():
                    out.midias.setdefault(key, caminhos)
                for key, alvo_id in citacoes.items():
                    out.citacoes.setdefault(key, alvo_id)
        if out.nome:
            return out
    return BancoWhatsApp()


def vincular_tars(rel: Relatorio, membros: set[str]) -> dict[str, Arquivo]:
    """Marca os arquivos cujo conteúdo só está dentro de um .tar do UFDR; devolve membro do tar → Arquivo do tar.

    O relatório lista o conteúdo do tar como ``<caminho do tar>/<caminho dentro dele>``; quando o arquivo não
    está solto no ZIP, ``tar``/``no_tar`` dizem onde lê-lo.
    """
    tars = {
        a.caminho.replace("\\", "/"): a
        for a in rel.arquivos.values()
        if a.local in membros and a.caminho.lower().endswith(".tar")
    }
    if not tars:
        return {}
    usados: dict[str, Arquivo] = {}
    for a in rel.arquivos.values():
        if a.local in membros:
            continue
        caminho = a.caminho.replace("\\", "/")
        i = caminho.lower().find(".tar/")
        if i < 0:
            continue
        t = tars.get(caminho[: i + 4])
        if t is None:
            continue
        a.tar, a.no_tar = t.local, caminho[i + 5 :]
        usados[t.local] = t
    return usados


class IndiceArquivos:
    """Localiza arquivos do relatório pelo id, pelo sufixo do caminho no aparelho ou pelo nome.

    Só entram arquivos com conteúdo no UFDR (soltos no ZIP ou dentro de um tar). Vários candidatos com o mesmo
    conteúdo (o arquivo no aparelho e a cópia no backup) não são ambiguidade: vale o solto no ZIP.
    """

    def __init__(self, rel: Relatorio, membros: set[str]):
        self.por_id = rel.arquivos
        self.por_nome: dict[str, list[Arquivo]] = {}
        for a in rel.arquivos.values():
            if (a.local and a.local in membros) or a.tar:
                self.por_nome.setdefault(Path(a.caminho).name.lower(), []).append(a)

    def pelo_id(self, file_id: str | None) -> Arquivo | None:
        return self.por_id.get(file_id) if file_id else None

    @staticmethod
    def _unico(achados: list[Arquivo]) -> Arquivo | None:
        diretos = sorted([a for a in achados if not a.tar] or achados, key=lambda a: a.sha256 is None)
        mesmo_membro = len({a.membro or a.id for a in diretos}) == 1
        mesmo_hash = all(a.sha256 for a in diretos) and len({a.sha256 for a in diretos}) == 1
        if not diretos or not (mesmo_membro or mesmo_hash):
            return None  # nenhum, ou conteúdos diferentes: ambíguo
        return diretos[0]

    def pelo_sufixo(self, relativo: str) -> Arquivo | None:
        rel = "/" + relativo.replace("\\", "/").lstrip("/").lower()
        return self._unico([a for a in self.por_nome.get(Path(rel).name, []) if a.caminho.lower().endswith(rel)])

    def pelo_nome(self, nome: str | None) -> Arquivo | None:
        """Só quando o nome é único entre os arquivos do relatório (ou todos têm o mesmo conteúdo)."""
        return self._unico(self.por_nome.get((nome or "").lower(), []))
