"""Backups de celular no Drive (DriveMobileBackups do retorno do Google), lidos no lugar.

* ``wa_<telefone>``: as mídias do backup do WhatsApp, em claro, na conta do telefone, **sem conversa por contato** (o
  caminho não traz o contato): uma conversa por tipo. Cada mídia tem um ``_file_metadata.json`` com o MD5, conferido
  aqui: o que não confere não é gravado. Os ``.crypt14`` (cifrados, sem chave) só são contados.
* ``ab_<pacote>_<Android ID>``: backup dos aplicativos do Android, cifrado: só o inventário (pacote, aparelho, data,
  tamanho), nunca aberto.
* ``g1_<Android ID>`` (Google One): arquivos em claro, itens avulsos na conta Google.

Cada zip interno é lido numa passada e anotado em ``fontes.parametros.backup_google.lidos`` na mesma transação dos
itens: reler a fonte o pula."""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import re
import sqlite3
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

from kinsight.db import now_iso, transaction
from kinsight.ingest.apple.itens import fechar_itens
from kinsight.ingest.google import acesso, datas, leitura
from kinsight.ingest.google.gravador import GravadorGoogle
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

APP_ONE = "google_one"
_RAIZ = "Drive Mobile Backups"
_META = "_file_metadata.json"
_MIDIA = re.compile(r"^(?:v\d+_)?Media_WhatsApp( Business)? (Voice Notes|Animated Gifs|[A-Za-z]+)_(.+)$", re.DOTALL)
_SEMANA = re.compile(r"^\d{6}_")
_DATA_NO_NOME = re.compile(r"^(?:IMG|VID|AUD|PTT|STK|DOC)-(\d{8})-WA\d+")
# tipo no nome → (rótulo da conversa, tipo do item; None = pela extensão)
TIPOS_WA = {
    "Voice Notes": ("Notas de voz", "audio"),
    "Audio": ("Áudios", "audio"),
    "Images": ("Imagens", "imagem"),
    "Documents": ("Documentos", "documento"),
    "Stickers": ("Figurinhas", "figurinha"),
    "Animated Gifs": ("GIFs", "video"),
    "Video": ("Vídeos", "video"),
}
# O Google achata as subpastas do WhatsApp no nome: ``Media_WhatsApp Images_Sent_IMG-…``. Só estas categorias têm a
# pasta de enviados no Android; nas notas de voz e figurinhas a ausência de ``Sent_`` não diz nada.
_PASTA = re.compile(r"^(Sent|Private)_")
_COM_ENVIADOS = {"Images", "Video", "Audio", "Documents", "Animated Gifs"}
_PASTAS = {"Sent": "Enviados", "Private": "Privado", None: "Recebidos"}
# Versão da leitura: a 2 passou a ler a pasta (direção e data); fontes lidas antes são acertadas só pelo banco.
_VERSAO = 2
_AVISO_ANTIGO = (
    "Mídia do backup do WhatsApp guardado no Google Drive: o retorno não traz o banco de mensagens, então não há "
    "contato, remetente, direção nem texto."
)
_AVISO = (
    "Mídia do backup do WhatsApp guardado no Google Drive: o retorno não traz o banco de mensagens, então não há "
    "contato nem texto. Em imagens, vídeos, áudios, documentos e GIFs a direção vem da pasta do WhatsApp (Enviados "
    "ou recebidos); mídia recebida e depois encaminhada pode continuar só entre os recebidos. Notas de voz e "
    "figurinhas não têm pasta de enviados."
)


@dataclass
class ResultadoBackup:
    internos: int = 0  # lidos agora
    pulados: int = 0
    midias: int = 0  # itens novos do WhatsApp
    repetidos: int = 0
    avulsos: int = 0  # arquivos do Google One
    md5_diferente: int = 0
    apps: int = 0  # na fonte, depois da leitura
    acertados: int = 0  # itens já lidos que ganharam direção e data pela pasta do WhatsApp
    itens: int = 0
    recusados: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return dict(self.__dict__)


