"""iCloud Drive do retorno da Apple (ICLOUDDRIVE): os arquivos do usuário e as mídias do backup do WhatsApp.

Os dois vivem nos mesmos zips (dezenas de GB) e saem de **uma leitura sequencial por zip**, que também confere o SHA-256
do zip contra o cadastro e calcula o de cada arquivo (e de cada arquivo de dentro dos ``.tar`` do WhatsApp). Nada é
extraído: o dado de cada item é um intervalo de bytes do zip. Zip que não bate com o cadastro não grava nada.

* **Drive (6a):** cada arquivo vira um item numa conversa ``arquivos`` por pasta, na conta iCloud (a mesma regra do
  UFDR: arquivos nunca se misturam às conversas reais). A data é a do arquivo dentro do zip (aproximada).
  ``.zip``, ``.dmg``, ``.pkg`` e outros contêineres do usuário são arquivos comuns: nunca são abertos nem
  executados.
* **WhatsApp (6b):** ``Accounts/<telefone>/backup/``: os ``*.enc`` (banco cifrado) só são contados; os ``.tar`` de
  mídia viram conversas reconstruídas pelo caminho (ver ``whatsapp.py``)."""

from __future__ import annotations

import mimetypes
import os
import sqlite3
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import PurePosixPath

from kinsight.db import transaction
from kinsight.hashes import limpar_anexos_trocados
from kinsight.ingest.apple.tar import TarIlegivel, membros_do_tar
from kinsight.ingest.apple.zips import Membro, ZipIlegivel, ler_zip
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

from .fotos import _chave, _repetidos, passada
from .gravador import GravadorApple
from .whatsapp import (
    ArquivoBackup,
    MidiaBackup,
    arquivo_do_backup,
    gravar_midia,
    midias_do_tar,
    separar_miniaturas,
)

DRIVE = "ICLOUDDRIVE"
# Lixo do sistema de arquivos, não arquivo do usuário.
_IGNORADOS = {".ds_store", "thumbs.db", "desktop.ini"}
_AUDIO = {".opus", ".m4a", ".mp3", ".aac", ".ogg", ".amr", ".wav", ".caf"}


def pasta_do_drive(membro: str) -> str:
    """Pasta do arquivo dentro do Drive (o que vem depois de ``iclouddrive/``), ``""`` na raiz."""
    partes = [p for p in PurePosixPath(membro).parts[:-1] if p not in ("/", "")]
    for i, p in enumerate(partes):
        if p.lower() == "iclouddrive":
            return "/".join(partes[i + 1 :])
    return "/".join(partes)


def _classificar(z: sqlite3.Row, membros: list[Membro], res, drive: bool, whatsapp: bool):
    """Separa o que é do Drive, do backup do WhatsApp (mídias e ``.enc``) e o que não se lê (compressão)."""
    arquivos_drive: list[Membro] = []
    midias: list[MidiaBackup] = []
    cifrados: list[ArquivoBackup] = []
    for m in membros:
        arq = arquivo_do_backup(m.nome)
        if arq is not None:
            if arq.cifrado:
                cifrados.append(arq)
            elif arq.categoria and whatsapp:
                if not m.stored:
                    res.avisos.append(f"Tar do WhatsApp guardado com compressão, não lido: {m.nome}")
                    continue
                try:
                    dentro = list(membros_do_tar(z["zip_caminho"], m.deslocamento, m.tamanho))
                except TarIlegivel as e:
                    res.avisos.append(f"Tar do WhatsApp ilegível, não lido: {m.nome} ({e})")
                    continue
                midias += midias_do_tar(arq, dentro)
            elif arq.categoria is None:
                res.backup_outros += 1  # tar de outro tipo ou arquivo que não é item: só contado
            continue
        if not drive:
            continue
        if PurePosixPath(m.nome).name.lower() in _IGNORADOS:
            res.drive_ignorados += 1
        elif not m.stored:
            res.avisos.append(f"Arquivo do Drive guardado com compressão, não importado: {m.nome}")
        else:
            arquivos_drive.append(m)
    return arquivos_drive, midias, cifrados


def _ja(conn: sqlite3.Connection, fonte_id: int) -> dict[str, tuple]:
    """origem_id → (sha256, deslocamento, tamanho, zip, md5) do que já está gravado (para pular a passada)."""
    return {
        r[0]: tuple(r[1:])
        for r in conn.execute(
            "SELECT a.origem_id, coalesce(x.sha256, a.sha256), coalesce(x.contentor_offset, a.contentor_offset), "
            "coalesce(x.contentor_tamanho, a.contentor_tamanho), coalesce(x.contentor_id, a.contentor_id), "
            "coalesce(x.md5, a.md5) "
            "FROM audios a LEFT JOIN anexos x ON x.audio_id = a.id AND x.seq = 1 "
            "WHERE a.fonte_id = ? AND a.app IN ('icloud_drive', 'whatsapp')",
            (fonte_id,),
        )
    }


