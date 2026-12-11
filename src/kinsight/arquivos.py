"""Página Arquivos (estilo gerenciador de arquivos): raízes, pastas e arquivos dos acervos de conteúdo ``arquivos``.

É uma forma de ver: o item continua na tabela ``audios`` e nada é copiado nem muda no esquema. A árvore sai das
**conversas**: cada ingestor já grava uma conversa por pasta, então a pasta de um arquivo é o ``jid`` da conversa dele
(uma consulta pequena por raiz, sem ler o ``detalhes`` de cada item) e a lista usa o índice ``ix_audios_conv_ts``.

De onde vem o caminho em cada origem (``conversas.app`` = ``audios.app``):

* ``icloud_drive``: ``drive:<pasta>``, a pasta depois de ``iclouddrive/`` no zip (``detalhes.pasta``).
* ``google_drive``: ``drive:<pasta>``, o caminho do membro do Takeout sem a pasta ``Drive/`` (``detalhes.drive.pasta``;
  ``detalhes.drive.caminho`` guarda o caminho inteiro). O nome é o título do Drive (``audios.nome``), não o do membro.
* ``google_one``: ``google_one:<aparelho>`` (backup do aparelho no Google One): plano, uma raiz por aparelho e sem
  subpastas (``detalhes.backup_google.aparelho``). O backup do WhatsApp no Drive (``backup_google:*``, ``app =
  'whatsapp'``) é conversa e **não** entra aqui.
* ``icloud_backup``: ``backup:<pasta>``, os documentos do backup do iCloud; o ingestor corta a pasta em dois níveis
  (``Documents/Pasta``); o caminho original inteiro está em ``detalhes.backup_icloud[].caminho_original``.
* ``aparelho``: ``arquivos:<chave>``, as pastas do usuário no UFDR (``dcim/camera``, ``download``…); o ingestor já
  agrupa em dois ou três níveis, então pastas mais fundas aparecem juntas; o caminho no aparelho inteiro é
  ``audios.path`` e o nome legível da pasta, ``detalhes.arquivo_aparelho.pasta``.

Uma **raiz** é uma conta (iCloud, Google), uma fonte (arquivos do aparelho: duas extrações do mesmo celular dividem a
conta) ou um aparelho (Google One). Chave opaca ``<app>:<n>`` conferida aqui, nunca montada em SQL. Só itens
``principal()`` de fontes ``ativa()``, como o resto do caso."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict

from kinsight.fontes_ativas import rotulos as rotulos_das_fontes
from kinsight.marcadores import listar as listar_marcadores
from kinsight.query import APPS_ACERVO, SQL_COMPARTILHADO, ativa, principal

APPS = tuple(a for a, c in APPS_ACERVO.items() if c == "arquivos")  # a ordem da lista de raízes
ORIGEM = {
    "icloud_drive": "iCloud Drive",
    "google_drive": "Google Drive",
    "google_one": "Backup do Google One",
    "icloud_backup": "Backup do iCloud",
    "aparelho": "Arquivos do aparelho",
}
# o que separa uma raiz da outra, em SQL (``c`` = conversas, ``a`` = audios)
_CHAVE = "(CASE c.app WHEN 'aparelho' THEN a.fonte_id WHEN 'google_one' THEN c.id ELSE coalesce(c.conta_id, 0) END)"
_VISIVEL = (
    f"FROM conversas c JOIN audios a ON a.conversa_id = c.id "
    f"WHERE c.app = ? AND {_CHAVE} = ? AND {ativa()} AND {principal()}"
)
ORDENS = {  # nome → ORDER BY (``{d}`` = ASC ou DESC; o que não tem valor fica no fim); ``a.id`` sempre desempata
    "nome": "a.nome COLLATE NOCASE {d}",
    "tamanho": "a.tamanho IS NULL, a.tamanho {d}",
    "data": "a.ts_epoch IS NULL, a.ts_epoch {d}",
    "tipo": "a.tipo {d}, a.ext {d}",
    "caminho": "c.jid COLLATE NOCASE {d}, a.nome COLLATE NOCASE {d}",
}
MAX_LIMITE = 500


def ler_raiz(raiz: str) -> tuple[str, int] | None:
    """``"google_drive:3"`` → (app, n); ``None`` se a chave não é de uma raiz possível."""
    app, _, n = (raiz or "").partition(":")
    return (app, int(n)) if app in APPS and n.isdigit() else None


def _caminho(app: str, jid: str) -> str:
    """A pasta de uma conversa (ver o docstring do módulo), sem barras nas pontas; ``""`` = a raiz."""
    if app == "google_one":
        return ""
    return jid.partition(":")[2].replace("\\", "/").strip("/")


def _conta_rotulo(r: sqlite3.Row) -> str:
    return r["conta_rotulo"] or r["conta_email"] or r["conta_numero"] or "conta sem nome"


def raizes(conn: sqlite3.Connection) -> list[dict]:
    """Uma raiz por (origem, conta, fonte ou aparelho), com a contagem e o tamanho dos arquivos."""
    nomes = rotulos_das_fontes(conn)
    marcas = ",".join("?" * len(APPS))
    linhas = conn.execute(
        f"SELECT c.app, {_CHAVE} AS n, min(c.id) AS conversa, count(*) AS qtd, coalesce(sum(a.tamanho), 0) AS tam, "
        "sum(a.deleted != 0) AS apagados, ct.rotulo AS conta_rotulo, ct.email AS conta_email, "
        "ct.numero AS conta_numero, min(c.jid) AS jid "
        "FROM conversas c JOIN audios a ON a.conversa_id = c.id LEFT JOIN contas ct ON ct.id = c.conta_id "
        f"WHERE c.app IN ({marcas}) AND {ativa()} AND {principal()} GROUP BY c.app, n",
        APPS,
    ).fetchall()
    saida = []
    for r in linhas:
        if r["app"] == "aparelho":
            quem = (nomes.get(r["n"]) or {}).get("curto") or f"fonte {r['n']}"
        elif r["app"] == "google_one":
            quem = r["jid"].partition(":")[2].removeprefix("g1_") or "aparelho"
        else:
            quem = _conta_rotulo(r)
        saida.append(
            {
                "id": f"{r['app']}:{r['n']}",
                "app": r["app"],
                "origem": ORIGEM[r["app"]],
                "rotulo": f"{ORIGEM[r['app']]} — {quem}",
                "n": r["qtd"],
                "tamanho": r["tam"],
                "apagados": r["apagados"],
            }
        )
    saida.sort(key=lambda x: (APPS.index(x["app"]), x["rotulo"].casefold(), x["id"]))
    return saida


def _pastas(conn: sqlite3.Connection, app: str, n: int) -> dict[int, dict]:
    """As conversas (pastas) da raiz com a contagem: {conversa: {caminho, n, tamanho}}; a única leitura por raiz."""
    return {
        r["id"]: {"caminho": _caminho(app, r["jid"]), "n": r["qtd"], "tamanho": r["tam"]}
        for r in conn.execute(
            f"SELECT c.id, c.jid, count(*) AS qtd, coalesce(sum(a.tamanho), 0) AS tam {_VISIVEL} GROUP BY c.id",
            (app, n),
        )
    }


def existe(conn: sqlite3.Connection, raiz: str) -> bool:
    r = ler_raiz(raiz)
    return bool(r and conn.execute(f"SELECT 1 {_VISIVEL} LIMIT 1", r).fetchone())


def _like(texto: str) -> str:
    return "%" + texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def marcas_por_id(
    conn: sqlite3.Connection, ids: list[int]
) -> tuple[dict[int, int | None], dict[int, int | None], dict[int, list[str]]]:
    """Relevância e marcadores dos itens da página (à parte: uma junção multiplicaria linhas e quebraria o LIMIT)."""
    em, par = "IN (SELECT value FROM json_each(?))", [json.dumps(ids)]
    ia = {r[0]: r[1] for r in conn.execute(f"SELECT audio_id, relevancia FROM llm_itens WHERE audio_id {em}", par)}
    rev = {r[0]: r[1] for r in conn.execute(f"SELECT audio_id, relevancia FROM revisoes WHERE audio_id {em}", par)}
    marcas: dict[int, list[str]] = defaultdict(list)
    for r in conn.execute(f"SELECT audio_id, tag FROM audio_tags WHERE audio_id {em} ORDER BY audio_id, tag", par):
        marcas[r[0]].append(r[1])
    return ia, rev, marcas


def pasta(
    conn: sqlite3.Connection,
    raiz: str,
    caminho: str = "",
    *,
    q: str | None = None,
    tipo: str | None = None,
    ordem: str = "nome",
    pagina: int = 0,
    limite: int = 100,
) -> dict | None:
    """Subpastas imediatas (com contagem de tudo que há abaixo) e os arquivos da pasta, em páginas. Com ``q`` o nome é
    buscado em toda a raiz (sem subpastas; cada resultado traz o seu caminho). ``None`` = raiz inexistente."""
    chave = ler_raiz(raiz)
    if chave is None or not existe(conn, raiz):
        return None
    app, n = chave
    caminho = caminho.replace("\\", "/").strip("/")
    pastas = _pastas(conn, app, n)
    baixo = ordem.startswith("-")
    por = ORDENS.get(ordem.lstrip("-"), ORDENS["nome"]).format(d="DESC" if baixo else "ASC")
    busca = bool(q and q.strip())

    subs: dict[str, dict] = {}
    aqui: list[int] = []
    for cid, p in pastas.items():
        if p["caminho"] == caminho:
            aqui.append(cid)
        elif not caminho or p["caminho"].startswith(caminho + "/"):
            resto = p["caminho"][len(caminho) :].lstrip("/")
            nome = resto.split("/", 1)[0]
            s = subs.setdefault(nome, {"nome": nome, "caminho": f"{caminho}/{nome}".strip("/"), "n": 0, "tamanho": 0})
            s["n"] += p["n"]
            s["tamanho"] += p["tamanho"]
    if caminho and not aqui and not subs and not busca:
        return None

    where, par = "", [app, n]
    if busca:
        where += " AND a.nome LIKE ? ESCAPE '\\'"
        par.append(_like(q.strip()))
    else:
        where += " AND c.id IN (SELECT value FROM json_each(?))"
        par.append(json.dumps(sorted(aqui)))
    if tipo:
        where += " AND a.tipo = ?"
        par.append(tipo)
    total = conn.execute(f"SELECT count(*) {_VISIVEL}{where}", par).fetchone()[0]
    limite = max(0, min(limite, MAX_LIMITE))
    itens: list[dict] = []
    if limite:
        linhas = conn.execute(
            "SELECT a.id, a.nome, a.ext, a.tipo, a.tamanho, a.ts_utc, a.sha256, a.deleted, a.conversa_id, c.jid, "
            f"{SQL_COMPARTILHADO} AS compartilhado, a.fonte_id {_VISIVEL}{where} "
            f"ORDER BY {por}, a.id LIMIT ? OFFSET ?",
            [*par, limite, max(0, pagina) * limite],
        ).fetchall()
        ia, rev, marcas = marcas_por_id(conn, [r["id"] for r in linhas])
        for r in linhas:
            itens.append(
                {
                    "id": r["id"],
                    "nome": r["nome"],
                    "ext": r["ext"],
                    "tipo": r["tipo"],
                    "tamanho": r["tamanho"],
                    "ts_utc": r["ts_utc"],
                    "sha256": r["sha256"],
                    "apagado": bool(r["deleted"]),
                    "compartilhado": bool(r["compartilhado"]) if app == "google_drive" else False,
                    "relevancia": rev.get(r["id"]),
                    "relevancia_ia": ia.get(r["id"]),
                    "marcadores": marcas.get(r["id"], []),
                    "caminho": _caminho(app, r["jid"]),
                    "conversa_id": r["conversa_id"],
                }
            )
    return {
        "raiz": raiz,
        "caminho": caminho,
        "pastas": [] if busca else sorted(subs.values(), key=lambda s: (s["nome"].casefold(), s["nome"])),
        "itens": itens,
        "total": total,
        "pagina": max(0, pagina),
        "limite": limite,
        "busca": busca,
        "marcadores": [{"nome": m["nome"], "cor": m["cor"]} for m in listar_marcadores(conn)],
    }


def ids_validos(conn: sqlite3.Connection, ids: list[int]) -> list[int]:
    """Dos ``ids`` pedidos, os que são arquivos visíveis do caso, na ordem pedida (o visualizador abre estes itens)."""
    marcas = ",".join("?" * len(APPS))
    achados = {
        r[0]
        for r in conn.execute(
            f"SELECT a.id FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE c.app IN ({marcas}) "
            f"AND {ativa()} AND {principal()} AND a.id IN (SELECT value FROM json_each(?))",
            (*APPS, json.dumps(ids)),
        )
    }
    return [i for i in ids if i in achados]


def localizar(conn: sqlite3.Connection, *, item: int | None = None, conversa: int | None = None) -> dict | None:
    """Para onde vai um link de conversa (ou item) de acervo ``arquivos``: a raiz, a pasta e o item."""
    marcas = ",".join("?" * len(APPS))
    if item is not None:
        r = conn.execute(
            f"SELECT c.id AS conversa, c.app, c.jid, c.conta_id, a.fonte_id, a.id AS item FROM audios a "
            f"JOIN conversas c ON c.id = a.conversa_id WHERE a.id = ? AND c.app IN ({marcas})",
            (item, *APPS),
        ).fetchone()
    elif conversa is not None:
        r = conn.execute(
            "SELECT c.id AS conversa, c.app, c.jid, c.conta_id, "
            "(SELECT min(fonte_id) FROM audios WHERE conversa_id = c.id) AS fonte_id, NULL AS item "
            f"FROM conversas c WHERE c.id = ? AND c.app IN ({marcas})",
            (conversa, *APPS),
        ).fetchone()
    else:
        return None
    if r is None:
        return None
    n = {"aparelho": r["fonte_id"], "google_one": r["conversa"]}.get(r["app"], r["conta_id"] or 0)
    return {"raiz": f"{r['app']}:{n}", "caminho": _caminho(r["app"], r["jid"]), "item": r["item"]}