def _cifrado(nome: str) -> str:
    n = nome.lower()
    if "stickers" in n:
        return "figurinhas"
    if "commerce.db" in n:
        return "commerce.db"
    if "backup.json" in n:
        return "backup.json"
    return "outros"


def _separar(base: str) -> tuple[str | None, str | None, str]:
    """(categoria, pasta, nome original) de um nome de mídia do backup; categoria ``None`` se não for uma."""
    m = _MIDIA.match(base)
    if not m:
        return None, None, base
    categoria, original = m[2], m[3]
    if categoria == "Voice Notes":
        return categoria, None, _SEMANA.sub("", original)
    if categoria not in _COM_ENVIADOS:
        return categoria, None, original
    p = _PASTA.match(original)
    return categoria, _PASTAS[p and p[1]], original[p.end() :] if p else original


def _direcao(detalhes: dict) -> tuple[list[str], int | None]:
    """Pastas em que o arquivo apareceu (todos os nomes do mesmo conteúdo) e ``de_titular``. Enviados vence: o titular
    mandou ao menos uma vez. Só a categoria do próprio item decide, para uma cópia solta não dar direção a uma nota
    de voz."""
    if detalhes["backup_google"].get("tipo") not in _COM_ENVIADOS:
        return [], None
    nomes = (o["arquivo"].rsplit("/", 1)[-1] for o in detalhes.get("origem") or [])
    pastas = sorted({pasta for n in nomes if (pasta := _separar(n)[1])})
    return pastas, int("Enviados" in pastas) if pastas else None


def _dia_do_nome(original: str, tz: ZoneInfo) -> datetime | None:
    if not (d := _DATA_NO_NOME.match(original)):
        return None
    try:
        dia = datetime.strptime(d[1], "%Y%m%d").date()
    except ValueError:
        return None
    return datetime.combine(dia, time(12), tz).astimezone(UTC)


_SO_O_DIA = "Só o dia, tirado do nome do arquivo (o horário não é conhecido)."


def _md5_b64(texto: str | None) -> str | None:
    try:
        return base64.b64decode(texto, validate=True).hex() if texto else None
    except ValueError:
        return None


