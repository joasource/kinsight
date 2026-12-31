"""Caso portátil: as páginas de acervo (Notas, Calendário, Arquivos, Atividade e Fotos) e as que se fazem do mesmo jeito
(Participantes, Conteúdo repetido e Triagem por IA, só leitura).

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

from kinsight import arquivos, atividade, calendario, fotos_acervo, notas, stats
from kinsight.casos import ConfigCaso
from kinsight.export.leitor.recorte import Recorte
from kinsight.query import SQL_ATIVIDADE_FORA
from kinsight.stats import repetidos


@contextlib.contextmanager
def _restringir(conn: sqlite3.Connection, **tabelas: str) -> Iterator[None]:
    """Dentro do bloco, cada ``tabela`` é uma view temporária com o ``WHERE`` dado sobre a tabela de verdade."""
    try:
        for tabela, onde in tabelas.items():
            conn.execute(f"CREATE TEMP VIEW {tabela} AS SELECT * FROM main.{tabela} WHERE {onde}")
        yield
    finally:
        for tabela in tabelas:
            conn.execute(f"DROP VIEW IF EXISTS temp.{tabela}")


@contextlib.contextmanager
def _so_o_pacote(conn: sqlite3.Connection, itens: list[int]) -> Iterator[None]:
    """Dentro do bloco, ``audios`` é só o que está em ``itens`` (o esquema temporário vem antes do principal)."""
    conn.execute("CREATE TEMP TABLE portatil_acervo (id INTEGER PRIMARY KEY)")
    try:
        conn.executemany("INSERT OR IGNORE INTO temp.portatil_acervo VALUES (?)", ((i,) for i in itens))
        # Cópia cuja principal ficou fora do pacote (pacote de uma fonte só) passa a contar no lugar dela; havendo
        # várias cópias da mesma principal, só a de menor id.
        colunas = [r[1] for r in conn.execute("PRAGMA main.table_xinfo(audios)")]
        dentro = "SELECT id FROM temp.portatil_acervo"
        colunas = [
            c
            if c != "duplicata_de"
            else f"CASE WHEN a.duplicata_de IN ({dentro}) THEN a.duplicata_de ELSE "
            "(SELECT min(b.id) FROM main.audios b WHERE b.duplicata_de = a.duplicata_de AND b.id < a.id "
            f"AND b.id IN ({dentro})) END AS duplicata_de"
            for c in colunas
        ]
        conn.execute(
            f"CREATE TEMP VIEW audios AS SELECT {', '.join(colunas)} FROM main.audios a WHERE a.id IN ({dentro})"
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


def _sem_sha256(valor: object) -> None:
    """Anula todo ``sha256`` da linha, inclusive o dos anexos aninhados."""
    if isinstance(valor, dict):
        if "sha256" in valor:
            valor["sha256"] = None
        for v in valor.values():
            _sem_sha256(v)
    elif isinstance(valor, list):
        for v in valor:
            _sem_sha256(v)


def _limpar(linhas: list[dict], r: Recorte) -> list[dict]:
    """O que as camadas do recorte tiram de cada linha, seja qual for a página."""
    for x in linhas:
        if not r.tem("marcadores"):
            x["marcadores"] = []
        if not r.tem("ia"):
            x["relevancia_ia"] = None
        if not r.tem("triagem"):
            x["relevancia"] = None
        if not r.tem("hashes"):
            _sem_sha256(x)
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


def _participantes(conn: sqlite3.Connection, r: Recorte) -> dict | None:
    # conversa sem item no pacote não pode entrar: a lista ao vivo inclui a conversa vazia, e aqui ela entregaria o
    # telefone de quem ficou fora do recorte
    with _restringir(
        conn,
        conversas="id IN (SELECT conversa_id FROM temp.audios)",
        contas="id IN (SELECT conta_id FROM temp.conversas UNION SELECT conta_id FROM temp.audios)",
    ):
        linhas = stats.participantes(conn)
    return {"itens": linhas} if linhas else None


def _repetidos(conn: sqlite3.Connection, r: Recorte) -> dict | None:
    if not r.tem("hashes"):  # a página é sobre o SHA-256
        return None
    grupos, _ = repetidos.filtrar(conn, ocultar_miudos=False)
    if not grupos:
        return None
    com_trecho = not r.so_midias and r.tem("transcricao_auto") and r.tem("transcricao_manual")
    itens, linhas = [], {}
    for g in grupos:
        d = repetidos.ocorrencias(conn, g["sha256"])
        x = d["grupo"]
        if not com_trecho:
            x["trecho"] = None
        if not r.tem("marcadores"):
            x["marcadores"] = []
        if not r.tem("ia"):
            x["relevancia_ia"] = None
        if not r.tem("triagem"):
            x["relevancia"] = None
        itens.append(x)
        linhas[x["sha256"]] = d["linha"]
    return {"itens": itens, "linhas": linhas}


def _triagem(conn: sqlite3.Connection, r: Recorte, config: ConfigCaso) -> dict | None:
    from kinsight.api.routes.llm import resumo

    if not r.tem("ia") or r.so_midias:
        return None
    dos_itens = "audio_id IN (SELECT id FROM temp.audios)"
    with _restringir(conn, llm_itens=dos_itens, llm_item_categorias=dos_itens, mencoes=dos_itens):
        d = resumo(conn, config, None)
    if not d["analisados"]:
        return None
    d["analises"], d["briefing"] = [], False  # quem rodou, quando e a que custo não é do pacote
    if not r.tem("triagem"):
        sugeridos = sum(d["triagem"].values())
        d["triagem"] = {"pendente": sugeridos} if sugeridos else {}
    return {"resumo": d}


PAGINAS = {"arquivos": _arquivos, "fotos": _fotos, "atividade": _atividade, "notas": _notas, "calendario": _calendario}
DE_TEXTO = ("atividade", "notas", "calendario")  # o pacote "só mídias" não leva o texto destas


def gerar(conn: sqlite3.Connection, config: ConfigCaso, itens: list[int], r: Recorte) -> dict[str, dict]:
    """``página → dados``, só das páginas que têm algum item no pacote."""
    out: dict[str, dict] = {}
    if not itens:
        return out
    fuso = ZoneInfo(config.timezone)
    with _so_o_pacote(conn, itens):
        for nome, gerador in PAGINAS.items():
            if r.so_midias and nome in DE_TEXTO:
                continue
            if (dados := gerador(conn, fuso, r)) is not None:
                out[nome] = dados
        if (dados := _participantes(conn, r)) is not None:
            out["participantes"] = dados
        if (dados := _repetidos(conn, r)) is not None:
            out["espelhos"] = dados
        if (dados := _triagem(conn, r, config)) is not None:
            out["triagem"] = dados
    return out
