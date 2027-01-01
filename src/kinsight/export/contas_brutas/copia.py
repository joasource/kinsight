"""Grava o zip de uma conta: cada arquivo do provedor é gravado **sem mexer num byte**, sem nova compressão, com o
mesmo nome e a mesma data. No Google ele é tirado do zip externo (o SHA-512 continua batendo com o PDF); na Apple é o
próprio zip entregue, conferido com o SHA-256 da importação, porque a Apple não manda lista de hashes.

O zip é montado em ``.parcial`` e só ganha o nome final completo: cancelamento ou disco cheio não deixam um zip que
pareça pronto."""

from __future__ import annotations

import hashlib
import json
import os
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

from kinsight.db import now_iso
from kinsight.export.contas_brutas.contas import ContaBruta, Peca
from kinsight.versao import VERSAO_COMPLETA

_BLOCO = 1024 * 1024
_COLUNAS = (
    "arquivo",
    "zip_externo",
    "zip_externo_sha256",
    "tamanho",
    "sha256",
    "sha512",
    "sha512_google",
    "conferencia",
)
_COLUNAS_APPLE = ("arquivo", "categoria", "tamanho", "sha256", "sha512", "sha256_importacao", "conferencia")
_DIVERGE = ("NÃO CONFERE", "DIFERE DA IMPORTAÇÃO")
_SEM_HASH = ("sem hash no PDF", "sem hash de referência")

Progresso = Callable[[int], None]  # bytes lidos até agora


def nome_do_zip(conta: ContaBruta) -> str:
    if conta.alvo:  # o nome que a própria Apple dá à pasta da conta
        base = f"{conta.email}-{conta.alvo}" if "@" in conta.email else f"apple-{conta.alvo}"
    else:
        base = f"{conta.email}-{conta.gaia}" if conta.gaia else conta.email
        if conta.entrega > 1:
            base += f"-entrega{conta.entrega}"
    return "".join(c if c.isalnum() or c in "@._-+" else "_" for c in base) + ".zip"


def total_a_ler(contas: list[ContaBruta]) -> int:
    """Bytes que a exportação vai ler: os arquivos das contas e, no Google, os zips externos ainda sem SHA-256."""
    sem_sha = {p.externo for c in contas if not c.alvo for p in c.pecas if not p.externo_sha256}
    return sum(c.bytes for c in contas) + sum(os.path.getsize(e) for e in sem_sha)


def _info(nome: str, data: tuple) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(nome, date_time=data)
    zi.compress_type = zipfile.ZIP_STORED
    zi.external_attr = 0o600 << 16
    return zi


def _conferencia(peca: Peca, sha512: str) -> str:
    if peca.sha512_importacao and sha512 != peca.sha512_importacao:
        return "DIFERE DA IMPORTAÇÃO"
    if not peca.sha512_google:
        return "sem hash no PDF"
    return "confere" if sha512 == peca.sha512_google else "NÃO CONFERE"


class _Leitura:
    """Conta os bytes lidos e guarda o SHA-256 de cada zip externo (um por exportação, mesmo com várias contas)."""

    def __init__(self, progresso: Progresso | None):
        self.lido = 0
        self.progresso = progresso
        self.externos: dict[str, str] = {}

    def blocos(self, f):
        while bloco := f.read(_BLOCO):
            self.lido += len(bloco)
            if self.progresso:
                self.progresso(self.lido)
            yield bloco

    def sha_externo(self, peca: Peca) -> str:
        if peca.externo_sha256:
            return peca.externo_sha256
        if peca.externo not in self.externos:
            h = hashlib.sha256()
            with open(peca.externo, "rb") as f:
                for bloco in self.blocos(f):
                    h.update(bloco)
            self.externos[peca.externo] = h.hexdigest()
        return self.externos[peca.externo]


def _hashes(f, leitura: _Leitura, saida=None) -> tuple[str, str]:
    h256, h512 = hashlib.sha256(), hashlib.sha512()
    for bloco in leitura.blocos(f):
        h256.update(bloco)
        h512.update(bloco)
        if saida:
            saida.write(bloco)
    return h256.hexdigest(), h512.hexdigest()


def _copiar_zips_apple(zf: zipfile.ZipFile, conta: ContaBruta, leitura: _Leitura) -> list[dict]:
    linhas = []
    for p in conta.pecas:
        data = time.gmtime(os.path.getmtime(p.externo))[:6]  # UTC: o mesmo hash em qualquer máquina
        with open(p.externo, "rb") as f, zf.open(_info(p.membro, data), "w", force_zip64=True) as saida:
            sha256, sha512 = _hashes(f, leitura, saida)
        if not p.sha256_importacao:
            conferencia = "sem hash de referência"
        else:
            conferencia = "confere com a importação" if sha256 == p.sha256_importacao else "DIFERE DA IMPORTAÇÃO"
        linhas.append(
            {
                "arquivo": p.membro,
                "categoria": p.categoria,
                "tamanho": p.tamanho,
                "sha256": sha256,
                "sha512": sha512,
                "sha256_importacao": p.sha256_importacao,
                "conferencia": conferencia,
            }
        )
    return linhas


