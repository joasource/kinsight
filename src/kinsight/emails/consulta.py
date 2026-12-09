"""Consultas da página E-mails: caixas, lista de fios e fio aberto. Só itens principais de fontes ativas.

Cada conta tem os seus fios; com mais de uma conta à vista, os fios de contas diferentes que têm o mesmo e-mail (mesmo
Message-ID) viram uma linha só. Cada item continua à parte: é a prova de que o e-mail estava naquela conta."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict

from kinsight.emails import busca as _busca
from kinsight.emails.indice import NOMES_PASTAS, SQL_FALTA_LER
from kinsight.marcadores import listar as listar_marcadores
from kinsight.query import ativa, principal

_VISIVEL = f"FROM emails e JOIN audios a ON a.id = e.item_id WHERE {ativa()} AND {principal()}"
_TRECHO = 200


def _j(texto: str | None) -> list:
    return json.loads(texto) if texto else []


def _recorte(conta: int | None, fonte: int | None, so: set[int] | None = None) -> tuple[str, list]:
    """Filtro de conta e fonte. ``so``: só estes itens (o recorte do Caso portátil; ``None`` = todos os do caso)."""
    w, p = "", []
    if so is not None:
        w, p = " AND a.id IN (SELECT value FROM json_each(?))", [json.dumps(sorted(so))]
    if conta is not None:
        w, p = w + " AND a.conta_id = ?", [*p, conta]
    if fonte is not None:
        w, p = w + " AND a.fonte_id = ?", [*p, fonte]
    return w, p


def _nome_pasta(chave: str) -> str:
    return NOMES_PASTAS.get(chave, chave)


def _contagem(c: Counter) -> list[dict]:
    return [{"nome": k, "n": c[k]} for k in sorted(c, key=lambda k: (k.casefold(), k))]


def caixas(
    conn: sqlite3.Connection, conta: int | None = None, fonte: int | None = None, so: set[int] | None = None
) -> dict:
    w0, p0 = _recorte(None, None, so)
    contas = [
        dict(r)
        for r in conn.execute(
            "SELECT k.id, k.numero, k.email, k.rotulo, x.n FROM contas k JOIN "
            f"(SELECT a.conta_id AS id, count(*) AS n {_VISIVEL}{w0} GROUP BY a.conta_id) x ON x.id = k.id "
            "ORDER BY k.numero, k.id",
            p0,
        )
    ]
    w, p = _recorte(conta, fonte, so)
    pastas, rotulos, categorias, marcas = Counter(), Counter(), Counter(), Counter()
    sem_cabecalhos = total = 0
    for r in conn.execute(f"SELECT e.pasta, e.rotulos, e.categoria, {SQL_FALTA_LER} AS falta_ler {_VISIVEL}{w}", p):
        total += 1
        pastas[r["pasta"]] += 1
        rotulos.update(_j(r["rotulos"]))
        if r["categoria"]:
            categorias[r["categoria"]] += 1
        sem_cabecalhos += r["falta_ler"]
    for r in conn.execute(
        f"SELECT t.tag, count(*) FROM audio_tags t WHERE t.audio_id IN (SELECT a.id {_VISIVEL}{w}) GROUP BY t.tag", p
    ):
        marcas[r[0]] = r[1]
    ordem = list(NOMES_PASTAS)
    chaves = sorted(pastas, key=lambda k: (ordem.index(k) if k in ordem else len(ordem), k.casefold(), k))
    return {
        "total": total,
        "sem_cabecalhos": sem_cabecalhos,
        "contas": contas,
        "pastas": [{"chave": k, "nome": _nome_pasta(k), "n": pastas[k]} for k in chaves],
        "rotulos": _contagem(rotulos),
        "categorias": _contagem(categorias),
        "marcadores": [
            {"nome": m["nome"], "cor": m["cor"], "n": marcas[m["nome"]]}
            for m in listar_marcadores(conn)
            if marcas[m["nome"]]
        ],
    }


def agrupar_fios(
    conn: sqlite3.Connection, conta: int | None, fonte: int | None, so: set[int] | None = None
) -> list[list[sqlite3.Row]]:
    """Os fios do recorte, juntando os de contas diferentes pelo Message-ID; mensagens em ordem de data."""
    w, p = _recorte(conta, fonte, so)
    linhas = conn.execute(
        "SELECT a.id, a.conta_id, a.msg_uid, a.ts_epoch, e.fio, e.pasta, e.rotulos, e.categoria "
        f"{_VISIVEL}{w} ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id",
        p,
    ).fetchall()
    pai: dict[str, str] = {}

    def raiz(x: str) -> str:
        while pai.setdefault(x, x) != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    primeiro: dict[str, sqlite3.Row] = {}
    for r in linhas:
        uid = r["msg_uid"]
        if not uid or uid.startswith("gmail:"):
            continue
        antes = primeiro.setdefault(uid, r)
        if antes["conta_id"] != r["conta_id"]:
            a, b = sorted((raiz(antes["fio"]), raiz(r["fio"])))
            pai[b] = a
    grupos: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in linhas:
        grupos[raiz(r["fio"])].append(r)
    return list(grupos.values())


def _mensagens(linhas: list) -> list[list]:
    """O mesmo e-mail em contas diferentes é uma mensagem com várias cópias; na mesma conta (o "alterado" do Gmail),
    são duas mensagens."""
    saida: list[list] = []
    por_uid: dict[str, list[list]] = defaultdict(list)
    for r in linhas:
        uid = r["msg_uid"]
        real = uid and not uid.startswith("gmail:")
        grupo = None
        if real:
            grupo = next((g for g in por_uid[uid] if all(x["conta_id"] != r["conta_id"] for x in g)), None)
        if grupo is None:
            grupo = []
            saida.append(grupo)
            if real:
                por_uid[uid].append(grupo)
        grupo.append(r)
    return saida


def _por_id(conn: sqlite3.Connection, ids: list[int]) -> tuple[dict[int, sqlite3.Row], dict[int, list[str]]]:
    em, par = "IN (SELECT value FROM json_each(?))", [json.dumps(ids)]  # a lista inteira passa do limite de "?"
    itens = {
        r["id"]: r
        for r in conn.execute(
            "SELECT a.id, a.origem, a.conta_id, a.fonte_id, a.msg_uid, a.nome, a.texto, a.ts_utc, a.remetente, "
            "a.remetente_nome, a.de_titular, a.deleted, a.estado_origem, a.sha256, a.detalhes, e.fio, e.para, e.cc, "
            "e.cco, e.pasta, e.rotulos, e.lido, e.tem_anexo, e.so_cabecalho, e.contentor_id, "
            f"NOT {SQL_FALTA_LER} AS cabecalhos_lidos, "
            "l.relevancia AS relevancia_ia, r.relevancia FROM emails e JOIN audios a ON a.id = e.item_id "
            "LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes r ON r.audio_id = a.id "
            f"WHERE a.id {em}",
            par,
        )
    }
    marcas: dict[int, list[str]] = defaultdict(list)
    for r in conn.execute(f"SELECT audio_id, tag FROM audio_tags WHERE audio_id {em} ORDER BY audio_id, tag", par):
        marcas[r[0]].append(r[1])
    return itens, marcas


def _corpo(texto: str | None) -> str:
    t = texto or ""
    if t.startswith("Assunto: "):
        t = t.partition("\n")[2]
    return t.strip()


def _maior(valores) -> int | None:
    return max((v for v in valores if v is not None), default=None)


def _resumo(msgs: list[list], itens: dict, marcas: dict, fio: str) -> dict:
    todos = [itens[x["id"]] for g in msgs for x in g]
    ultima = [itens[x["id"]] for x in msgs[-1]]
    quem = ["eu" if m["de_titular"] else m["remetente_nome"] or m["remetente"] or "(sem remetente)" for m in todos]
    return {
        "fio": fio,
        "mensagens": len(msgs),
        "assunto": todos[0]["nome"],
        "correspondentes": list(dict.fromkeys(quem)),
        "trecho": " ".join(_corpo(ultima[0]["texto"]).split())[:_TRECHO],
        "ts_utc": ultima[0]["ts_utc"],
        "ids": [m["id"] for m in todos],
        "ids_recente": [m["id"] for m in ultima],
        "contas": sorted({m["conta_id"] for m in todos}),
        "pastas": sorted({m["pasta"] for m in todos}),
        "rotulos": sorted({x for m in todos for x in _j(m["rotulos"])}),
        "marcadores": sorted({x for m in todos for x in marcas.get(m["id"], [])}),
        "tem_anexo": any(m["tem_anexo"] for m in todos),
        "apagado": any(m["deleted"] for m in todos),
        "spam": any(m["pasta"] == "spam" for m in todos),
        "nao_lido": any(m["lido"] == 0 for m in todos),
        "so_cabecalho": all(m["so_cabecalho"] for m in todos),
        "por_assunto": any(m["fio"].startswith("s") for m in todos),
        "relevancia": _maior(m["relevancia"] for m in todos),
        "relevancia_ia": _maior(m["relevancia_ia"] for m in todos),
    }


def _da_categoria(do_email: str | None, pedida: str) -> bool:
    """ "Principal" é a aba do Gmail para o que não tem categoria (ou é Pessoal); as demais casam pelo nome."""
    if pedida == "Principal":
        return do_email in (None, "", "Pessoal")
    return do_email == pedida


def listar(
    conn: sqlite3.Connection,
    *,
    conta: int | None = None,
    fonte: int | None = None,
    pasta: str | None = None,
    rotulo: str | None = None,
    categoria: str | None = None,
    marcador: str | None = None,
    busca: str | None = None,
    inicio: int = 0,
    limite: int = 100,
    so: set[int] | None = None,
) -> dict:
    """O fio entra se alguma mensagem dele passa nos filtros, e aparece inteiro. Mais recentes primeiro."""
    marcados = None
    if marcador:
        marcados = {r[0] for r in conn.execute("SELECT audio_id FROM audio_tags WHERE tag = ?", (marcador,))}

    achados = None
    b = _busca.analisar(busca)
    if not b.vazia:
        w, p = _busca.condicoes(b)
        w0, p0 = _recorte(None, None, so)
        achados = {r[0] for r in conn.execute(f"SELECT a.id {_VISIVEL}{w0}{w}", [*p0, *p])}

    def passa(r: sqlite3.Row) -> bool:
        return (
            (achados is None or r["id"] in achados)
            and (pasta is None or r["pasta"] == pasta)
            and (rotulo is None or rotulo in _j(r["rotulos"]))
            and (categoria is None or _da_categoria(r["categoria"], categoria))
            and (marcados is None or r["id"] in marcados)
        )

    grupos = [g for g in agrupar_fios(conn, conta, fonte, so) if any(passa(r) for r in g)]
    grupos.sort(key=lambda g: (max(r["ts_epoch"] or -(2**62) for r in g), max(r["id"] for r in g)), reverse=True)
    pagina = grupos[inicio : inicio + limite]
    ids = [r["id"] for g in pagina for r in g]
    itens, marcas = _por_id(conn, ids) if ids else ({}, {})
    return {
        "total": len(grupos),
        "itens": [_resumo(_mensagens(g), itens, marcas, min(r["fio"] for r in g)) for g in pagina],
    }


def localizar(conn: sqlite3.Connection, *, item: int | None = None, conversa: int | None = None) -> dict | None:
    """O fio (e a conta) de um item de e-mail ou, dada a conversa, da mensagem mais recente dela. Serve ao
    redirecionamento de /conversas/<id> (links da Análise, das Pessoas e dos relatórios) para a página E-mails."""
    if item is not None:
        w, p = "a.id = ?", [item]
    elif conversa is not None:
        w, p = "a.conversa_id = ?", [conversa]
    else:
        return None
    r = conn.execute(
        f"SELECT e.fio, a.conta_id, a.id AS item_id {_VISIVEL} AND {w} "
        "ORDER BY a.ts_epoch IS NULL, a.ts_epoch DESC, a.id DESC LIMIT 1",
        p,
    ).fetchone()
    return dict(r) if r else None


def abrir(conn: sqlite3.Connection, fio: str, *, conta: int | None = None, so: set[int] | None = None) -> dict | None:
    grupo = next((g for g in agrupar_fios(conn, conta, None, so) if any(r["fio"] == fio for r in g)), None)
    return None if grupo is None else abrir_grupo(conn, grupo)


def abrir_grupo(conn: sqlite3.Connection, grupo: list[sqlite3.Row]) -> dict:
    """O fio já agrupado por ``agrupar_fios`` (o Caso portátil abre todos de uma vez, sem reagrupar a cada fio)."""
    ids = [r["id"] for r in grupo]
    itens, marcas = _por_id(conn, ids)
    anexos: dict[int, list[dict]] = defaultdict(list)
    for r in conn.execute(
        "SELECT id, audio_id, tipo, nome, mime, tamanho, sha256, (contentor_id IS NOT NULL OR arquivo_local IS NOT "
        f"NULL) AS tem_arquivo FROM anexos WHERE audio_id IN ({','.join('?' * len(ids))}) ORDER BY audio_id, seq",
        ids,
    ):
        a = dict(r)
        anexos[a.pop("audio_id")].append(a | {"tem_arquivo": bool(a["tem_arquivo"])})
    mensagens = []
    for copias in _mensagens(grupo):
        m = itens[copias[0]["id"]]
        mensagens.append(
            {
                "id": m["id"],
                "conta_id": m["conta_id"],
                "fonte_id": m["fonte_id"],
                "ts_utc": m["ts_utc"],
                "assunto": m["nome"],
                "de": m["remetente"],
                "de_nome": m["remetente_nome"],
                "de_titular": bool(m["de_titular"]),
                "para": _j(m["para"]),
                "cc": _j(m["cc"]),
                "cco": _j(m["cco"]),
                "cabecalhos_lidos": bool(m["cabecalhos_lidos"]),
                "pasta": m["pasta"],
                "pasta_nome": _nome_pasta(m["pasta"]),
                "rotulos": _j(m["rotulos"]),
                "texto": _corpo(m["texto"]),
                "apagado": bool(m["deleted"]),
                "estado_origem": m["estado_origem"],
                "so_cabecalho": bool(m["so_cabecalho"]),
                "relatorio_cellebrite": m["origem"] == "ufdr",  # sem .eml: só o corpo que o relatório trouxe
                "tem_original": not m["so_cabecalho"],  # Apple em zip comprimido não tem ponteiro: lê pelo nome
                "sha256": m["sha256"],
                "relevancia": m["relevancia"],
                "relevancia_ia": m["relevancia_ia"],
                "marcadores": sorted({t for x in copias for t in marcas.get(x["id"], [])}),
                "anexos": anexos.get(m["id"], []),
                "detalhes": json.loads(m["detalhes"] or "{}"),
                "copias": [
                    {"id": x["id"], "conta_id": x["conta_id"], "fonte_id": itens[x["id"]]["fonte_id"]} for x in copias
                ],
            }
        )
    chave = min(r["fio"] for r in grupo)
    assunto = mensagens[0]["assunto"]
    return {
        "fio": chave,
        "assunto": assunto,
        "por_assunto": any(r["fio"].startswith("s") for r in grupo),
        "mensagens": mensagens,
    }
