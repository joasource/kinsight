"""Google Fotos do retorno do Google, lido no lugar: um item por mídia, com a ficha JSON do Google (data, fuso,
envio com IP e aparelho, câmera, local do EXIF, exclusão), o vídeo da Live Photo como segundo anexo e as marcas de
exclusão contadas. Nada é extraído: cada arquivo é um membro do zip interno (``anexos.contentor_membro``).

Os dados de uma mídia se espalham pelas partes (uma parte das fichas fica em parte diferente da mídia):
antes de gravar qualquer item, uma passada **por todas as partes** junta as fichas, as marcas de exclusão, os álbuns e
os nomes das mídias. Só depois cada parte é lida, numa transação, e anotada em ``fontes.parametros.google_fotos.lidos``.
Se alguma parte da fonte não pôde ser usada na primeira passada, as lidas ficam marcadas como incompletas e são relidas
na próxima vez (sem duplicar), para a ficha que faltava chegar à sua mídia."""

from __future__ import annotations

import base64
import binascii
import json
import mimetypes
import re
import sqlite3
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

from kinsight.db import now_iso, transaction
from kinsight.hashes import hashes_fluxo
from kinsight.ingest.apple.itens import fechar_itens
from kinsight.ingest.google import acesso, datas, leitura
from kinsight.ingest.google.exclusoes import MASSA
from kinsight.ingest.google.gravador import GravadorGoogle

APP = "google_fotos"
PRODUTO = "GooglePhotos"
# subir quando a leitura mudar o que grava: as partes já lidas são relidas
VERSAO = 1
ESTADO_EXCLUIDA = "Excluída no Google Fotos"
_FOTOS = "Google Photos/Photos/"
_ALBUNS = "Google Photos/Albums/"
_FICHA = re.compile(r"^(.*)\.json(\(\d+\))?$", re.DOTALL)
_REPETIDO = re.compile(r"\(\d+\)$")
_VIRGULA_SOLTA = re.compile(r"([{\[])\s*,")  # o Google gera "{ ," em algumas fichas
_VIDEO = {".mov", ".mp4", ".m4v", ".3gp", ".avi", ".mkv", ".webm", ".mpg", ".wmv"}
_MIMES = {".heic": "image/heic", ".heif": "image/heif", ".mov": "video/quicktime", ".m4v": "video/x-m4v"}
_LIMITE_JSON = 16 * 1024 * 1024
_BLOCO = 1 << 20


@dataclass
class ResultadoFotos:
    internos: int = 0  # lidos agora
    pulados: int = 0
    midias: int = 0  # itens novos
    videos_live: int = 0  # ligados agora como segundo anexo
    repetidos: int = 0  # a mesma mídia em outra parte: só a segunda origem
    sem_ficha: int = 0
    excluidas: int = 0
    itens: int = 0
    recusados: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class _Tudo:
    """O que a primeira passada juntou de todas as partes."""

    fichas: dict[str, dict] = field(default_factory=dict)  # nome da mídia → ficha resumida
    fichas_da_parte: dict[tuple[str, str], dict] = field(default_factory=dict)  # (zip, nome da mídia) → ficha
    repetidas: set[str] = field(default_factory=set)  # nomes com fichas diferentes em partes diferentes
    nomes: set[str] = field(default_factory=set)  # nomes das mídias, em minúsculas
    albuns: dict[str, list[dict]] = field(default_factory=dict)  # SHA-256 → cópias em álbuns
    marcas: dict[str, str | None] = field(default_factory=dict)  # photoId excluído → expurgo
    aparelhos: dict[str, dict] = field(default_factory=dict)
    cadastro: dict = field(default_factory=dict)
    completo: bool = True


def _d(o, *chaves) -> dict:
    for c in chaves:
        o = o.get(c) if isinstance(o, dict) else None
    return o if isinstance(o, dict) else {}


