"""Itens do retorno da Apple (etapa 3): e-mail, notas, calendário, contatos e convites do FaceTime, lidos dos zips.

Só zips pequenos (alguns MB) e só depois de conferidos: o tamanho e o SHA-256 recalculado precisam bater com o
cadastro de ``fonte_arquivos``; zip que mudou é recusado e nada dele é gravado."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable
from functools import partial
from zoneinfo import ZoneInfo

from kinsight.db import now_iso, transaction
from kinsight.emails import montar_fios
from kinsight.hashes import sha256_hex
from kinsight.ingest import atualizar_ocorrencias, calcular_sessoes
from kinsight.ingest.apple.zips import ZipIlegivel, _abrir
from kinsight.nomes import atualizar_nomes

from .backup_icloud import BACKUP, ler_backup
from .categorias import (
    Contexto,
    ResultadoItens,
    ler_calendarios,
    ler_contatos,
    ler_emails,
    ler_facetime,
    ler_notas,
)
from .drive import DRIVE, ler_drive
from .formatos import ler_email, ler_eventos, ler_vcards  # noqa: F401  (reexportados para os testes)
from .fotos import ler_fotos
from .gravador import GravadorApple

CATEGORIAS_LIDAS = ("ACCOUNT", "CONTACTS", "MAIL", "MAILHEADER", "NOTES", "CALENDARS", "FACETIME-LOG")
FOTOS = "CLOUDPHOTOLIBRARY"  # lida à parte (zips de GB, SHA-256 numa passada só): ver fotos.py
LIMITE_ZIP = 512 * 1024 * 1024  # as categorias lidas têm de alguns KB a dezenas de MB; acima disso não é o esperado


def _recusa(z: sqlite3.Row) -> str | None:
    """Motivo para não ler o zip, ou ``None`` se ele é o que foi cadastrado."""
    try:
        tam = os.path.getsize(z["zip_caminho"])
    except OSError:
        return f"{z['zip_nome']}: arquivo ausente ({z['zip_caminho']})"
    if tam != z["tamanho"]:
        return f"{z['zip_nome']}: tamanho {tam} ≠ cadastrado {z['tamanho']} (zip alterado, não lido)"
    if tam > LIMITE_ZIP:
        return f"{z['zip_nome']}: grande demais para esta leitura ({tam} bytes)"
    if not z["sha256"]:
        return f"{z['zip_nome']}: sem SHA-256 cadastrado (rode a importação até o fim)"
    if sha256_hex(z["zip_caminho"]) != z["sha256"]:
        return f"{z['zip_nome']}: SHA-256 diferente do cadastrado (zip alterado, não lido)"
    return None


def ler_itens(conn: sqlite3.Connection, fonte_id: int, *, gap_min: int, **kw) -> ResultadoItens:
    """Lê todas as categorias da fonte e fecha UMA vez no fim. O fechamento (ocorrências, sessões e nomes) varre o
    caso inteiro; feito após cada categoria, uma fonte com uma nota só levava minutos num caso grande. O
    ``finally`` garante o fechamento do que já foi gravado se uma etapa posterior falhar ou for cancelada."""
    res = ResultadoItens()
    try:
        return _ler_tudo(conn, fonte_id, gap_min=gap_min, _res=res, **kw)
    finally:
        with transaction(conn):
            fechar_itens(conn, fonte_id, res, gap_min)


def _ler_tudo(
    conn: sqlite3.Connection,
    fonte_id: int,
    *,
    tz: ZoneInfo,
    gap_min: int,
    fotos: bool = True,
    drive: bool = True,
    whatsapp: bool = True,
    miniaturas: bool = True,
    backup: bool = True,
    backup_documentos: bool = True,
    backup_miniaturas: bool = False,
    telefone_whatsapp: str | None = None,
    pequenas: bool = True,
    registrar_sha: bool = False,
    calcular_hashes: bool = True,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
    _res: ResultadoItens | None = None,
) -> ResultadoItens:
    """Lê os itens da fonte ``apple_telematico`` e os grava numa transação (cancelar desfaz tudo; rodar de novo
    atualiza pelo ``origem_id``, sem duplicar). Não faz cruzamento entre fontes: quem chama decide."""
    res = _res if _res is not None else ResultadoItens()
    fonte = conn.execute("SELECT * FROM fontes WHERE id = ? AND tipo = 'apple_telematico'", (fonte_id,)).fetchone()
    if fonte is None:
        raise ValueError(f"A fonte #{fonte_id} não é um retorno da Apple.")
    par = json.loads(fonte["parametros"] or "{}")
    marcas = ",".join("?" * len(CATEGORIAS_LIDAS))
    zips = list(
        conn.execute(
            f"SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND categoria IN ({marcas}) "
            "ORDER BY categoria, parte, zip_nome",
            (fonte_id, *CATEGORIAS_LIDAS),
        )
    )
    tem_mail = any(z["categoria"] == "MAIL" for z in zips)
    if not pequenas:  # leitura só de um grupo grande (importado depois)
        zips = []
    zips = [z for z in zips if z["categoria"] not in ("ACCOUNT",) and not (z["categoria"] == "MAILHEADER" and tem_mail)]
    g = GravadorApple(conn, fonte_id, str(par.get("alvo") or ""), par.get("conta") or {}, tz)
    with transaction(conn):
        for n, z in enumerate(zips):
            if progresso:
                progresso(n, len(zips), z["zip_nome"])
            motivo = _recusa(z)
            if motivo:
                res.recusados.append(motivo)
                if log:
                    log(f"Zip recusado: {motivo}", "aviso")
                continue
            tick = partial(progresso, n, len(zips), z["zip_nome"]) if progresso else (lambda: None)
            try:
                zf = _abrir(z["zip_caminho"])
            except ZipIlegivel as e:
                res.recusados.append(f"{z['zip_nome']}: {e}")
                continue
            with zf:
                c = Contexto(
                    g,
                    zf,
                    z["zip_nome"],
                    z["zip_caminho"],
                    z["id"],
                    res,
                    tz,
                    tick,
                    calcular_hashes=calcular_hashes,
                )
                cat = z["categoria"]
                if cat == "MAIL":
                    ler_emails(c, so_cabecalho=False)
                elif cat == "MAILHEADER":
                    ler_emails(c, so_cabecalho=True)
                elif cat == "NOTES":
                    ler_notas(c)
                elif cat == "CALENDARS":
                    ler_calendarios(c)
                elif cat == "CONTACTS":
                    ler_contatos(c)
                elif cat == "FACETIME-LOG":
                    ler_facetime(c)
    if fotos:
        zf = list(
            conn.execute(
                "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND categoria = ? ORDER BY parte, zip_nome",
                (fonte_id, FOTOS),
            )
        )
        if zf:
            ler_fotos(
                conn,
                g,
                zf,
                res,
                progresso=progresso,
                log=log,
                registrar_sha=registrar_sha,
                calcular_hashes=calcular_hashes,
            )
    if drive or whatsapp:
        zd = list(
            conn.execute(
                "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND categoria = ? ORDER BY parte, zip_nome",
                (fonte_id, DRIVE),
            )
        )
        if zd:
            ler_drive(
                conn,
                g,
                zd,
                res,
                drive=drive,
                whatsapp=whatsapp,
                miniaturas=miniaturas,
                calcular_hashes=calcular_hashes,
                progresso=progresso,
                log=log,
            )
            with transaction(conn):
                if whatsapp:
                    # a Integridade e a Central avisam: banco do WhatsApp cifrado, sem chave, conversas só pelas mídias
                    conn.execute(
                        "UPDATE fontes SET parametros = json_set(coalesce(parametros, '{}'), '$.whatsapp_cifrados', "
                        "json(?)) WHERE id = ?",
                        (json.dumps(sorted(res.enc_nomes), ensure_ascii=False), fonte_id),
                    )
    if backup:
        zb = list(
            conn.execute(
                "SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND categoria = ? ORDER BY parte, zip_nome",
                (fonte_id, BACKUP),
            )
        )
        if zb:
            ler_backup(
                conn,
                g,
                zb,
                res,
                documentos=backup_documentos,
                miniaturas=backup_miniaturas,
                telefone=telefone_whatsapp,
                calcular_hashes=calcular_hashes,
                progresso=progresso,
                log=log,
            )
    return res


def fechar_itens(conn: sqlite3.Connection, fonte_id: int, res: ResultadoItens, gap_min: int) -> None:
    res.itens = conn.execute("SELECT count(*) FROM audios WHERE fonte_id = ?", (fonte_id,)).fetchone()[0]
    conn.execute("UPDATE fontes SET itens = ?, atualizado_em = ? WHERE id = ?", (res.itens, now_iso(), fonte_id))
    atualizar_ocorrencias(conn)
    calcular_sessoes(conn, gap_min)
    atualizar_nomes(conn)
    montar_fios(conn)


__all__ = ["CATEGORIAS_LIDAS", "GravadorApple", "ResultadoItens", "ler_itens"]
