"""Google Drive do retorno do Google: um item por arquivo, numa conversa ``arquivos`` por pasta (como o iCloud Drive),
com as versões anteriores que diferem do atual e as imagens embutidas nos documentos como anexos do mesmo item.

Cada arquivo tem uma ficha ``<nome>-info.json`` (dono, datas, compartilhamento, IP de envio, histórico de atividade).
Os arquivos não são extraídos: cada um é um membro do zip interno (``anexos.contentor_membro``). As ações da própria
conta com IP vão também para ``acessos_conta`` (``tipo='drive'``).

Cada zip interno é lido numa passada e anotado em ``fontes.parametros.drive.lidos`` na mesma transação dos itens: reler
a fonte o pula."""

from __future__ import annotations

import hashlib
import io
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
from kinsight.ingest.apple.itens import fechar_itens
from kinsight.ingest.google import acesso, datas, leitura
from kinsight.ingest.google.gravador import GravadorGoogle
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

APP = "google_drive"
ESTADO_LIXEIRA = "Lixeira do Drive"
PAPEIS = {"OWNER": "dono", "WRITER": "editor", "EDITOR": "editor", "COMMENTER": "comentarista"} | {
    "READER": "leitor",
    "VIEWER": "leitor",
}
_FICHA = re.compile(r"^(.*)-info\.json(\(\d+\))?$", re.DOTALL)
_COLISAO = re.compile(r"\(\d+\)$")
_VERSAO = re.compile(r"^(.*)-at-(\d{4}-\d\d-\d\dT\d\d_\d\d_\d\d(?:\.\d+)?Z)-(pinned|unpinned)(\.[^.]*?)?(\(\d+\))?$")
_MINIATURA = re.compile(r"^thumbnail-\d+-(.*)\.[^.(]+(\(\d+\))?$")
_CONTA = "Drive Account-Level User Metadata.json"
_AUDIO = {".opus", ".m4a", ".mp3", ".aac", ".ogg", ".amr", ".wav", ".caf"}
_LIMITE_FICHA = 16 * 1024 * 1024
_LIMITE_NATIVO = 64 * 1024 * 1024
NATIVOS = {
    ".docx": "Documento Google",
    ".xlsx": "Planilha Google",
    ".pptx": "Apresentação Google",
    ".html": "Projeto do Google Earth",
}
# (ação, verbo no painel, nome do acesso): a ordem é a prioridade de quando um registro traz várias ações
_ACOES = (
    ("upload", "enviou", "enviou"),
    ("create", "criou", "criou"),
    ("edit", "editou", "editou"),
    ("rename", "renomeou", "renomeou"),
    ("move", "moveu", "moveu"),
    ("copy", "copiou", "copiou"),
    ("source_copy", "copiou", "copiou"),
    ("download", "baixou", "baixou"),
    ("view", "abriu", "abriu"),
    ("acl_change", "mudou o compartilhamento", "compartilhou"),
)
_MUDANCAS = {
    "CREATE_DRIVE_ITEM": "criação",
    "UPDATE_DRIVE_ITEM": "atualização",
    "MODIFY_CONTENT": "conteúdo alterado",
    "UPDATE_TITLE": "nome alterado",
    "ADD_PARENT": "pasta alterada",
    "VIEW": "visualização",
    "PROBABLE_FIRST_VIEW": "primeira visualização",
    "ADD_SUBSCRIBER": "acompanhante incluído",
    "MY_DRIVE_RAW_ACL_CHANGED": "permissões alteradas",
    "MY_DRIVE_INHERITED_ACL_CHANGED": "permissões herdadas alteradas",
    "UPDATE_RAW_ACCESS": "permissões alteradas",
}


@dataclass
class ResultadoDrive:
    internos: int = 0  # lidos agora
    pulados: int = 0
    arquivos: int = 0  # itens novos
    repetidos: int = 0
    alterados: int = 0
    versoes: int = 0  # anexos de versões diferentes da atual
    acoes: int = 0  # acessos com IP gravados
    itens: int = 0
    recusados: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class _Membro:
    sha256: str
    tamanho: int
    extensao: str | None = None  # só dos sem extensão no nome: o que o conteúdo é
    md5: str | None = None


def _sem_extensao(nome: str) -> bool:
    ext = PurePosixPath(_COLISAO.sub("", nome)).suffix
    return not ext or " " in ext or len(ext) > 8


