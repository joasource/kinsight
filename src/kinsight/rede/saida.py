"""Saídas da rede: intermediação, comunidades, a rede do recorte, caminhos e as provas de cada ligação."""

from __future__ import annotations

import copy
import gzip
import heapq
import json
import math
import random
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from itertools import pairwise

from kinsight.ingest.paths import format_phone
from kinsight.query import Filtros
from kinsight.rede import disco
from kinsight.rede.base import (
    AMOSTRA_INTERMEDIACAO,
    CAMADAS,
    CAMADAS_CAMINHO,
    CAMADAS_COMUNIDADE,
    CAMADAS_IA,
    CAMADAS_SEM_CAMINHO,
    LIMIAR_FRONTEIRA,
    LIMITE_INTERMEDIACAO_EXATA,
    MAX_PASSOS_CAMINHO,
    MIN_COMUNIDADE,
    NOS_REDE_GRANDE,
    RODADAS_ESTABILIDADE,
    RODADAS_ESTABILIDADE_REDE_GRANDE,
    TIPOS_GOOGLE,
)
from kinsight.rede.modelo import _Aresta, _contraparte, _Rede, _remetente
from kinsight.rede.montagem import _montar
from kinsight.stats.painel import _segundos

# ─── Saídas ──────────────────────────────────────────────────────────────────


def _intermediacao(nos: list[dict], arestas: list[dict]) -> dict[str, float]:
    import networkx as nx

    # Nós e ligações em ordem fixa: a amostra (e a soma) não pode depender da ordem dos conjuntos de onde vieram. A
    # conta e o aparelho do Google ficam fora: soltos no grafo das conversas, mudariam a escala de todos (e a amostra)
    # só por o caso ter retorno do Google.
    g = nx.Graph()
    g.add_nodes_from(sorted(n["id"] for n in nos if n["tipo"] not in TIPOS_GOOGLE))
    g.add_edges_from(
        sorted(
            {
                tuple(sorted((e["source"], e["target"])))
                for e in arestas
                if e["camada"] in ("direta", "grupo", "resposta")
            }
        )
    )
    return _brandes(g, None if g.number_of_nodes() <= LIMITE_INTERMEDIACAO_EXATA else AMOSTRA_INTERMEDIACAO)


def _brandes(g, k: int | None) -> dict[str, float]:
    """A intermediação do ``nx.betweenness_centrality(g, k=k, seed=0)`` (grafo simples, sem peso), com os mesmos
    números e várias vezes mais rápida: nós viram índices de listas em vez de chaves de dicionário."""
    nos = list(g)
    n = len(nos)
    indice = {no: i for i, no in enumerate(nos)}
    vizinhos = [[indice[w] for w in g[v]] for v in nos]
    if k == n:
        k = None
    fontes = range(n) if k is None else [indice[no] for no in random.Random(0).sample(nos, k)]
    total = [0.0] * n
    dist = [-1] * n
    caminhos = [0.0] * n
    anteriores: list[list[int]] = [[] for _ in range(n)]
    delta = [0.0] * n
    for s in fontes:
        dist[s], caminhos[s], anteriores[s] = 0, 1.0, []
        ordem = [s]
        for v in ordem:  # a lista cresce enquanto é percorrida: é a fila da busca em largura
            d, cv = dist[v] + 1, caminhos[v]
            for w in vizinhos[v]:
                if dist[w] < 0:
                    dist[w], caminhos[w], anteriores[w] = d, cv, [v]
                    ordem.append(w)
                elif dist[w] == d:
                    caminhos[w] += cv
                    anteriores[w].append(v)
        for w in reversed(ordem):
            parte = (1 + delta[w]) / caminhos[w]
            for v in anteriores[w]:
                delta[v] += caminhos[v] * parte
            if w != s:
                total[w] += delta[w]
        for v in ordem:
            dist[v], delta[v] = -1, 0.0
    m = n - 1
    if m >= 2:
        if k is None:
            escala = [1 / (m * (m - 1))] * n
        else:  # quem foi origem da amostra não conta a si mesmo
            sorteados = set(fontes)
            escala = [1 / ((k - 1) * (m - 1)) if i in sorteados else 1 / (k * (m - 1)) for i in range(n)]
        total = [t * e for t, e in zip(total, escala, strict=True)]
    return dict(zip(nos, total, strict=True))


