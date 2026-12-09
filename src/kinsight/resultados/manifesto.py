"""Ler e conferir o pacote: o manifesto (formato, esquema, SHA-256 de cada arquivo) e as linhas de um domínio."""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Iterator
from pathlib import Path

from kinsight.db import SCHEMA_VERSION
from kinsight.resultados.base import BLOCO, FORMATO


def _validar_estrutura(m: dict, nomes: set[str]) -> None:
    """O que o resto do código lê do manifesto sem conferir: ``arquivos`` (nome -> sha256 e linhas, todos dentro do
    .zip) e ``fontes`` (cada uma com sha256). Pacote vem de fora; um manifesto torto virava KeyError/AttributeError
    (500 na API, traceback na CLI) em vez de uma recusa com motivo."""
    arquivos, fontes = m.get("arquivos"), m.get("fontes")
    if not isinstance(arquivos, dict):
        raise ValueError("Pacote de resultados inválido: o manifesto não lista os arquivos ('arquivos').")
    if not isinstance(fontes, list):
        raise ValueError("Pacote de resultados inválido: o manifesto não lista as fontes ('fontes').")
    for nome, info in arquivos.items():
        if nome not in nomes:
            raise ValueError(f"Pacote de resultados inválido: o manifesto lista {nome}, que não está no .zip.")
        if not isinstance(info, dict) or not isinstance(info.get("sha256"), str):
            raise ValueError(f"Pacote de resultados inválido: o manifesto não traz o SHA-256 de {nome}.")
        if nome.endswith(".jsonl") and not isinstance(info.get("linhas"), int):  # recorte de rosto não tem
            raise ValueError(f"Pacote de resultados inválido: o manifesto não traz o total de linhas de {nome}.")
    for f in fontes:
        if not isinstance(f, dict) or not isinstance(f.get("sha256"), str):
            raise ValueError("Pacote de resultados inválido: uma fonte do manifesto não traz o SHA-256.")


def ler_manifesto(arquivo: str | Path, *, conferir: bool = True) -> dict:
    """Manifesto do pacote; com ``conferir``, relê cada arquivo e compara o SHA-256 (ValueError se divergir)."""
    try:
        zf = zipfile.ZipFile(arquivo)
    except (zipfile.BadZipFile, OSError) as e:
        raise ValueError(f"Não é um pacote de resultados válido: {e}") from e
    with zf:
        try:
            m = json.loads(zf.read("manifesto.json"))
        except (KeyError, ValueError) as e:
            raise ValueError("O .zip não tem manifesto.json: não é um pacote de resultados do kinsight.") from e
        if not isinstance(m, dict):
            raise ValueError("Pacote de resultados inválido: o manifesto.json não é um objeto.")
        if m.get("formato") != FORMATO:
            raise ValueError(f"Formato de pacote não suportado: {m.get('formato')}.")
        if (m.get("schema") or 0) > SCHEMA_VERSION:
            raise ValueError(
                f"O pacote foi gerado por um kinsight mais novo (esquema v{m['schema']}; este é o v{SCHEMA_VERSION}). "
                "Atualize este computador antes de importar."
            )
        _validar_estrutura(m, set(zf.namelist()))
        if conferir:
            for nome, info in m["arquivos"].items():
                h = hashlib.sha256()
                with zf.open(nome) as f:
                    while b := f.read(BLOCO):
                        h.update(b)
                if h.hexdigest() != info["sha256"]:
                    raise ValueError(f"SHA-256 não confere: {nome}. O pacote está corrompido ou foi alterado.")
    return m


def _ler_jsonl(arquivo: str | Path, nome: str) -> Iterator[dict]:
    with zipfile.ZipFile(arquivo) as zf, zf.open(nome) as f:
        for linha in f:
            if linha.strip():
                yield json.loads(linha)