def _extensao_pelo_conteudo(dados: bytes) -> str | None:
    if dados.startswith(b"%PDF"):
        return ".pdf"
    if dados.lstrip()[:1] == b"<":
        return ".html"
    if dados.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(dados)) as z:
                nomes = z.namelist()
        except zipfile.BadZipFile:
            return None
        for pasta, ext in (("word/", ".docx"), ("xl/", ".xlsx"), ("ppt/", ".pptx")):
            if any(n.startswith(pasta) for n in nomes):
                return ext
    if dados.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if dados.startswith(b"\x89PNG"):
        return ".png"
    return None


def _ler_membro(
    z: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    ver_conteudo: bool,
    *,
    calcular_md5: bool = False,
) -> _Membro:
    sha, guardado = hashlib.sha256(), []
    md5 = hashlib.md5(usedforsecurity=False) if calcular_md5 else None
    guardar = ver_conteudo and info.file_size <= _LIMITE_NATIVO
    with z.open(info) as f:
        while pedaco := f.read(1 << 20):
            sha.update(pedaco)
            if md5 is not None:
                md5.update(pedaco)
            if guardar:
                guardado.append(pedaco)
    return _Membro(
        sha.hexdigest().upper(),
        info.file_size,
        _extensao_pelo_conteudo(b"".join(guardado)) if guardar else None,
        md5.hexdigest().upper() if md5 is not None else None,
    )


class _Pessoas:
    """ID Google → e-mail, juntando os dicionários de todas as fichas do zip (a atividade traz só o ID)."""

    def __init__(self):
        self.email: dict[int, str] = {}
        self.grupo: dict[int, str] = {}
        self.apagadas: set[int] = set()

    def juntar(self, o) -> None:
        if isinstance(o, dict):
            gaia = o.get("gaia_id")
            if isinstance(gaia, int):
                usuario = o.get("user") if isinstance(o.get("user"), dict) else {}
                if email := usuario.get("email_address"):
                    self.email.setdefault(gaia, email.lower())
                elif o.get("error"):
                    self.apagadas.add(gaia)
                elif email := o.get("email"):
                    self.grupo.setdefault(gaia, email.lower())
            for v in o.values():
                self.juntar(v)
        elif isinstance(o, list):
            for v in o:
                self.juntar(v)

    def nome(self, gaia) -> str | None:
        if gaia is None:
            return None
        return self.email.get(gaia) or self.grupo.get(gaia) or f"conta Google {gaia}"

    def primeiro(self, campo) -> str | None:
        """O e-mail do primeiro usuário de ``{"user_info": [...]}``."""
        lista = [x for x in (campo or {}).get("user_info") or [] if isinstance(x, dict)]
        return self.nome(lista[0].get("gaia_id")) if lista else None


def _quem(permissao: dict, pessoas: _Pessoas) -> str:
    if "anyone" in permissao:
        return "qualquer pessoa com o link"
    if grupo := permissao.get("group"):
        return grupo.get("email") or grupo.get("title") or "um grupo"
    usuario = permissao.get("user") or {}
    desconhecido = usuario.get("unknown_user") or usuario.get("known_user") or {}
    return pessoas.nome(desconhecido.get("gaia_id")) or "alguém"


def _permissao(permissao: dict, pessoas: _Pessoas) -> str:
    papel = permissao.get("role") or ""
    return f"{_quem(permissao, pessoas)} ({PAPEIS.get(papel, papel.lower())})"


def _descrever(acao: str, verbo: str, dados: dict, pessoas: _Pessoas) -> str:
    if acao == "rename" and dados.get("previous_title"):
        return f"{verbo} (antes: {dados['previous_title']})"
    if acao == "move":
        de = ", ".join(p.get("title") or "?" for p in dados.get("removed_parents") or [])
        para = ", ".join(p.get("title") or "?" for p in dados.get("added_parents") or [])
        trecho = " ".join(x for x in (de and f"de {de}", para and f"para {para}") if x)
        return f"{verbo} {trecho}".strip()
    if acao in ("copy", "source_copy"):
        outro = dados.get("source_item" if acao == "copy" else "dest_item") or {}
        if outro.get("title"):
            return f"copiou {'de' if acao == 'copy' else 'para'} {outro['title']}"
    if acao == "acl_change":
        mudanca = dados.get("permission_change") or {}
        partes = []
        for chave, texto in (("added_permissions", "deu acesso a"), ("removed_permissions", "tirou o acesso de")):
            if lista := mudanca.get(chave):
                partes.append(f"{texto} " + ", ".join(_permissao(p, pessoas) for p in lista))
        return "; ".join(partes) or verbo
    return verbo


