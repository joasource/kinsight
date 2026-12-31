"""Backup do aparelho no iCloud (categoria ``BACKUP``): mídias do WhatsApp e documentos, com o manifesto.

Os zips do BACKUP guardam ``F_<snapshot>_<hash>_<tam>_<sufixo>`` sem nome nem data; o ``FileInfoList`` do último zip
(ver ``ingest/apple/backup.py``) diz o caminho original e as datas de cada um. Daí saem:

* **Mídias do WhatsApp** (``Message/Media/<jid>/…``, ``stickers/``, ``gif/``): itens nas **mesmas conversas por JID**
  que a etapa 6 criou a partir do iCloud Drive, na conta do telefone achado no Drive. Sem remetente nem direção (o
  manifesto dá caminho e data do arquivo, não quem mandou); data = ``modified`` da ficha (``mtime_backup``).
* **Mídia que já está no Drive** (mesmo SHA-256 num item da mesma fonte) não vira segundo item: a origem do backup é
  acrescentada ao item que já existe (``detalhes.backup_icloud``), para a prova das duas origens ficar e a contagem
  não dobrar. O mesmo vale para o conteúdo repetido dentro do próprio backup.
* **Documentos do usuário** (``Documents/…``: PDF, Office, vídeo, áudio): uma conversa ``arquivos`` por pasta.
* O resto (fotos de perfil, miniaturas de status, plist, cache, bancos de sistema) **não** vira item: só é contado, e
  os nomes dos aplicativos saem do nome dos ``Library/Preferences/<bundle>.plist`` (nada de conteúdo de plist).

Segurança de custódia: o SHA-256 do zip que traz o manifesto é conferido (na mesma passada que calcula o de cada
arquivo) antes de gravar qualquer item do backup; se não bater, nada do backup é gravado."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath

from kinsight.db import now_iso, transaction
from kinsight.hashes import limpar_anexos_trocados
from kinsight.ingest.apple.backup import (
    NOME_FICHAS,
    NOME_KEYBAG,
    Ficha,
    chave_do_membro,
    fichas_do_zip,
    inventario_de_apps,
    keybag_do_zip,
)
from kinsight.ingest.apple.zips import Membro, ZipIlegivel, ler_zip
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

from .fotos import passada
from .gravador import GravadorApple
from .whatsapp import (
    EXT_AUDIO,
    EXT_IMAGEM,
    EXT_VIDEO,
    conversa_do_jid,
    jid_do_caminho,
)

BACKUP = "BACKUP"
APP_DOCUMENTOS = "icloud_backup"
_THUMBS = {".thumb", ".mmsthumb"}
_DOC_EXT = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".rtf", ".epub",
    ".mp4", ".mov", ".m4v", ".3gp", ".mp3", ".m4a", ".wav", ".aac",
}  # fmt: skip
_DOC_TXT = {".txt", ".csv"}  # só soltos em Documents/ ou Documents/Inbox: o resto são logs de aplicativos
_DOC_FORA = {"advertising-ios", "dial", "rules", "creek", "mlOnDemandImages"}  # cache e firmware de aplicativos
_RE_SNAPSHOT = re.compile(r"(?:^|/)S_([0-9A-Fa-f-]{36})/")
_TEXTO_DATA = (
    "Data de modificação do arquivo no aparelho, lida do manifesto do backup do iCloud (FileInfoList). O banco de "
    "mensagens não está no backup: não há a data da mensagem."
)
_TEXTO_DATA_DOC = "Data de modificação do arquivo no aparelho, lida do manifesto do backup do iCloud (FileInfoList)."
AVISO_BACKUP = (
    "Reconstruída pelo caminho no backup do iCloud, sem o banco de mensagens: sem remetente, direção nem texto "
    "(a data é a da modificação do arquivo no aparelho)."
)


@dataclass(frozen=True)
class Classe:
    """O que o caminho original diz de um arquivo do backup."""

    tipo: str  # midia | miniatura | favicon | figurinha | gif | documento | perfil | status | outro
    jid: str | None = None
    rel: str | None = None  # caminho no formato do tar do Drive (``Media/<jid>/x/y/<uuid>.<ext>``)

    @property
    def stem(self) -> tuple[str, str]:
        """(conversa, caminho sem extensão): a miniatura e a mídia compartilham o caminho; só muda a extensão. Os
        ``.tar`` do Drive trazem ``/Media/<jid>/…`` (barra inicial); o manifesto, ``Media/<jid>/…``."""
        return self.jid or "", str(PurePosixPath((self.rel or "").lstrip("/")).with_suffix("")).lower()


def classificar(caminho: str) -> Classe:
    p = PurePosixPath(caminho)
    ext, partes = p.suffix.lower(), p.parts
    if caminho.startswith("Message/Media/"):
        rel = caminho[len("Message/") :]
        jid = jid_do_caminho(rel)
        if ext in _THUMBS:
            return Classe("miniatura", jid, rel)
        # .favicon = ícone de pré-visualização de link, nunca item
        return Classe("favicon" if ext == ".favicon" else "midia", jid, rel)
    if caminho.startswith("Media/Profile/"):
        return Classe("perfil")
    if caminho.startswith("Library/Assets/StatusThumb/"):
        return Classe("status")
    if partes[0] == "stickers" and ext in (".webp", ".png"):
        return Classe("figurinha")
    if partes[0] == "gif" and ext in EXT_VIDEO:
        return Classe("gif")
    if partes[0] == "Documents" and len(partes) > 1:
        pasta = partes[1:-1]
        if any(x.startswith(".") or x in _DOC_FORA for x in pasta):
            return Classe("outro")
        if ext in _DOC_EXT or (ext in _DOC_TXT and len(pasta) <= 1 and (not pasta or pasta[0] == "Inbox")):
            return Classe("documento")
    return Classe("outro")


def tipo_por_conteudo(cab: bytes, nome: str) -> str:
    """audio | imagem | figurinha | video | documento pelos primeiros bytes (a extensão do caminho é a do WhatsApp e
    quase sempre confere, mas o tipo vem do conteúdo); sem assinatura conhecida, pela extensão."""
    if cab[:4] == b"OggS" or cab[:3] == b"ID3" or cab[:5] == b"#!AMR" or cab[:4] == b"fLaC" or cab[:2] in _MP3:
        return "audio"
    if cab[:4] == b"RIFF" and cab[8:12] == b"WAVE":
        return "audio"
    if cab[:4] == b"RIFF" and cab[8:12] == b"WEBP":
        return "figurinha"
    if cab[:3] == b"\xff\xd8\xff" or cab[:8] == b"\x89PNG\r\n\x1a\n" or cab[:4] == b"GIF8":
        return "imagem"
    if cab[4:8] == b"ftyp":
        marca = cab[8:12]
        if marca in (b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1"):
            return "imagem"
        return "audio" if marca in (b"M4A ", b"M4B ", b"M4P ") else "video"
    if cab[:4] == b"\x1a\x45\xdf\xa3":
        return "video"
    if cab[:4] == b"%PDF":
        return "documento"
    ext = PurePosixPath(nome).suffix.lower()
    if ext in EXT_AUDIO:
        return "audio"
    if ext == ".webp":
        return "figurinha"
    if ext in EXT_VIDEO:
        return "video"
    if ext in EXT_IMAGEM:
        return "imagem"
    return tipo_anexo(None, nome)


_MP3 = (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")


@dataclass
class Cand:
    """Um arquivo do backup que casou com a ficha do manifesto."""

    z: sqlite3.Row
    m: Membro
    f: Ficha
    c: Classe
    snap: str
    sha: str | None = None
    md5: str | None = None
    cab: bytes = b""

    @property
    def origem_id(self) -> str:
        return f"{self.z['zip_nome']}:{self.m.nome}"

    @property
    def arquivo(self) -> str:
        return f"{self.z['zip_nome']} › {PurePosixPath(self.m.nome).name}"

    @property
    def chave_ordem(self) -> tuple:
        # desempate pelo caminho original, não pela ordem dos zips: o mesmo caso dá sempre a mesma saída
        return (self.f.caminho, self.z["zip_nome"], self.m.nome)

    def entrada(self) -> dict:
        return {
            "arquivo": self.arquivo,
            "origem_id": self.origem_id,
            "sha256": self.sha,
            "caminho_original": self.f.caminho,
            "modificado_em": _iso(self.f.modified),
            "criado_em": _iso(self.f.birth),
            "snapshot": self.snap or None,
            "tamanho_ficha": self.f.tamanho,
        }


def _iso(d: datetime | None) -> str | None:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


@dataclass
class _Zips:
    ok: list[sqlite3.Row] = field(default_factory=list)
    membros: dict[int, list[Membro]] = field(default_factory=dict)
    fichas: tuple[sqlite3.Row, Membro] | None = None
    keybag: tuple[sqlite3.Row, Membro] | None = None


def _validar(zips: list[sqlite3.Row], res) -> list[sqlite3.Row]:
    ok = []
    for z in zips:
        try:
            tam = os.path.getsize(z["zip_caminho"])
        except OSError:
            res.recusados.append(f"{z['zip_nome']}: arquivo ausente ({z['zip_caminho']})")
            continue
        if tam != z["tamanho"] or not z["sha256"]:
            res.recusados.append(
                f"{z['zip_nome']}: "
                + ("sem SHA-256 cadastrado" if not z["sha256"] else "tamanho diferente do cadastro")
            )
            continue
        ok.append(z)
    return ok


def telefones_do_drive(conn: sqlite3.Connection, fonte_id: int) -> list[str]:
    """Telefones das contas do WhatsApp que a leitura do Drive criou nesta fonte (só dígitos)."""
    return sorted(
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT c.numero FROM audios a JOIN contas c ON c.id = a.conta_id "
            "WHERE a.fonte_id = ? AND a.app = 'whatsapp' AND c.numero NOT GLOB '*[^0-9]*'",
            (fonte_id,),
        )
    )


def _conhecidos(conn: sqlite3.Connection, fonte_id: int) -> dict[str, str]:
    """origem_id → SHA-256 do que já foi lido do backup (itens criados e conteúdo acrescentado a outro item): a
    reexecução não relê esses arquivos."""
    out: dict[str, str] = {}
    for (d,) in conn.execute(
        "SELECT detalhes FROM audios WHERE fonte_id = ? AND json_type(detalhes, '$.backup_icloud') IS NOT NULL",
        (fonte_id,),
    ):
        for e in json.loads(d).get("backup_icloud") or []:
            if e.get("origem_id") and e.get("sha256"):
                out[e["origem_id"]] = e["sha256"]
    return out


def _estado_do_drive(conn: sqlite3.Connection, fonte_id: int):
    """(sha → itens do WhatsApp da fonte, caminhos com mídia, caminhos com só miniatura) como estão no banco."""
    por_sha: dict[str, list[tuple[int, int, bool]]] = {}
    com_midia: set[tuple[str, str]] = set()
    so_mini: dict[tuple[str, str], int] = {}
    for r in conn.execute(
        "SELECT id, conversa_id, sha256, estado_origem, origem_id, "
        "json_extract(detalhes, '$.backup_whatsapp.caminho') AS cam, "
        "json_extract(detalhes, '$.backup_whatsapp.categoria') AS cat, "
        "json_type(detalhes, '$.criado_pelo_backup') IS NOT NULL AS do_backup "
        "FROM audios WHERE fonte_id = ? AND app = 'whatsapp' ORDER BY id",
        (fonte_id,),
    ):
        if r["cam"]:
            k = Classe("midia", jid_do_caminho(r["cam"]), r["cam"]).stem
            if r["estado_origem"] == "so_miniatura":
                so_mini[k] = r["id"]
            elif r["cat"] != "miniatura":
                com_midia.add(k)
        if r["sha256"] and r["estado_origem"] != "so_miniatura":
            por_sha.setdefault(r["sha256"], []).append((r["id"], r["conversa_id"], bool(r["do_backup"])))
    return por_sha, com_midia, so_mini


def _preparar(conn, zips: list[sqlite3.Row], res) -> tuple[_Zips, dict[str, Ficha], str | None]:
    """Valida os zips, lê o manifesto e casa fichas e membros. Devolve também por que não há o que ler."""
    z = _Zips(ok=_validar(zips, res))
    for zz in list(z.ok):
        try:
            z.membros[zz["id"]] = ler_zip(zz["zip_caminho"], com_deslocamento=True)
        except ZipIlegivel as e:
            res.recusados.append(str(e))
            z.ok.remove(zz)
            continue
        for m in z.membros[zz["id"]]:
            nome = PurePosixPath(m.nome).name
            if nome == NOME_FICHAS and m.stored:
                z.fichas = (zz, m)
            elif nome == NOME_KEYBAG and m.stored:
                z.keybag = (zz, m)
    if z.fichas is None:
        return (
            z,
            {},
            (
                f"Backup do iCloud sem o {NOME_FICHAS} (manifesto com caminho e data de cada arquivo): "
                "nada do backup foi lido, porque sem ele os arquivos não têm nome nem data."
            ),
        )
    zz, m = z.fichas
    fi = fichas_do_zip(zz["zip_caminho"], m.deslocamento, m.tamanho)
    res.backup_fichas = len(fi.por_membro)
    res.backup_fichas_sem_caminho = fi.sem_caminho
    res.backup_fichas_cdata = fi.cdata
    res.backup_nome_repetido = fi.nome_repetido
    return z, fi.por_membro, None


def ler_backup(
    conn: sqlite3.Connection,
    g: GravadorApple,
    zips: list[sqlite3.Row],
    res,
    *,
    documentos: bool = True,
    miniaturas: bool = False,
    telefone: str | None = None,
    calcular_hashes: bool = False,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> None:
    """Lê os zips BACKUP da fonte. Reexecução não relê o que já está gravado e não duplica."""
    if not zips:
        return
    z, fichas, motivo = _preparar(conn, zips, res)
    if motivo:
        res.avisos.append(motivo)
        return
    # casa fichas e membros ─────────────────────────────────────────────────────
    cands: list[Cand] = []
    vistos: set[str] = set()
    todos_caminhos: list[str] = []
    for zz in z.ok:
        for m in z.membros[zz["id"]]:
            k = chave_do_membro(m.nome)
            if k is None:
                continue
            res.backup_membros += 1
            f = fichas.get(k)
            if f is None:
                res.backup_sem_ficha += 1
                continue
            if k in vistos:  # o mesmo nome em dois zips: a junção ficaria ambígua, nenhum dos dois vale
                res.backup_nome_repetido += 1
                continue
            vistos.add(k)
            if not m.stored:
                res.avisos.append(f"Arquivo do backup guardado com compressão, não importado: {m.nome}")
                continue
            sn = _RE_SNAPSHOT.search(m.nome)
            cands.append(Cand(zz, m, f, classificar(f.caminho), sn.group(1).upper() if sn else ""))
    res.backup_ficha_sem_membro = len(fichas) - len(vistos)
    todos_caminhos = [f.caminho for f in fichas.values()]
    snaps: dict[str, int] = {}
    for c in cands:
        snaps[c.snap or "(sem snapshot)"] = snaps.get(c.snap or "(sem snapshot)", 0) + 1
        res.backup_perfil += c.c.tipo == "perfil"
        res.backup_status_miniaturas += c.c.tipo == "status"
    # telefone da conta do WhatsApp ────────────────────────────────────────────
    quer_wa = any(c.c.tipo in ("midia", "miniatura", "figurinha", "gif") for c in cands)
    fone = "".join(ch for ch in (telefone or "") if ch.isdigit()) or None
    if quer_wa and fone is None:
        tel = telefones_do_drive(conn, g.fonte_id)
        if len(tel) == 1:
            fone = tel[0]
        else:
            res.avisos.append(
                "Backup do iCloud: as mídias do WhatsApp não foram lidas porque "
                + (
                    "o Drive não trouxe o telefone da conta do WhatsApp."
                    if not tel
                    else f"o Drive trouxe mais de um telefone ({', '.join(tel)})."
                )
                + " Informe o telefone (telefone_whatsapp) e leia de novo."
            )
    por_sha, com_midia_drive, so_mini_drive = _estado_do_drive(conn, g.fonte_id)
    conhecidos = _conhecidos(conn, g.fonte_id)
    ja_item = {r[0]: r[1] for r in conn.execute("SELECT origem_id, id FROM audios WHERE fonte_id = ?", (g.fonte_id,))}
    # o que vira candidato a item ──────────────────────────────────────────────
    midia_bk = {c.c.stem for c in cands if c.c.tipo == "midia"}
    quer: list[Cand] = []
    for c in cands:
        t = c.c.tipo
        if (t in ("midia", "figurinha", "gif") and fone) or (t == "documento" and documentos):
            quer.append(c)
        elif t == "miniatura" and fone:
            k = c.c.stem
            if k in com_midia_drive or k in midia_bk:
                res.backup_miniaturas_apoio += 1
            elif k in so_mini_drive:
                res.backup_miniaturas_ja_item += 1
            else:
                res.backup_miniaturas_sem_midia += 1
                if miniaturas:
                    quer.append(c)
    # miniatura "só miniatura" do Drive cuja mídia agora existe no backup (não muda o item; só se conta)
    res.backup_miniaturas_agora_com_midia = sum(1 for k in so_mini_drive if k in midia_bk)
    res.backup_apps = len(inventario_de_apps(todos_caminhos))
    novos = [c for c in quer if c.origem_id not in conhecidos and c.origem_id not in ja_item]
    # SHA-256 + cabeçalho numa passada por zip; o zip do manifesto primeiro ────────
    por_zip: dict[int, list[Cand]] = {}
    for c in novos:
        por_zip.setdefault(c.z["id"], []).append(c)
    id_manifesto = z.fichas[0]["id"] if z.fichas else None
    ordem = sorted(z.ok, key=lambda zz: (zz["id"] != id_manifesto, zz["zip_nome"]))
    custodia: dict[str, dict] = {}
    guardado = _guardado(conn, g.fonte_id)
    total = sum(zz["tamanho"] for zz in ordem if por_zip.get(zz["id"]) or _custodia_do_zip(zz, z, guardado))
    lido = 0
    abortar = False
    for zz in ordem:
        mine = por_zip.get(zz["id"], [])
        extras = _custodia_do_zip(zz, z, guardado)
        if not mine and not extras:
            continue
        intervalos = [(c.origem_id, c.m.deslocamento, c.m.tamanho) for c in mine] + [
            (f"#{nome}", m.deslocamento, m.tamanho) for nome, m in extras
        ]
        base = lido

        def tick(b: int, _zz=zz, _base=base) -> None:
            nonlocal lido
            lido += b
            if progresso:
                progresso(lido, total, _zz["zip_nome"])

        cab: dict[str, bytes] = {}
        md5s: dict[str, str] | None = {} if calcular_hashes else None
        try:
            zip_sha, shas = passada(zz["zip_caminho"], intervalos, tick, cab, md5s=md5s)
        except ZipIlegivel as e:
            res.recusados.append(str(e))
            por_zip[zz["id"]] = []
            abortar = zz["id"] == id_manifesto
            if abortar:
                break
            continue
        if zip_sha != zz["sha256"]:
            lido = base + zz["tamanho"]
            res.recusados.append(f"{zz['zip_nome']}: SHA-256 diferente do cadastrado (zip alterado, não lido)")
            if log:
                log(f"Zip recusado: {zz['zip_nome']}: SHA-256 diferente do cadastrado", "aviso")
            for c in mine:
                c.sha = None
            por_zip[zz["id"]] = []
            if z.fichas is not None and zz["id"] == z.fichas[0]["id"]:
                abortar = True  # as datas e os caminhos de todos os zips vêm deste: sem ele nada se grava
                break
            continue
        for c in mine:
            c.sha, c.cab = shas.get(c.origem_id), cab.get(c.origem_id, b"")
            if md5s is not None:
                c.md5 = md5s.get(c.origem_id)
        for nome, m in extras:
            custodia[nome] = {
                "zip": zz["zip_nome"],
                "membro": m.nome,
                "tamanho": m.tamanho,
                "sha256": (shas.get(f"#{nome}") or "").lower() or None,  # custódia
            }
    if abortar:
        res.avisos.append(
            "Backup do iCloud não lido: o zip com o manifesto (FileInfoList) não confere com o cadastro, então "
            "nenhuma data nem caminho dele é confiável."
        )
        return
    novos = [c for c in novos if c.sha]
    # decide quem vira item e quem só acrescenta a origem ────────────────────────
    _gravar(conn, g, res, novos, por_sha, fone)
    _guardar_inventario(conn, g, z, fichas, snaps, custodia, todos_caminhos, res)
    if log:
        log(
            f"Backup do iCloud: {res.backup_fichas} fichas do manifesto para {res.backup_membros} arquivos "
            f"({res.backup_sem_ficha} sem ficha, {res.backup_ficha_sem_membro} fichas sem arquivo)"
        )


def _guardado(conn, fonte_id: int) -> dict:
    p = conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0]
    return json.loads(p or "{}").get("backup_icloud", {})


def _custodia_do_zip(zz, z: _Zips, guardado: dict) -> list[tuple[str, Membro]]:
    """O manifesto e o keyBag ganham SHA-256 próprio (são a prova de onde vêm as datas e os caminhos), na passada do
    zip que os contém; já guardados, não se refaz."""
    out = []
    for par, chave in ((z.fichas, "fichas"), (z.keybag, "keybag")):
        if par and par[0]["id"] == zz["id"] and not (guardado.get(chave) or {}).get("sha256"):
            out.append((chave, par[1]))
    return out


def _gravar(conn, g: GravadorApple, res, novos: list[Cand], por_sha, fone) -> None:
    """Grava os itens novos e acrescenta a origem do backup aos itens que já têm o mesmo conteúdo. A ordem é a do
    caminho original (não a dos zips) para que o item de um conteúdo repetido seja sempre o mesmo."""
    extras: dict[int, list[dict]] = {}  # item que recebe → entradas do backup
    por_sha = {k: list(v) for k, v in por_sha.items()}
    with transaction(conn):
        for c in sorted(novos, key=lambda c: c.chave_ordem):
            t = c.c.tipo
            if t == "documento":
                _item_documento(conn, g, c, res)
            elif t == "miniatura":
                _item_whatsapp(conn, g, c, fone, so_miniatura=True)
                res.backup_miniaturas_itens += 1
            else:  # midia | figurinha | gif
                alvo = _conversa_existente(conn, g.conta_whatsapp(fone), c.c.jid, t)
                donos = por_sha.get(c.sha or "", [])
                if donos:
                    mesma = [d for d in donos if alvo is not None and d[1] == alvo]
                    dono = (mesma or donos)[0]
                    extras.setdefault(dono[0], []).append(c.entrada())
                    res.backup_repetidos += dono[2]
                    res.backup_ja_no_drive += not dono[2]
                    res.backup_dup_outra_conversa += not mesma
                    continue
                item = _item_whatsapp(conn, g, c, fone)
                tipo, conv = conn.execute("SELECT tipo, conversa_id FROM audios WHERE id = ?", (item,)).fetchone()
                por_sha.setdefault(c.sha, []).append((item, conv, True))
                res.backup_itens += 1
                res.backup_audios += tipo == "audio"
        for item, entradas in extras.items():
            _acrescentar_origem(conn, item, entradas)


def _conversa_existente(conn, conta: int, jid: str | None, tipo: str) -> int | None:
    if jid is None:
        from .whatsapp import JID_FIGURINHAS, JID_SEM_CONVERSA

        jid = JID_FIGURINHAS if tipo in ("figurinha", "gif") else JID_SEM_CONVERSA
    r = conn.execute("SELECT id FROM conversas WHERE conta_id = ? AND jid = ?", (conta, jid)).fetchone()
    return r[0] if r else None


def _item_whatsapp(conn, g: GravadorApple, c: Cand, fone: str, *, so_miniatura: bool = False) -> int:
    categoria = c.c.tipo if c.c.tipo in ("figurinha", "gif") else "miniatura" if so_miniatura else "media"
    conta, conversa = conversa_do_jid(g, fone, c.c.jid, categoria)
    nome = PurePosixPath(c.f.caminho).name
    tipo = "imagem" if so_miniatura else "figurinha" if c.c.tipo == "figurinha" else tipo_por_conteudo(c.cab, nome)
    detalhes = {
        "reconstruida_do_backup": True,
        "criado_pelo_backup": True,
        "data_aproximada": _TEXTO_DATA if c.f.modified else None,
        "so_miniatura": "A mídia não está no backup; só a miniatura de ~1,5 KB." if so_miniatura else None,
        "backup_icloud": [c.entrada()],
        "origem": [{"arquivo": c.arquivo, "tabela": None, "offset": None}],
    }
    item = g.item(
        origem_id=c.origem_id,
        zip_nome=c.z["zip_nome"],
        membro=c.f.caminho,
        tipo=tipo,
        app="whatsapp",
        conversa_id=conversa,
        nome=nome,
        texto=None,
        ts=c.f.modified,
        ts_fonte="mtime_backup",
        sha256=c.sha,
        md5=c.md5,
        tamanho=c.m.tamanho,
        estado_origem="so_miniatura" if so_miniatura else None,
        detalhes=detalhes,
        conta_id=conta,
        contentor=(c.z["id"], c.m.deslocamento, c.m.tamanho) if tipo == "audio" else None,
    )
    _anexo(conn, g, c, item, tipo, nome)
    return item


def _item_documento(conn, g: GravadorApple, c: Cand, res) -> None:
    partes = PurePosixPath(c.f.caminho).parts
    pasta = "/".join(partes[:2]) if len(partes) > 2 else partes[0]
    conversa = g.conversa(
        f"backup:{pasta}",
        f"Backup do iCloud › {pasta}",
        app=APP_DOCUMENTOS,
        tipo="arquivos",
        notas="Pasta do aparelho recuperada do backup do iCloud. O backup não diz de qual aplicativo é: só o caminho.",
    )
    nome = PurePosixPath(c.f.caminho).name
    tipo = tipo_por_conteudo(c.cab, nome)
    item = g.item(
        origem_id=c.origem_id,
        zip_nome=c.z["zip_nome"],
        membro=c.f.caminho,
        tipo=tipo,
        app=APP_DOCUMENTOS,
        conversa_id=conversa,
        nome=nome,
        texto=None,
        ts=c.f.modified,
        ts_fonte="arquivo_modificado",
        remetente=g.apple_id,
        de_titular=1,
        sha256=c.sha,
        md5=c.md5,
        tamanho=c.m.tamanho,
        detalhes={
            "criado_pelo_backup": True,
            "pasta": pasta,
            "data_aproximada": _TEXTO_DATA_DOC if c.f.modified else None,
            "backup_icloud": [c.entrada()],
            "origem": [{"arquivo": c.arquivo, "tabela": None, "offset": None}],
        },
        contentor=(c.z["id"], c.m.deslocamento, c.m.tamanho) if tipo == "audio" else None,
    )
    _anexo(conn, g, c, item, tipo, nome)
    res.backup_documentos += 1
    res.sem_horario += c.f.modified is None


def _anexo(conn, g: GravadorApple, c: Cand, item: int, tipo: str, nome: str) -> None:
    limpar_anexos_trocados(conn, item, {1: (c.sha, c.m.tamanho)})
    g.anexo_no_zip(
        item,
        1,
        nome=nome,
        tipo=tipo,
        mime=mimetypes.guess_type(nome)[0],
        tamanho=c.m.tamanho,
        sha256=c.sha,
        md5=c.md5,
        membro=c.m.nome,
        contentor_id=c.z["id"],
        deslocamento=c.m.deslocamento,
        vinculo="pasta",
        origem_id=c.origem_id,
    )


def _acrescentar_origem(conn, item: int, entradas: list[dict]) -> None:
    """Acrescenta ao item as origens do backup, por ``origem_id`` (idempotente: a mesma entrada não se repete)."""
    d = json.loads(conn.execute("SELECT detalhes FROM audios WHERE id = ?", (item,)).fetchone()[0] or "{}")
    atuais = {e["origem_id"]: e for e in d.get("backup_icloud") or []}
    for e in entradas:
        atuais[e["origem_id"]] = e
    d["backup_icloud"] = sorted(atuais.values(), key=lambda e: (e.get("caminho_original") or "", e["origem_id"]))
    arquivos = {o.get("arquivo") for o in d.get("origem") or []}
    d["origem"] = list(d.get("origem") or []) + [
        {"arquivo": e["arquivo"], "tabela": None, "offset": None}
        for e in d["backup_icloud"]
        if e["arquivo"] not in arquivos
    ]
    conn.execute("UPDATE audios SET detalhes = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), item))


def _guardar_inventario(conn, g: GravadorApple, z: _Zips, fichas, snaps, custodia, caminhos, res) -> None:
    """Resumo do backup em ``fontes.parametros.backup_icloud`` (Integridade e Central leem daí): sem esquema novo."""
    antes = json.loads(
        (conn.execute("SELECT parametros FROM fontes WHERE id = ?", (g.fonte_id,)).fetchone()[0]) or "{}"
    )
    bk = dict(antes.get("backup_icloud") or {})
    bk["snapshots_arquivos"] = {k: snaps[k] for k in sorted(snaps)}
    bk["apps"] = inventario_de_apps(caminhos)
    # a junção manifesto × arquivos vem do manifesto e dos zips (não do que já estava gravado): vale a cada leitura
    bk["juncao"] = {
        "fichas": res.backup_fichas,
        "membros": res.backup_membros,
        "sem_ficha": res.backup_sem_ficha,
        "ficha_sem_membro": res.backup_ficha_sem_membro,
        "nome_repetido": res.backup_nome_repetido,
        "lido_em": now_iso(),
    }
    bk["fichas"] = (bk.get("fichas") or {}) | custodia.get("fichas", {}) | {"n": len(fichas)}
    if z.keybag is not None:
        zz, m = z.keybag
        kb = keybag_do_zip(zz["zip_caminho"], m.deslocamento, m.tamanho)
        bk["keybag"] = (
            (bk.get("keybag") or {})
            | custodia.get("keybag", {})
            | {
                "dominios": kb.dominios,
                "dispositivos": kb.dispositivos,
                "snapshots": kb.snapshots,
            }
        )
    with transaction(conn):
        conn.execute(
            "UPDATE fontes SET parametros = json_set(coalesce(parametros, '{}'), '$.backup_icloud', json(?)) "
            "WHERE id = ?",
            (json.dumps(bk, ensure_ascii=False), g.fonte_id),
        )


def previa_backup(caminhos: list[str], estado_drive: tuple | None = None) -> dict | None:
    """O que o backup tem, só pelo manifesto (segundos, sem ler o conteúdo de nenhum arquivo). ``estado_drive`` =
    ``_estado_do_drive`` da fonte já importada, para dizer quantas mídias já estão lá (por caminho: a conta final é
    por SHA-256 e pode dar menos). ``None`` se nenhum zip traz o manifesto."""
    achado = None
    for cam in sorted(caminhos, reverse=True):  # o manifesto está no último zip: costuma ser o primeiro a tentar
        try:
            ms = ler_zip(cam)
        except ZipIlegivel:
            continue
        for m in ms:
            if PurePosixPath(m.nome).name == NOME_FICHAS and m.stored:
                achado = (cam, ler_zip(cam, com_deslocamento=True))
                break
        if achado:
            break
    if achado is None:
        return None
    cam, ms = achado
    m = next(x for x in ms if PurePosixPath(x.nome).name == NOME_FICHAS)
    fichas = fichas_do_zip(cam, m.deslocamento, m.tamanho)
    cont: dict[str, int] = {}
    tipos = {"audio": 0, "imagem": 0, "figurinha": 0, "video": 0, "documento": 0}
    midia_stems: set = set()
    minis: list = []
    jids: set = set()
    bytes_midia = 0
    for f in fichas.por_membro.values():
        c = classificar(f.caminho)
        cont[c.tipo] = cont.get(c.tipo, 0) + 1
        if c.tipo in ("midia", "figurinha", "gif"):
            bytes_midia += f.tamanho or 0
            ext = PurePosixPath(f.caminho).suffix.lower()
            t = (
                "audio"
                if ext in EXT_AUDIO
                else "figurinha"
                if c.tipo == "figurinha" or ext == ".webp"
                else "video"
                if ext in EXT_VIDEO
                else "imagem"
                if ext in EXT_IMAGEM
                else "documento"
            )
            tipos[t] += 1
            if c.jid:
                jids.add(c.jid)
            if c.tipo == "midia":
                midia_stems.add(c.stem)
        elif c.tipo == "miniatura":
            minis.append(c.stem)
    com_midia_drive = estado_drive[1] if estado_drive else set()
    so_mini_drive = estado_drive[2] if estado_drive else {}
    sem_midia = [k for k in minis if k not in midia_stems and k not in com_midia_drive and k not in so_mini_drive]
    return {
        "zip_manifesto": PurePosixPath(cam).name,
        "fichas": len(fichas.por_membro),
        "midias": sum(tipos.values()),
        "audios": tipos["audio"],
        "imagens": tipos["imagem"],
        "figurinhas": tipos["figurinha"],
        "videos": tipos["video"],
        "documentos_whatsapp": tipos["documento"],
        "conversas": len(jids),
        "bytes_midia": bytes_midia,
        "miniaturas_sem_midia": len(sem_midia),
        "ja_no_drive_por_caminho": len(midia_stems & com_midia_drive) if estado_drive else None,
        "documentos_usuario": cont.get("documento", 0),
        "perfil": cont.get("perfil", 0),
        "status_miniaturas": cont.get("status", 0),
        "apps": len(inventario_de_apps([f.caminho for f in fichas.por_membro.values()])),
    }


__all__ = [
    "APP_DOCUMENTOS",
    "AVISO_BACKUP",
    "BACKUP",
    "classificar",
    "ler_backup",
    "previa_backup",
    "tipo_por_conteudo",
]