class _Interno:
    def __init__(self, g: GravadorGoogle, linha: sqlite3.Row, externo_nome: str, z: zipfile.ZipFile, estado: dict):
        self.g, self.linha, self.externo_nome, self.z, self.estado = g, linha, externo_nome, z, estado
        self.nome = linha["zip_nome"]
        self.cont: Counter = Counter()

    def ler(self, res: ResultadoBackup, existentes: dict, tick: Callable[[int], None]) -> None:
        infos = {i.filename: i for i in self.z.infolist() if not i.is_dir()}
        arquivos = []
        desconhecidas: Counter = Counter()
        for nome, info in sorted(infos.items(), key=lambda kv: kv[1].header_offset):
            partes = nome.split("/")
            if len(partes) < 3 or partes[0] != _RAIZ:
                continue
            pasta, base = partes[1], partes[-1]
            if pasta.startswith("ab_"):
                if base == "backup_metadata.json":
                    self._app(json.loads(self.z.read(info)), res)
            elif pasta.startswith(("wa_", "g1_")) and not base.endswith(_META):
                if base.lower().endswith(".crypt14"):
                    self.estado["cifrados"][f"{pasta}/{base}"] = _cifrado(base)
                else:
                    arquivos.append((pasta, base, nome, info))
            elif not pasta.startswith(("wa_", "g1_")):
                desconhecidas[pasta] += 1
        res.avisos += [
            f"{self.nome}: pasta {pasta} do backup não é reconhecida ({n} arquivos não importados)"
            for pasta, n in sorted(desconhecidas.items())
        ]
        metas = {}
        for _pasta, _base, nome, _info in arquivos:
            if meta := infos.get(nome + _META):
                try:
                    metas[nome] = json.loads(self.z.read(meta))
                except ValueError as e:
                    res.avisos.append(f"{self.nome}: metadados de {nome} não lidos ({e})")
        feito = 0
        for pasta, base, nome, info in arquivos:
            meta = metas.get(nome) or {}
            sha, md5 = hashlib.sha256(), hashlib.md5(usedforsecurity=False)
            with self.z.open(info) as f:
                while pedaco := f.read(1 << 20):
                    sha.update(pedaco)
                    md5.update(pedaco)
            feito += info.file_size
            tick(feito)
            esperado = _md5_b64(meta.get("md5"))
            if esperado and esperado != md5.hexdigest():
                res.md5_diferente += 1
                self.cont["md5_diferente"] += 1
                res.avisos.append(f"{self.nome}: {nome} não confere com o MD5 do Google, não importado")
                continue
            self._gravar(
                res, existentes, pasta, base, nome, info.file_size, sha.hexdigest().upper(), md5.hexdigest(), meta
            )

    def _app(self, meta: dict, res: ResultadoBackup) -> None:
        pacote, android = meta.get("package_name"), meta.get("android_id")
        if not pacote:
            return
        interno = meta.get("internal_metadata") if isinstance(meta.get("internal_metadata"), dict) else {}
        tamanho = str(meta.get("size") or "")
        app = {
            "pacote": pacote,
            "android_id": android,
            "ultima_atualizacao": meta.get("last_update_time"),
            "tamanho": int(tamanho) if tamanho.isdigit() else None,
            "formato": interno.get("format"),
            "cifrado": interno.get("encoding") == "ENCRYPTED",
            "apagado_em": meta.get("backup_deletion_time") or None,
        }
        chave = f"{pacote}_{android}"
        antes = self.estado["apps"].get(chave)
        if not antes or (app["ultima_atualizacao"] or "") > (antes["ultima_atualizacao"] or ""):
            self.estado["apps"][chave] = app

    def _gravar(
        self,
        res: ResultadoBackup,
        existentes: dict,
        pasta: str,
        base: str,
        membro: str,
        tamanho: int,
        sha: str,
        md5: str,
        meta: dict,
    ) -> None:
        g = self.g
        atualizado = meta.get("last_update_time")
        quando = datas.instante((atualizado or "").replace("T", " "))
        ts, ts_fonte = quando, "mtime_backup"
        business = False
        if pasta.startswith("wa_"):
            fone = "".join(c for c in pasta[3:] if c.isdigit())
            categoria, _pasta_wa, original = _separar(base)
            if not categoria:
                self.cont["outros"] += 1
                res.avisos.append(f"{self.nome}: {membro} não é mídia reconhecida, não importado")
                return
            business = bool(_MIDIA.match(base)[1])
            rotulo, tipo = TIPOS_WA.get(categoria, (categoria, None))
            tipo = tipo or tipo_anexo(mimetypes.guess_type(original)[0], original)
            conta = g.conta_whatsapp(fone)
            chave = (conta, sha)
            if dia := _dia_do_nome(original, g.tz):
                ts, ts_fonte = dia, "data_no_nome"
        else:
            fone, categoria, original = None, None, base
            tipo = tipo_anexo(mimetypes.guess_type(base)[0], base)
            conta = g.conta_id()
            chave = (conta, sha)
        origem = {"arquivo": f"{self.externo_nome} › {self.nome} › {membro}", "tabela": None, "offset": None}
        if item := existentes["sha"].get(chave):  # o mesmo arquivo com outro nome, ou a parte repetida
            self._outra_origem(item, origem)
            res.repetidos += 1
            self.cont["repetidos"] += 1
            return
        origem_id = f"{self.nome}:{membro}"
        if membro in existentes["membros"]:
            res.avisos.append(f"{self.nome}: {membro} aparece com conteúdo diferente (item próprio)")
        apagado = bool(meta.get("tombstoned"))
        if fone:
            conversa = g.conversa(
                f"backup_google:{categoria}",
                f"Backup do WhatsApp no Google Drive — {rotulo}",
                app="whatsapp",
                tipo="arquivos",
                conta=conta,
                notas=_AVISO,
            )
        else:
            conversa = g.conversa(f"google_one:{pasta}", "Backup do Google One", app=APP_ONE, tipo="arquivos")
        info = {
            "telefone": fone,
            "business": True if business else None,
            "tipo": categoria,
            "aparelho": pasta[3:] if not fone else None,
            "nome_no_backup": base,
            "ultima_atualizacao": atualizado,
            "versao_do_backup": meta.get("backup_version"),
            "md5": md5,
            "md5_conferido": True if _md5_b64(meta.get("md5")) else None,
        }
        aproximada = {
            "data_no_nome": _SO_O_DIA,
            "mtime_backup": "Data da última atualização no backup, não da mensagem." if ts else None,
        }[ts_fonte]
        detalhes = {
            "backup_google": {k: v for k, v in info.items() if v is not None},
            "data_aproximada": aproximada,
            "origem": [origem],
        }
        pastas, de_titular = _direcao(detalhes) if fone else ([], 1)
        if pastas:
            detalhes["backup_google"]["pastas"] = pastas
        item = g.item(
            origem_id=origem_id,
            zip_nome=self.nome,
            membro=membro,
            ext=PurePosixPath(original).suffix.lstrip(".").lower() or None,
            tipo=tipo,
            app="whatsapp" if fone else APP_ONE,
            conversa_id=conversa,
            conta_id=conta,
            nome=original,
            texto=None,
            ts=ts,
            ts_fonte=ts_fonte,
            de_titular=de_titular,
            deleted=int(apagado),
            estado_origem="Excluído do backup" if apagado else None,
            sha256=sha,
            md5=md5.upper(),
            tamanho=tamanho,
            detalhes=detalhes,
            contentor=(self.linha["id"], 0, tamanho) if tipo == "audio" else None,
            contentor_membro=membro if tipo == "audio" else None,
        )
        g.anexo_no_membro(
            item,
            1,
            nome=original,
            tipo=tipo,
            mime=mimetypes.guess_type(original)[0],
            tamanho=tamanho,
            sha256=sha,
            md5=md5.upper(),
            membro=membro,
            contentor_id=self.linha["id"],
            vinculo="pasta",
            origem_id=origem_id,
        )
        existentes["sha"][chave] = item
        existentes["membros"].add(membro)
        if fone:
            res.midias += 1
            self.cont["midias"] += 1
            self.cont["md5_conferidos"] += bool(_md5_b64(meta.get("md5")))
        else:
            res.avulsos += 1
            self.cont["avulsos"] += 1

    def _outra_origem(self, item_id: int, origem: dict) -> None:
        conn = self.g.conn
        d = json.loads(conn.execute("SELECT detalhes FROM audios WHERE id = ?", (item_id,)).fetchone()[0] or "{}")
        if origem not in d.setdefault("origem", []):
            d["origem"].append(origem)
            pastas, de_titular = _direcao(d) if d["backup_google"].get("telefone") else ([], None)
            if pastas:
                d["backup_google"]["pastas"] = pastas
            conn.execute(
                "UPDATE audios SET detalhes = ?, de_titular = coalesce(?, de_titular) WHERE id = ?",
                (json.dumps(d, ensure_ascii=False), de_titular, item_id),
            )


