"""Arquivos do aparelho sem vínculo com mensagem (UFDR) — importação opcional.

O UFDR traz, além das mensagens decodificadas, os arquivos da memória do aparelho. Os que são anexo de alguma
mensagem já entram com ela; os demais (mídia de mensagens apagadas, câmera, capturas de tela, downloads…)
entram aqui, só das pastas do usuário: o resto (cache e recursos de aplicativos, miniaturas do sistema) é só
contado, para constar do relatório.

Cada arquivo vira um item (tabela ``audios``) numa "conversa" própria por pasta (``conversas.tipo =
'arquivos'``), numa conta do aparelho; nunca se mistura às conversas reais. O arquivo é copiado para a pasta do
caso e conferido pelo SHA-256 do relatório, e também entra em ``anexos`` (vínculo ``arquivo``), para o OCR, a
descrição e o relatório funcionarem como nos anexos de mensagens.
"""

from __future__ import annotations

import json
import re
import sqlite3
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

from kinsight.hashes import MANTER_MD5, limpar_anexos_trocados, md5_dos_anexos
from kinsight.ingest.ufdr import Arquivo, Relatorio

REGRAS = "pastas-usuario-3"  # versão das regras abaixo (gravada na fonte e em cada item); 2: + iPhone;
# 3: + iPhone em extração completa (caminho lógico: /root/private/var/mobile e AppGroup/<UUID>)
TIPO_CONVERSA = "arquivos"
APP = "aparelho"

# Raízes do armazenamento do usuário, como aparecem nos caminhos do Cellebrite.
_RAIZES = (
    ("sdcard",),
    ("armazenamento interno compartilhado",),
    ("internal shared storage",),
    ("storage", "emulated", "0"),
    ("data", "media", "0"),
    ("storage", "self", "primary"),
)
# Pastas de primeiro nível do usuário → rótulo.
_PASTAS = {
    "dcim": "Câmera e galeria",
    "pictures": "Imagens",
    "movies": "Vídeos",
    "download": "Downloads",
    "documents": "Documentos",
    "recordings": "Gravações",
    "sounds": "Gravações",
    "telegram": "Telegram",
}
_SUBPASTAS = {
    ("dcim", "camera"): "Câmera",
    ("pictures", "screenshots"): "Capturas de tela",
    ("dcim", "screenshots"): "Capturas de tela",
    ("movies", "screenrecorder"): "Gravações de tela",
}
# WhatsApp: …/WhatsApp[ Business]/Media/<categoria>
_WHATSAPP = {
    "images": "imagens",
    "video": "vídeos",
    "audio": "áudios",
    "voice notes": "mensagens de voz",
    "documents": "documentos",
    "animated gifs": "GIFs",
    ".statuses": "status vistos",
}
_WA_SUB = {"sent": "enviadas", "private": "privadas (fora da galeria)"}
# Arquivos de dentro de outro arquivo (imagens de um PDF, recursos de um APK…) não são arquivos do usuário.
_CONTEINERES = (
    ".pdf",
    ".zip",
    ".apk",
    ".ab",
    ".ttf",
    ".otf",
    ".jar",
    ".rar",
    ".7z",
    ".tar",
    ".gz",
    ".docx",
    ".xlsx",
    ".pptx",
    ".odt",
    ".ods",
    ".db",
    ".sqlite",
)
_DOCUMENTOS = (
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".odt",
    ".ods",
    ".odp",
    ".rtf",
    ".txt",
    ".csv",
)
_AUDIO = (".opus", ".m4a", ".aac", ".mp3", ".ogg", ".amr", ".wav", ".3ga", ".awb", ".flac")
_IMAGEM = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif", ".bmp")
_VIDEO = (".mp4", ".3gp", ".mov", ".mkv", ".webm", ".avi")


@dataclass
class Pasta:
    chave: str  # caminho relativo à raiz do usuário, minúsculo (ex.: "dcim/camera") — a "conversa"
    rotulo: str


@dataclass
class ResultadoArquivos:
    no_relatorio: int = 0  # arquivos de qualquer tipo listados no relatório
    em_mensagens: int = 0  # já são anexo de alguma mensagem da fonte
    incluidos: int = 0
    copiados: int = 0
    hash_divergente: int = 0
    apagados: int = 0
    por_pasta: dict[str, int] = field(default_factory=dict)
    por_tipo: dict[str, int] = field(default_factory=dict)
    fora: dict[str, int] = field(default_factory=dict)  # motivo → arquivos que ficaram de fora