def atividade(ficha: dict, pessoas: _Pessoas, gaia: int | None) -> list[dict]:
    """Os registros de ``activity_records`` traduzidos, em ordem de horário. Registro só de indexação fica de fora."""
    metadados = ficha.get("lis_metadata") or {}
    saida = []
    for ev in (metadados.get("activity_records") or {}).get("activity_event_records") or []:
        achadas: dict[str, list[str]] = {}
        principal = None
        for chave, verbo, nome in _ACOES:
            for a in ev.get("actions") or []:
                if chave in a:
                    achadas.setdefault(chave, []).append(_descrever(chave, verbo, a[chave] or {}, pessoas))
                    principal = principal or nome
        if not principal:
            continue
        ator = ev.get("actor") or {}
        usuario = ator.get("user") or {}
        autor = (usuario.get("unknown_user") or usuario.get("known_user") or {}).get("gaia_id")
        if autor is not None:
            quem = pessoas.nome(autor)
        elif "anonymous_user" in usuario:
            quem = "usuário anônimo"
        else:
            quem = "sistema do Google" if ator.get("system_event") else "administrador"
        saida.append(
            {
                "data": datas.iso(ev.get("time")),
                "acao": "; ".join(dict.fromkeys(t for textos in achadas.values() for t in textos)),
                "principal": principal,
                "quem": quem,
                "propria": True if autor is not None and autor == gaia else None,
                "ip": ator.get("ip_address"),
            }
        )
    return sorted(saida, key=lambda e: (e["data"] or "", e["acao"], e["ip"] or ""))