def _pronto(z: sqlite3.Row, origem_id: str, desl: int, tam: int, ja: dict[str, tuple]) -> bool:
    r = ja.get(origem_id)
    return bool(r and r[0] and r[1] == desl and r[2] == tam and r[3] == z["id"])


def ler_drive(
    conn: sqlite3.Connection,
    g: GravadorApple,
    zips: list[sqlite3.Row],
    res,
    *,
    drive: bool = True,
    whatsapp: bool = True,
    miniaturas: bool = True,
    calcular_hashes: bool = False,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> None:
    """Lê todos os zips ICLOUDDRIVE da fonte. Uma transação por zip; rodar de novo atualiza no lugar, sem duplicar e
    sem reler o que já tem SHA-256 gravado."""
    ok: list[sqlite3.Row] = []
    for z in zips:
        try:
            tam = os.path.getsize(z["zip_caminho"])
        except OSError:
            res.recusados.append(f"{z['zip_nome']}: arquivo ausente ({z['zip_caminho']})")
            continue
        if tam != z["tamanho"] or not z["sha256"]:
            res.recusados.append(
                f"{z['zip_nome']}: "
                + ("sem SHA-256 cadastrado" if not z["sha256"] else "tamanho diferente do cadastro")
            )
            continue
        ok.append(z)
    ja = _ja(conn, g.fonte_id)
    lidos: list[tuple[sqlite3.Row, list[Membro], list[MidiaBackup], list[ArquivoBackup]]] = []
    for z in ok:
        try:
            membros = ler_zip(z["zip_caminho"], com_deslocamento=True)
        except ZipIlegivel as e:
            res.recusados.append(str(e))
            continue
        lidos.append((z, *_classificar(z, membros, res, drive, whatsapp)))
    # A miniatura e a mídia vêm em tars (e zips) diferentes: quais miniaturas ficaram sem a mídia só se sabe olhando
    # todos os zips da fonte de uma vez.
    soltas, apoio = separar_miniaturas([x for _z, _d, midias, _c in lidos for x in midias], miniaturas)
    res.miniaturas_apoio += apoio
    plano: list[tuple[sqlite3.Row, list[Membro], list[MidiaBackup], list[ArquivoBackup]]] = []
    total = 0
    for z, arq_drive, todas, cifrados in lidos:
        midias = [x for x in todas if x.categoria != "miniatura" or x.chave in soltas]
        rep = _repetidos(arq_drive)
        prontos = all(_pronto(z, f"{z['zip_nome']}:{_chave(m, rep)}", m.deslocamento, m.tamanho, ja) for m in arq_drive)
        prontos = prontos and all(
            _pronto(z, f"{z['zip_nome']}:{x.chave}", x.deslocamento, x.tamanho, ja) for x in midias
        )
        if (arq_drive or midias) and not prontos:
            total += z["tamanho"]
        plano.append((z, arq_drive, midias, cifrados))
    lido = 0
    conversas_wa: set[int] = set()  # de todos os zips: as mídias de uma conversa se espalham por vários
    for z, arq_drive, midias, cifrados in plano:
        res.enc_cifrados += len(cifrados)
        res.enc_nomes += [f"{c.telefone}/{c.nome}" for c in cifrados]
        if not arq_drive and not midias:
            continue
        rep = _repetidos(arq_drive)
        intervalos = [(f"{z['zip_nome']}:{_chave(m, rep)}", m.deslocamento, m.tamanho) for m in arq_drive]
        intervalos += [(f"{z['zip_nome']}:{x.chave}", x.deslocamento, x.tamanho) for x in midias]
        if all(_pronto(z, k, d, t, ja) for k, d, t in intervalos):
            shas = {k: ja[k][0] for k, _d, _t in intervalos}
            # Sem reler o zip, os anexos são regravados com o MD5 que o cadastro já tem (senão ele se perderia).
            md5s = {k: ja[k][4] for k, _d, _t in intervalos}
        else:
            base = lido

            def tick(b: int, _z=z, _base=base) -> None:
                nonlocal lido
                lido += b
                if progresso:
                    progresso(lido, total, _z["zip_nome"])

            md5s = {} if calcular_hashes else None
            zip_sha, shas = passada(z["zip_caminho"], intervalos, tick, md5s=md5s)
            if zip_sha != z["sha256"]:
                lido = base + z["tamanho"]
                res.recusados.append(f"{z['zip_nome']}: SHA-256 diferente do cadastrado (zip alterado, não lido)")
                if log:
                    log(f"Zip recusado: {z['zip_nome']}: SHA-256 diferente do cadastrado", "aviso")
                continue
        with transaction(conn):
            _gravar_zip(conn, g, z, arq_drive, rep, midias, soltas, shas, res, conversas_wa, md5s=md5s)
        if progresso:
            progresso(lido, total, z["zip_nome"])
    res.whatsapp_conversas += len(conversas_wa)


def _gravar_zip(
    conn,
    g: GravadorApple,
    z,
    arq_drive,
    rep,
    midias,
    soltas,
    shas,
    res,
    conversas_wa: set[int],
    *,
    md5s: dict[str, str] | None = None,
) -> None:
    datas: dict[str, datetime | None] = {}
    if arq_drive:
        with zipfile.ZipFile(z["zip_caminho"]) as zf:
            for m in arq_drive:
                try:
                    datas[m.nome_bruto] = datetime(*zf.getinfo(m.nome_bruto).date_time, tzinfo=UTC)
                except (ValueError, KeyError):
                    datas[m.nome_bruto] = None
    for m in sorted(arq_drive, key=lambda m: (m.nome, m.deslocamento)):
        k = f"{z['zip_nome']}:{_chave(m, rep)}"
        _gravar_arquivo(
            conn, g, z, m, shas[k], _chave(m, rep), datas[m.nome_bruto], res, md5=md5s.get(k) if md5s else None
        )
    for x in sorted(midias, key=lambda x: (x.arq.telefone, x.chave)):
        so_min = x.chave in soltas
        k = f"{z['zip_nome']}:{x.chave}"
        item = gravar_midia(conn, g, z, x, shas[k], so_miniatura=so_min, md5=md5s.get(k) if md5s else None)
        conversas_wa.add(conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (item,)).fetchone()[0])
        if so_min:
            res.miniaturas_sem_midia += 1
        else:
            res.whatsapp_itens += 1
            res.whatsapp_audios += x.tipo == "audio"


