"""Fotos e vídeos da fototeca do iCloud (CLOUDPHOTOLIBRARY), lidos de dentro dos zips.

Cada arquivo de mídia vira um item (``imagem``/``video``) com o anexo apontando para o intervalo de bytes no zip: nada
é extraído. A ficha de cada foto está no ``Metadata.txt`` (registros CloudKit): nome original, data original (UTC),
apagada/expurgada, favorita, oculta. O arquivo e o registro se casam por (nome, tamanho): o nome sozinho repete entre
pastas (``IMG_0513.HEIC``).

O SHA-256 do zip e o de cada foto saem de **uma única leitura sequencial** do zip (em vez de ler dezenas de GB duas
vezes): o do zip precisa bater com o cadastro, e se não bater nada daquele zip é gravado."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import mimetypes
import os
import sqlite3
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import PurePosixPath

from kinsight.db import transaction
from kinsight.hashes import limpar_anexos_trocados
from kinsight.ingest.apple.zips import ZipIlegivel, ler_zip
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

from .gravador import GravadorApple

EXT_IMAGEM = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp"}
EXT_VIDEO = {".mov", ".mp4", ".m4v"}
MIMES = {
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".mov": "video/quicktime",
    ".m4v": "video/x-m4v",
}
APAGADA, EXPURGADA = "Apagados recentemente", "Expurgado"
_BLOCO = 1 << 20


@dataclass
class Ficha:
    """O que o ``Metadata.txt`` sabe de uma foto (o master e o asset ligado a ele)."""

    nome: str
    tamanho: int | None
    criada: datetime | None
    apagada: bool
    expurgada: bool
    favorita: bool | None = None
    oculta: bool | None = None
    visualizacoes: int | None = None
    adicionada: datetime | None = None
    checksum_apple: str | None = None
    record: str = ""


def _campo(r: dict, k: str):
    v = (r.get("fields") or {}).get(k)
    return v.get("value") if isinstance(v, dict) else v


def _ms(v) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(v) / 1000, tz=UTC) if v is not None else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _b64(v) -> str | None:
    try:
        return base64.b64decode(v).decode("utf-8") if v else None
    except (binascii.Error, UnicodeError, ValueError):
        return None


def _ref(v) -> str | None:
    v = v.get("value") if isinstance(v, dict) and "value" in v else v
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return None
    return v.get("recordName") if isinstance(v, dict) else None


@dataclass
class Indice:
    """Fichas do alvo: ``(nome em minúsculas, tamanho)`` → ficha."""

    fichas: dict[tuple[str, int | None], Ficha] = field(default_factory=dict)
    albuns: list[str] = field(default_factory=list)
    usadas: set[tuple[str, int | None]] = field(default_factory=set)


def montar_indice(registros: list[dict]) -> Indice:
    ix = Indice()
    assets: dict[str, dict] = {}
    masters: dict[str, Ficha] = {}
    for r in registros:
        tipo = r.get("recordType")
        if tipo == "CPLAsset":
            m = _ref((r.get("fields") or {}).get("masterRef"))
            if m:
                assets[m] = r
        elif tipo == "CPLMaster":
            f = r.get("fields") or {}
            nome = _b64(_campo(r, "filenameEnc"))
            if not nome:
                continue
            tam = _campo(r, "resOriginalFileSize")
            res = _campo(r, "resOriginalRes")
            if isinstance(res, str):
                try:
                    res = json.loads(res)
                except ValueError:
                    res = None
            masters[r.get("recordName", "")] = Ficha(
                nome=nome,
                tamanho=int(tam) if tam is not None else None,
                criada=_ms(_campo(r, "originalCreationDate")),
                apagada=bool(_campo(r, "isDeleted") or r.get("deleted")),
                expurgada=bool(_campo(r, "isExpunged") or f.get("expunged")),
                checksum_apple=(res or {}).get("fileChecksum") if isinstance(res, dict) else None,
                record=r.get("recordName", ""),
            )
        elif tipo == "CPLAlbum":
            n = _b64(_campo(r, "albumNameEnc"))
            if n and n not in ix.albuns:
                ix.albuns.append(n)
    for rec, ficha in sorted(masters.items()):
        a = assets.get(rec)
        if a:
            ficha.favorita = bool(_campo(a, "isFavorite")) if _campo(a, "isFavorite") is not None else None
            ficha.oculta = bool(_campo(a, "isHidden")) if _campo(a, "isHidden") is not None else None
            vv = _campo(a, "viewCount")
            ficha.visualizacoes = int(vv) if vv is not None else None
            ficha.adicionada = _ms(_campo(a, "mostRecentAddedDate"))
        ix.fichas.setdefault((ficha.nome.lower(), ficha.tamanho), ficha)
    return ix


def passada(
    caminho: str,
    membros: list[tuple[str, int, int]],
    progresso: Callable[[int], None] | None = None,
    cabecalhos: dict[str, bytes] | None = None,
    n_cabecalho: int = 32,
    md5s: dict[str, str] | None = None,
):
    """Uma leitura sequencial do zip: (SHA-256 do zip inteiro, {chave: SHA-256 do membro}). O do zip sai em minúsculas
    (como o cadastro em ``fonte_arquivos``); os dos membros, em maiúsculas (como ``audios``/``anexos``).

    ``membros``: (chave, início, tamanho) dos dados; o zip é "stored", então os intervalos não se sobrepõem.
    ``cabecalhos`` (opcional, preenchido aqui): {chave: primeiros ``n_cabecalho`` bytes do membro}, para reconhecer o
    tipo pelo conteúdo sem uma segunda leitura (acesso aleatório) do mesmo zip.
    ``md5s`` (opcional, preenchido aqui): {chave: MD5 em maiúsculas} calculado no mesmo passo."""
    ms = sorted(membros, key=lambda m: m[1])
    for a, b in pairwise(ms):
        if a[1] + a[2] > b[1]:
            raise ZipIlegivel(f"membros sobrepostos em {os.path.basename(caminho)}")
    hz = hashlib.sha256()
    hm = [hashlib.sha256() for _ in ms]
    hmd5 = [hashlib.md5(usedforsecurity=False) for _ in ms] if md5s is not None else None
    fim_de: dict[int, str] = {}
    fim_md5: dict[int, str] = {}
    cab: dict[int, bytes] = {}
    k, pos = 0, 0
    with open(caminho, "rb", buffering=0) as f:
        while bloco := f.read(_BLOCO):
            hz.update(bloco)
            fim = pos + len(bloco)
            mv = memoryview(bloco)
            j = k
            while j < len(ms) and ms[j][1] < fim:
                ini, tam = ms[j][1], ms[j][2]
                a, b = max(ini, pos), min(ini + tam, fim)
                if b > a:
                    fatia = mv[a - pos : b - pos]
                    hm[j].update(fatia)
                    if hmd5 is not None:
                        hmd5[j].update(fatia)
                    if cabecalhos is not None and len(cab.get(j, b"")) < n_cabecalho:
                        falta = n_cabecalho - len(cab.get(j, b""))
                        cab[j] = cab.get(j, b"") + bytes(mv[a - pos : min(b, a + falta) - pos])
                if ini + tam <= fim:
                    fim_de[j] = hm[j].hexdigest().upper()
                    if hmd5 is not None:
                        fim_md5[j] = hmd5[j].hexdigest().upper()
                    if j == k:
                        k += 1
                j += 1
            pos = fim
            if progresso:
                progresso(len(bloco))
    for j, m in enumerate(ms):
        if m[2] == 0 and j not in fim_de:
            fim_de[j] = hashlib.sha256().hexdigest().upper()
            if hmd5 is not None:
                fim_md5[j] = hashlib.md5(usedforsecurity=False).hexdigest().upper()
    if cabecalhos is not None:
        cabecalhos.update({ms[j][0]: c for j, c in cab.items()})
    if md5s is not None:
        md5s.update({ms[j][0]: h for j, h in fim_md5.items()})
    return hz.hexdigest(), {ms[j][0]: h for j, h in fim_de.items()}


def _eh_midia(nome: str) -> bool:
    return PurePosixPath(nome).suffix.lower() in EXT_IMAGEM | EXT_VIDEO


def _pasta(nome: str) -> str | None:
    partes = {p.lower() for p in PurePosixPath(nome).parts[:-1]}
    return EXPURGADA if "expunged" in partes else APAGADA if "deleted" in partes else None


def _registros_metadata(caminho: str) -> list[dict]:
    out: list[dict] = []
    try:
        with zipfile.ZipFile(caminho) as z:
            for i in z.infolist():
                if not i.is_dir() and PurePosixPath(i.filename).name == "Metadata.txt":
                    try:
                        d = json.loads(z.read(i))
                    except ValueError:
                        continue
                    out += [r for r in d if isinstance(r, dict)] if isinstance(d, list) else []
    except (zipfile.BadZipFile, OSError) as e:
        raise ZipIlegivel(f"{os.path.basename(caminho)}: {e}") from e
    return out


def _repetidos(membros: list) -> set[str]:
    """Caminhos que aparecem mais de uma vez no mesmo zip. Ex.: vários arquivos diferentes chamados
    ``PersonalLibrary/FullSizeRender.heic`` (versões editadas); pelo caminho só o último sobrevivia."""
    return {n for n, v in Counter(m.nome for m in membros).items() if v > 1}


def _chave(m, rep: set[str]) -> str:
    """Identifica o membro no zip: o caminho; se ele se repete, o caminho mais o início do dado (único no zip)."""
    return f"{m.nome}#{m.deslocamento}" if m.nome in rep else m.nome


def bytes_da_passada(z: sqlite3.Row, membros: list, ja: dict[str, tuple]) -> int:
    """Quantos bytes a leitura deste zip vai ler (0 se tudo já está gravado com SHA-256 e deslocamento)."""
    rep = _repetidos(membros)
    return 0 if membros and all(_pronto(z, m, ja, rep) for m in membros) else z["tamanho"]


def _pronto(z: sqlite3.Row, m, ja: dict[str, tuple], rep: set[str]) -> bool:
    r = ja.get(f"{z['zip_nome']}:{_chave(m, rep)}")
    return bool(r and r[0] and r[1] == m.deslocamento and r[2] == m.tamanho and r[3] == z["id"])


def ler_fotos(
    conn: sqlite3.Connection,
    g: GravadorApple,
    zips: list[sqlite3.Row],
    res,
    *,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
    registrar_sha: bool = False,
    calcular_hashes: bool = False,
) -> None:
    """Lê as fotos de todos os zips CLOUDPHOTOLIBRARY de uma fonte. Uma transação por zip. ``registrar_sha``: zip ainda
    sem SHA-256 (importado depois) tem o dele calculado e gravado nesta mesma passada, para não ler duas vezes."""
    if not zips:
        return
    ok: list[sqlite3.Row] = []
    for z in zips:
        try:
            tam = os.path.getsize(z["zip_caminho"])
        except OSError:
            res.recusados.append(f"{z['zip_nome']}: arquivo ausente ({z['zip_caminho']})")
            continue
        if tam != z["tamanho"] or not (z["sha256"] or registrar_sha):
            res.recusados.append(
                f"{z['zip_nome']}: "
                + ("sem SHA-256 cadastrado" if not z["sha256"] else "tamanho diferente do cadastro")
            )
            continue
        ok.append(z)
    registros: list[dict] = []
    for z in ok:
        try:
            registros += _registros_metadata(z["zip_caminho"])
        except ZipIlegivel as e:
            res.recusados.append(str(e))
    ix = montar_indice(registros)
    res.albuns += len(ix.albuns)
    ja = {
        r["origem_id"]: (r["sha256"], r["contentor_offset"], r["contentor_tamanho"], r["contentor_id"], r["md5"])
        for r in conn.execute(
            "SELECT a.origem_id, x.sha256, x.contentor_offset, x.contentor_tamanho, x.contentor_id, x.md5 "
            "FROM audios a JOIN anexos x ON x.audio_id = a.id WHERE a.fonte_id = ? AND a.app = 'fotos_icloud'",
            (g.fonte_id,),
        )
    }
    total = 0
    lista: dict[int, list] = {}
    for z in ok:
        try:
            lista[z["id"]] = [m for m in ler_zip(z["zip_caminho"], com_deslocamento=True) if _eh_midia(m.nome)]
        except ZipIlegivel as e:
            res.recusados.append(str(e))
            continue
        total += bytes_da_passada(z, lista[z["id"]], ja)
    lido = 0
    conversa = None
    for z in ok:
        if z["id"] not in lista:
            continue
        membros = lista[z["id"]]
        nao_stored = [m for m in membros if not m.stored]
        for m in nao_stored:
            res.avisos.append(f"Foto não guardada sem compressão, não importada: {m.nome}")
        membros = [m for m in membros if m.stored]
        if not membros:
            continue
        rep = _repetidos(membros)
        if all(_pronto(z, m, ja, rep) for m in membros):
            shas = {_chave(m, rep): ja[f"{z['zip_nome']}:{_chave(m, rep)}"][0] for m in membros}
            # Sem reler o zip, o anexo é regravado com o MD5 que o cadastro já tem (senão ele se perderia).
            md5s = {_chave(m, rep): ja[f"{z['zip_nome']}:{_chave(m, rep)}"][4] for m in membros}
        else:
            base = lido

            def tick(b: int, _z=z) -> None:
                nonlocal lido
                lido += b
                if progresso:
                    progresso(lido, total, _z["zip_nome"])

            intervalos = [(_chave(m, rep), m.deslocamento, m.tamanho) for m in membros]
            md5s = {} if calcular_hashes else None
            zip_sha, shas = passada(z["zip_caminho"], intervalos, tick, md5s=md5s)
            if z["sha256"] and zip_sha != z["sha256"]:
                lido = base + z["tamanho"]
                res.recusados.append(f"{z['zip_nome']}: SHA-256 diferente do cadastrado (zip alterado, não lido)")
                if log:
                    log(f"Zip recusado: {z['zip_nome']}: SHA-256 diferente do cadastrado", "aviso")
                continue
        if conversa is None:
            conversa = g.conversa("fotos_icloud", "Fotos do iCloud", app="fotos_icloud")
        with transaction(conn):
            if not z["sha256"]:
                conn.execute("UPDATE fonte_arquivos SET sha256 = ? WHERE id = ?", (zip_sha, z["id"]))
            _gravar_zip(conn, g, z, membros, shas, ix, conversa, res, rep, md5s=md5s)
        if progresso:
            progresso(lido, total, z["zip_nome"])
    res.registros_sem_arquivo += len([k for k in ix.fichas if k not in ix.usadas])
    if log and ix.albuns:
        nomes = ", ".join(ix.albuns)
        log(f"Álbuns na fototeca (só os nomes; a Apple não diz quais fotos estão em cada um): {nomes}")


def _gravar_zip(
    conn,
    g: GravadorApple,
    z,
    membros,
    shas,
    ix: Indice,
    conversa: int,
    res,
    rep: set[str],
    *,
    md5s: dict[str, str] | None = None,
) -> None:
    vivas = {}  # (pasta, nome-base) → itens, para ligar a Live Photo (HEIC + MOV do mesmo nome)
    for m in sorted(membros, key=lambda m: m.nome):
        p = PurePosixPath(m.nome)
        vivas.setdefault((str(p.parent), p.stem.lower()), []).append(p.name)
    for m in sorted(membros, key=lambda m: (m.nome, m.deslocamento)):
        p = PurePosixPath(m.nome)
        chave = _chave(m, rep)
        ext = p.suffix.lower()
        ficha = ix.fichas.get((p.name.lower(), m.tamanho))
        if ficha:
            ix.usadas.add((p.name.lower(), m.tamanho))
        else:
            res.arquivos_sem_registro += 1
        pasta = _pasta(m.nome)
        apagada = bool(pasta) or bool(ficha and ficha.apagada)
        expurgada = pasta == EXPURGADA or bool(ficha and ficha.expurgada)
        if ficha and bool(pasta) != ficha.apagada and (pasta or ficha.apagada):
            res.avisos.append(f"Pasta e registro discordam sobre apagada: {m.nome}")
        estado = EXPURGADA if expurgada else APAGADA if apagada else None
        ts, ts_fonte = (ficha.criada, "data_original") if ficha and ficha.criada else (None, "desconhecida")
        if ts is None:
            try:
                with zipfile.ZipFile(z["zip_caminho"]) as zf:
                    ts, ts_fonte = datetime(*zf.getinfo(m.nome_bruto).date_time, tzinfo=UTC), "data_no_zip"
            except (ValueError, KeyError, OSError, zipfile.BadZipFile):
                pass
        res.sem_horario += ts is None
        video = ext in EXT_VIDEO
        par = [n for n in vivas.get((str(p.parent), p.stem.lower()), []) if n != p.name]
        mime = MIMES.get(ext) or mimetypes.guess_type(p.name)[0]
        nome = ficha.nome if ficha else p.name
        item = g.item(
            origem_id=f"{z['zip_nome']}:{chave}",
            zip_nome=z["zip_nome"],
            membro=m.nome,
            tipo="video" if video else "imagem",
            app="fotos_icloud",
            conversa_id=conversa,
            nome=nome,
            texto=None,
            ts=ts,
            ts_fonte=ts_fonte,
            remetente=g.apple_id,
            de_titular=1,
            deleted=int(apagada),
            estado_origem=estado,
            sha256=shas[chave],
            md5=md5s.get(chave) if md5s else None,
            tamanho=m.tamanho,
            detalhes={
                "pasta": pasta or "PersonalLibrary",
                "favorita": ficha.favorita if ficha else None,
                "oculta": ficha.oculta if ficha else None,
                "visualizacoes": ficha.visualizacoes if ficha else None,
                "adicionada_em": ficha.adicionada.strftime("%Y-%m-%dT%H:%M:%SZ")
                if ficha and ficha.adicionada
                else None,
                "checksum_apple": ficha.checksum_apple if ficha else None,
                "checksum_apple_nota": "Referência da Apple; não é o SHA-256 do arquivo." if ficha else None,
                "par_live": par or None,
                "data_aproximada": "Sem registro no Metadata.txt: vale a data do arquivo dentro do zip."
                if ts_fonte == "data_no_zip"
                else None,
                "origem": [{"arquivo": f"{z['zip_nome']} › {m.nome}", "tabela": None, "offset": None}],
            },
        )
        limpar_anexos_trocados(conn, item, {1: (shas[chave], m.tamanho)})
        g.anexo_no_zip(
            item,
            1,
            nome=nome,
            tipo=tipo_anexo(mime, nome),
            mime=mime,
            tamanho=m.tamanho,
            sha256=shas[chave],
            md5=md5s.get(chave) if md5s else None,
            membro=m.nome,
            contentor_id=z["id"],
            deslocamento=m.deslocamento,
            vinculo="pasta",
            origem_id=f"{z['zip_nome']}:{chave}",
        )
        if video:
            res.videos += 1
        else:
            res.fotos += 1
        res.fotos_apagadas += bool(apagada) and not expurgada
        res.fotos_expurgadas += bool(expurgada)
        res.heic += ext in (".heic", ".heif")