def _copiar_conta(zf: zipfile.ZipFile, conta: ContaBruta, leitura: _Leitura) -> list[dict]:
    linhas: list[dict] = []
    gravados: dict[str, str] = {}  # nome no zip de saída → SHA-512
    abertos: dict[str, zipfile.ZipFile] = {}
    try:
        for p in conta.pecas:
            z = abertos.get(p.externo) or abertos.setdefault(p.externo, zipfile.ZipFile(p.externo))
            info = z.getinfo(p.membro)
            externo = os.path.basename(p.externo)
            destino = p.membro
            if destino in gravados:
                # mesmo nome em dois externos: conteúdo igual entra uma vez só; diferente, numa pasta do externo
                with z.open(info) as f:
                    sha256, sha512 = _hashes(f, leitura)
                if sha512 != gravados[destino]:
                    destino = f"{externo}/{p.membro}"
            if destino not in gravados:
                with z.open(info) as f, zf.open(_info(destino, info.date_time), "w", force_zip64=True) as saida:
                    sha256, sha512 = _hashes(f, leitura, saida)
                gravados[destino] = sha512
            linhas.append(
                {
                    "arquivo": destino,
                    "zip_externo": externo,
                    "zip_externo_sha256": leitura.sha_externo(p),
                    "tamanho": info.file_size,
                    "sha256": sha256,
                    "sha512": sha512,
                    "sha512_google": p.sha512_google,
                    "conferencia": _conferencia(p, sha512),
                }
            )
    finally:
        for z in abertos.values():
            z.close()
    return linhas


def _manifestos(conta: ContaBruta, linhas: list[dict], gerado_em: str, usuario: str | None) -> dict[str, bytes]:
    if conta.alvo:
        colunas = _COLUNAS_APPLE
        identificacao = {"apple_id": conta.email if "@" in conta.email else None, "alvo": conta.alvo}
    else:
        colunas = _COLUNAS
        identificacao = {"email": conta.email, "google_account_id": conta.gaia, "pdf_hashes_sha256": conta.pdf_sha256}
    cabecalho = {
        "provedor": conta.provedor,
        **identificacao,
        "gerado_em": gerado_em,
        "gerado_por": usuario,
        "kinsight": VERSAO_COMPLETA,
    }
    tsv = ["\t".join(colunas)] + ["\t".join(str(ln[c] or "") for c in colunas) for ln in linhas]
    return {
        "MANIFESTO.tsv": ("\n".join(tsv) + "\n").encode(),
        "manifesto.json": json.dumps(cabecalho | {"arquivos": linhas}, ensure_ascii=False, indent=2).encode(),
    }


def exportar(
    contas: list[ContaBruta],
    destino: Path,
    *,
    usuario: str | None = None,
    progresso: Progresso | None = None,
    agora: str | None = None,
) -> list[dict]:
    """Um zip por conta em ``destino``, cada um com ``<nome>.zip.sha256`` ao lado. Nunca sobrescreve."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    gerado_em = agora or now_iso()
    data = tuple(
        int(x) for x in (gerado_em[:4], gerado_em[5:7], gerado_em[8:10], gerado_em[11:13], gerado_em[14:16], 0)
    )
    nomes = [nome_do_zip(c) for c in contas]
    if repetidos := sorted({n for n in nomes if nomes.count(n) > 1}):
        # o segundo gravaria por cima do primeiro
        raise ValueError(f"Contas escolhidas dariam o mesmo arquivo ({', '.join(repetidos)}): exporte uma por vez.")
    for c in contas:
        if (destino / nome_do_zip(c)).exists():
            raise ValueError(f"Já existe {destino / nome_do_zip(c)}: escolha outra pasta de destino.")
    leitura = _Leitura(progresso)
    resultado = []
    for conta in contas:
        final = destino / nome_do_zip(conta)
        parcial = final.with_name(final.name + ".parcial")
        try:
            with zipfile.ZipFile(parcial, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
                linhas = (_copiar_zips_apple if conta.alvo else _copiar_conta)(zf, conta, leitura)
                for nome, dados in _manifestos(conta, linhas, gerado_em, usuario).items():
                    zf.writestr(_info(nome, data), dados)
            with open(parcial, "rb") as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
            parcial.replace(final)
        finally:
            parcial.unlink(missing_ok=True)
        final.with_name(final.name + ".sha256").write_text(f"{sha}  {final.name}\n", encoding="utf-8")
        resultado.append(
            {
                "chave": conta.chave,
                "email": conta.email,
                "arquivo": str(final),
                "sha256": sha,
                "tamanho": final.stat().st_size,
                "arquivos": len(linhas),
                "nao_conferem": sorted({ln["arquivo"] for ln in linhas if ln["conferencia"] in _DIVERGE}),
                "sem_hash": sum(ln["conferencia"] in _SEM_HASH for ln in linhas),
            }
        )
    return resultado
