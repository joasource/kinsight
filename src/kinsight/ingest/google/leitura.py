"""Abre os zips internos pequenos do retorno do Google: o membro inteiro do zip externo, na memória, conferido de novo.

Nada se lê de um arquivo cujo SHA-512 não seja o cadastrado (ou, se ainda não foi calculado, o do PDF do Google).
Os grandes (e-mail, fotos, Drive) são lidos no lugar pelo índice de acesso (``acesso.py``), nas etapas seguintes."""

from __future__ import annotations

import hashlib
import io
import os
import sqlite3
import zipfile
import zlib
from collections.abc import Callable

from kinsight.ingest.google import acesso
from kinsight.ingest.google.nomes import analisar_interno

LIMITE = 64 * 1024 * 1024
ERROS = (OSError, zipfile.BadZipFile, KeyError, EOFError, NotImplementedError, zlib.error, acesso.FluxoCorrompido)
# Ao percorrer um zip interno inteiro, também o dado que não se interpreta (posição negativa, texto inválido)
ERROS_NO_ZIP = (*ERROS, ValueError)


def internos_conferidos(
    conn: sqlite3.Connection, fonte_id: int, categoria: str, recusados: list[str], recurso: str | None = None
) -> list[sqlite3.Row]:
    """Zips internos de um produto já conferidos (o grupo foi importado), a parte principal antes da repetida. O que
    diverge do PDF do Google entra em ``recusados`` e não é lido."""
    saida = []
    for r in conn.execute(
        "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND categoria = ? AND contentor_pai_id IS NOT NULL",
        (fonte_id, categoria),
    ):
        d = analisar_interno(r["zip_nome"])
        if not d or (recurso and d.recurso != recurso) or not r["sha512"]:
            continue
        if r["sha512_google"] and r["sha512"] != r["sha512_google"]:
            recusados.append(f"{r['zip_nome']}: SHA-512 diferente do PDF do Google")
            continue
        saida.append(r)
    return sorted(saida, key=lambda r: r["zip_nome"].removesuffix(".zip"))


class Recusado(Exception):
    pass


def membros(linha: sqlite3.Row, quer: Callable[[str], bool] | None = None) -> list[tuple[str, bytes]]:
    """``(membro, bytes)`` do zip interno da linha de ``fonte_arquivos``, em ordem de nome. Arquivo solto (CSV do
    Waze) volta como um membro só, com o próprio nome. Com ``quer``, só os membros pedidos são abertos (e só eles contam
    para o limite de tamanho)."""
    nome = linha["zip_nome"]
    esperado = linha["sha512"] or linha["sha512_google"]
    if linha["sha512"] and linha["sha512_google"] and linha["sha512"] != linha["sha512_google"]:
        raise Recusado(f"{nome}: SHA-512 diferente do PDF do Google")
    if not esperado:
        raise Recusado(f"{nome}: sem SHA-512 cadastrado nem no PDF (rode a importação até o fim)")
    if (linha["tamanho"] or 0) > LIMITE:
        raise Recusado(f"{nome}: grande demais para esta leitura ({linha['tamanho']} bytes)")
    if not os.path.isfile(linha["zip_caminho"]):
        raise Recusado(f"{nome}: o zip externo está ausente ({linha['zip_caminho']})")
    try:
        with zipfile.ZipFile(linha["zip_caminho"]) as externo:
            info = externo.getinfo(nome)
            if info.file_size > LIMITE:
                raise Recusado(f"{nome}: grande demais para esta leitura ({info.file_size} bytes)")
            dados = externo.read(info)
        if hashlib.sha512(dados).hexdigest() != esperado:
            raise Recusado(f"{nome}: SHA-512 diferente do cadastrado (zip alterado, não lido)")
        if not nome.lower().endswith(".zip"):
            return [(nome, dados)]
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            saida = []
            for i in sorted(z.infolist(), key=lambda i: i.filename):
                if i.is_dir() or (quer and not quer(i.filename)):
                    continue
                if i.file_size > LIMITE:
                    raise Recusado(f"{nome}: {i.filename} grande demais")
                saida.append((i.filename, z.read(i)))
            return saida
    except (zipfile.BadZipFile, KeyError, OSError, EOFError, NotImplementedError, zlib.error) as e:
        raise Recusado(f"{nome}: ilegível ({e})") from e
