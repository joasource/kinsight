"""Formato de cada arquivo (anexo ou áudio) pelo conteúdo, gravado em ``fmt``.

O Leitor ao vivo abria cada arquivo da conversa só para ler 16 bytes: com os zips da Apple num disco do
Windows (9p do WSL), uma conversa grande levava minutos para abrir. Mime e extensão não bastam para deduzir (miniatura
JPEG com nome de vídeo, figurinha .webp que é PNG, .mp3 que é MP4), então o formato é lido uma vez e guardado.

``fmt`` NULL = ainda não lido (quem precisa abre o arquivo); ``''`` = lido, formato desconhecido. Volta a NULL pelos
gatilhos do esquema (SHA-256, fatia do zip ou presença do arquivo mudaram) e onde um caminho novo pode ser outro arquivo
(Localizar áudios, reimportação do UFDR); só trocar o caminho (caso movido ou reapontado) mantém o formato.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from kinsight.anexos_io import Origem, referencia, tem_arquivo_sql
from kinsight.midia import legivel

LOTE = 2000
_TABELAS = ("anexos", "audios")


def do_cabecalho(cab: bytes) -> str | None:
    """Formato pelos primeiros 16 bytes."""
    if cab.startswith(b"\xff\xd8"):
        return "jpeg"
    if cab.startswith(b"\x89PNG"):
        return "png"
    if cab.startswith(b"GIF8"):
        return "gif"
    if cab[:4] == b"RIFF" and cab[8:12] == b"WEBP":
        return "webp"
    if cab.startswith(b"%PDF"):
        return "pdf"
    if cab.startswith(b"OggS"):
        return "ogg"
    if cab[4:8] == b"ftyp":
        # HEIC/HEIF (foto do iPhone e do iCloud) tem a mesma caixa ``ftyp`` do vídeo: a marca diz qual é.
        return "heic" if cab[8:12] in legivel.MARCAS_HEIF else "mp4"
    if cab[:3] == b"ID3" or cab[:2] in (b"\xff\xfb", b"\xff\xf3"):
        return "mp3"
    return None


def sondar(origem: Origem) -> tuple[bool, str | None]:
    """(``tem_arquivo``, formato) com uma abertura só. Antes eram duas, e abrir um anexo dentro de zip ou de e-mail
    custa uma fatia do zip (e a decodificação da parte)."""
    if not origem:
        return False, None
    try:
        f = origem.abrir()
    except OSError:
        return False, None
    try:
        with f:
            cab = f.read(16)
    except OSError:
        return True, None  # abriu (há arquivo), mas não deu para ler o começo
    return True, do_cabecalho(cab)


def _ler(origem: Origem) -> str | None:
    """O que gravar em ``fmt``; None (não grava, tenta de novo depois) se o arquivo não abre ou não se deixa ler.
    Qualquer erro (parte MIME malformada no ``.eml``…) vale como ilegível: um anexo ruim não derruba a leitura toda."""
    try:
        with origem.abrir() as f:
            cab = f.read(16)
    except Exception:
        return None
    return do_cabecalho(cab) or ""


def _filtro(tabela: str) -> str:
    filtro = f"x.fmt IS NULL AND {tem_arquivo_sql('x', tabela)}"
    if tabela == "audios":
        filtro += " AND coalesce(x.tipo, 'audio') = 'audio'"  # só o áudio solto do item é mostrado pelo arquivo dele
    return filtro


def contar(conn: sqlite3.Connection) -> dict[str, int]:
    """Quantos arquivos faltam ler, só pelo banco (a prévia não pode tocar no disco)."""
    r = {t: conn.execute(f"SELECT count(*) FROM {t} x WHERE {_filtro(t)}").fetchone()[0] for t in _TABELAS}
    return r | {"total": sum(r.values())}


def _pendentes(conn: sqlite3.Connection, tabela: str) -> list[int]:
    # na ordem em que estão nos zips: leitura quase sequencial
    return [
        r[0]
        for r in conn.execute(
            f"SELECT x.id FROM {tabela} x WHERE {_filtro(tabela)} ORDER BY x.contentor_id, x.contentor_offset, x.id"
        )
    ]


Pendentes = dict[str, list[int]]


def pendentes(conn: sqlite3.Connection, excluir: Pendentes | None = None) -> Pendentes:
    """Ids ainda não lidos, por tabela. ``excluir``: os que já estavam pendentes antes de uma operação, para ela ler só
    o que acrescentou ou trocou (num caso grande de antes da v38, uma importação pequena não vira a leitura do caso
    inteiro; para isso há a operação Ler formato dos arquivos)."""
    r = {t: _pendentes(conn, t) for t in _TABELAS}
    if excluir:
        antes = {t: set(excluir.get(t, ())) for t in r}
        r = {t: [x for x in ids if x not in antes[t]] for t, ids in r.items()}
    return r


def total(p: Pendentes) -> int:
    return sum(len(ids) for ids in p.values())


def preencher(
    conn: sqlite3.Connection, progresso: Callable[[int], None] | None = None, alvo: Pendentes | None = None
) -> dict[str, int]:
    """Lê e grava o formato dos arquivos pendentes (ou só os de ``alvo``), confirmando a cada lote (cancelar não perde
    o que foi lido). ``progresso`` recebe o total tratado até ali."""
    alvo = pendentes(conn) if alvo is None else alvo
    lidos = ilegiveis = 0
    with ThreadPoolExecutor(8) as ex:
        for tabela in _TABELAS:
            ids = alvo.get(tabela, [])
            for i in range(0, len(ids), LOTE):
                lote = ids[i : i + LOTE]
                origens = [referencia(conn, x, tabela) for x in lote]  # o banco só é usado nesta thread
                achados = [(f, x) for x, f in zip(lote, ex.map(_ler, origens), strict=True) if f is not None]
                conn.executemany(f"UPDATE {tabela} SET fmt = ? WHERE id = ?", achados)
                conn.commit()
                lidos += len(achados)
                ilegiveis += len(lote) - len(achados)
                if progresso:
                    progresso(lidos + ilegiveis)
    return {"lidos": lidos, "ilegiveis": ilegiveis}
