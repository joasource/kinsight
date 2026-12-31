"""Mídias do WhatsApp no backup do iCloud Drive (``Accounts/<telefone>/backup/``), lidas de dentro dos zips.

O backup traz o banco de mensagens **cifrado** (``*.enc``: sem chave, nada é decifrado) e as mídias em ``.tar`` sem
compressão (``Media.tar``, ``Document.tar``, ``Thumbnail.tar``, ``Stickers.tar``, ``GIFs.tar``), que dentro do zip
"stored" são intervalos de bytes: nada é extraído. Sem o banco não há data da mensagem, remetente, direção nem texto:
só o caminho ``Media/<jid>/<x>/<y>/<uuid>.<ext>`` (a conversa) e o ``mtime`` do cabeçalho do tar (a data da mídia no
backup). Por isso a conversa é **reconstruída pelo caminho**, sem remetente (``de_titular`` nulo), e o item carrega a
data como aproximada (``ts_fonte='mtime_backup'``), fora do "no mesmo momento".

A conta é o telefone da pasta ``Accounts/<telefone>`` (``contas.numero`` = só dígitos, como no UFDR): se o mesmo celular
também veio num UFDR, conta e conversas se juntam e a deduplicação por SHA-256 entre fontes funciona."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath

from kinsight.hashes import limpar_anexos_trocados
from kinsight.ingest.apple.tar import MembroTar
from kinsight.ingest.paths import classify_jid
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

from .gravador import GravadorApple

_RE_BACKUP = re.compile(r"(?:^|/)Accounts/(\d+)/backup/+([^/]+)$", re.I)
_RE_JID = re.compile(r"^[^/@\s]+@(?:s\.whatsapp\.net|g\.us|broadcast|lid|newsletter|status)$", re.I)
EXT_AUDIO = {".opus", ".m4a", ".mp3", ".aac", ".ogg", ".amr", ".wav"}
EXT_IMAGEM = {".jpg", ".jpeg", ".png", ".heic", ".gif", ".bmp"}
EXT_VIDEO = {".mp4", ".mov", ".3gp", ".m4v", ".mkv", ".webm"}
CATEGORIAS_TAR = {
    "media": "media",
    "document": "documento",
    "thumbnail": "miniatura",
    "sticker": "figurinha",
    "gif": "gif",
}
AVISO_RECONSTRUIDA = (
    "Conversa reconstruída pelo caminho no backup do WhatsApp (iCloud), sem o banco de mensagens, que está cifrado: "
    "sem remetente, direção, texto nem data da mensagem (a data é a da gravação da mídia no backup)."
)
JID_FIGURINHAS = "backup:figurinhas-e-gifs"
JID_SEM_CONVERSA = "backup:sem-conversa"


@dataclass(frozen=True)
class ArquivoBackup:
    """Arquivo da pasta ``backup/`` de uma conta do WhatsApp (o ``.tar`` ou o ``.enc``)."""

    telefone: str
    nome: str  # nome do arquivo (Media.tar, ChatStorage.sqlite.enc…)
    membro: str  # caminho dentro do zip

    @property
    def cifrado(self) -> bool:
        return self.nome.lower().endswith(".enc")

    @property
    def categoria(self) -> str | None:
        """O que o tar contém (media, documento, miniatura, figurinha, gif); ``None`` para o que não é tar de mídia."""
        if not self.nome.lower().endswith(".tar"):
            return None
        base = self.nome.lower()
        return next((v for k, v in CATEGORIAS_TAR.items() if base.startswith(k)), None)


def arquivo_do_backup(caminho_no_zip: str) -> ArquivoBackup | None:
    """``ArquivoBackup`` se o membro está em ``…/Accounts/<telefone>/backup/``, senão ``None`` (é arquivo do Drive)."""
    m = _RE_BACKUP.search(caminho_no_zip)
    return ArquivoBackup(m.group(1), m.group(2), caminho_no_zip) if m else None


@dataclass(frozen=True)
class MidiaBackup:
    """Um arquivo de um tar de mídia do backup, com o que o caminho diz dele."""

    arq: ArquivoBackup
    categoria: str
    chave: str  # único no zip: ``<tar no zip>›<caminho no tar>`` (com o deslocamento se o caminho se repete)
    rel: str  # caminho dentro do tar
    nome: str
    jid: str | None  # conversa pela pasta; ``None`` para figurinhas/GIFs salvos e o que não está numa conversa
    deslocamento: int
    tamanho: int
    mtime: int

    @property
    def stem(self) -> tuple[str, str | None, str]:
        """(telefone, conversa, caminho sem extensão): a miniatura e a mídia compartilham o caminho, só muda a
        extensão."""
        return self.arq.telefone, self.jid, str(PurePosixPath(self.rel).with_suffix("")).lower()

    @property
    def ext(self) -> str:
        return PurePosixPath(self.nome).suffix.lower()

    @property
    def tipo(self) -> str:
        """audio | imagem | figurinha | video | documento."""
        if self.categoria == "miniatura":
            return "imagem"
        if self.ext in EXT_AUDIO:
            return "audio"
        if self.categoria == "figurinha" or self.ext == ".webp":
            return "figurinha"
        if self.ext in EXT_VIDEO:
            return "video"
        if self.ext in EXT_IMAGEM:
            return "imagem"
        return tipo_anexo(None, self.nome)


def jid_do_caminho(rel: str) -> str | None:
    return next((p for p in PurePosixPath(rel).parts[:-1] if _RE_JID.match(p)), None)


def midias_do_tar(arq: ArquivoBackup, membros: list[MembroTar]) -> list[MidiaBackup]:
    cat = arq.categoria or "media"
    repetidos = {n for n in {m.nome for m in membros} if sum(1 for x in membros if x.nome == n) > 1}
    out = []
    for m in membros:
        chave = f"{arq.membro}›{m.nome}" + (f"#{m.deslocamento}" if m.nome in repetidos else "")
        out.append(
            MidiaBackup(
                arq=arq,
                categoria=cat,
                chave=chave,
                rel=m.nome,
                nome=PurePosixPath(m.nome).name,
                jid=jid_do_caminho(m.nome),
                deslocamento=m.deslocamento,
                tamanho=m.tamanho,
                mtime=m.mtime,
            )
        )
    return out


def separar_miniaturas(todas: list[MidiaBackup], miniaturas: bool) -> tuple[set[str], int]:
    """(chaves das miniaturas que viram item, quantas miniaturas só servem de apoio à mídia que veio).

    Vale para **todos os zips da fonte de uma vez**: a miniatura e a mídia vêm em tars (e zips) diferentes. Miniatura
    com a mídia no backup não vira item; sem a mídia vira ``so_miniatura`` (prova de que a mídia existiu naquela
    conversa), a menos que ``miniaturas`` esteja desligado."""
    tem = {m.stem for m in todas if m.categoria != "miniatura"}
    minis = [m for m in todas if m.categoria == "miniatura"]
    soltas = {m.chave for m in minis if m.stem not in tem}
    return (soltas if miniaturas else set()), len(minis) - len(soltas)


def conversa_do_jid(g: GravadorApple, telefone: str, jid: str | None, categoria: str) -> tuple[int, int]:
    """(conta, conversa) onde uma mídia do WhatsApp entra, criando o que faltar. ``jid`` ``None`` = fora de conversa
    (figurinhas e GIFs salvos, ou arquivo sem pasta de conversa)."""
    conta = g.conta_whatsapp(telefone)
    if jid is None:
        figurinha = categoria in ("figurinha", "gif")
        jid = JID_FIGURINHAS if figurinha else JID_SEM_CONVERSA
        nome = "Figurinhas e GIFs salvos" if figurinha else "Arquivos do backup do WhatsApp sem conversa"
        return conta, g.conversa(jid, nome, app="whatsapp", tipo="arquivos", conta=conta, notas=AVISO_RECONSTRUIDA)
    if jid.lower().startswith("status@"):
        tipo, numero, nota = "status", None, "Status (stories) do WhatsApp"
    elif jid.lower().endswith("@broadcast"):
        tipo, numero, nota = "outro", None, "Lista de transmissão"
    else:
        info = classify_jid(jid, telefone)
        tipo, numero, nota = info.tipo, info.numero, info.notas
    notas = "; ".join(x for x in (nota, AVISO_RECONSTRUIDA) if x)
    return conta, g.conversa(jid, None, app="whatsapp", tipo=tipo, numero=numero, conta=conta, notas=notas)


def conversa_da_midia(g: GravadorApple, m: MidiaBackup) -> tuple[int, int]:
    """(conta, conversa) onde a mídia do ``.tar`` entra, criando o que faltar."""
    return conversa_do_jid(g, m.arq.telefone, m.jid, m.categoria)


def preservar_backup(detalhes_antigos: str | None, detalhes: dict) -> dict:
    """Reescrever o item do Drive (reexecução) não pode apagar o que a leitura do backup do iCloud acrescentou: as
    entradas de ``backup_icloud`` e as linhas de ``origem`` que apontam para elas (o ``arquivo`` é o mesmo)."""
    try:
        antigo = json.loads(detalhes_antigos) if detalhes_antigos else {}
    except ValueError:
        return detalhes
    extras = antigo.get("backup_icloud") if isinstance(antigo, dict) else None
    if not extras:
        return detalhes
    arquivos = {e.get("arquivo") for e in extras}
    detalhes["backup_icloud"] = extras
    detalhes["origem"] = list(detalhes.get("origem") or []) + [
        o for o in antigo.get("origem") or [] if o.get("arquivo") in arquivos
    ]
    return detalhes


def gravar_midia(
    conn: sqlite3.Connection,
    g: GravadorApple,
    z: sqlite3.Row,
    m: MidiaBackup,
    sha: str,
    *,
    so_miniatura: bool = False,
    md5: str | None = None,
) -> int:
    """Grava um item do backup do WhatsApp. Áudio: o arquivo fica em ``audios.contentor_*``; os demais tipos, num
    anexo (o que o OCR, a visão e os rostos leem). Reexecução atualiza pelo ``origem_id`` sem duplicar."""
    conta, conversa = conversa_da_midia(g, m)
    ts = datetime.fromtimestamp(m.mtime, tz=UTC)
    tipo = "imagem" if so_miniatura else m.tipo
    origem_id = f"{z['zip_nome']}:{m.chave}"
    antes = conn.execute(
        "SELECT detalhes FROM audios WHERE fonte_id = ? AND origem_id = ?", (g.fonte_id, origem_id)
    ).fetchone()
    detalhes = {
        "reconstruida_do_backup": True,
        "backup_whatsapp": {"telefone": m.arq.telefone, "tar": m.arq.nome, "caminho": m.rel, "categoria": m.categoria},
        "data_aproximada": "Data da gravação da mídia no backup do WhatsApp (o banco de mensagens está cifrado: "
        "não há a data da mensagem).",
        "so_miniatura": "A mídia não está no backup; só a miniatura de ~1,5 KB." if so_miniatura else None,
        "origem": [{"arquivo": f"{z['zip_nome']} › {m.arq.membro} › {m.rel}", "tabela": None, "offset": None}],
    }
    detalhes = preservar_backup(antes[0] if antes else None, detalhes)
    contentor = (z["id"], m.deslocamento, m.tamanho) if tipo == "audio" else None
    item = g.item(
        origem_id=origem_id,
        zip_nome=z["zip_nome"],
        membro=m.rel,
        tipo=tipo,
        app="whatsapp",
        conversa_id=conversa,
        nome=m.nome,
        texto=None,
        ts=ts,
        ts_fonte="mtime_backup",
        sha256=sha,
        md5=md5,
        tamanho=m.tamanho,
        estado_origem="so_miniatura" if so_miniatura else None,
        detalhes=detalhes,
        conta_id=conta,
        contentor=contentor,
    )
    # Como no UFDR, o item de áudio guarda o arquivo nele (transcrição, vozes) e também num anexo (hash, relatório,
    # leitor): todos os arquivos de um item estão em anexos.
    limpar_anexos_trocados(conn, item, {1: (sha, m.tamanho)})
    g.anexo_no_zip(
        item,
        1,
        nome=m.nome,
        tipo=tipo,
        mime=None,
        tamanho=m.tamanho,
        sha256=sha,
        md5=md5,
        membro=m.rel,
        contentor_id=z["id"],
        deslocamento=m.deslocamento,
        vinculo="pasta",
        origem_id=origem_id,
    )
    return item
