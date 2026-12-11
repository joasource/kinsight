"""Página Atividade: linha do tempo da Minha Atividade do Google (``audios.app = 'google_atividade'``).

É uma forma de ver: o item continua na tabela ``audios`` e nada é copiado nem muda no esquema. ``knowledgec`` e
``biome`` (uso do iPhone) estão reservados no mapa de acervos (``query.APPS_ACERVO``) mas não têm ingestor: se um dia
gravarem itens com ``detalhes.atividade`` aparecem aqui sem mudar nada.

O que o ingestor (``ingest/google/minha_atividade.py``) guarda, e portanto o que dá para mostrar:

* Um item ``texto`` por atividade distinta, numa conversa por produto (os usos de app, numa só, "Apps usados"):
  ``nome`` = a primeira linha do texto (a ação, até 200 caracteres), ``texto`` = o registro inteiro (no Gemini, o
  pedido e a resposta), ``ts`` = o instante gravado pelo Google (UTC ao segundo), ``ts_fonte = 'registro'``.
* ``detalhes.atividade``: ``produto`` (nome legível: Pesquisa, Maps, YouTube, Chrome…), ``produto_original``, ``grupo``
  (``pesquisa``, ``navegacao``, ``video``, ``maps``, ``app``, ``voz``, ``outra``; é o que decide o corte da triagem),
  ``acao`` (o verbo original, em inglês), ``url`` e ``dominio``, ``canal`` (YouTube), ``detalhes`` (explicações do
  Google), ``vezes`` (o mesmo registro repetido no arquivo, contado como um item), e ``local`` = a coordenada
  **consultada** no Maps (``lat``/``lon``), que **não é** a localização do aparelho.
* Gravações do Voice Match são itens ``audio`` (``grupo = voz``) e as imagens do Gemini, itens ``imagem`` **sem data**.
* Avisos gerados pelo Google (notificações, cartões, anúncios exibidos) não viram item: só são contados na fonte.

Por padrão a página esconde o mesmo que a triagem da IA deixa de fora (``query.SQL_ATIVIDADE_FORA``: navegação, uso
de apps e vídeos assistidos, o grosso do volume); ``todos`` mostra tudo e a resposta diz quantos ficaram escondidos.
Só itens ``principal()`` de fontes ``ativa()``. Ordem: a mais recente primeiro, ``id`` desempata; item sem data no
fim. O dia é o do fuso do caso."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from kinsight.arquivos import marcas_por_id
from kinsight.marcadores import listar as listar_marcadores
from kinsight.query import APPS_ACERVO, SQL_ATIVIDADE_FORA, SQL_GRUPO_ATIVIDADE, ativa, fts_query, principal

APPS = tuple(a for a, c in APPS_ACERVO.items() if c == "atividade")
GRUPOS = {
    "pesquisa": "Pesquisas",
    "navegacao": "Navegação",
    "video": "Vídeos",
    "maps": "Maps",
    "app": "Uso de apps",
    "voz": "Gravações de voz",
    "outra": "Outras",
}
MAX_LIMITE = 500
SQL_PRODUTO = "coalesce(json_extract(a.detalhes, '$.atividade.produto'), a.app)"
_DE = (
    "FROM audios a JOIN conversas c ON c.id = a.conversa_id "
    f"WHERE a.app IN ({', '.join(repr(x) for x in APPS)}) AND c.app = a.app AND {ativa()} AND {principal()}"
)


def _epoch_do_dia(dia: str, fim: bool, tz: ZoneInfo) -> int:
    d = datetime.fromisoformat(dia)
    if fim:
        d = d.replace(hour=23, minute=59, second=59)
    return int(d.replace(tzinfo=tz).timestamp())


def _onde(
    tz: ZoneInfo,
    *,
    produto: str | None = None,
    grupo: str | None = None,
    de: str | None = None,
    ate: str | None = None,
    q: str | None = None,
    so_lugares: bool = False,
    todos: bool = False,
    sem: str | None = None,
) -> tuple[str, list]:
    """WHERE da página. ``sem`` tira um critério (``produto``, ``grupo`` ou ``corte``) para contar as opções dele."""
    w, p = "", []
    if produto and sem != "produto":
        w += f" AND {SQL_PRODUTO} = ?"
        p.append(produto)
    if grupo and sem != "grupo":
        w += f" AND coalesce({SQL_GRUPO_ATIVIDADE}, 'outra') = ?"
        p.append(grupo)
    if not todos and sem != "corte":
        w += f" AND NOT {SQL_ATIVIDADE_FORA}"
    if de:
        w += " AND a.ts_epoch >= ?"
        p.append(_epoch_do_dia(de, False, tz))
    if ate:
        w += " AND a.ts_epoch <= ?"
        p.append(_epoch_do_dia(ate, True, tz))
    if q and q.strip() and (fq := fts_query(q)):
        w += " AND a.id IN (SELECT rowid FROM audios_fts WHERE audios_fts MATCH ?)"
        p.append(fq)
    if so_lugares:
        w += " AND json_extract(a.detalhes, '$.atividade.local.lat') IS NOT NULL"
    return w, p


def _trecho(texto: str | None) -> str:
    """O texto sem a primeira linha (que é o título), numa linha só, para a lista."""
    resto = " ".join(" ".join((texto or "").strip().splitlines()[1:]).split())
    return resto[:240] + ("…" if len(resto) > 240 else "")


def listar(conn: sqlite3.Connection, tz: ZoneInfo, *, pagina: int = 0, limite: int = 200, **filtro) -> dict:
    """Uma página da linha do tempo. O resumo (``produtos``, ``grupos``, ``escondidos``) só vem na primeira página.

    ``produtos`` conta pelos filtros todos menos o de produto (para as opções continuarem escolhíveis), ``grupos``
    idem sem o de grupo; ``escondidos`` é quantos o corte padrão tirou do resto do filtro (0 com ``todos``)."""
    onde, par = _onde(tz, **filtro)
    limite = max(0, min(limite, MAX_LIMITE))
    pagina = max(0, pagina)
    total = conn.execute(f"SELECT count(*) {_DE}{onde}", par).fetchone()[0]
    itens: list[dict] = []
    if limite:
        linhas = conn.execute(
            "SELECT a.id, a.app, a.nome, a.texto, a.tipo, a.ts_epoch, a.ts_utc, a.deleted, a.conversa_id, "
            f"{SQL_PRODUTO} AS produto, {SQL_GRUPO_ATIVIDADE} AS grupo, "
            "json_extract(a.detalhes, '$.atividade.url') AS url, "
            "json_extract(a.detalhes, '$.atividade.dominio') AS dominio, "
            "json_extract(a.detalhes, '$.atividade.vezes') AS vezes, "
            "json_extract(a.detalhes, '$.atividade.local.lat') AS lat, "
            "json_extract(a.detalhes, '$.atividade.local.lon') AS lon "
            f"{_DE}{onde} ORDER BY a.ts_epoch IS NULL, a.ts_epoch DESC, a.id DESC LIMIT ? OFFSET ?",
            [*par, limite, pagina * limite],
        ).fetchall()
        ia, rev, marcas = marcas_por_id(conn, [r["id"] for r in linhas])
        for r in linhas:
            quando = datetime.fromtimestamp(r["ts_epoch"], tz) if r["ts_epoch"] is not None else None
            itens.append(
                {
                    "id": r["id"],
                    "titulo": r["nome"] or "(sem texto)",
                    "trecho": _trecho(r["texto"]),
                    "tipo": r["tipo"],
                    "produto": r["produto"],
                    "grupo": r["grupo"],
                    "url": r["url"],
                    "dominio": r["dominio"],
                    "vezes": r["vezes"],
                    "lugar": {"lat": r["lat"], "lon": r["lon"]}
                    if r["lat"] is not None and r["lon"] is not None
                    else None,
                    "ts_utc": r["ts_utc"],
                    "dia": quando.strftime("%Y-%m-%d") if quando else None,
                    "hora": quando.strftime("%H:%M:%S") if quando else None,
                    "apagado": bool(r["deleted"]),
                    "relevancia": rev.get(r["id"]),
                    "relevancia_ia": ia.get(r["id"]),
                    "marcadores": marcas.get(r["id"], []),
                    "conversa_id": r["conversa_id"],
                }
            )
    produtos: list[dict] = []
    grupos: list[dict] = []
    escondidos = 0
    if pagina == 0:
        o, p = _onde(tz, **filtro, sem="produto")
        produtos = [
            {"produto": r[0], "n": r[1]}
            for r in conn.execute(f"SELECT {SQL_PRODUTO}, count(*) {_DE}{o} GROUP BY 1 ORDER BY 2 DESC, 1", p)
        ]
        o, p = _onde(tz, **filtro, sem="grupo")
        grupos = [
            {"grupo": r[0], "n": r[1]}
            for r in conn.execute(
                f"SELECT coalesce({SQL_GRUPO_ATIVIDADE}, 'outra'), count(*) {_DE}{o} GROUP BY 1 ORDER BY 2 DESC, 1", p
            )
        ]
        if not filtro.get("todos"):
            o, p = _onde(tz, **filtro, sem="corte")
            escondidos = conn.execute(f"SELECT count(*) {_DE}{o} AND {SQL_ATIVIDADE_FORA}", p).fetchone()[0]
    return {
        "itens": itens,
        "total": total,
        "pagina": pagina,
        "limite": limite,
        "produtos": produtos,
        "grupos": grupos,
        "escondidos": escondidos,
        "marcadores": [{"nome": m["nome"], "cor": m["cor"]} for m in listar_marcadores(conn)],
    }


def localizar(
    conn: sqlite3.Connection, tz: ZoneInfo, *, item: int | None = None, conversa: int | None = None
) -> dict | None:
    """Para onde vai um link de conversa (ou item) de acervo ``atividade``: o produto e o dia, e se o corte padrão o
    esconderia (``todos``). Conversa: o produto dela e ``todos`` se algum item seu fica escondido."""
    marcas = ", ".join("?" * len(APPS))
    if item is not None:
        r = conn.execute(
            f"SELECT a.id AS item, {SQL_PRODUTO} AS produto, a.ts_epoch, {SQL_ATIVIDADE_FORA} AS fora "
            f"FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE a.id = ? AND a.app IN ({marcas})",
            (item, *APPS),
        ).fetchone()
        if r is None:
            return None
        dia = datetime.fromtimestamp(r["ts_epoch"], tz).strftime("%Y-%m-%d") if r["ts_epoch"] is not None else None
        return {"item": r["item"], "produto": r["produto"], "dia": dia, "todos": bool(r["fora"])}
    if conversa is None:
        return None
    r = conn.execute(
        f"SELECT min({SQL_PRODUTO}) AS produto, coalesce(max({SQL_ATIVIDADE_FORA}), 0) AS fora FROM audios a "
        f"JOIN conversas c ON c.id = a.conversa_id WHERE c.id = ? AND a.app IN ({marcas})",
        (conversa, *APPS),
    ).fetchone()
    if r is None or r["produto"] is None:
        return None
    return {"item": None, "produto": r["produto"], "dia": None, "todos": bool(r["fora"])}