def _existentes(conn: sqlite3.Connection, fonte_id: int) -> dict:
    """(conta, SHA-256) → item e os membros já gravados dos backups desta fonte."""
    sha, membros = {}, set()
    for r in conn.execute(
        "SELECT id, conta_id, sha256, path FROM audios WHERE fonte_id = ? "
        "AND (json_extract(detalhes, '$.backup_google') IS NOT NULL) ORDER BY id",
        (fonte_id,),
    ):
        sha.setdefault((r["conta_id"], r["sha256"]), r["id"])
        membros.add(r["path"])
    return {"sha": sha, "membros": membros}


def _acertar_pastas(conn: sqlite3.Connection, fonte_id: int, tz: ZoneInfo) -> int:
    """Itens lidos antes da versão 2: direção, nome e data saem dos nomes já guardados, sem abrir nenhum zip."""
    linhas = conn.execute(
        "SELECT id, nome, ts_fonte, conversa_id, detalhes FROM audios WHERE fonte_id = ? "
        "AND json_extract(detalhes, '$.backup_google.telefone') IS NOT NULL ORDER BY id",
        (fonte_id,),
    ).fetchall()
    n = 0
    for r in linhas:
        d = json.loads(r["detalhes"])
        pastas, de_titular = _direcao(d)
        if not pastas:
            continue
        d["backup_google"]["pastas"] = pastas
        _categoria, _pasta, original = _separar(d["backup_google"]["nome_no_backup"])
        vals: dict = {"de_titular": de_titular}
        if r["nome"] != original[:300]:
            vals["nome"] = original[:300]
            conn.execute("UPDATE anexos SET nome = ? WHERE audio_id = ? AND nome = ?", (original, r["id"], r["nome"]))
        if r["ts_fonte"] != "data_no_nome" and (dia := _dia_do_nome(original, tz)):
            d["data_aproximada"] = _SO_O_DIA
            vals |= {
                "ts_utc": dia.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "ts_epoch": int(dia.timestamp()),
                "ts_local": dia.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S"),
                "ts_fonte": "data_no_nome",
            }
        vals["detalhes"] = json.dumps(d, ensure_ascii=False)
        conn.execute(f"UPDATE audios SET {', '.join(f'{c} = ?' for c in vals)} WHERE id = ?", (*vals.values(), r["id"]))
        n += 1
    conn.execute(
        "UPDATE conversas SET notas = ? WHERE notas = ? AND id IN (SELECT conversa_id FROM audios WHERE fonte_id = ?)",
        (_AVISO, _AVISO_ANTIGO, fonte_id),
    )
    return n