def _gravar_arquivo(
    conn,
    g: GravadorApple,
    z,
    m: Membro,
    sha: str,
    chave: str,
    ts: datetime | None,
    res,
    *,
    md5: str | None = None,
) -> None:
    p = PurePosixPath(m.nome)
    pasta = pasta_do_drive(m.nome)
    conversa = g.conversa(
        f"drive:{pasta}", f"iCloud Drive › {pasta}" if pasta else "iCloud Drive", app="icloud_drive", tipo="arquivos"
    )
    mime = mimetypes.guess_type(p.name)[0]
    tipo = "audio" if p.suffix.lower() in _AUDIO else tipo_anexo(mime, p.name)
    origem_id = f"{z['zip_nome']}:{chave}"
    res.sem_horario += ts is None
    item = g.item(
        origem_id=origem_id,
        zip_nome=z["zip_nome"],
        membro=m.nome,
        tipo=tipo,
        app="icloud_drive",
        conversa_id=conversa,
        nome=p.name,
        texto=None,
        ts=ts,
        ts_fonte="data_no_zip",
        remetente=g.apple_id,
        de_titular=1,
        sha256=sha,
        md5=md5,
        tamanho=m.tamanho,
        detalhes={
            "pasta": pasta or None,
            "data_aproximada": "Data do arquivo dentro do zip da Apple (o Drive não informa a data do arquivo)."
            if ts
            else None,
            "origem": [{"arquivo": f"{z['zip_nome']} › {m.nome}", "tabela": None, "offset": None}],
        },
        contentor=(z["id"], m.deslocamento, m.tamanho) if tipo == "audio" else None,
    )
    # Como no UFDR, o item de áudio guarda o arquivo nele (transcrição, vozes) e também num anexo (hash, relatório,
    # leitor): todos os arquivos de um item estão em anexos.
    limpar_anexos_trocados(conn, item, {1: (sha, m.tamanho)})
    g.anexo_no_zip(
        item,
        1,
        nome=p.name,
        tipo=tipo,
        mime=mime,
        tamanho=m.tamanho,
        sha256=sha,
        md5=md5,
        membro=m.nome,
        contentor_id=z["id"],
        deslocamento=m.deslocamento,
        vinculo="pasta",
        origem_id=origem_id,
    )
    res.drive_arquivos += 1


__all__ = ["DRIVE", "ler_drive", "pasta_do_drive"]