def _estabilidade(g, partes: list[set[str]]) -> dict[str, float]:
    """Quanto cada nó fica com os mesmos colegas quando o Louvain roda com outras sementes (0 a 1).

    Para cada rodada extra (sementes fixas 1, 2, …), compara a comunidade do nó na partição principal com o bloco em
    que ele cai na rodada (Jaccard) e tira a média. Perto de 1: o nó é do núcleo; baixo: fica na fronteira entre blocos
    e a comunidade dele é uma escolha do algoritmo, não um fato. Só mede quem entrou numa comunidade numerada.
    """
    import networkx as nx

    rodadas = RODADAS_ESTABILIDADE if g.number_of_nodes() <= NOS_REDE_GRANDE else RODADAS_ESTABILIDADE_REDE_GRANDE
    principal = {no: p for p in partes for no in p}
    soma = dict.fromkeys(principal, 0.0)
    for semente in range(1, rodadas):
        bloco: dict[str, set[str]] = {}
        for q in nx.community.louvain_communities(g, weight="weight", seed=semente):
            for no in q:
                bloco[no] = q
        for no, p in principal.items():
            q = bloco[no]
            soma[no] += len(p & q) / len(p | q)
    n = max(1, rodadas - 1)
    return {no: round(v / n, 4) for no, v in sorted(soma.items())}


def _comunidades(
    nos: list[dict], arestas: list[dict], inter: dict[str, float]
) -> tuple[dict[str, int], list[dict], dict[str, float]]:
    """Comunidades (Louvain, semente fixa) no que se observa de conversa: quem conversa, escreve, responde ou está
    no mesmo grupo.

    Os titulares dos aparelhos ficam de fora (ligam todo mundo e juntariam a rede inteira numa comunidade só); quem
    só fala com o titular fica sem comunidade. Peso da ligação = 1 + log₂(itens), para um grupo muito ativo não
    engolir os outros. Numeradas da maior para a menor; com menos de ``MIN_COMUNIDADE`` membros não ganha número.
    As pontes são os membros com ligação para outra comunidade, pela intermediação. Devolve também a estabilidade de
    cada membro (``_estabilidade``); os nós de fronteira (abaixo de ``LIMIAR_FRONTEIRA``) saem em cada comunidade.
    """
    import networkx as nx

    titulares = {n["id"] for n in nos if n.get("titular")}
    pesos: dict[tuple[str, str], list[float]] = defaultdict(list)
    itens_par: Counter = Counter()
    com_titular: dict[str, set[str]] = defaultdict(set)
    for e in arestas:
        if e["camada"] not in CAMADAS_COMUNIDADE:
            continue
        if e["source"] in titulares or e["target"] in titulares:
            if e["camada"] != "membro":
                t, o = (e["source"], e["target"]) if e["source"] in titulares else (e["target"], e["source"])
                com_titular[o].add(t)
        else:
            a, b = e["source"], e["target"]
            itens_par[frozenset((a, b))] += e["n"]
            pesos[tuple(sorted((a, b)))].append(1 + math.log2(max(1, e["n"])))
    # O Louvain percorre os nós na ordem em que entraram no grafo (embaralhada pela semente): com a entrada em ordem
    # fixa, o mesmo conjunto de ligações dá sempre as mesmas comunidades, qualquer que seja a ordem de chegada.
    g = nx.Graph()
    for (a, b), ps in sorted(pesos.items()):
        g.add_edge(a, b, weight=sum(sorted(ps)))
    if g.number_of_edges() == 0:
        return {}, [], {}
    partes = nx.community.louvain_communities(g, weight="weight", seed=0)
    partes = sorted((p for p in partes if len(p) >= MIN_COMUNIDADE), key=lambda p: (-len(p), min(p)))
    estab = _estabilidade(g, partes) if partes else {}
    de = {no: i for i, p in enumerate(partes, 1) for no in p}
    rotulo = {n["id"]: n["label"] for n in nos}
    tipo = {n["id"]: n["tipo"] for n in nos}
    saida = []
    for i, p in enumerate(partes, 1):
        forca = {no: sum(d["weight"] for _, _, d in g.edges(no, data=True)) for no in p}
        pontes = {
            no: sorted({de.get(v) for v in g.neighbors(no) if de.get(v) != i and de.get(v) is not None}) for no in p
        }
        pontes = {no: cs for no, cs in sorted(pontes.items()) if cs}
        pessoas = [no for no in p if tipo.get(no) in ("pessoa", "titular")]
        principais = sorted(pessoas or p, key=lambda no: (-forca[no], no))[:3]
        saida.append(
            {
                "id": i,
                "membros": len(p),
                "pessoas": len(pessoas),
                "grupos": sum(1 for no in p if tipo.get(no) == "grupo"),
                "itens": sum(itens_par[frozenset((a, b))] for a, b in g.subgraph(p).edges()),
                "titulares": sorted({t for no in p for t in com_titular.get(no, ())}),
                "principais": [{"no": no, "label": rotulo.get(no, no)} for no in principais],
                "coesao": round(sum(estab[no] for no in sorted(p)) / len(p), 4),
                "fronteira": [
                    {"no": no, "label": rotulo.get(no, no), "estabilidade": estab[no]}
                    for no in sorted(p, key=lambda no: (estab[no], no))
                    if estab[no] < LIMIAR_FRONTEIRA
                ][:10],
                "pontes": [
                    {"no": no, "label": rotulo.get(no, no), "comunidades": cs}
                    for no, cs in sorted(pontes.items(), key=lambda kv: (-inter.get(kv[0], 0), -forca[kv[0]]))[:5]
                ],
            }
        )
    return de, saida, estab