def _segmentos(caminho: str) -> list[str]:
    return [s for s in caminho.replace("\\", "/").split("/") if s]


# iPhone: contêiner compartilhado do WhatsApp (…/group.net.whatsapp.WhatsApp[SMB].shared/Message/Media/<jid>/…) e
# backup do WhatsApp no iCloud (…/Mobile Documents/<equipe>~net~whatsapp~WhatsApp[SMB]/Accounts/<n>/backup/Media.tar/…).
_IOS_WA = {
    "group.net.whatsapp.whatsapp.shared": "WhatsApp",
    "group.net.whatsapp.whatsappsmb.shared": "WhatsApp Business",
}
_IOS_WA_BACKUP = {"net~whatsapp~whatsapp": "WhatsApp", "net~whatsapp~whatsappsmb": "WhatsApp Business"}
_IOS_TARS = ("media.tar", "media_1.tar", "document.tar", "gifs.tar")  # miniaturas e figurinhas ficam de fora


_RE_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.[a-z0-9]+$")


def _nome_unico(caminho: str) -> str | None:
    """Nome que identifica o arquivo sozinho (mídia do WhatsApp no iPhone: <uuid>.<ext>), para reconhecer a cópia
    do backup sem hash no relatório."""
    nome = PurePosixPath(caminho.replace("\\", "/")).name.lower()
    return f"uuid:{nome}" if _RE_UUID.match(nome) else None


def _jid_curto(jid: str) -> str:
    return jid.split("@", 1)[0]


def _pasta_ios(segs: list[str], baixo: list[str]) -> Pasta | bool | None:
    """Pastas do usuário no iPhone; False quando o caminho não é do iPhone (segue para as regras do Android)."""
    pais, psegs = baixo[:-1], segs[:-1]
    if not pais or pais[0] != "mobile":
        return False
    if pais[1:3] == ["media", "dcim"]:
        return Pasta("ios/dcim", "Câmera e galeria")
    if pais[1:3] == ["media", "recordings"]:
        return Pasta("ios/recordings", "Gravações")
    if any(s.startswith(".thumbnail") or s == "thumbnails" for s in pais):
        return None
    for i, s in enumerate(pais):
        if s in _IOS_WA and pais[i + 1 : i + 3] == ["message", "media"] and len(pais) > i + 3:
            jid = psegs[i + 3]
            return Pasta(f"ios/{s}/media/{jid.lower()}", f"{_IOS_WA[s]} — mídia sem mensagem · {_jid_curto(jid)}")
        if s == "file provider storage":
            return Pasta("ios/arquivos", "Arquivos (no iPhone)")
        if s == "mobile documents" and i + 1 < len(pais):
            nuvem = pais[i + 1]
            app = next((v for k, v in _IOS_WA_BACKUP.items() if nuvem.endswith(k)), None)
            if app and "backup" in pais and any(t in pais for t in _IOS_TARS):
                j = next(k for k, t in enumerate(pais) if t in _IOS_TARS)
                if pais[j] == "document.tar" or len(pais) <= j + 2:
                    return Pasta(f"ios/{nuvem}/backup", f"{app} — backup no iCloud")
                jid = psegs[j + 2]
                return Pasta(f"ios/{nuvem}/backup/{jid.lower()}", f"{app} — backup no iCloud · {_jid_curto(jid)}")
            if nuvem == "com~apple~clouddocs":
                return Pasta("ios/icloud-drive", "iCloud Drive")
            return None
    return None


