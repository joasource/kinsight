"""Caso portátil: as páginas de acervo (Notas, Calendário, Arquivos, Atividade e Fotos).

Os itens de acervo já vão no pacote com o Explorador; aqui se grava o que as rotas dessas páginas responderiam, e o
navegador (``web/src/portatil/acervos.ts``) refaz o filtro e a paginação. As respostas saem das mesmas funções da
interface ao vivo, rodadas com uma view temporária ``audios`` que só enxerga os itens do pacote: contagens, pastas,
contas e calendários já nascem contados só sobre o recorte, e o que ficou de fora não tem por onde entrar.

As páginas não são módulos do seletor: cada uma aparece sozinha quando o pacote leva item daquele acervo."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from zoneinfo import ZoneInfo

from kinsight import arquivos, atividade, calendario, fotos_acervo, notas
from kinsight.export.leitor.recorte import Recorte
from kinsight.query import SQL_ATIVIDADE_FORA


@contextlib.contextmanager
def _so_o_pacote(conn: sqlite3.Connection, itens: list[int]) -> Iterator[None]:
    """Dentro do bloco, ``audios`` é só o que está em ``itens`` (o esquema temporário vem antes do principal)."""
    conn.execute("CREATE TEMP TABLE portatil_acervo (id INTEGER PRIMARY KEY)")
    try:
        conn.executemany("INSERT OR IGNORE INTO temp.portatil_acervo VALUES (?)", ((i,) for i in itens))
        conn.execute(
            "CREATE TEMP VIEW audios AS SELECT * FROM main.audios WHERE id IN (SELECT id FROM temp.portatil_acervo)"
        )
        yield
    finally:
        conn.execute("DROP VIEW IF EXISTS temp.audios")
        conn.execute("DROP TABLE IF EXISTS temp.portatil_acervo")


def _todas(pagina: Callable[[int], dict]) -> list[dict]:
    out: list[dict] = []
    n = 0
    while True:
        lote = pagina(n)["itens"]
        out.extend(lote)
        if not lote:
            return out
        n += 1


def _limpar(linhas: list[dict], r: Recorte) -> list[dict]:
    """O que as camadas do recorte tiram de cada linha, seja qual for a página."""
    for x in linhas:
        if not r.tem("marcadores"):
            x["marcadores"] = []
        if not r.tem("ia"):
            x["relevancia_ia"] = None
        if not r.tem("triagem"):
            x["relevancia"] = None
        if "sha256" in x and not r.tem("hashes"):
            x["sha256"] = None
        if not r.tem("origem"):
            if "origem" in x and isinstance(x["origem"], list):
                x["origem"] = []
            if "lugar" in x:
                x["lugar"] = None
            if "gps" in x:
                x["gps"] = False
            if "aviso_data" in x:
                x["aviso_data"] = None
        if "lugar_reconhecido" in x:
            x["lugar_reconhecido"] = False  # palpite do Google pela imagem: fora do pacote, como na Análise
    return linhas


def _marcadores(linhas: list[dict], conn: sqlite3.Connection) -> list[dict]:
    """Os marcadores que de fato aparecem nas linhas (o nome dos outros não vai para o pacote)."""
    usados = {m for x in linhas for m in x["marcadores"]}
    return [{"nome": m["nome"], "cor": m["cor"]} for m in notas.listar_marcadores(conn) if m["nome"] in usados]


def _notas(conn: sqlite3.Connection, tz: ZoneInfo, r: Recorte) -> dict | None:
    linhas = _todas(lambda n: notas.listar(conn, pagina=n, limite=notas.MAX_LIMITE))
    if not linhas:
        return None
    itens = _limpar([notas.abrir(conn, x["id"]) for x in linhas], r)
    conversas = {
        str(c): conta
        for c, conta in conn.execute(
            "SELECT DISTINCT c.id, c.conta_id FROM audios a JOIN conversas c ON c.id = a.conversa_id "
            "WHERE c.app = 'notas' ORDER BY c.id"
        )
    }
    return {
        "contas": notas.contas(conn),
        "itens": itens,
        "conversas": conversas,
        "marcadores": _marcadores(itens, conn),
    }


def _calendario(conn: sqlite3.Connection, tz: ZoneInfo, r: Recorte) -> dict | None:
    itens = _todas(lambda n: calendario.eventos(conn, tz, pagina=n, limite=calendario.MAX_LIMITE))
    if not itens:
        return None
    _limpar(itens, r)
    return {**calendario.calendarios(conn, tz), "itens": itens, "marcadores": _marcadores(itens, conn)}


def _atividade(conn: sqlite3.Connection, tz: ZoneInfo, r: Recorte) -> dict | None:
    itens = _todas(lambda n: atividade.listar(conn, tz, pagina=n, limite=atividade.MAX_LIMITE, todos=True))
    if not itens:
        return None
    _limpar(itens, r)
    extra = {
        i: (bool(fora), texto)
        for i, fora, texto in conn.execute(f"SELECT a.id, {SQL_ATIVIDADE_FORA}, a.texto FROM audios a")
    }
    for x in itens:
        x["fora"], texto = extra[x["id"]]
        x["texto_busca"] = texto or ""
    return {"itens": itens, "marcadores": _marcadores(itens, conn)}


def _fotos(conn: sqlite3.Connection, tz: ZoneInfo, r: Recorte) -> dict | None:
    itens = _todas(lambda n: fotos_acervo.listar(conn, tz, pagina=n, limite=fotos_acervo.MAX_LIMITE))
    if not itens:
        return None
    _limpar(itens, r)
    filtros = {**fotos_acervo.filtros(conn), "com_lugar": 0}
    albuns: dict[int, list[str]] = {}
    if r.tem("origem"):
        for i, det in conn.execute("SELECT id, detalhes FROM audios WHERE app = 'google_fotos'"):
            albuns[i] = (json.loads(det or "{}").get("google_fotos") or {}).get("albuns") or []
    else:
        filtros |= {"albuns": [], "com_gps": 0}
    for x in itens:
        x["albuns"] = albuns.get(x["id"], [])
    return {"filtros": filtros, "itens": itens, "marcadores": _marcadores(itens, conn)}


def _arquivos(conn: sqlite3.Connection, tz: ZoneInfo, r: Recorte) -> dict | None:
    raizes = arquivos.raizes(conn)
    if not raizes:
        return None
    itens: list[dict] = []
    for raiz in raizes:
        fila = [""]
        while fila:
            caminho = fila.pop()

            def pagina(n: int, caminho: str = caminho, raiz: str = raiz["id"]) -> dict:
                return arquivos.pasta(conn, raiz, caminho, pagina=n, limite=arquivos.MAX_LIMITE) or {"itens": []}

            itens += [{**x, "raiz": raiz["id"]} for x in _todas(pagina)]
            aqui = arquivos.pasta(conn, raiz["id"], caminho, limite=0)
            fila += [p["caminho"] for p in (aqui or {"pastas": []})["pastas"]]
    itens.sort(key=lambda x: x["id"])
    _limpar(itens, r)
    return {"raizes": raizes, "itens": itens, "marcadores": _marcadores(itens, conn)}


PAGINAS = {"arquivos": _arquivos, "fotos": _fotos, "atividade": _atividade, "notas": _notas, "calendario": _calendario}
DE_TEXTO = ("atividade", "notas", "calendario")  # o pacote "só mídias" não leva o texto destas


def gerar(conn: sqlite3.Connection, tz: str, itens: list[int], r: Recorte) -> dict[str, dict]:
    """``página → dados``, só das páginas que têm algum item no pacote."""
    out: dict[str, dict] = {}
    if not itens:
        return out
    fuso = ZoneInfo(tz)
    with _so_o_pacote(conn, itens):
        for nome, gerador in PAGINAS.items():
            if r.so_midias and nome in DE_TEXTO:
                continue
            if (dados := gerador(conn, fuso, r)) is not None:
                out[nome] = dados
    return out