def _instante(valor, divisor: int = 1) -> str | None:
    try:
        n = int(valor) / divisor
        return datetime.fromtimestamp(n, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if n else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _numero(valor) -> int | None:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _json(dados: bytes) -> tuple[dict, bool]:
    """``(conteúdo, consertado)``."""
    texto = dados.decode("utf-8-sig", errors="replace")
    try:
        d, consertado = json.loads(texto), False
    except ValueError:
        d, consertado = json.loads(_VIRGULA_SOLTA.sub(r"\1", texto)), True
    if not isinstance(d, dict):
        raise ValueError("não é um objeto JSON")
    return d, consertado


def resumir_ficha(d: dict) -> dict:
    """Só o que se guarda: a ficha inteira tem ~11 KB (miniaturas, rostos, processamento) e são dezenas de milhares."""
    datas_ = _d(d, "photoTimestamps", "photo", "header")
    lista = [x for x in datas_.get("timeStampInfoList") or [] if isinstance(x, dict)]
    ultima = lista[-1] if lista else {}
    meta = _d(d, "photoMetadata", "photo")
    cab, corpo = _d(meta, "header"), _d(meta, "body")
    aparelho = _d(corpo, "uploadDeviceInfo")
    exif = _d(d, "photoExif", "photo", "body")
    local = _d(d, "photoLocationInformation", "photo")
    geo = _d(local, "exifLocation", "geoLocation")
    lat, lon = geo.get("latitudeDegrees"), geo.get("longitudeDegrees")
    pontos = [x for x in _d(local, "body", "geo").get("landmark") or [] if isinstance(x, dict) and x.get("name")]
    ids = _d(d, "photosIdentifiers", "photo", "header")
    texto = _d(d, "photoTextFields", "photo", "header")
    apagada = _d(d, "deletedPhotos", "photo", "deleted")
    lapide = _d(apagada, "tombstoneSourceInfo")
    ficha = {
        "titulo": texto.get("title") or None,
        "descricao": texto.get("description") or None,
        "photo_id": str(ids.get("photoId") or "") or None,
        "streams": [str(s) for s in ids.get("streamIdList") or []],
        "ts": _instante(datas_.get("timeStamp")),
        "data_fonte": ultima.get("source"),
        "data_ajuste": ultima.get("adjustment"),
        "fuso_s": _numero(datas_.get("timeZoneOffsetSec")),
        "envio": {
            "data": datas.iso(_d(meta, "origin").get("uploadTime"))
            or _instante(datas_.get("originalUploadTimestampMs"), 1000),
            "ip": cab.get("uploadIpAddress") or corpo.get("uploadIpAddress") or None,
            "fabricante": aparelho.get("manufacturer") or None,
            "modelo": aparelho.get("model") or None,
        },
        "camera": {"fabricante": exif.get("exifCameraMake"), "modelo": exif.get("exifCameraModel")},
        # só a coordenada gravada no arquivo; o "lugar reconhecido" é palpite do Google pela imagem, nunca local
        "local": {
            k: v for k, v in (("lat", lat), ("lon", lon), ("altitude", geo.get("altitudeMeters"))) if v is not None
        }
        if lat or lon
        else None,
        "ponto_sugerido": [{"nome": x["name"], "pontuacao": x.get("score")} for x in pontos[:5]],
        "copia": True if cab.get("heritage") == "COPY" else None,
        "excluida": {
            "data": _instante(lapide.get("deleteTimeMs"), 1000),
            "pelo_google": True if lapide.get("deleteSource") == "SYSTEM_DELETE" else None,
        }
        if apagada
        else None,
    }
    for chave in ("envio", "camera"):
        ficha[chave] = {k: v for k, v in ficha[chave].items() if v} or None
    return {k: v for k, v in ficha.items() if v not in (None, "", [], {})}


def _photo_id(entity_id: str) -> str | None:
    """``entityId`` das marcas: protobuf em base64 com o photoId no campo 1."""
    try:
        b = base64.b64decode(entity_id)
    except (ValueError, binascii.Error):
        return None
    if not b or b[0] != 0x08:
        return None
    n = desloca = 0
    for x in b[1:]:
        n |= (x & 127) << desloca
        desloca += 7
        if x < 128:
            return str(n)
    return None


def _hashes(
    z: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    tick: Callable[[int], None] | None = None,
    *,
    calcular_md5: bool = False,
) -> tuple[str, str | None]:
    with z.open(info) as f:
        sha, md5 = hashes_fluxo(f, sha256=True, md5=calcular_md5, tick=tick, bloco=_BLOCO)
    return (sha or "").upper(), (md5.upper() if md5 else None)


def _outros_json(tudo: _Tudo, base: str, d: dict) -> None:
    conteudo = _d(d, "defaultContent")
    if base.startswith("Deletion Markers"):
        for r in conteudo.get("entityDeletionRecord") or []:
            e = _d(r, "entityDeletionRecord")
            if e.get("entityType") != "PHOTO":
                continue
            if pid := _photo_id(str(e.get("entityId") or "")):
                tudo.marcas[pid] = tudo.marcas.get(pid) or datas.iso(r.get("purgeTime"))
    elif base.startswith("Device Identifier"):
        for a in conteudo.get("userDevice") or []:
            if isinstance(a, dict) and a.get("dusi"):
                tudo.aparelhos[str(a["dusi"])] = {
                    "id": str(a["dusi"]),
                    "primeiro_uso": datas.iso(a.get("firstActiveTimestamp")),
                    "ultimo_uso": datas.iso(a.get("lastActiveTimestamp")),
                }
    elif base.startswith("User Information"):
        c = _d(d, "usersMetadata", "user", "userColumn")
        tudo.cadastro |= {
            k: n for k, v in (("fotos", "numPhotos"), ("videos", "numVideos")) if (n := _numero(c.get(v))) is not None
        }


def _juntar_parte(tudo: _Tudo, z: zipfile.ZipFile, interno: str, res: ResultadoFotos) -> None:
    for info in sorted((i for i in z.infolist() if not i.is_dir()), key=lambda i: i.header_offset):
        nome, base = info.filename, PurePosixPath(info.filename).name
        ficha = _FICHA.match(base)
        if nome.startswith(_FOTOS):
            if not ficha:
                tudo.nomes.add(base.lower())
                continue
        elif nome.startswith(_ALBUNS):
            if not ficha:  # a cópia do álbum só vira segunda origem do item de mesmo conteúdo
                album = PurePosixPath(nome[len(_ALBUNS) :]).parent.as_posix()
                sha, _ = _hashes(z, info)
                tudo.albuns.setdefault(sha, []).append({"album": album, "zip": interno, "membro": nome})
            continue
        elif not ficha:
            continue
        if info.file_size > _LIMITE_JSON:
            res.avisos.append(f"{interno}: {nome} grande demais, não lido")
            continue
        try:
            d, consertado = _json(z.read(info))
        except ValueError as e:
            res.avisos.append(f"{interno}: {nome} não lido ({e})")
            continue
        if nome.startswith(_FOTOS):
            midia = ficha[1] + (ficha[2] or "")
            ficha_lida = resumir_ficha(d) | ({"consertada": True} if consertado else {})
            tudo.fichas_da_parte[(interno, midia)] = ficha_lida
            if tudo.fichas.setdefault(midia, ficha_lida) != ficha_lida:
                tudo.repetidas.add(midia)
        else:
            _outros_json(tudo, base, d)


def _juntar(linhas: list[sqlite3.Row], pasta_caso: Path, res: ResultadoFotos, tick: Callable[[str], None]) -> _Tudo:
    tudo = _Tudo()
    for r in linhas:
        tick(r["zip_nome"])
        try:
            with (
                acesso.zip_do_interno(r, pasta_caso) as z,
            ):
                _juntar_parte(tudo, z, r["zip_nome"], res)
        except leitura.ERROS_NO_ZIP as e:
            res.recusados.append(f"{r['zip_nome']}: {e}")
            tudo.completo = False
    return tudo


def _origem(externo: str, interno: str, membro: str) -> dict:
    return {"arquivo": f"{externo} › {interno} › {membro}", "tabela": None, "offset": None}


def _nome_video(foto: str) -> str:
    return f"{PurePosixPath(foto).stem} (vídeo da Live Photo).mov"


class _Gravacao:
    def __init__(
        self,
        g: GravadorGoogle,
        tudo: _Tudo,
        videos: dict,
        res: ResultadoFotos,
        *,
        calcular_hashes: bool = False,
    ):
        self.g, self.tudo, self.res = g, tudo, res
        self.calcular_hashes = calcular_hashes
        self.videos = videos  # nome da foto (minúsculas) → vídeo da Live Photo esperando o item dela
        self.por_conteudo: dict[tuple[str, str], tuple[int, str]] = {}  # (nome, SHA-256) → (item, origem_id)
        self.por_nome: dict[str, int] = {}
        self._conversa: int | None = None
        for r in g.conn.execute(
            "SELECT id, sha256, origem_id, json_extract(detalhes, '$.google_fotos.arquivo') AS arquivo FROM audios "
            "WHERE fonte_id = ? AND app = ? ORDER BY id",
            (g.fonte_id, APP),
        ):
            self.por_conteudo.setdefault((r["arquivo"], r["sha256"]), (r["id"], r["origem_id"]))
            self.por_nome.setdefault(r["arquivo"].lower(), r["id"])

    def eh_video_live(self, base: str) -> bool:
        b = base.lower()
        if not b.endswith(".heic(1)") or base in self.tudo.fichas:
            return False
        # com parte faltando, a foto pode estar nela: o vídeo espera em vez de virar um item que depois sobraria
        return b[:-3] in self.tudo.nomes or not self.tudo.completo

    def parte(
        self, linha: sqlite3.Row, externo: str, z: zipfile.ZipFile, tick: Callable[[int], None], cont: Counter
    ) -> None:
        nome_zip = linha["zip_nome"]
        for info in sorted((i for i in z.infolist() if not i.is_dir()), key=lambda i: i.header_offset):
            base = PurePosixPath(info.filename).name
            if not info.filename.startswith(_FOTOS) or _FICHA.match(base):
                continue
            sha, md5 = _hashes(z, info, tick, calcular_md5=self.calcular_hashes)
            origem = _origem(externo, nome_zip, info.filename)
            if self.eh_video_live(base):
                video = {
                    "sha256": sha,
                    "md5": md5,
                    "tamanho": info.file_size,
                    "membro": info.filename,
                    "contentor_id": linha["id"],
                    "zip": nome_zip,
                    "externo": externo,
                }
                foto = base[:-3].lower()
                if item := self.por_nome.get(foto):
                    self._ligar_video(item, video)
                else:
                    self.videos[foto] = video
                continue
            self._midia(linha, base, info, sha, origem, cont, md5=md5)

    def _midia(
        self,
        linha,
        base: str,
        info: zipfile.ZipInfo,
        sha: str,
        origem: dict,
        cont: Counter,
        *,
        md5: str | None = None,
    ) -> None:
        g = self.g
        origem_id = f"{linha['zip_nome']}:{info.filename}"
        antes = self.por_conteudo.get((base, sha))
        if antes and antes[1] != origem_id:  # a mesma parte exportada duas vezes
            self._outra_origem(antes[0], origem)
            self.res.repetidos += 1
            cont["repetidos"] += 1
            return
        # Fotos diferentes com o mesmo nome em partes diferentes: vale a ficha da própria parte.
        ficha = self.tudo.fichas_da_parte.get((linha["zip_nome"], base)) or self.tudo.fichas.get(base) or {}
        if base in self.tudo.repetidas and (linha["zip_nome"], base) not in self.tudo.fichas_da_parte:
            self.res.avisos.append(f"{base}: há fichas diferentes com este nome; confira data e local")
        sem_repeticao = _REPETIDO.sub("", base)
        nome = ficha.get("titulo") or sem_repeticao
        ext = PurePosixPath(sem_repeticao).suffix.lower()
        mime = _MIMES.get(ext) or mimetypes.guess_type(sem_repeticao)[0]
        tipo = "video" if ext in _VIDEO or (mime or "").startswith("video/") else "imagem"
        ts = datetime.fromisoformat(ficha["ts"]) if ficha.get("ts") else None
        do_aparelho = ficha.get("data_fonte") == "CLIENT"
        pid = ficha.get("photo_id")
        excluida = ficha.get("excluida")
        if excluida is None and pid and pid in self.tudo.marcas:
            excluida = {}
        info_fotos = {
            "arquivo": base,
            **{k: v for k, v in ficha.items() if k not in ("titulo", "ts", "excluida")},
            "fuso_do_ip": True if ficha.get("data_ajuste") == "TZ_FROM_REQUEST_IP" else None,
            "sem_ficha": None if ficha else True,
            "excluida": excluida,
            "expurgo": self.tudo.marcas.get(pid) if pid else None,
            "albuns": sorted({a["album"] for a in self.tudo.albuns.get(sha, [])}),
        }
        origens = [origem]
        for a in self.tudo.albuns.get(sha, []):
            origens.append({"arquivo": f"{a['zip']} › {a['membro']}", "tabela": None, "offset": None})
        if antes:  # releitura: as origens que outras partes acrescentaram continuam
            d = json.loads(g.conn.execute("SELECT detalhes FROM audios WHERE id = ?", (antes[0],)).fetchone()[0])
            origens += [o for o in d.get("origem") or [] if o not in origens]
        if self._conversa is None:
            self._conversa = g.conversa(APP, "Google Fotos", app=APP, tipo="arquivos")
        estado = None
        if excluida is not None:
            estado = ESTADO_EXCLUIDA + (" pelo próprio Google" if excluida.get("pelo_google") else "")
        item = g.item(
            origem_id=origem_id,
            zip_nome=linha["zip_nome"],
            membro=info.filename,
            ext=ext.lstrip(".") or None,
            tipo=tipo,
            app=APP,
            conversa_id=self._conversa,
            nome=nome,
            texto=None,
            ts=ts,
            ts_fonte="data_aparelho" if do_aparelho else "data_original",
            remetente=g.apple_id,
            de_titular=1,
            deleted=int(excluida is not None),
            estado_origem=estado,
            sha256=sha,
            md5=md5,
            tamanho=info.file_size,
            detalhes={
                "google_fotos": {k: v for k, v in info_fotos.items() if v not in (None, "", [])},
                "data_aproximada": "Data informada pelo aparelho ao Google, não gravada na mídia."
                if ts and do_aparelho
                else None,
                "origem": origens,
            },
        )
        g.anexo_no_membro(
            item,
            1,
            nome=nome,
            tipo=tipo,
            mime=mime,
            tamanho=info.file_size,
            sha256=sha,
            md5=md5,
            membro=info.filename,
            contentor_id=linha["id"],
            vinculo="pasta",
            origem_id=origem_id,
        )
        g.conn.execute(  # releitura com a ficha que faltava: o vídeo já ligado acompanha o nome
            "UPDATE anexos SET nome = ? WHERE audio_id = ? AND seq = 2", (_nome_video(nome), item)
        )
        self.por_conteudo[(base, sha)] = (item, origem_id)
        self.por_nome.setdefault(base.lower(), item)
        if video := self.videos.pop(base.lower(), None):
            self._ligar_video(item, video)
        if not antes:
            self.res.midias += 1
            self.res.excluidas += excluida is not None
            self.res.sem_ficha += not ficha
        cont["midias"] += 1

    def _ligar_video(self, item: int, v: dict) -> None:
        conn = self.g.conn
        ja = conn.execute("SELECT sha256 FROM anexos WHERE audio_id = ? AND seq = 2", (item,)).fetchone()
        self._outra_origem(item, _origem(v["externo"], v["zip"], v["membro"]))
        if ja:
            return
        nome = conn.execute("SELECT nome FROM audios WHERE id = ?", (item,)).fetchone()[0]
        self.g.anexo_no_membro(
            item,
            2,
            nome=_nome_video(nome),
            tipo="video",
            mime="video/quicktime",
            tamanho=v["tamanho"],
            sha256=v["sha256"],
            md5=v.get("md5"),
            membro=v["membro"],
            contentor_id=v["contentor_id"],
            vinculo="live",
            origem_id=f"{v['zip']}:{v['membro']}",
        )
        self.res.videos_live += 1

    def _outra_origem(self, item_id: int, origem: dict) -> None:
        conn = self.g.conn
        d = json.loads(conn.execute("SELECT detalhes FROM audios WHERE id = ?", (item_id,)).fetchone()[0] or "{}")
        if origem not in d.setdefault("origem", []):
            d["origem"].append(origem)
            conn.execute("UPDATE audios SET detalhes = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), item_id))


def _acessos(conn: sqlite3.Connection, fonte_id: int, conta_id: int) -> None:
    """Refaz os acessos ``fotos`` pelo que está gravado: um por IP e minuto de envio (dezenas de milhares de
    mídias dão poucos milhares de registros), ligado à primeira mídia."""
    zips = dict(conn.execute("SELECT zip_nome, id FROM fonte_arquivos WHERE fonte_id = ?", (fonte_id,)).fetchall())
    grupos: dict[tuple[str, str], list] = {}
    for r in conn.execute(
        "SELECT id, container, json_extract(detalhes, '$.google_fotos.envio.data') AS data, "
        "json_extract(detalhes, '$.google_fotos.envio.ip') AS ip FROM audios WHERE fonte_id = ? AND app = ? "
        "AND json_extract(detalhes, '$.google_fotos.envio.ip') IS NOT NULL "
        "AND json_extract(detalhes, '$.google_fotos.envio.data') IS NOT NULL ORDER BY data, id",
        (fonte_id, APP),
    ):
        g = grupos.setdefault((r["data"][:16], r["ip"]), [r["data"], r["id"], r["container"], 0])
        g[3] += 1
    linhas = [
        (
            fonte_id,
            conta_id,
            zips.get(zip_nome),
            data,
            int(datetime.fromisoformat(data).timestamp()),
            "fotos",
            f"Fotos: enviou {n} {'mídia' if n == 1 else 'mídias'}",
            ip,
            item,
        )
        for (_minuto, ip), (data, item, zip_nome, n) in sorted(grupos.items())
    ]
    conn.execute("DELETE FROM acessos_conta WHERE fonte_id = ? AND tipo = 'fotos'", (fonte_id,))
    conn.executemany(
        "INSERT INTO acessos_conta(fonte_id, conta_id, arquivo_id, ts_utc, ts_epoch, tipo, tipo_original, ip, item_id) "
        "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
        linhas,
    )


def _exclusoes(marcas: dict[str, str | None]) -> dict:
    """Registros de exclusão por dia do expurgo (o Google não diz quando a pessoa excluiu, nem o que era)."""
    dias = Counter(d[:10] for d in marcas.values() if d)
    return {
        "registros": len(marcas),
        "sem_data": sum(not d for d in marcas.values()),
        "por_dia": dict(sorted(dias.items())),
        "massa": [{"dia": d, "quantas": n} for d, n in sorted(dias.items()) if n >= MASSA],
    }


def _guardar(conn: sqlite3.Connection, fonte_id: int, estado: dict, res: ResultadoFotos) -> None:
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    par["google_fotos"] = estado | {"em": now_iso(), "recusados": list(dict.fromkeys(res.recusados))}
    conn.execute(
        "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
        (json.dumps(par, ensure_ascii=False), now_iso(), fonte_id),
    )


def resumo(conn: sqlite3.Connection, fonte_id: int) -> dict | None:
    """Os números do Google Fotos de uma fonte (cartão, relatório e Integridade); ``None`` se não houve leitura."""
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    estado = par.get("google_fotos") or {}
    if not estado.get("lidos"):
        return None
    campo = "json_extract(detalhes, '$.google_fotos.{}')".format
    r = conn.execute(
        f"SELECT count(*), coalesce(sum(tipo = 'video'), 0), coalesce(sum(deleted), 0), "
        f"coalesce(sum({campo('sem_ficha')} IS NOT NULL), 0), coalesce(sum({campo('local')} IS NOT NULL), 0), "
        f"coalesce(sum({campo('envio.ip')} IS NOT NULL), 0), min(ts_utc), max(ts_utc), "
        f"min({campo('envio.data')}), max({campo('envio.data')}), "
        "coalesce(sum(coalesce(json_array_length(detalhes, '$.google_fotos.ponto_sugerido'), 0) > 0), 0) "
        "FROM audios WHERE fonte_id = ? AND app = ?",
        (fonte_id, APP),
    ).fetchone()
    live = conn.execute(
        "SELECT count(*) FROM anexos x JOIN audios a ON a.id = x.audio_id "
        "WHERE a.fonte_id = ? AND a.app = ? AND x.vinculo = 'live'",
        (fonte_id, APP),
    ).fetchone()[0]
    conversa = conn.execute(
        "SELECT min(conversa_id) FROM audios WHERE fonte_id = ? AND app = ?", (fonte_id, APP)
    ).fetchone()[0]
    return {
        "conversa_id": conversa,
        "midias": r[0],
        "fotos": r[0] - r[1],
        "videos": r[1],
        "videos_live": live,
        "excluidas": r[2],
        "sem_ficha": r[3],
        "com_local": r[4],
        "com_ip_envio": r[5],
        "captura_inicio": r[6],
        "captura_fim": r[7],
        "envio_inicio": r[8],
        "envio_fim": r[9],
        "com_lugar_reconhecido": r[10],
        "cadastro": estado.get("cadastro") or {},
        "aparelhos": estado.get("aparelhos") or [],
        "exclusoes": estado.get("exclusoes") or {},
        "incompleto": any(not v.get("completo") for v in estado["lidos"].values()),
    }


def ler_fotos(
    conn: sqlite3.Connection,
    fonte_id: int,
    *,
    pasta_caso: Path,
    tz: ZoneInfo,
    gap_min: int,
    calcular_hashes: bool = False,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> ResultadoFotos:
    """Uma transação por zip interno (cancelar não perde os prontos). ``progresso(feito, total, nome)`` em bytes."""
    fonte = conn.execute("SELECT * FROM fontes WHERE id = ? AND tipo = 'google_telematico'", (fonte_id,)).fetchone()
    if fonte is None:
        raise ValueError(f"A fonte #{fonte_id} não é um retorno do Google.")
    par = json.loads(fonte["parametros"] or "{}")
    res = ResultadoFotos()
    estado = par.get("google_fotos") or {}
    lidos, videos = estado.get("lidos") or {}, estado.get("videos_sem_foto") or {}
    linhas = leitura.internos_conferidos(conn, fonte_id, PRODUTO, res.recusados)
    pendentes = []
    for r in linhas:
        v = lidos.get(r["zip_nome"]) or {}
        if v.get("sha512") == r["sha512"] and v.get("versao") == VERSAO and v.get("completo"):
            res.pulados += 1
        else:
            pendentes.append(r)
    cadastrados = conn.execute(
        "SELECT count(*) FROM fonte_arquivos WHERE fonte_id = ? AND categoria = ? AND contentor_pai_id IS NOT NULL",
        (fonte_id, PRODUTO),
    ).fetchone()[0]
    # nada mudou desde a última leitura incompleta: o que falta continua faltando
    if len(linhas) < cadastrados and all((lidos.get(r["zip_nome"]) or {}).get("partes") == len(linhas) for r in linhas):
        res.pulados, pendentes = len(linhas), []

    if pendentes:
        total = sum(r["tamanho"] or 0 for r in pendentes)
        tudo = _juntar(linhas, pasta_caso, res, lambda nome: progresso and progresso(0, total, nome))
        tudo.completo = tudo.completo and len(linhas) == cadastrados
        conta = par.get("conta") or {}
        g = GravadorGoogle(conn, fonte_id, str(par.get("gaia") or ""), {"apple_id": par.get("email")}, tz)
        g.conta_info = {"ds_id": par.get("gaia"), "nome": conta.get("nome")}
        gravacao = _Gravacao(g, tudo, videos, res, calcular_hashes=calcular_hashes)
        estado = {
            "lidos": lidos,
            "videos_sem_foto": videos,
            "cadastro": tudo.cadastro,
            "aparelhos": [tudo.aparelhos[k] for k in sorted(tudo.aparelhos)],
            "exclusoes": _exclusoes(tudo.marcas),
        }
        feito = 0
        for r in pendentes:
            nome = r["zip_nome"]
            externo = conn.execute(
                "SELECT zip_nome FROM fonte_arquivos WHERE id = ?", (r["contentor_pai_id"],)
            ).fetchone()[0]
            memoria = (dict(gravacao.por_conteudo), dict(gravacao.por_nome), dict(videos))
            lido = 0

            def tick(n: int, base: int = feito, nome: str = nome) -> None:
                nonlocal lido
                lido += n
                if progresso:
                    progresso(min(base + lido, total), total, nome)

            cont: Counter = Counter()
            try:
                with (
                    transaction(conn),
                    acesso.zip_do_interno(r, pasta_caso) as z,
                ):
                    gravacao.parte(r, externo, z, tick, cont)
                    lidos[nome] = {
                        "sha512": r["sha512"],
                        "versao": VERSAO,
                        "completo": tudo.completo,
                        "partes": len(linhas),
                    } | {k: cont[k] for k in sorted(cont)}
                    _guardar(conn, fonte_id, estado, res)
            except leitura.ERROS_NO_ZIP as e:
                res.recusados.append(f"{nome}: {e}")
                gravacao.por_conteudo, gravacao.por_nome = memoria[0], memoria[1]
                videos.clear()
                videos.update(memoria[2])
                gravacao._conversa = None
                g.esquecer_cache()
                lidos.pop(nome, None)
                feito += r["tamanho"] or 0
                continue
            feito += r["tamanho"] or 0
            res.internos += 1
        gravados = {
            str(r[0]).upper()
            for r in conn.execute("SELECT sha256 FROM audios WHERE fonte_id = ? AND app = ?", (fonte_id, APP))
        }
        if so_album := sum(sha.upper() not in gravados for sha in tudo.albuns):
            res.avisos.append(f"{so_album} fotos estão só em álbuns do Google Fotos e não viraram item")
        with transaction(conn):
            _acessos(conn, fonte_id, g.conta_id())
            _guardar(conn, fonte_id, estado, res)
            fechar_itens(conn, fonte_id, res, gap_min)
    res.recusados = list(dict.fromkeys(res.recusados))
    if log:
        for x in res.recusados:
            log(f"Não lido: {x}", "aviso")
    return res