def pasta_do_usuario(caminho: str) -> Pasta | None:
    """A pasta do usuário onde o arquivo está, ou None (aplicativo, sistema, miniatura, dentro de outro arquivo)."""
    segs = _segmentos(caminho)
    baixo = [s.lower() for s in segs]
    pais = baixo[:-1]
    ios = _pasta_ios(segs, baixo)
    if ios is not False:
        return ios
    if any(s.startswith(".thumbnail") for s in pais) or any(s.endswith(_CONTEINERES) for s in pais):
        return None
    # WhatsApp (em Android/media/com.whatsapp/… ou na raiz antiga)
    for i in range(len(pais) - 1):
        if pais[i] in ("whatsapp", "whatsapp business") and pais[i + 1] == "media" and i + 2 < len(pais):
            cat = pais[i + 2].removeprefix("whatsapp business ").removeprefix("whatsapp ")
            if cat not in _WHATSAPP:
                return None  # figurinhas, papéis de parede, fotos de perfil, bancos…
            app = "WhatsApp Business" if pais[i] == "whatsapp business" else "WhatsApp"
            rotulo = f"{app} — {_WHATSAPP[cat]}"
            sub = pais[i + 3] if i + 3 < len(pais) and pais[i + 3] in _WA_SUB else None
            if sub:
                rotulo += f" · {_WA_SUB[sub]}"
            return Pasta("/".join(pais[i : i + 3] + ([sub] if sub else [])), rotulo)
    if "android" in pais:
        return None  # dados e cache de aplicativos
    for raiz in _RAIZES:
        n = len(raiz)
        if tuple(pais[:n]) == raiz and len(pais) > n and pais[n] in _PASTAS:
            rel, orig = pais[n:], segs[n:-1]
            if len(rel) > 1 and (rel[0], rel[1]) in _SUBPASTAS:
                return Pasta("/".join(rel[:2]), _SUBPASTAS[(rel[0], rel[1])])
            rotulo = _PASTAS[rel[0]] + (f" · {orig[1]}" if len(rel) > 1 else "")
            return Pasta("/".join(rel[:2]), rotulo)
    return None


def tipo_do_arquivo(nome: str) -> str | None:
    n = nome.lower()
    ext = PurePosixPath(n).suffix
    if ext in _AUDIO:
        return "audio"
    if ext in _IMAGEM:
        return "imagem"
    if ext in _VIDEO:
        return "video"
    if ext in _DOCUMENTOS:
        return "documento"
    return None


def _ja_em_mensagens(conn: sqlite3.Connection | None, fonte_id: int) -> tuple[set[str], set[str]]:
    """Membros do ZIP e caminhos no aparelho dos anexos de mensagens da fonte."""
    membros, caminhos = set(), set()
    for m, c, h in conn.execute(
        "SELECT n.membro, n.caminho_origem, n.sha256 FROM anexos n JOIN audios a ON a.id = n.audio_id "
        "LEFT JOIN conversas c ON c.id = a.conversa_id WHERE a.fonte_id = ? "
        "AND coalesce(c.tipo, '') != ?",
        (fonte_id, TIPO_CONVERSA),
    ):
        if m:
            membros.add(m)
        if c:
            caminhos.add(c.lower())
        if h:
            membros.add(f"sha256:{h}")
        if c and (u := _nome_unico(c)):
            membros.add(u)
    return membros, caminhos


def candidatos(
    conn: sqlite3.Connection | None, rel: Relatorio, membros_zip: set[str], fonte_id: int, res: ResultadoArquivos
) -> list[tuple[Arquivo, Pasta, str]]:
    """Arquivos que entram (arquivo, pasta, tipo), contando em ``res`` os que ficam de fora e por quê."""
    membros, caminhos = _ja_em_mensagens(conn, fonte_id) if fonte_id else (set(), set())
    out = []
    vistos: set[str] = set()  # SHA-256 já incluídos: a cópia do backup não repete o arquivo do aparelho
    # Soltos no ZIP primeiro, depois o conteúdo dos tar (backup).
    for a in sorted(rel.arquivos.values(), key=lambda x: bool(x.tar)):
        res.no_relatorio += 1
        unico = _nome_unico(a.caminho)
        if (
            (a.membro and a.membro in membros)
            or a.caminho.lower() in caminhos
            or (a.sha256 and f"sha256:{a.sha256}" in membros)
            or (unico and unico in membros)
        ):
            res.em_mensagens += 1
            continue
        pasta = pasta_do_usuario(rel.caminho_logico(a.caminho))
        if pasta is None:
            motivo = "fora das pastas do usuário"
        elif (tipo := tipo_do_arquivo(PurePosixPath(a.caminho.replace("\\", "/")).name)) is None:
            motivo = "tipo de arquivo não incluído"
        elif not a.tar and (not a.local or a.local not in membros_zip):
            motivo = "sem conteúdo no UFDR"
        elif (a.sha256 and a.sha256 in vistos) or (unico and unico in vistos):
            motivo = "cópia de outro arquivo incluído (mesmo conteúdo)"
        else:
            vistos.update(x for x in (a.sha256, unico) if x)
            out.append((a, pasta, tipo))
            continue
        res.fora[motivo] = res.fora.get(motivo, 0) + 1
    return out


