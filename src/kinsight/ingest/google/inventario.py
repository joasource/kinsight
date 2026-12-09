"""Inventário da entrega: as duas camadas de zip, agrupadas por conta e produto, só pelos diretórios centrais.

Os zips internos pequenos são abertos para saber se têm registros ou só ``NoRecords.txt``; os grandes têm."""

from __future__ import annotations

import io
import os
import zipfile
import zlib
from dataclasses import dataclass, field

from kinsight.ingest.google.hashes_pdf import HashesPdf, achar_pdf, ler_pdf
from kinsight.ingest.google.nomes import (
    PRODUTO_FOTOS,
    ROTULOS,
    NomeInterno,
    analisar_externo,
    analisar_interno,
    grupo_do_produto,
)

_PEQUENO = 64 * 1024  # zip interno até este tamanho é aberto na prévia


@dataclass(frozen=True)
class Interno:
    nome: str
    dados: NomeInterno
    externo: str  # nome do zip externo
    tamanho: int  # descomprimido (o tamanho do zip interno)
    comprimido: int
    vazio: bool
    sha512_google: str | None

    @property
    def grupo(self) -> str:
        return grupo_do_produto(self.dados.produto)


@dataclass
class Externo:
    nome: str
    caminho: str
    tamanho: int
    numero: int
    protocolo: str
    internos: list[Interno] = field(default_factory=list)
    so_fotos: bool = False  # só Google Fotos: na etapa 6 pode mudar de lugar
    erro: str | None = None

    @property
    def categoria(self) -> str:
        return "ENTREGA_FOTOS" if self.so_fotos else "ENTREGA"


@dataclass
class ContaGoogle:
    chave: str  # Google Account ID (ou o e-mail, se a entrega não trouxe ID): é uma fonte
    email: str
    gaia: str | None
    android_ids: list[str]
    internos: list[Interno]
    duplicados: set[str]  # nomes cujo conteúdo repete o de outro (mesmo SHA-512 no PDF)

    def por_produto(self) -> list[dict]:
        grupos: dict[str, list[Interno]] = {}
        for i in self.internos:
            grupos.setdefault(i.dados.produto, []).append(i)
        return [
            {
                "produto": p,
                "rotulo": ROTULOS.get(p, p),
                "arquivos": len(v),
                "vazios": sum(i.vazio for i in v),
                "duplicados": sum(i.nome in self.duplicados for i in v),
                "tamanho": sum(i.tamanho for i in v),
            }
            for p, v in sorted(grupos.items())
        ]


@dataclass
class Inventario:
    pasta: str
    externos: list[Externo]
    contas: dict[str, ContaGoogle]
    pdf: str | None
    hashes: HashesPdf | None
    sem_hash: list[str]  # arquivos da entrega que o PDF não lista
    nao_entregues: list[str]  # arquivos do PDF que não estão na entrega
    ignorados: list[str]
    avisos: list[str]


def _vazio(z: zipfile.ZipFile, info: zipfile.ZipInfo) -> bool:
    if info.file_size > _PEQUENO or not info.filename.lower().endswith(".zip"):
        return False
    with zipfile.ZipFile(io.BytesIO(z.read(info))) as dentro:
        return any(n.rsplit("/", 1)[-1].endswith("NoRecords.txt") for n in dentro.namelist())


