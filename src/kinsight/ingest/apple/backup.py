"""Backup do aparelho no iCloud (categoria ``BACKUP``): o manifesto ``FileInfoList`` e o ``keyBag``.

O último zip de cada alvo traz o ``FileInfoList.zip`` (zip *deflate* dentro do zip *stored*) e o ``keyBag.txt``. O
``FileInfoList.txt`` é o manifesto do backup: caminho original, datas e tamanho de **cada** arquivo ``F_<snapshot>_…``
dos zips (o UUID do nome não é o aplicativo: quem manda é o ``relativePath``). Não é JSON válido (aspas do
``<?xml …?>`` dentro de uma string, quebras de linha cruas): cada registro é lido por expressão regular, sem
``json.loads``. A junção ficha × membro tem de dar 100% (a prévia mostra o que sobra de cada lado).

Segredos (``wrapping_key``, ``pcs``, ``pcsInfo``, chaves do ``keyBag``) **nunca** são lidos nem guardados: não há o que
decifrar (os arquivos já vêm em claro) e só se aproveita o que é descrição (``domainName``, dispositivo, datas)."""

from __future__ import annotations

import codecs
import html
import io
import json
import re
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath

from kinsight.anexos_io import Fatia

NOME_FICHAS = "FileInfoList.zip"
NOME_KEYBAG = "keyBag.txt"
_INICIO = '[{"id":"F:'  # só o início de registro: `___recordID` repete `{"id":"F:` dentro de cada um
_EPOCA_APPLE = datetime(2001, 1, 1, tzinfo=UTC)
_ANO_MINIMO = 2005  # `modified` de 1999 é zero/inválido: vale "sem data"
_RE_ID = re.compile(r'^([^"]+)"')
_RE_CAMPO = {
    k: re.compile(rf"<key>{k}</key>\s*<string>(.*?)</string>", re.S)
    for k in ("relativePath", "birth", "modified", "size")
}
_CDATA = re.compile(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", re.S)
_RE_MEMBRO = re.compile(r"(?:^|/)(F_[^/]+)$")
_BLOCO = 8 << 20


@dataclass(frozen=True)
class Ficha:
    """O que o manifesto sabe de um arquivo do backup. ``id`` = ``F:<snapshot>:<hash>:<tam>:<sufixo>``."""

    id: str
    caminho: str  # relativePath: onde o arquivo estava no aparelho
    birth: datetime | None
    modified: datetime | None
    tamanho: int | None  # o do plist; o do membro no zip é o que vale (diverge em ~310 arquivos)

    @property
    def nome_do_membro(self) -> str:
        """Nome do membro no zip: ``:`` virou ``_`` e ``/`` virou ``__``. A volta é ambígua (``_`` existe nos
        nomes), por isso a junção sempre parte da ficha."""
        return chave_do_id(self.id)


def chave_do_id(ficha_id: str) -> str:
    return ficha_id.replace(":", "_").replace("/", "__")


def chave_do_membro(nome: str) -> str | None:
    """Último componente do caminho se ele é ``F_…`` (arquivo do backup); ``None`` para o resto."""
    m = _RE_MEMBRO.search(nome)
    return m.group(1) if m else None


def data_apple(valor: str | None) -> datetime | None:
    """Segundos desde 2001-01-01 UTC (a época da Apple); antes de 2005 = sem data."""
    try:
        d = _EPOCA_APPLE + timedelta(seconds=float(valor))  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    return d if d.year >= _ANO_MINIMO else None


def _texto(v: str | None) -> str | None:
    if v is None:
        return None
    m = _CDATA.match(v)  # 97 caminhos vêm embrulhados em <![CDATA[…]]>
    return html.unescape(m.group(1) if m else v)


def _registro(seg: str) -> tuple[Ficha | None, bool]:
    """(ficha, tinha CDATA). ``None`` se o registro não traz ``relativePath``."""
    m = _RE_ID.match(seg)
    if not m:
        return None, False
    campos = {k: (r.search(seg) or [None, None])[1] for k, r in _RE_CAMPO.items()}
    cdata = "<![CDATA[" in (campos["relativePath"] or "")
    caminho = _texto(campos["relativePath"])
    if not caminho:
        return None, cdata
    try:
        tam = int(campos["size"]) if campos["size"] is not None else None
    except ValueError:
        tam = None
    return Ficha("F:" + m.group(1), caminho, data_apple(campos["birth"]), data_apple(campos["modified"]), tam), cdata


@dataclass
class Fichas:
    """Fichas lidas do manifesto, por nome de membro, e o que não bateu (vai para o resultado, não para o log)."""

    por_membro: dict[str, Ficha] = field(default_factory=dict)
    sem_caminho: int = 0
    cdata: int = 0
    nome_repetido: int = 0  # duas fichas que dariam o mesmo nome de membro: a junção ficaria ambígua


def _segmentos(fonte, progresso: Callable[[int], None] | None) -> Iterator[str]:
    """Cada registro do manifesto (do ``"id":"F:`` ao seguinte), em blocos de 8 MB, carregando o registro cortado na
    fronteira de um bloco para o seguinte. O cabeçalho (texto livre e a linha ``mbksync``) vem antes do primeiro
    registro e é descartado. A decodificação é incremental: um caractere UTF-8 cortado na fronteira não vira ``�``."""
    dec = codecs.getincrementaldecoder("utf-8")("replace")
    buf, primeiro = "", True
    while True:
        bloco = fonte.read(_BLOCO)
        if progresso and bloco:
            progresso(len(bloco))
        buf += dec.decode(bloco, final=not bloco)
        if primeiro:
            i = buf.find(_INICIO)
            if i < 0:
                buf = buf[-len(_INICIO) :] if bloco else ""
                if not bloco:
                    return
                continue
            buf, primeiro = buf[i:], False
        partes = buf.split(_INICIO)  # buf começa no marcador: partes[0] é ""
        buf = _INICIO + partes[-1]
        yield from partes[1:-1]
        if not bloco:
            yield partes[-1]
            return


def ler_fichas(fonte, progresso: Callable[[int], None] | None = None) -> Fichas:
    """Lê o ``FileInfoList.txt`` (fluxo de bytes já aberto) e devolve as fichas por nome de membro."""
    out = Fichas()
    for seg in _segmentos(fonte, progresso):
        f, cdata = _registro(seg)
        out.cdata += cdata
        if f is None:
            out.sem_caminho += 1
            continue
        k = f.nome_do_membro
        if k in out.por_membro:
            out.nome_repetido += 1
            continue
        out.por_membro[k] = f
    return out


def _dentro(zip_caminho, deslocamento: int, tamanho: int):
    """Zip interno (*deflate*) que está em ``[deslocamento, +tamanho)`` do zip externo (*stored*): ``ZipFile`` precisa
    de um arquivo que se posiciona, e a ``Fatia`` dá isso sem extrair nada."""
    bruto = open(zip_caminho, "rb")  # noqa: SIM115 - fechado pelo ZipFile (Fatia.close)
    return zipfile.ZipFile(io.BufferedReader(Fatia(bruto, deslocamento, tamanho), 1 << 16))


def fichas_do_zip(
    zip_caminho, deslocamento: int, tamanho: int, progresso: Callable[[int], None] | None = None
) -> Fichas:
    """Fichas do ``FileInfoList.zip`` que está no zip externo (centenas de MB descomprimido: segundos)."""
    with _dentro(zip_caminho, deslocamento, tamanho) as zi:
        nomes = [i for i in zi.infolist() if not i.is_dir() and i.filename.lower().endswith(".txt")]
        if not nomes:
            raise ValueError(f"{NOME_FICHAS} sem o FileInfoList.txt")
        with zi.open(nomes[0]) as f:
            return ler_fichas(f, progresso)


@dataclass
class Keybag:
    """Só o que descreve o backup. Chaves, ``wrapping_key`` e ``pcs`` nunca saem daqui."""

    dominios: list[str] = field(default_factory=list)  # domainName de cada Manifest (AppDomain-com.…)
    dispositivos: list[dict] = field(default_factory=list)
    snapshots: list[dict] = field(default_factory=list)

    def como_dict(self) -> dict:
        return {"dominios": self.dominios, "dispositivos": self.dispositivos, "snapshots": self.snapshots}


def _ms(v) -> str | None:
    try:
        return datetime.fromtimestamp(int(v) / 1000, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def ler_keybag(texto: str) -> Keybag:
    """``keyBag.txt``: cabeçalho de texto e depois ``{"results":[…]}`` (JSON válido). Só ``domainName``, o
    dispositivo e as datas dos snapshots."""
    kb = Keybag()
    i = texto.find('{"results"')
    if i < 0:
        return kb
    try:
        registros = json.loads(texto[i:]).get("results") or []
    except ValueError:
        return kb
    dominios = set()
    for r in registros:
        f = r.get("fields") or {}
        tipo = r.get("recordType")
        if tipo == "Manifest" and f.get("domainName"):
            dominios.add(str(f["domainName"]))
        elif tipo == "Device":
            kb.dispositivos.append(
                {
                    "nome": f.get("deviceName"),
                    "modelo": f.get("marketingName"),
                    "produto": f.get("productType"),
                    "serie": f.get("serialNumber"),
                    "snapshots_gravados_em": [d for d in map(_ms, f.get("snapshotCommittedDates") or []) if d],
                }
            )
        elif tipo == "Snapshot":
            kb.snapshots.append(
                {
                    "id": str(r.get("id", "")).removeprefix("S:"),
                    "criado_em": _ms(f.get("___createTime")),
                    "ios": f.get("productVersion"),
                    "compilacao": f.get("buildVersion"),
                    "tipo_backup": f.get("backupType"),
                }
            )
    kb.dominios = sorted(dominios)
    kb.snapshots.sort(key=lambda s: (s["criado_em"] or "", s["id"]))
    return kb


def keybag_do_zip(zip_caminho, deslocamento: int, tamanho: int) -> Keybag:
    with open(zip_caminho, "rb") as f:
        f.seek(deslocamento)
        return ler_keybag(f.read(tamanho).decode("utf-8", "replace"))


def inventario_de_apps(caminhos: list[str]) -> list[str]:
    """Nomes dos aplicativos pelo nome do arquivo ``Library/Preferences/<bundle>.plist`` (só o nome do arquivo: nada de
    conteúdo de plist). A maioria é do sistema (``com.apple.*``); o analista filtra."""
    out = set()
    for c in caminhos:
        p = PurePosixPath(c)
        if p.parent.as_posix().endswith("Library/Preferences") and p.suffix.lower() == ".plist":
            out.add(p.stem)
    return sorted(out)


__all__ = [
    "Ficha",
    "Fichas",
    "Keybag",
    "chave_do_id",
    "chave_do_membro",
    "data_apple",
    "fichas_do_zip",
    "inventario_de_apps",
    "keybag_do_zip",
    "ler_fichas",
    "ler_keybag",
]