def prever(conn: sqlite3.Connection | None, rel: Relatorio, membros_zip: set[str], fonte_id: int | None) -> dict:
    """O que entraria (sem gravar nada). Sem fonte (pré-visualização da importação), as mensagens ainda não foram
    lidas: "incluidos" é um teto, que conta também os arquivos que vão entrar como anexo de mensagem."""
    res = ResultadoArquivos()
    lista = candidatos(conn, rel, membros_zip, fonte_id or 0, res)
    for _, p, t in lista:
        res.por_pasta[p.rotulo] = res.por_pasta.get(p.rotulo, 0) + 1
        res.por_tipo[t] = res.por_tipo.get(t, 0) + 1
    res.incluidos = len(lista)
    return res.__dict__ | {"regras": REGRAS, "teto": not fonte_id}


def gravar(
    conn: sqlite3.Connection,
    zf: zipfile.ZipFile,
    rel: Relatorio,
    *,
    fonte_id: int,
    pasta_midia: Path,
    tz: ZoneInfo,
    copiar: Callable[[zipfile.ZipFile, Arquivo, Path], tuple[str | None, int | None]],
    progresso: Callable[[int], None] | None = None,
) -> ResultadoArquivos:
    """Grava os arquivos das pastas do usuário que não são anexo de mensagem (idempotente: pelo id do arquivo no
    relatório). Chamar dentro de uma transação; quem chama refaz ocorrências, sessões e a contagem da fonte."""
    res = ResultadoArquivos()
    lista = candidatos(conn, rel, set(zf.namelist()), fonte_id, res)
    if not lista:
        return res
    ap = rel.aparelho()
    ident = ap.get("imei") or ap.get("nome") or f"fonte-{fonte_id}"
    numero = f"{APP}:{ident}"
    conn.execute(
        "INSERT INTO contas(numero, app, nome) VALUES (?,?,?) ON CONFLICT(numero) DO NOTHING",
        (numero, APP, " ".join(x for x in (ap.get("fabricante"), ap.get("modelo")) if x) or None),
    )
    conta_id = conn.execute("SELECT id FROM contas WHERE numero = ?", (numero,)).fetchone()[0]
    conversas: dict[str, int] = {}
    # Conteúdo do backup sem hash no relatório: só depois de copiado se sabe se repete um anexo ou outro arquivo.
    shas = {
        h
        for (h,) in conn.execute(
            "SELECT n.sha256 FROM anexos n JOIN audios a ON a.id = n.audio_id WHERE a.fonte_id = ? "
            "AND n.sha256 IS NOT NULL AND coalesce(a.app, '') != ?",
            (fonte_id, APP),
        )
    }
    # A repetida só é descartada (e a cópia apagada) se não for item de antes e se nada mais usa aquele caminho:
    # dois registros sem hash podem apontar o mesmo membro, e versões anteriores gravaram as duas cópias como item.
    ja_item = {
        r[0] for r in conn.execute("SELECT origem_id FROM audios WHERE fonte_id = ? AND app = ?", (fonte_id, APP))
    }
    em_uso = {
        r[0]
        for r in conn.execute(
            "SELECT arquivo_local FROM audios WHERE arquivo_local IS NOT NULL "
            "UNION SELECT arquivo_local FROM anexos WHERE arquivo_local IS NOT NULL"
        )
    }
    for n, (a, pasta, tipo) in enumerate(lista, 1):
        sem_hash = a.sha256 is None
        if sem_hash:
            local, ok = copiar(zf, a, pasta_midia)
            if a.sha256 and a.sha256 in shas and a.id not in ja_item:
                if local and local not in em_uso:
                    Path(local).unlink(missing_ok=True)
                motivo = "cópia de outro arquivo incluído (mesmo conteúdo)"
                res.fora[motivo] = res.fora.get(motivo, 0) + 1
                continue
        if a.sha256:
            shas.add(a.sha256)
        if pasta.chave not in conversas:
            jid = f"{TIPO_CONVERSA}:{pasta.chave}"
            conn.execute(
                "INSERT INTO conversas(conta_id, jid, tipo, notas, app, nome) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(conta_id, jid) DO UPDATE SET nome = excluded.nome",
                (
                    conta_id,
                    jid,
                    TIPO_CONVERSA,
                    f"Arquivos encontrados no aparelho, sem vínculo com mensagem (pasta {pasta.chave})",
                    APP,
                    pasta.rotulo,
                ),
            )
            conversas[pasta.chave] = conn.execute(
                "SELECT id FROM conversas WHERE conta_id = ? AND jid = ?", (conta_id, jid)
            ).fetchone()[0]
        if not sem_hash:
            local, ok = copiar(zf, a, pasta_midia)
        if local:
            em_uso.add(local)
        res.copiados += local is not None
        res.hash_divergente += ok == 0
        res.apagados += a.apagado
        ts, ts_fonte = (
            (a.modificado, "arquivo_modificado")
            if a.modificado
            else (a.criado, "arquivo_criado")
            if a.criado
            else (None, "desconhecida")
        )
        nome = PurePosixPath(a.caminho.replace("\\", "/")).name
        detalhes = {
            "arquivo_aparelho": {
                "pasta": pasta.rotulo,
                "chave": pasta.chave,
                "regras": REGRAS,
                "sistema_arquivos": a.sistema,
                "criado": _iso(a.criado),
                "modificado": _iso(a.modificado),
            },
            "origem": [{"arquivo": a.caminho}],
        }
        vals = dict(
            fonte_id=fonte_id,
            nome=nome,
            ext=PurePosixPath(nome).suffix.lstrip(".").lower() or None,
            sha256=a.sha256,
            md5=a.md5,
            tamanho=a.tamanho,
            path=a.caminho,
            conta_id=conta_id,
            conversa_id=conversas[pasta.chave],
            origem="ufdr",
            ts_utc=_iso(ts),
            ts_epoch=int(ts.timestamp()) if ts else None,
            ts_local=ts.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") if ts else None,
            ts_fonte=ts_fonte,
            status_transcricao=("pendente" if local else "sem_arquivo") if tipo == "audio" else None,
            deleted=int(a.apagado),
            carved=0,
            arquivo_local=local,
            hash_ok=ok,
            tipo=tipo,
            app=APP,
            origem_id=a.id,
            decodificador="arquivo",
            estado_origem="Deleted" if a.apagado else "Intact",
            detalhes=json.dumps(detalhes, ensure_ascii=False),
        )
        cols = ", ".join(vals)
        upd = ", ".join(f"{c} = excluded.{c}" for c in vals if c not in ("fonte_id", "origem_id", "status_transcricao"))
        upd = upd.replace(
            "md5 = excluded.md5",
            f"md5 = {MANTER_MD5}",
        )
        # outro caminho pode ser outro arquivo (extração sem hash): o formato é lido de novo (formatos.py)
        upd += ", fmt = CASE WHEN audios.arquivo_local IS excluded.arquivo_local THEN audios.fmt END"
        item = conn.execute(
            f"INSERT INTO audios({cols}) VALUES ({', '.join('?' * len(vals))}) "
            f"ON CONFLICT(fonte_id, origem_id) WHERE origem_id IS NOT NULL DO UPDATE SET {upd} RETURNING id",
            tuple(vals.values()),
        ).fetchone()[0]
        md5_de = md5_dos_anexos(conn, item)
        limpar_anexos_trocados(conn, item, {1: (a.sha256, a.tamanho)})
        conn.execute(
            "INSERT INTO anexos(audio_id, seq, tipo, nome, tamanho, sha256, md5, caminho_origem, membro, "
            "arquivo_local, hash_ok, vinculo, origem_id) VALUES (?,1,?,?,?,?,?,?,?,?,?,'arquivo',?) "
            "ON CONFLICT(audio_id, seq) DO UPDATE SET tipo=excluded.tipo, nome=excluded.nome, md5=excluded.md5, "
            "caminho_origem=excluded.caminho_origem, membro=excluded.membro, arquivo_local=excluded.arquivo_local, "
            "hash_ok=excluded.hash_ok, vinculo=excluded.vinculo, origem_id=excluded.origem_id",
            (
                item,
                tipo,
                nome,
                a.tamanho,
                a.sha256,
                a.md5 or md5_de.get(a.sha256),
                a.caminho,
                a.membro,
                local,
                ok,
                a.id,
            ),
        )
        res.incluidos += 1
        res.por_pasta[pasta.rotulo] = res.por_pasta.get(pasta.rotulo, 0) + 1
        res.por_tipo[tipo] = res.por_tipo.get(tipo, 0) + 1
        if progresso and n % 20 == 0:
            progresso(n)
    return res


def _iso(d) -> str | None:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else None