def varrer(pasta: str | os.PathLike, contas: list[str] | None = None) -> Inventario:
    """``contas``: e-mails a considerar (vazio: todas). A ordem de tudo é determinística."""
    pasta = os.fspath(pasta)
    quer = {c.lower() for c in contas or []}
    externos: list[Externo] = []
    ignorados: list[str] = []
    avisos: list[str] = []
    for nome in sorted(os.listdir(pasta)):
        caminho = os.path.join(pasta, nome)
        n = analisar_externo(nome)
        if not n or not os.path.isfile(caminho):
            if nome.lower().endswith(".zip"):
                ignorados.append(nome)
            continue
        externos.append(Externo(nome, caminho, os.path.getsize(caminho), n.numero, n.protocolo))
    externos.sort(key=lambda e: (e.protocolo, e.numero, e.nome))

    pdf = achar_pdf(pasta) if externos else None
    hashes = None
    if pdf:
        try:
            hashes = ler_pdf(pdf)
        except (OSError, RuntimeError) as e:
            avisos.append(str(e))
    elif externos:
        avisos.append("Sem o PDF de hashes na pasta: os zips internos não serão conferidos com o Google.")

    todos: set[str] = set()
    sem_hash: list[str] = []
    for e in externos:
        try:
            with zipfile.ZipFile(e.caminho) as z:
                for info in sorted(z.infolist(), key=lambda i: i.filename):
                    if info.is_dir():
                        continue
                    todos.add(info.filename)
                    d = analisar_interno(info.filename)
                    if not d:
                        ignorados.append(f"{e.nome}: {info.filename}")
                        continue
                    sha = hashes.de(info.filename) if hashes else None
                    if hashes and not sha:
                        sem_hash.append(info.filename)
                    e.internos.append(
                        Interno(info.filename, d, e.nome, info.file_size, info.compress_size, _vazio(z, info), sha)
                    )
        except (zipfile.BadZipFile, OSError, EOFError, ValueError, NotImplementedError, zlib.error) as erro:
            e.erro = str(erro)
            e.internos = []
            avisos.append(f"{e.nome}: zip ilegível ({erro})")
        e.so_fotos = bool(e.internos) and all(i.dados.produto == PRODUTO_FOTOS for i in e.internos)

    nao_entregues = []
    if hashes:
        nao_entregues = [n for n in hashes.sem_arquivo(todos) if analisar_interno(n)]
        if hashes.ilegiveis:
            avisos.append(f"{hashes.ilegiveis} hashes do PDF não puderam ser lidos.")
        if nao_entregues:
            avisos.append(f"O PDF de hashes lista {len(nao_entregues)} arquivos que não estão na pasta.")
        if sem_hash:
            avisos.append(f"{len(sem_hash)} arquivos da entrega não estão no PDF de hashes.")

    resultado = _contas(externos, quer, avisos)
    return Inventario(pasta, externos, resultado, pdf, hashes, sorted(sem_hash), nao_entregues, ignorados, avisos)


def _contas(externos: list[Externo], quer: set[str], avisos: list[str]) -> dict[str, ContaGoogle]:
    """Uma conta por Google Account ID: o mesmo e-mail pode ter duas (conta apagada e recriada). O que não traz o ID
    da conta (aparelhos Android, arquivos soltos) fica na conta do e-mail com mais registros."""
    por_email: dict[str, list[Interno]] = {}
    for e in externos:
        for i in e.internos:
            por_email.setdefault(i.dados.email, []).append(i)
    resultado: dict[str, ContaGoogle] = {}
    for email, todos in sorted(por_email.items()):
        por_gaia: dict[str, list[Interno]] = {}
        sem_gaia: list[Interno] = []
        for i in todos:
            if i.dados.codigo and not i.dados.aparelho:
                por_gaia.setdefault(i.dados.codigo, []).append(i)
            else:
                sem_gaia.append(i)
        if len(por_gaia) > 1:
            avisos.append(f"{email}: {len(por_gaia)} contas Google com este e-mail (IDs diferentes), uma fonte cada.")
        principal = min(por_gaia, key=lambda g: (-sum(not i.vazio for i in por_gaia[g]), g), default=None)
        grupos = por_gaia or {None: []}
        for gaia, internos in sorted(grupos.items(), key=lambda kv: kv[0] or ""):
            internos = internos + (sem_gaia if gaia == principal else [])
            chave = gaia or email
            if quer and email not in quer and chave not in quer:
                continue
            internos.sort(key=lambda i: (i.nome, i.externo))
            androids = sorted({i.dados.codigo for i in internos if i.dados.codigo and i.dados.aparelho})
            vistos: set[str] = set()
            duplicados = set()
            for i in internos:
                if i.sha512_google and not i.vazio:
                    if i.sha512_google in vistos:
                        duplicados.add(i.nome)
                    vistos.add(i.sha512_google)
            resultado[chave] = ContaGoogle(chave, email, gaia, androids, internos, duplicados)
    return resultado