def resumo(conn: sqlite3.Connection, fonte_id: int) -> dict | None:
    """Os números dos backups de uma fonte (cartão, relatório e Integridade); ``None`` se não houve leitura."""
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    estado = par.get("backup_google")
    if not estado or not estado.get("lidos"):
        return None
    soma: Counter = Counter()
    for v in estado["lidos"].values():
        soma.update({k: n for k, n in v.items() if isinstance(n, int)})
    numeros: dict[str, Counter] = {}
    for r in conn.execute(
        "SELECT json_extract(detalhes, '$.backup_google.telefone') AS fone, "
        "json_extract(detalhes, '$.backup_google.tipo') AS tipo, count(*) FROM audios "
        "WHERE fonte_id = ? AND json_extract(detalhes, '$.backup_google.telefone') IS NOT NULL GROUP BY 1, 2",
        (fonte_id,),
    ):
        numeros.setdefault(r["fone"], Counter())[TIPOS_WA.get(r["tipo"], (r["tipo"], None))[0]] = r[2]
    cifrados = Counter(estado.get("cifrados", {}).values())
    apps = sorted(estado.get("apps", {}).values(), key=lambda a: (a["android_id"] or "", a["pacote"]))
    aparelhos: dict[str, dict] = {}
    for a in apps:
        ap = aparelhos.setdefault(a["android_id"], {"android_id": a["android_id"], "apps": 0, "ultimo": None})
        ap["apps"] += 1
        ap["ultimo"] = max(filter(None, (ap["ultimo"], a["ultima_atualizacao"])), default=None)
    fichas = {ap["android_id"]: ap.get("modelo") for ap in par.get("aparelhos") or []}
    return {
        "numeros": [
            {"telefone": f, "midias": sum(c.values()), "por_tipo": dict(sorted(c.items()))}
            for f, c in sorted(numeros.items())
        ],
        "midias": soma["midias"],
        "md5_conferidos": soma["md5_conferidos"],
        "md5_diferente": soma["md5_diferente"],
        "repetidos": soma["repetidos"],
        "avulsos": soma["avulsos"],
        "cifrados": dict(sorted(cifrados.items())),
        "apps": apps,
        "aparelhos": [
            ap | {"modelo": fichas.get(ap["android_id"])}
            for ap in sorted(aparelhos.values(), key=lambda x: x["android_id"] or "")
        ],
    }