def juntar_dos_nos(*nos: str | None) -> set[int]:
    """Os aparelhos com as contas juntadas que os nós pedem (``a:<fonte>``)."""
    return {int(n[2:]) for n in nos if n and n.startswith("a:") and n[2:].isdigit()}


def rede(
    conn: sqlite3.Connection,
    tz: str,
    f: Filtros | None = None,
    max_direto: int = 3,
    juntar: Iterable[int] = (),
    contas: Mapping[int, str] | None = None,
) -> dict:
    """Nós (pessoas, titulares, grupos, arquivos compartilhados) e arestas por camada, com as contagens.
    ``juntar``: aparelhos (fontes) cujas contas viram um titular só; ``contas``: conta → junta, separada ou oculta
    (vale sobre o aparelho)."""
    # Cópia: quem usa pode mexer no resultado sem estragar o que está no cache.
    return copy.deepcopy(_saida(_montar(conn, tz, f, max_direto, juntar, contas), max_direto))


def rede_compactada(
    conn: sqlite3.Connection,
    tz: str,
    f: Filtros | None = None,
    max_direto: int = 3,
    juntar: Iterable[int] = (),
    contas: Mapping[int, str] | None = None,
) -> bytes:
    """A mesma resposta de ``rede`` já em JSON compactado, guardada com a rede: repetir o pedido não copia, converte nem
    compacta de novo (em casos grandes, mais de um segundo)."""
    r = _montar(conn, tz, f, max_direto, juntar, contas)
    if max_direto not in r.respostas:
        texto = json.dumps(_saida(r, max_direto), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        r.respostas[max_direto] = gzip.compress(texto.encode(), compresslevel=5, mtime=0)
        if r.guardar:
            disco.gravar(r, *r.guardar)
    return r.respostas[max_direto]


def _saida(r: _Rede, max_direto: int) -> dict:
    if max_direto not in r.saida:
        r.saida[max_direto] = _calcular_saida(r, max_direto)
    return r.saida[max_direto]


def _calcular_saida(r: _Rede, max_direto: int) -> dict:
    arestas = []
    grau: Counter = Counter()
    itens: Counter = Counter()
    ligacoes: Counter = Counter()
    for e in r.arestas.values():
        arestas.append(
            {
                "source": e.a,
                "target": e.b,
                "camada": e.camada,
                "n": e.n,
                "por_tipo": dict(e.por_tipo),
                "ab": e.ab,
                "ba": e.ba,
                "ligacoes": e.lig,
                "ligacoes_atendidas": e.lig_atendidas,
                "ligacoes_seg": e.lig_seg,
                "primeiro": e.primeiro,
                "ultimo": e.ultimo,
                "conversas": sorted(e.conversas),
                "admin": e.admin,
                "saiu": e.saiu,
                "origem": "ia" if e.camada in CAMADAS_IA else "observado",
                "via": [{"no": no, "n": n} for no, n in e.via.most_common()],
                "nomes": e.nomes,
                "pix": e.pix,
                "fatos": e.fatos,
                "valor": round(e.valor, 2) if e.valor else None,
                **({"google": e.google} if e.camada == "google" else {}),
            }
        )
        if e.camada in ("direta", "grupo", "resposta"):
            for x in (e.a, e.b):
                grau[x] += 1
                itens[x] += e.n
                ligacoes[x] += e.lig
    nos = list(r.nos.values())
    inter = _intermediacao(nos, arestas)
    for n in nos:
        n["grau"] = grau[n["id"]]
        n["itens"] = itens[n["id"]]
        n["ligacoes"] = ligacoes[n["id"]]
        n["intermediacao"] = round(inter.get(n["id"], 0.0), 4)
    comunidade, comunidades, estabilidade = _comunidades(nos, arestas, inter)
    for n in nos:
        n["comunidade"] = comunidade.get(n["id"])
        n["estabilidade"] = estabilidade.get(n["id"])
    datas = [x for e in r.arestas.values() for x in (e.primeiro, e.ultimo) if x]
    return {
        "nos": nos,
        "arestas": arestas,
        "periodo": {"primeiro": min(datas) if datas else None, "ultimo": max(datas) if datas else None},
        "max_direto": max_direto,
        "comunidades": comunidades,
        "aparelhos": r.aparelhos,
    }


def refazer(g: dict) -> dict:
    """A rede ``g`` (resposta de ``rede``) depois de alguém tirar arestas dela: some o nó que ficou sem ligação (menos
    o titular do aparelho) e refazem-se a intermediação, as comunidades e o período, que dependem das arestas. Os
    aparelhos e os limites ficam como estão. Mesma conta de ``_calcular_saida``: sai a rede que o servidor montaria se
    as arestas tiradas nunca tivessem existido (o Caso portátil leva só as camadas que o recorte leva)."""
    usados = {x for e in g["arestas"] for x in (e["source"], e["target"])}
    nos = [n for n in g["nos"] if n["id"] in usados or n.get("titular")]
    inter = _intermediacao(nos, g["arestas"])
    comunidade, comunidades, estabilidade = _comunidades(nos, g["arestas"], inter)
    for n in nos:
        n["intermediacao"] = round(inter.get(n["id"], 0.0), 4)
        n["comunidade"] = comunidade.get(n["id"])
        n["estabilidade"] = estabilidade.get(n["id"])
    datas = [x for e in g["arestas"] for x in (e["primeiro"], e["ultimo"]) if x]
    return {
        **g,
        "nos": nos,
        "periodo": {"primeiro": min(datas) if datas else None, "ultimo": max(datas) if datas else None},
        "comunidades": comunidades,
    }


def custo_passo(itens: int) -> float:
    """Custo de um passo do caminho: 1 + 0,1/log₂(itens + 2), sempre entre 1 e 1,1."""
    return 1 + 0.1 / math.log2(itens + 2)


def menores_caminhos(pares: Mapping[tuple[str, str], int], a: str, b: str, k: int) -> list[list[str]]:
    """Até ``k`` caminhos simples de ``a`` a ``b`` (Yen sobre Dijkstra), do mais barato ao mais caro. ``pares`` dá, para
    cada par de nós (em ordem), o total de itens das ligações; o custo vem de ``custo_passo``. O custo é somado em
    inteiros (nano-unidades) e o empate entre caminhos de mesmo custo se desfaz pela lista de nós: a mesma conta, passo
    a passo, está em ``caminhosRede`` (``web/src/lib/rede.ts``) e os dois lados passam pelo mesmo caso de teste
    (``web/src/lib/rede_caminho.fixture.json``), então o pacote portátil mostra os mesmos caminhos da interface."""
    vizinhos: dict[str, dict[str, int]] = defaultdict(dict)
    for (x, y), n in pares.items():
        custo = round(custo_passo(n) * 1e9)
        vizinhos[x][y] = vizinhos[y][x] = custo
    if a == b or a not in vizinhos or b not in vizinhos:
        return []

    def custo_de(caminho: tuple[str, ...]) -> int:
        return sum(vizinhos[x][y] for x, y in pairwise(caminho))

    def dijkstra(origem: str, nos_fora: set[str], arestas_fora: set[tuple[str, str]]) -> tuple[str, ...] | None:
        fila: list[tuple[int, tuple[str, ...]]] = [(0, (origem,))]
        fechados: set[str] = set()
        while fila:
            custo, caminho = heapq.heappop(fila)
            no = caminho[-1]
            if no in fechados:
                continue
            if no == b:
                return caminho
            fechados.add(no)
            for viz, c in vizinhos[no].items():
                if viz not in fechados and viz not in nos_fora and (no, viz) not in arestas_fora:
                    heapq.heappush(fila, (custo + c, (*caminho, viz)))
        return None

    primeiro = dijkstra(a, set(), set())
    if primeiro is None:
        return []
    achados = [primeiro]
    candidatos: list[tuple[int, tuple[str, ...]]] = []
    vistos = {primeiro}
    while len(achados) < k:
        anterior = achados[-1]
        for i in range(len(anterior) - 1):
            raiz = anterior[: i + 1]
            proibidas = {(p[i], p[i + 1]) for p in achados if p[: i + 1] == raiz}
            resto = dijkstra(raiz[-1], set(raiz[:-1]), proibidas)
            if resto is not None:
                novo = (*raiz[:-1], *resto)
                if novo not in vistos:
                    vistos.add(novo)
                    heapq.heappush(candidatos, (custo_de(novo), novo))
        if not candidatos:
            break
        proximo = heapq.heappop(candidatos)[1]
        if len(proximo) - 1 > MAX_PASSOS_CAMINHO:
            break
        achados.append(proximo)
    return [list(c) for c in achados if len(c) - 1 <= MAX_PASSOS_CAMINHO]


def caminhos(
    conn: sqlite3.Connection,
    tz: str,
    f: Filtros | None,
    a: str,
    b: str,
    camadas: list[str] | None = None,
    *,
    max_direto: int = 3,
    k: int = 4,
    provas: int = 3,
    juntar: Iterable[int] = (),
    contas: Mapping[int, str] | None = None,
) -> dict:
    """Os caminhos mais curtos de ``a`` até ``b`` (o principal e até ``k - 1`` alternativos), com a prova de cada passo.

    Conta primeiro o número de passos; entre caminhos do mesmo tamanho, vence o de ligações mais fortes (ver
    ``custo_passo``: cada passo custa entre 1 e 1,1, então um caminho mais longo nunca vence um mais curto, por fracas
    que sejam as ligações deste). Cada passo traz as camadas que ligam o par (das pedidas) e os primeiros itens de
    cada uma, em ordem de tempo.
    """
    usar = (set(camadas or CAMADAS_CAMINHO) & set(CAMADAS)) - CAMADAS_SEM_CAMINHO
    r = _montar(conn, tz, f, max_direto, {*juntar, *juntar_dos_nos(a, b)}, contas)
    rotulo = {no: d["label"] for no, d in r.nos.items()}
    if a not in r.nos or b not in r.nos:
        return {"a": a, "b": b, "caminhos": [], "rotulos": _rotulos(rotulo, (a, b))}
    pares: dict[tuple[str, str], list[_Aresta]] = defaultdict(list)
    for e in r.arestas.values():
        if e.camada in usar:
            pares[tuple(sorted((e.a, e.b)))].append(e)
    saida = menores_caminhos({par: sum(e.n for e in es) for par, es in pares.items()}, a, b, k)
    resultado = []
    for caminho in saida:
        passos = []
        for x, y in pairwise(caminho):
            es = sorted(pares[tuple(sorted((x, y)))], key=lambda e: (e.camada in CAMADAS_IA, -e.n))
            passos.append(
                {
                    "a": x,
                    "b": y,
                    "ligacoes": [
                        {
                            "camada": e.camada,
                            "n": e.n,
                            "origem": "ia" if e.camada in CAMADAS_IA else "observado",
                            "primeiro": e.primeiro,
                            "ultimo": e.ultimo,
                            "itens": _itens(conn, r, e, provas, 0) if e.itens else [],
                        }
                        for e in es
                    ],
                }
            )
        resultado.append({"nos": caminho, "passos": passos})
    nos = {no for c in saida for no in c} | {a, b}
    return {"a": a, "b": b, "caminhos": resultado, "rotulos": _rotulos(rotulo, nos)}


def _rotulos(rotulo: dict[str, str], nos: Iterable[str]) -> dict[str, str]:
    return {no: rotulo.get(no, no) for no in nos}


def itens_do_vinculo(
    conn: sqlite3.Connection,
    tz: str,
    f: Filtros | None,
    a: str,
    b: str,
    camada: str,
    *,
    max_direto: int = 3,
    limite: int = 100,
    offset: int = 0,
    juntar: Iterable[int] = (),
    contas: Mapping[int, str] | None = None,
) -> dict:
    """Os itens que sustentam uma aresta (a prova), em ordem de tempo, com quem enviou."""
    r = _montar(conn, tz, f, max_direto, {*juntar, *juntar_dos_nos(a, b)}, contas)
    e = r.arestas.get((*sorted((a, b)), camada))
    if not e or not e.itens:
        return {"total": 0, "itens": []}
    return {"total": len(e.itens), "itens": _itens(conn, r, e, limite, offset)}


def provas_das_arestas(
    conn: sqlite3.Connection,
    tz: str,
    f: Filtros | None,
    chaves: Iterable[tuple[str, str, str]],
    n: int = 3,
    max_direto: int = 3,
    juntar: Iterable[int] = (),
    contas: Mapping[int, str] | None = None,
) -> dict[tuple[str, str, str], list[dict]]:
    """Os primeiros ``n`` itens de cada ligação ``(a, b, camada)``, montando a rede uma vez só."""
    r = _montar(conn, tz, f, max_direto, juntar, contas)
    saida = {}
    for a, b, camada in chaves:
        e = r.arestas.get((*sorted((a, b)), camada))
        saida[(a, b, camada)] = _itens(conn, r, e, n, 0) if e and e.itens else []
    return saida


def _itens(conn: sqlite3.Connection, r: _Rede, e: _Aresta, limite: int, offset: int) -> list[dict]:
    ids = e.itens
    rows = conn.execute(
        """SELECT a.id, a.conversa_id, a.tipo, a.ts_local, a.de_titular, a.remetente, a.remetente_nome,
                  a.fonte_id, a.origem_id, a.iped_id, a.conta_id,
                  a.duracao, a.detalhes, substr(coalesce(a.texto, a.transcricao, a.midia, a.nome), 1, 280) AS texto,
                  c.tipo AS ctipo, c.rotulo, c.nome, c.numero, c.jid, coalesce(a.app, c.app) AS app
           FROM audios a JOIN conversas c ON c.id = a.conversa_id
           WHERE a.id IN (SELECT value FROM json_each(?)) ORDER BY a.ts_epoch, a.id LIMIT ? OFFSET ?""",
        (json.dumps(ids), limite, offset),
    ).fetchall()
    saida = []
    for x in rows:
        titular = r.ident.titular_conta.get(x["conta_id"])
        outro = None if x["ctipo"] == "grupo" else _contraparte(r, x)
        de = _remetente(r, x, titular, outro)
        lig = None
        if x["tipo"] == "ligacao":
            d = json.loads(x["detalhes"] or "{}")
            lig = {
                "segundos": _segundos(d.get("duracao")) or int(x["duracao"] or 0),
                "situacao": d.get("situacao"),
                "video": bool(d.get("video")),
            }
        saida.append(
            {
                "id": x["id"],
                "conversa_id": x["conversa_id"],
                "conversa": x["rotulo"] or x["nome"] or format_phone(x["numero"]) or x["jid"],
                "grupo": x["ctipo"] == "grupo",
                "tipo": x["tipo"],
                "ts_local": x["ts_local"],
                "de": de,
                "de_nome": r.nos[de]["label"] if de in r.nos else x["remetente_nome"],
                "texto": x["texto"],
                "ligacao": lig,
                "nota": e.notas.get(x["id"]),
                "fonte_id": x["fonte_id"],
                "origem_id": x["origem_id"],
                "iped_id": x["iped_id"],
            }
        )
    return saida
