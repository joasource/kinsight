"""Lê o original dos e-mails importados antes da v44, para completar Cco, In-Reply-To e References (e o ponteiro dos
e-mails da Apple sem anexo). Só usa o que lê se o SHA-256 confere com o do item."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sqlite3
import zipfile
from collections.abc import Callable

from kinsight.anexos_io import referencia
from kinsight.db import transaction
from kinsight.emails.fios import montar_fios
from kinsight.emails.indice import SQL_FALTA_LER
from kinsight.ingest.apple.itens.formatos import ler_encadeamento
from kinsight.ingest.apple.zips import ler_zip

_LOTE = 500
_ERROS = (OSError, zipfile.BadZipFile, KeyError)


def contar(conn: sqlite3.Connection) -> dict:
    r = conn.execute(
        f"SELECT count(*), coalesce(sum({SQL_FALTA_LER}), 0), coalesce(sum(e.so_cabecalho), 0) "
        "FROM emails e JOIN audios a ON a.id = e.item_id"
    ).fetchone()
    return {"emails": r[0], "a_ler": r[1], "so_cabecalho": r[2]}


class _Apple:
    """Cada zip da Apple aberto uma vez só: reabrir a cada e-mail relia o diretório central."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self._zips: dict[tuple[int, str], tuple] = {}

    def ler(self, item_id: int) -> tuple[bytes, tuple | None]:
        """Os bytes e o ponteiro (zip, deslocamento, tamanho), que só se grava depois de o SHA-256 conferir."""
        a = self.conn.execute("SELECT fonte_id, container, path FROM audios WHERE id = ?", (item_id,)).fetchone()
        chave = (a["fonte_id"], a["container"])
        if chave not in self._zips:
            z = self.conn.execute(
                "SELECT id, zip_caminho FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", chave
            ).fetchone()
            if z is None:
                raise KeyError(a["container"])
            membros = {m.nome: m for m in ler_zip(z["zip_caminho"], com_deslocamento=True)}
            self._zips[chave] = (z["id"], zipfile.ZipFile(z["zip_caminho"]), membros)
        zip_id, zf, membros = self._zips[chave]
        m = membros[a["path"]]
        ponteiro = (zip_id, m.deslocamento, m.tamanho) if m.stored and m.deslocamento is not None else None
        return zf.read(m.nome_bruto), ponteiro

    def fechar(self) -> None:
        for _id, zf, _membros in self._zips.values():
            zf.close()
        self._zips = {}


class _Mbox:
    """O mbox aberto uma vez e percorrido em ordem de deslocamento (reabrir a cada e-mail relê o índice)."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.contentor: int | None = None
        self.arquivo = None

    def ler(self, item_id: int, contentor: int, deslocamento: int, tamanho: int) -> bytes:
        if contentor != self.contentor:
            self.fechar()
            origem = referencia(self.conn, item_id, "emails")
            self.arquivo = dataclasses.replace(origem, offset=0, tamanho=1 << 62, sha256_fatia=None).abrir()
            self.contentor = contentor
        self.arquivo.seek(deslocamento)
        partes, falta = [], tamanho
        while falta and (b := self.arquivo.read(falta)):
            partes.append(b)
            falta -= len(b)
        return b"".join(partes)

    def fechar(self) -> None:
        if self.arquivo is not None:
            self.arquivo.close()
        self.arquivo = self.contentor = None


def completar(conn: sqlite3.Connection, progresso: Callable[[int], None] | None = None) -> dict:
    pendentes = conn.execute(
        "SELECT e.item_id, e.contentor_id, e.contentor_offset, e.contentor_tamanho, a.origem, a.sha256 "
        f"FROM emails e JOIN audios a ON a.id = e.item_id WHERE {SQL_FALTA_LER} "
        "ORDER BY e.contentor_id, e.contentor_offset, e.item_id"
    ).fetchall()
    res = {"lidos": 0, "divergentes": 0, "indisponiveis": 0}
    apple, mbox = _Apple(conn), _Mbox(conn)
    try:
        for inicio in range(0, len(pendentes), _LOTE):
            with transaction(conn):
                for n, r in enumerate(pendentes[inicio : inicio + _LOTE], inicio + 1):
                    ponteiro = None
                    try:
                        if r["origem"] != "google":
                            dados, ponteiro = apple.ler(r["item_id"])
                        elif r["contentor_id"] is not None:
                            dados = mbox.ler(
                                r["item_id"], r["contentor_id"], r["contentor_offset"], r["contentor_tamanho"]
                            )
                        else:
                            raise KeyError("sem o intervalo no mbox")
                    except _ERROS:
                        mbox.fechar()
                        res["indisponiveis"] += 1
                        dados = None
                    if dados is not None:
                        if hashlib.sha256(dados).hexdigest().upper() != (r["sha256"] or "").upper():
                            res["divergentes"] += 1
                        else:
                            em = ler_encadeamento(dados)
                            conn.execute(
                                "UPDATE emails SET cco = ?, in_reply_to = ?, refs = ?, cabecalhos_lidos = 1 "
                                "WHERE item_id = ?",
                                (
                                    json.dumps(em.cco) if em.cco else None,
                                    em.in_reply_to,
                                    json.dumps(em.references) if em.references else None,
                                    r["item_id"],
                                ),
                            )
                            if ponteiro:  # o só cabeçalho não tem original a apontar
                                conn.execute(
                                    "UPDATE emails SET contentor_id = ?, contentor_offset = ?, contentor_tamanho = ? "
                                    "WHERE item_id = ? AND so_cabecalho = 0",
                                    (*ponteiro, r["item_id"]),
                                )
                            res["lidos"] += 1
                    if progresso:
                        progresso(n)
    finally:
        mbox.fechar()
        apple.fechar()
        # também ao cancelar: o que já foi lido entra nos fios
        with transaction(conn):
            res["fios_mudados"] = montar_fios(conn)
    return res