def ler_backup(
    conn: sqlite3.Connection,
    fonte_id: int,
    *,
    pasta_caso: Path,
    tz: ZoneInfo,
    gap_min: int,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> ResultadoBackup:
    """Uma transação por zip interno (cancelar não perde os prontos). ``progresso(feito, total, nome)`` em bytes."""
    fonte = conn.execute("SELECT * FROM fontes WHERE id = ? AND tipo = 'google_telematico'", (fonte_id,)).fetchone()
    if fonte is None:
        raise ValueError(f"A fonte #{fonte_id} não é um retorno do Google.")
    par = json.loads(fonte["parametros"] or "{}")
    res = ResultadoBackup()
    antes = par.get("backup_google") or {}
    estado = {k: dict(antes.get(k) or {}) for k in ("lidos", "cifrados", "apps")}
    if antes.get("lidos") and antes.get("versao", 1) < _VERSAO:
        with transaction(conn):
            res.acertados = _acertar_pastas(conn, fonte_id, tz)
            res.recusados = list(antes.get("recusados") or [])
            _guardar(conn, fonte_id, estado, res)
            fechar_itens(conn, fonte_id, res, gap_min)
        res.recusados = []
    pendentes = []
    for r in leitura.internos_conferidos(conn, fonte_id, "DriveMobileBackups", res.recusados):
        if (estado["lidos"].get(r["zip_nome"]) or {}).get("sha512") == r["sha512"]:
            res.pulados += 1
        else:
            pendentes.append(r)
    if pendentes:
        conta = par.get("conta") or {}
        g = GravadorGoogle(conn, fonte_id, str(par.get("gaia") or ""), {"apple_id": par.get("email")}, tz)
        g.conta_info = {"ds_id": par.get("gaia"), "nome": conta.get("nome")}
        total = sum(r["tamanho"] or 0 for r in pendentes)
        feito = 0
        existentes = _existentes(conn, fonte_id)
        for r in pendentes:
            nome = r["zip_nome"]
            externo_nome = conn.execute(
                "SELECT zip_nome FROM fonte_arquivos WHERE id = ?", (r["contentor_pai_id"],)
            ).fetchone()[0]
            guardado = {k: dict(v) for k, v in estado.items()}
            copia = {"sha": dict(existentes["sha"]), "membros": set(existentes["membros"])}
            try:
                with (
                    transaction(conn),
                    acesso.zip_do_interno(r, pasta_caso) as z,
                ):
                    um = _Interno(g, r, externo_nome, z, estado)
                    um.ler(
                        res, existentes, lambda n, base=feito, nome=nome: progresso and progresso(base + n, total, nome)
                    )
                    estado["lidos"][nome] = {"sha512": r["sha512"]} | {k: um.cont[k] for k in sorted(um.cont)}
                    _guardar(conn, fonte_id, estado, res)
            except leitura.ERROS_NO_ZIP as e:
                res.recusados.append(f"{nome}: {e}")
                estado, existentes = guardado, copia
                g.esquecer_cache()
                feito += r["tamanho"] or 0
                continue
            feito += r["tamanho"] or 0
            res.internos += 1
        with transaction(conn):
            _guardar(conn, fonte_id, estado, res)
            fechar_itens(conn, fonte_id, res, gap_min)
    res.apps = len(estado["apps"])
    res.recusados = list(dict.fromkeys(res.recusados))
    if log:
        for x in res.recusados:
            log(f"Não lido: {x}", "aviso")
    return res


def _guardar(conn: sqlite3.Connection, fonte_id: int, estado: dict, res: ResultadoBackup) -> None:
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    par["backup_google"] = {"em": now_iso(), "versao": _VERSAO, "recusados": list(dict.fromkeys(res.recusados))} | {
        k: {c: estado[k][c] for c in sorted(estado[k])} for k in ("lidos", "cifrados", "apps")
    }
    conn.execute(
        "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
        (json.dumps(par, ensure_ascii=False), now_iso(), fonte_id),
    )