def mudancas(ficha: dict, historico: list[dict]) -> list[dict]:
    """Os registros de ``delta_log_records`` que não repetem (no mesmo segundo) um registro de atividade."""
    registrados = {e["data"] for e in historico}
    saida = []
    delta = (ficha.get("lis_metadata") or {}).get("delta_log_records") or {}
    for d in delta.get("item_deltas") or []:
        segundos = (d.get("server_update_time") or {}).get("seconds")
        if not segundos:
            continue
        data = datetime.fromtimestamp(int(segundos), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if data in registrados:
            continue
        pedido = d.get("request_info") or {}
        saida.append(
            {
                "data": data,
                "tipos": [_MUDANCAS.get(t, t) for t in d.get("change_types") or []],
                "ip": pedido.get("ip_address"),
            }
        )
    return sorted(saida, key=lambda e: (e["data"], e["tipos"]))


def compartilhamento(ficha: dict, pessoas: _Pessoas, proprio: str | None) -> dict:
    """Quem tem acesso, pela ACL da ficha: link público, pessoas (com e-mail e papel) e grupos. O dono fica de fora."""
    saida: dict = {}
    pessoas_, grupos = [], []
    for proto in ((ficha.get("lis") or {}).get("raw_acl") or {}).get("protos") or []:
        acl = proto.get("raw_acl") or {}
        nomes = {x.get("key"): x.get("value") for x in acl.get("role_decoder_ring") or []}
        for e in (acl.get("raw_acl") or {}).get("Entries") or []:
            nome = nomes.get(e.get("Role")) or str(e.get("Role"))
            papel = PAPEIS.get(nome, nome.lower())
            escopo = e.get("Scope") or {}
            if escopo.get("AllUsers"):
                saida["link_publico"] = papel
            elif (g := escopo.get("GaiaGroup")) is not None:
                grupos.append({"email": pessoas.nome(g), "papel": papel})
            elif (g := escopo.get("GaiaId")) is not None and nome != "OWNER":
                email = pessoas.email.get(g)
                pessoa = {"email": email or f"conta Google {g}", "papel": papel}
                if g in pessoas.apagadas:
                    pessoa["apagada"] = True
                if email and email == proprio:
                    pessoa["propria"] = True
                pessoas_.append(pessoa)
    if pessoas_:
        saida["pessoas"] = sorted(pessoas_, key=lambda p: (p["email"], p["papel"]))
    if grupos:
        saida["grupos"] = sorted(grupos, key=lambda p: (p["email"] or "", p["papel"]))
    return saida


def _pasta(membro: str) -> str:
    partes = PurePosixPath(membro).parts[:-1]
    return "/".join(partes[1:] if partes[:1] == ("Drive",) else partes)


def _chave_versao(nome: str, fichas: dict) -> tuple[str, str, bool] | None:
    """(membro atual, data da revisão, fixada) se ``nome`` é uma versão de um arquivo que tem ficha."""
    pasta, _, base = nome.rpartition("/")
    if not (m := _VERSAO.match(base)):
        return None
    ext, colisao = m[4] or "", m[5] or ""
    for candidato in (f"{m[1]}{ext}{colisao}", f"{m[1]}{colisao}"):
        atual = f"{pasta}/{candidato}" if pasta else candidato
        if atual in fichas:
            data = m[2].replace("_", ":")
            return atual, data, m[3] == "pinned"
    return None


def _chave_miniatura(nome: str, fichas: dict) -> str | None:
    pasta, _, base = nome.rpartition("/")
    if not (m := _MINIATURA.match(base)):
        return None
    atual = f"{pasta}/{m[1]}{m[2] or ''}" if pasta else f"{m[1]}{m[2] or ''}"
    return atual if atual in fichas else None


class _Interno:
    def __init__(
        self,
        g: GravadorGoogle,
        linha: sqlite3.Row,
        externo_nome: str,
        z: zipfile.ZipFile,
        existentes: dict[str, list[tuple[int, str]]],
        res: ResultadoDrive,
        gaia: int | None,
        *,
        calcular_hashes: bool = False,
    ):
        self.g, self.linha, self.externo_nome, self.z = g, linha, externo_nome, z
        self.existentes, self.res, self.gaia = existentes, res, gaia
        self.calcular_hashes = calcular_hashes
        self.nome = linha["zip_nome"]
        self.pessoas = _Pessoas()
        self.fichas: dict[str, dict] = {}  # membro (ou pasta) → ficha
        self.membros: dict[str, _Membro] = {}
        self.versoes: dict[str, list[tuple[str, str, bool]]] = {}  # atual → (data, membro, fixada)
        self.miniaturas: dict[str, list[str]] = {}
        self.pastas: dict[str, dict] = {}
        self.cont: Counter = Counter()

    def ler(self, tick: Callable[[int], None]) -> None:
        infos = {i.filename: i for i in self.z.infolist() if not i.is_dir()}
        for nome, info in infos.items():
            if nome.rsplit("/", 1)[-1] == _CONTA:
                self.pessoas.juntar(json.loads(self.z.read(info)))
            elif (m := _FICHA.match(nome)) and f"{nome}-info.json" not in infos and info.file_size <= _LIMITE_FICHA:
                try:
                    ficha = json.loads(self.z.read(info).decode("utf-8-sig"))
                except ValueError as e:
                    self.res.avisos.append(f"{self.nome}: ficha {nome} não lida ({e})")
                    continue
                if isinstance(ficha, dict) and "lis" in ficha:
                    self.fichas[m[1] + (m[2] or "")] = ficha
                    self.pessoas.juntar(ficha)
        arquivos_ficha = {n for n in infos if (m := _FICHA.match(n)) and m[1] + (m[2] or "") in self.fichas}
        resto = []
        for nome, info in sorted(infos.items(), key=lambda kv: kv[1].header_offset):
            base = nome.rsplit("/", 1)[-1]
            if nome in arquivos_ficha or base == _CONTA or base.endswith((".ExportSummary.txt", "NoRecords.txt")):
                continue
            resto.append((nome, info))
        feito = 0
        for nome, info in resto:
            base = nome.rsplit("/", 1)[-1]
            self.membros[nome] = _ler_membro(
                self.z, info, nome in self.fichas and _sem_extensao(base), calcular_md5=self.calcular_hashes
            )
            feito += info.file_size
            tick(feito)

    def classificar(self) -> dict[str, str]:
        """Separa versões e miniaturas; devolve nome (ID) → membro dos que sobram sem ficha (imagens embutidas)."""
        soltos: dict[str, str] = {}
        self.sem_ficha: list[str] = []
        for nome in sorted(self.membros):
            if nome in self.fichas:
                continue
            if v := _chave_versao(nome, self.fichas):
                self.versoes.setdefault(v[0], []).append((v[1], nome, v[2]))
            elif atual := _chave_miniatura(nome, self.fichas):
                self.miniaturas.setdefault(atual, []).append(nome)
            else:
                soltos[nome.rsplit("/", 1)[-1]] = nome
                self.sem_ficha.append(nome)
        return soltos

    def gravar(self) -> None:
        soltos = self.classificar()
        usados: set[str] = set()
        for membro in sorted(self.fichas):
            if membro in self.membros:
                self._arquivo(membro, soltos, usados)
            else:
                self._guardar_pasta(membro)
        sobras = [m for m in self.sem_ficha if m.rsplit("/", 1)[-1] not in usados]
        if sobras:
            self.cont["sem_ficha"] += len(sobras)
            self.res.avisos.append(f"{self.nome}: {len(sobras)} arquivos sem ficha, não importados")

    def _guardar_pasta(self, membro: str) -> None:
        ficha = self.fichas[membro]
        historico = atividade(ficha, self.pessoas, self.gaia)
        self.cont["pastas"] += 1
        self.pastas[membro] = {"zip": self.nome, "atividade": historico}

    def _arquivo(self, membro: str, soltos: dict[str, str], usados: set[str]) -> None:
        g, ficha, m = self.g, self.fichas[membro], self.membros[membro]
        lis, meta = ficha.get("lis") or {}, ficha.get("lis_metadata") or {}
        base = membro.rsplit("/", 1)[-1]
        titulo = ficha.get("title") or lis.get("title") or _COLISAO.sub("", base)
        ext = PurePosixPath(_COLISAO.sub("", base)).suffix.lower()
        nativo = None
        if _sem_extensao(base) and m.extensao:
            ext = m.extensao
            if not titulo.lower().endswith(ext):
                titulo += ext
            if rotulo := NATIVOS.get(ext):
                nativo = f"{rotulo} (exportado como {ext})"
        origem = {"arquivo": f"{self.externo_nome} › {self.nome} › {membro}", "tabela": None, "offset": None}

        antes = self.existentes.get(membro, [])
        igual = next((i for i, s in antes if s == m.sha256), None)
        if igual is not None:  # a parte repetida da exportação
            self._outra_origem(igual, origem)
            self.res.repetidos += 1
            self.cont["repetidos"] += 1
            usados.update(n for n in meta.get("image_embedded_names") or [] if n in soltos)
            return
        origem_id = f"{self.nome}:{membro}"
        if antes:
            self.res.alterados += 1
            self.res.avisos.append(f"{self.nome}: {membro} aparece com conteúdo diferente (item próprio)")

        mime = mimetypes.guess_type(f"x{ext}")[0]
        tipo = "audio" if ext in _AUDIO else tipo_anexo(mime, titulo)
        pasta = _pasta(membro)
        conversa = g.conversa(
            f"drive:{pasta}", f"Google Drive › {pasta}" if pasta else "Drive (raiz)", app=APP, tipo="arquivos"
        )
        historico = atividade(ficha, self.pessoas, self.gaia)
        versoes, diferentes = [], []
        for data, nome_versao, fixada in sorted(self.versoes.get(membro, [])):
            mesma = self.membros[nome_versao].sha256 == m.sha256
            versoes.append({"data": datas.iso(data.replace("T", " ")) or data, "fixada": fixada, "igual": mesma})
            self.cont["versoes_iguais" if mesma else "versoes_anexo"] += 1
            if not mesma:
                diferentes.append((data, nome_versao))
        embutidas = [soltos[n] for n in meta.get("image_embedded_names") or [] if n in soltos]
        usados.update(n.rsplit("/", 1)[-1] for n in embutidas)
        miniaturas = sorted(self.miniaturas.get(membro, []))
        if ext != ".html" or not nativo:  # só o Earth: a exportação é um HTML sem o mapa
            self.cont["miniaturas_ignoradas"] += len(miniaturas)
            miniaturas = []
        self.cont["embutidas"] += len(embutidas)

        dono = self.pessoas.primeiro(lis.get("owners"))
        modificado = datas.instante(lis.get("modified"))
        lixeira = bool(lis.get("trashed") or lis.get("is_explicitly_trashed"))
        proprio = g.apple_id
        partilha = compartilhamento(ficha, self.pessoas, proprio)
        outros = [p for p in partilha.get("pessoas") or [] if not p.get("propria")]
        ids = (meta.get("activity_records") or {}).get("activity_event_records") or []
        drive = {
            "caminho": membro,
            "id": next((e["target"]["item_id"]["id"] for e in ids if (e.get("target") or {}).get("item_id")), None),
            "pasta": pasta or None,
            "dono": dono,
            "criador": self.pessoas.primeiro(lis.get("creator_id")),
            "criado": datas.iso(lis.get("creation_date")),
            "modificado": datas.iso(lis.get("modified")),
            "criado_servidor": datas.iso(lis.get("server_creation_date")),
            "modificado_servidor": datas.iso(lis.get("server_modified")),
            "visto": datas.iso(lis.get("viewed_by_me")),
            "compartilhado_comigo": datas.iso(lis.get("shared_with_me")),
            "estrela": True if lis.get("starred") else None,
            "compartilhamento": partilha,
            "compartilhado": True if partilha.get("link_publico") or outros or partilha.get("grupos") else None,
            "ip_envio": next(iter(meta.get("creation_upload_ip_address") or []), None),
            "versoes": versoes,
            "atividade": historico,
            "mudancas": mudancas(ficha, historico),
            "nativo": nativo,
        }
        item = g.item(
            origem_id=origem_id,
            zip_nome=self.nome,
            membro=membro,
            ext=ext.lstrip(".") or None,
            tipo=tipo,
            app=APP,
            conversa_id=conversa,
            nome=titulo,
            texto=None,
            ts=modificado,
            ts_fonte="arquivo_modificado",
            remetente=dono,
            de_titular=None if not dono else int(dono == proprio),
            deleted=int(lixeira),
            estado_origem=ESTADO_LIXEIRA if lixeira else None,
            sha256=m.sha256,
            md5=m.md5,
            tamanho=m.tamanho,
            detalhes={"drive": {k: v for k, v in drive.items() if v not in (None, "", [], {})}, "origem": [origem]},
            contentor=(self.linha["id"], 0, m.tamanho) if tipo == "audio" else None,
            contentor_membro=membro if tipo == "audio" else None,
        )
        self.existentes.setdefault(membro, []).append((item, m.sha256))

        anexos = [(titulo, tipo, mime, membro, "pasta")]
        radical = PurePosixPath(titulo).stem
        for data, nome_versao in diferentes:
            quando = datas.instante(data.replace("T", " ").replace("_", ":"))
            dia = quando.astimezone(g.tz).strftime("%d/%m/%Y %Hh%M") if quando else data
            anexos.append((f"{radical} (versão de {dia}){ext}", tipo, mime, nome_versao, "versao"))
        for n, nome_embutida in enumerate(embutidas, 1):
            anexos.append((f"{radical} (imagem embutida {n})", "imagem", None, nome_embutida, "embutida"))
        for n, nome_mini in enumerate(miniaturas, 1):
            anexos.append((f"{radical} (miniatura {n})", "imagem", None, nome_mini, "miniatura"))
        for seq, (nome_anexo, tipo_a, mime_a, membro_a, vinculo) in enumerate(anexos, 1):
            a = self.membros[membro_a]
            g.anexo_no_membro(
                item,
                seq,
                nome=nome_anexo,
                tipo=tipo_a,
                mime=mime_a,
                tamanho=a.tamanho,
                sha256=a.sha256,
                md5=a.md5,
                membro=membro_a,
                contentor_id=self.linha["id"],
                vinculo=vinculo,
                origem_id=f"{self.nome}:{membro_a}",
            )
        g.limpar_anexos_alem(item, len(anexos))
        self.res.versoes += len(diferentes)
        self.res.arquivos += 1
        self.cont["arquivos"] += 1

    def _outra_origem(self, item_id: int, origem: dict) -> None:
        conn = self.g.conn
        d = json.loads(conn.execute("SELECT detalhes FROM audios WHERE id = ?", (item_id,)).fetchone()[0] or "{}")
        if origem not in d.setdefault("origem", []):
            d["origem"].append(origem)
            conn.execute("UPDATE audios SET detalhes = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), item_id))


def _existentes(conn: sqlite3.Connection, fonte_id: int) -> dict[str, list[tuple[int, str]]]:
    """Caminho no Drive → itens já gravados na fonte (id, SHA-256)."""
    saida: dict[str, list[tuple[int, str]]] = {}
    for r in conn.execute(
        "SELECT id, sha256, json_extract(detalhes, '$.drive.caminho') AS caminho FROM audios "
        "WHERE fonte_id = ? AND app = ? ORDER BY id",
        (fonte_id, APP),
    ):
        if r["caminho"]:
            saida.setdefault(r["caminho"], []).append((r["id"], r["sha256"]))
    return saida


def _acessos(conn: sqlite3.Connection, fonte_id: int, conta_id: int, pastas: dict, res: ResultadoDrive) -> int:
    """Refaz os acessos ``drive`` da fonte pelo que está gravado: cada registro de atividade da própria conta com IP,
    e o IP de envio que não repete um deles. Ações de outras pessoas ficam só no painel do arquivo."""
    zips = dict(conn.execute("SELECT zip_nome, id FROM fonte_arquivos WHERE fonte_id = ?", (fonte_id,)).fetchall())
    registros: list[tuple[str, str, str, int | None, str]] = []  # (data, ip, nome, item, zip)
    for r in conn.execute(
        "SELECT id, container, json_extract(detalhes, '$.drive') AS drive FROM audios "
        "WHERE fonte_id = ? AND app = ? ORDER BY id",
        (fonte_id, APP),
    ):
        d = json.loads(r["drive"] or "{}")
        historico = d.get("atividade") or []
        for e in historico:
            if e.get("ip") and e.get("data") and e.get("propria"):
                registros.append((e["data"], e["ip"], f"Drive: {e['principal']}", r["id"], r["container"]))
        ip, criado = d.get("ip_envio"), d.get("criado")
        if ip and criado:
            quando = datetime.fromisoformat(criado)
            repete = any(
                e.get("ip") == ip
                and e.get("data")
                and abs((datetime.fromisoformat(e["data"]) - quando).total_seconds()) < 120
                for e in historico
            )
            if not repete:
                registros.append((criado, ip, "Drive: enviou", r["id"], r["container"]))
    for caminho in sorted(pastas):
        p = pastas[caminho]
        for e in p["atividade"]:
            if e.get("ip") and e.get("data") and e.get("propria"):
                registros.append((e["data"], e["ip"], f"Drive: {e['principal']}", None, p["zip"]))
    vistos: Counter = Counter()
    linhas = []
    for data, ip, nome, item, zip_nome in registros:
        vistos[(data, ip, nome)] += 1
        epoch = int(datetime.fromisoformat(data).timestamp())
        linhas.append(
            (fonte_id, conta_id, zips.get(zip_nome), data, epoch, "drive", nome, ip, vistos[(data, ip, nome)], item)
        )
    conn.execute("DELETE FROM acessos_conta WHERE fonte_id = ? AND tipo = 'drive'", (fonte_id,))
    conn.executemany(
        "INSERT INTO acessos_conta(fonte_id, conta_id, arquivo_id, ts_utc, ts_epoch, tipo, tipo_original, ip, "
        "ocorrencia, item_id) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
        linhas,
    )
    res.acoes = len(linhas)
    return len(linhas)


def resumo(conn: sqlite3.Connection, fonte_id: int) -> dict | None:
    """Os números do Drive de uma fonte, pelo que está gravado (cartão, relatório e Integridade); ``None`` se não
    houve leitura com arquivos."""
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    lidos = (par.get("drive") or {}).get("lidos") or {}
    soma: Counter = Counter()
    for v in lidos.values():
        soma.update({k: n for k, n in v.items() if isinstance(n, int)})
    r = conn.execute(
        "SELECT count(*), coalesce(sum(json_extract(detalhes, '$.drive.compartilhado')), 0), "
        "coalesce(sum(json_extract(detalhes, '$.drive.compartilhamento.link_publico') IS NOT NULL), 0), "
        "coalesce(sum(deleted), 0), coalesce(sum(json_extract(detalhes, '$.drive.ip_envio') IS NOT NULL), 0), "
        "min(ts_utc), max(ts_utc) FROM audios WHERE fonte_id = ? AND app = ?",
        (fonte_id, APP),
    ).fetchone()
    if not r[0]:
        return None
    acoes = conn.execute(
        "SELECT count(*) FROM acessos_conta WHERE fonte_id = ? AND tipo = 'drive'", (fonte_id,)
    ).fetchone()[0]
    return {
        "arquivos": r[0],
        "compartilhados": r[1],
        "link_publico": r[2],
        "lixeira": r[3],
        "com_ip_envio": r[4],
        "inicio": r[5],
        "fim": r[6],
        "acoes_ip": acoes,
        "pastas": soma["pastas"],
        "versoes_iguais": soma["versoes_iguais"],
        "versoes_anexo": soma["versoes_anexo"],
        "miniaturas_ignoradas": soma["miniaturas_ignoradas"],
        "embutidas": soma["embutidas"],
        "repetidos": soma["repetidos"],
    }


def ler_drive(
    conn: sqlite3.Connection,
    fonte_id: int,
    *,
    pasta_caso: Path,
    tz: ZoneInfo,
    gap_min: int,
    calcular_hashes: bool = False,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> ResultadoDrive:
    """Uma transação por zip interno (cancelar não perde os prontos). ``progresso(feito, total, nome)`` em bytes."""
    fonte = conn.execute("SELECT * FROM fontes WHERE id = ? AND tipo = 'google_telematico'", (fonte_id,)).fetchone()
    if fonte is None:
        raise ValueError(f"A fonte #{fonte_id} não é um retorno do Google.")
    par = json.loads(fonte["parametros"] or "{}")
    res = ResultadoDrive()
    estado = par.get("drive") or {}
    lidos, pastas = estado.get("lidos") or {}, estado.get("pastas") or {}
    pendentes = []
    for r in leitura.internos_conferidos(conn, fonte_id, "Drive", res.recusados):
        if (lidos.get(r["zip_nome"]) or {}).get("sha512") == r["sha512"]:
            res.pulados += 1
        else:
            pendentes.append(r)

    if pendentes:
        conta = par.get("conta") or {}
        g = GravadorGoogle(conn, fonte_id, str(par.get("gaia") or ""), {"apple_id": par.get("email")}, tz)
        g.conta_info = {"ds_id": par.get("gaia"), "nome": conta.get("nome")}
        gaia = int(par["gaia"]) if str(par.get("gaia") or "").isdigit() else None
        total = sum(r["tamanho"] or 0 for r in pendentes)
        feito = 0
        existentes = _existentes(conn, fonte_id)
        for r in pendentes:
            nome = r["zip_nome"]
            externo_nome = conn.execute(
                "SELECT zip_nome FROM fonte_arquivos WHERE id = ?", (r["contentor_pai_id"],)
            ).fetchone()[0]
            conhecidos = {k: list(v) for k, v in existentes.items()}
            try:
                with (
                    transaction(conn),
                    acesso.zip_do_interno(r, pasta_caso) as z,
                ):
                    um = _Interno(g, r, externo_nome, z, existentes, res, gaia, calcular_hashes=calcular_hashes)
                    um.ler(lambda n, base=feito, nome=nome: progresso and progresso(base + n, total, nome))
                    um.gravar()
                    lidos[nome] = {"sha512": r["sha512"]} | {k: um.cont[k] for k in sorted(um.cont)}
                    pastas.update(um.pastas)
                    _guardar(conn, fonte_id, lidos, pastas, res)
            except leitura.ERROS_NO_ZIP as e:
                res.recusados.append(f"{nome}: {e}")
                existentes = conhecidos
                lidos.pop(nome, None)
                g.esquecer_cache()
                feito += r["tamanho"] or 0
                continue
            feito += r["tamanho"] or 0
            res.internos += 1
        with transaction(conn):
            _acessos(conn, fonte_id, g.conta_id(), pastas, res)
            _guardar(conn, fonte_id, lidos, pastas, res)
            fechar_itens(conn, fonte_id, res, gap_min)
    res.recusados = list(dict.fromkeys(res.recusados))
    if log:
        for x in res.recusados:
            log(f"Não lido: {x}", "aviso")
    return res


def _guardar(conn: sqlite3.Connection, fonte_id: int, lidos: dict, pastas: dict, res: ResultadoDrive) -> None:
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    par["drive"] = {
        "em": now_iso(),
        "lidos": {k: lidos[k] for k in sorted(lidos)},
        "pastas": {k: pastas[k] for k in sorted(pastas)},
        "recusados": list(dict.fromkeys(res.recusados)),
    }
    conn.execute(
        "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
        (json.dumps(par, ensure_ascii=False), now_iso(), fonte_id),
    )
