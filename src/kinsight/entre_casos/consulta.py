"""Comparação dos índices: ``cruzar`` (tudo o que os casos têm em comum) e ``onde_aparece`` (uma chave, com as
provas). Devolvem dicionários simples, usados pela API, pela CLI e pelo MCP.

Os índices são lidos já em ordem e juntados por ``heapq.merge``: a memória não cresce com o tamanho dos casos, só
com o número de coincidências. O cache em processo guarda a ordem das chaves, nunca quem pode vê-las: o acesso é
conferido antes, a cada chamada, e os casos liberados fazem parte da chave do cache.
"""

from __future__ import annotations

import heapq
import sqlite3
import threading
from collections import Counter, OrderedDict
from collections.abc import Callable, Collection, Iterator, Mapping
from itertools import combinations, groupby
from operator import itemgetter
from typing import NamedTuple

from kinsight.casos import ConfigCaso
from kinsight.db import get_meta
from kinsight.entre_casos import auditoria, decisoes, elegiveis, visuais
from kinsight.entre_casos.chaves import TIPOS, exibir, gravados, ler_chave
from kinsight.entre_casos.elegiveis import Situacao
from kinsight.entre_casos.forca import FORCAS, PAPEIS, forca, peso
from kinsight.entre_casos.prova import provas as ler_provas
from kinsight.ingest.google.cruzar import imeis_ufdr
from kinsight.query import ativa

AVISO = "Coincidência não prova relação: confira cada chave nas provas de cada caso."
SEM_PROVA = "Índice desatualizado: nada encontrado ao vivo neste caso."
OCULTAVEIS = ("servico", "circulacao")
DECISOES_FILTRO = ("sem_decisao", "confirmado")
ORDENS = ("forca", "dado", "tipo", "itens", "casos", "primeira", "ultima")
_ORDENS_DESCENDENTES = ("forca", "itens", "casos", "ultima")  # o sentido de quem não pede um
LIMITE_MAXIMO = 500
MAX_CACHE = 4
_cache: OrderedDict[tuple, tuple] = OrderedDict()
_trava = threading.Lock()

# uma linha do índice de um caso, para uma chave: (papel, itens, conversas, primeira, ultima, sinal)
_COLUNAS = "papel, itens, conversas, primeira, ultima, sinal"


def _linhas(conn: sqlite3.Connection, i: int, tipos: tuple[str, ...]) -> Iterator[tuple]:
    cur = conn.cursor()
    cur.row_factory = None
    onde = f"WHERE tipo IN ({','.join('?' * len(tipos))}) " if tipos else ""
    cur.execute(f"SELECT tipo, chave, {_COLUNAS} FROM cruz_chaves {onde}ORDER BY tipo, chave, papel", tipos)
    for r in cur:
        yield (r[0], r[1], i, r[2:])


def _visiveis(tipo: str, por_caso: dict[int, list], circulacao: bool) -> dict[int, list]:
    """Tira o que não identifica quem tem em comum. Arquivo que circula em um caso circula: a chave toda sai;
    serviço é de cada papel em cada caso (o número que ali só aparece em propaganda pode ser o titular de outro)."""
    if circulacao:
        return por_caso
    if tipo == "arquivo" and any(x[5] == "circulacao" for xs in por_caso.values() for x in xs):
        return {}
    return {i: v for i, xs in por_caso.items() if (v := [x for x in xs if x[5] not in OCULTAVEIS])}


def _pares(tipo: str, chave: str, por_caso: dict[int, list], ids: list[int], decididos: dict) -> list[tuple]:
    """``(i, j, força, decisão, nota)`` de cada par de casos que tem a chave, inclusive os descartados."""
    pesos = {i: max(peso(tipo, x[0], x[5]) for x in xs) for i, xs in por_caso.items() if xs}
    saida = []
    for i, j in combinations(sorted(pesos), 2):
        a, b = sorted((ids[i], ids[j]))
        decisao, nota = decididos.get((a, b, tipo, chave), (None, None))
        saida.append((i, j, forca(pesos[i], pesos[j]), decisao, nota))
    return saida


def _avaliar(tipo: str, chave: str, por_caso: dict, ids: list[int], decididos: dict) -> tuple | None:
    """``(força 0-2, casos, pares)`` que sustentam o cruzamento, ou None se nenhum par sobrou."""
    pares = [p for p in _pares(tipo, chave, por_caso, ids, decididos) if p[3] != "descartado"]
    if not pares:
        return None
    casos = sorted({i for p in pares for i in p[:2]})
    return max(FORCAS.index(p[2]) for p in pares), casos, pares


def _sem_sugestoes(tipo: str, por_caso: dict[int, list]) -> dict[int, list]:
    return {i: v for i, xs in por_caso.items() if (v := [x for x in xs if peso(tipo, x[0], x[5])])}


class Achado(NamedTuple):
    """Uma chave que sustenta cruzamento, com o que os filtros e a ordenação precisam: eles não releem os índices."""

    tipo: str
    chave: str
    forca: int  # posição em FORCAS
    casos: frozenset[int]  # posições dos casos com ao menos um par não descartado
    itens: int
    papeis: frozenset[str]
    confirmado: bool
    primeira: int | None
    ultima: int | None


def _julgar(
    tipo: str,
    chave: str,
    linhas: list[tuple],
    ids: list[int],
    decididos: dict,
    circulacao: bool,
    sugestoes: bool,
) -> tuple:
    """Uma chave na varredura, sem depender de filtro: ``(força, casos, posições das linhas que contam, papéis,
    confirmada, força sem ocultar, sinal que ocultou)``. A última força só vem quando algo foi ocultado."""
    por_caso: dict[int, list] = {}
    for x in linhas:
        por_caso.setdefault(x[2], []).append(x[3])
    if not sugestoes:
        por_caso = _sem_sugestoes(tipo, por_caso)
    visiveis = _visiveis(tipo, por_caso, circulacao)
    r = _avaliar(tipo, chave, visiveis, ids, decididos)
    rank, casos, contam, papeis, confirmado = None, frozenset(), (), frozenset(), False
    if r:
        rank, casos = r[0], frozenset(r[1])
        usadas = {(i, x) for i in r[1] for x in visiveis[i]}
        contam = tuple(n for n, x in enumerate(linhas) if (x[2], x[3]) in usadas)
        papeis = frozenset(linhas[n][3][0] for n in contam)
        confirmado = any(p[3] == "confirmado" for p in r[2])
    bruto, sinal = None, None
    if visiveis != por_caso and (inteiro := _avaliar(tipo, chave, por_caso, ids, decididos)):
        bruto = inteiro[0]
        sinais = {x[5] for xs in por_caso.values() for x in xs}
        sinal = "circulacao" if "circulacao" in sinais else "servico"
    return rank, casos, contam, papeis, confirmado, bruto, sinal


def _ordem_padrao(a: Achado) -> tuple:
    return -a.forca, -len(a.casos), -a.itens, a.tipo, a.chave


def _examinar_chaves(
    dentro: list[Situacao],
    tipos: tuple[str, ...],
    circulacao: bool,
    sugestoes: bool,
    ignoradas: set,
    decididos: dict,
    por_par: bool = False,
) -> tuple[list[Achado], Counter, Counter]:
    """A varredura dos índices: os achados na ordem padrão; contadas por ``(tipo, força, força sem ocultar,
    sinal)``, as chaves de que algo foi ocultado; e, com ``por_par``, o que cada par de casos teria se fosse
    cruzado sozinho, contado por ``(i, j, tipo, força, papéis, confirmada)``."""
    ids = [s.caso.id for s in dentro]
    achados: list[Achado] = []
    escondidas: Counter = Counter()
    pares: Counter = Counter()
    decididas = {k[2:] for k in decididos}
    # fora as chaves com decisão, o julgamento só depende do tipo e de (caso, papel, sinal) de cada linha, que se
    # repetem aos milhares: julgar uma vez por combinação poupa a maior parte do tempo em casos grandes
    julgados: dict[tuple, tuple] = {}

    def julgar(tipo: str, chave: str, linhas: list[tuple]) -> tuple:
        if (tipo, chave) in decididas:
            return _julgar(tipo, chave, linhas, ids, decididos, circulacao, sugestoes)
        padrao = (tipo, *[(x[2], x[3][0], x[3][5]) for x in linhas])
        if (v := julgados.get(padrao)) is None:
            v = julgados[padrao] = _julgar(tipo, chave, linhas, ids, decididos, circulacao, sugestoes)
        return v

    juntas = heapq.merge(*(_linhas(s.conn, i, tipos) for i, s in enumerate(dentro)))
    for par, grupo in groupby(juntas, key=itemgetter(0, 1)):
        linhas = list(grupo)
        if linhas[0][2] == linhas[-1][2] or par in ignoradas:  # de um caso só (a ordem é por caso)
            continue
        tipo, chave = par
        v = julgar(tipo, chave, linhas)
        rank, casos, contam, papeis, confirmado, bruto, sinal = v
        if por_par:
            # cada par é julgado só com as linhas dos dois: sem os demais, a força, os papéis, a decisão e o que se
            # oculta podem ser outros (e a chave oculta no conjunto pode aparecer no par)
            presentes = sorted({x[2] for x in linhas})
            for i, j in combinations(presentes, 2):
                do_par = v if len(presentes) == 2 else julgar(tipo, chave, [x for x in linhas if x[2] in (i, j)])
                if do_par[0] is not None:
                    pares[i, j, tipo, do_par[0], do_par[3], do_par[4]] += 1
        if bruto is not None:
            escondidas[tipo, rank, bruto, sinal] += 1
        if rank is None:
            continue
        itens, primeira, ultima = 0, None, None
        for n in contam:
            _, n_itens, _, p_, u_, _ = linhas[n][3]
            itens += n_itens
            if p_ is not None and (primeira is None or p_ < primeira):
                primeira = p_
            if u_ is not None and (ultima is None or u_ > ultima):
                ultima = u_
        achados.append(Achado(tipo, chave, rank, casos, itens, papeis, confirmado, primeira, ultima))
    achados.sort(key=_ordem_padrao)
    return achados, escondidas, pares


def _contar(achados: list[Achado], escondidas: Counter, tipos: tuple[str, ...], minimo: int) -> tuple[dict, dict]:
    """``totais`` por força (inclusive abaixo do mínimo) e o que foi oculto e passaria do mínimo, nos tipos pedidos."""
    totais = dict.fromkeys(FORCAS, 0)
    ocultos = dict.fromkeys(OCULTAVEIS, 0)
    for a in achados:
        if not tipos or a.tipo in tipos:
            totais[FORCAS[a.forca]] += 1
    for (tipo, rank, bruto, sinal), n in escondidas.items():
        if (not tipos or tipo in tipos) and bruto >= minimo and (rank is None or rank < minimo):
            ocultos[sinal] += n
    return totais, ocultos


def _varrer(
    dentro: list[Situacao],
    tipos: tuple[str, ...],
    minimo: int,
    circulacao: bool,
    sugestoes: bool,
    ignoradas: set,
    decididos: dict,
) -> tuple[list[tuple], dict, dict]:
    """Para a planilha: ``(ordem, totais, ocultos)`` sem os filtros da tela; cada ``ordem`` termina em tipo e chave."""
    achados, escondidas, _ = _examinar_chaves(dentro, tipos, circulacao, sugestoes, ignoradas, decididos)
    totais, ocultos = _contar(achados, escondidas, tipos, minimo)
    return [_ordem_padrao(a) for a in achados if a.forca >= minimo], totais, ocultos


def _ordenar(achados: list[Achado], ordenar: str, direcao: str | None) -> list[Achado]:
    """Recebe na ordem padrão. Sem data vai sempre para o fim; empate por (tipo, chave)."""
    if ordenar == "forca" and direcao != "asc":
        return achados
    valor = {
        "forca": lambda a: (a.forca, len(a.casos), a.itens),
        "dado": lambda a: exibir(a.tipo, a.chave).casefold(),
        "tipo": lambda a: a.tipo,
        "itens": lambda a: a.itens,
        "casos": lambda a: len(a.casos),
        "primeira": lambda a: a.primeira,
        "ultima": lambda a: a.ultima,
    }[ordenar]
    desc = direcao == "desc" if direcao else ordenar in _ORDENS_DESCENDENTES
    base = sorted(achados, key=lambda a: (a.tipo, a.chave))
    # a ordenação é estável também ao contrário: o desempate continua crescente
    com = sorted((a for a in base if valor(a) is not None), key=valor, reverse=desc)
    return com + [a for a in base if valor(a) is None]


def _filtrar(achados: list[Achado], filtros: dict[str, Callable[[Achado], bool]], menos: str = "") -> list[Achado]:
    ativos = [f for campo, f in filtros.items() if campo != menos]
    return [a for a in achados if all(f(a) for f in ativos)]


def _facetas(achados: list[Achado], filtros: dict) -> dict:
    """Quantas chaves cada valor daria: sobre o resultado atual sem o filtro do próprio campo."""

    def contar(campo: str, valores: tuple, de: Callable[[Achado], Collection], sempre: bool) -> list[dict]:
        n = Counter(v for a in _filtrar(achados, filtros, campo) for v in de(a))
        return [{"valor": v, "n": n[v]} for v in valores if sempre or n[v]]

    return {
        "tipos": contar("tipos", TIPOS, lambda a: (a.tipo,), False),
        "forcas": contar("forcas", FORCAS[::-1], lambda a: (FORCAS[a.forca],), True),
        "papeis": contar("papeis", PAPEIS, lambda a: a.papeis, False),
        "decisoes": contar("decisoes", DECISOES_FILTRO, lambda a: (DECISOES_FILTRO[a.confirmado],), True),
    }


def _matriz(
    dentro: list[Situacao],
    pares: Counter,
    ranks: set[int],
    tipos: tuple[str, ...],
    papeis: list[str] | None,
    decisao: str | None,
    foco: str | None,
) -> list[dict]:
    """Por par de casos, quantas chaves o cruzamento só dos dois traria com os mesmos filtros, e de que tipos."""
    por_par: dict[tuple[int, int], Counter] = {}
    for (i, j, tipo, rank, papeis_par, confirmado), n in pares.items():
        if (
            rank in ranks
            and (not tipos or tipo in tipos)
            and (not papeis or not papeis_par.isdisjoint(papeis))
            and (not decisao or DECISOES_FILTRO[confirmado] == decisao)
            and (not foco or foco in (dentro[i].caso.slug, dentro[j].caso.slug))
        ):
            por_par.setdefault((i, j), Counter())[tipo] += n
    return [
        {
            "casos": [dentro[i].caso.slug, dentro[j].caso.slug],
            "n": sum(c.values()),
            "tipos": [{"valor": t, "n": c[t]} for t in TIPOS if c[t]],
        }
        for (i, j), c in sorted(por_par.items())
    ]


def _periodo(achados: list[Achado]) -> dict:
    """De quando a quando vai o resultado. ``inicio``/``fim`` deixam fora 2% de cada ponta: datas absurdas de
    arquivos (1970, 1980) espremeriam o gráfico."""
    primeiras = sorted(a.primeira for a in achados if a.primeira is not None)
    ultimas = sorted(a.ultima for a in achados if a.ultima is not None)
    if not primeiras or not ultimas:
        return dict.fromkeys(("inicio", "fim", "primeira", "ultima"))
    inicio = primeiras[(len(primeiras) - 1) * 2 // 100]
    fim = ultimas[-((len(ultimas) - 1) * 2 // 100) - 1]
    if inicio >= fim:  # um instante só: um dia para cada lado
        inicio, fim = inicio - 86_400, max(inicio, fim) + 86_400
    return {"inicio": inicio, "fim": fim, "primeira": primeiras[0], "ultima": ultimas[-1]}


def _mesma_extracao(dentro: list[Situacao]) -> list[dict]:
    """Par de casos com a mesma extração: quase tudo coincide, e isso não é vínculo."""
    marcas = []
    for s in dentro:
        sql = f"SELECT upper(sha256) FROM fontes f WHERE sha256 IS NOT NULL AND {ativa('f.id')}"
        marcas.append(
            (
                ("mesmo arquivo de extração", {r[0] for r in s.conn.execute(sql)}),
                ("mesmo IMEI de aparelho", set(imeis_ufdr(s.conn))),
                ("mesmo caso de origem (cópia)", {get_meta(s.conn, "caso_uid")} - {None}),
            )
        )
    saida = []
    for i, j in combinations(range(len(dentro)), 2):
        motivos = [nome for (nome, a), (_, b) in zip(marcas[i], marcas[j], strict=True) if a & b]
        if motivos:
            saida.append({"casos": [dentro[i].caso.slug, dentro[j].caso.slug], "motivos": motivos})
    return saida


def _do_indice(dentro: list[Situacao], tipo: str, chave: str) -> dict[int, list]:
    sql = f"SELECT {_COLUNAS} FROM cruz_chaves WHERE tipo = ? AND chave = ? ORDER BY papel"
    return {i: v for i, s in enumerate(dentro) if (v := [tuple(r) for r in s.conn.execute(sql, (tipo, chave))])}


def _papel(tipo: str, x: tuple) -> dict:
    return {
        "papel": x[0],
        "peso": peso(tipo, x[0], x[5]),
        "itens": x[1],
        "conversas": x[2],
        "primeira": x[3],
        "ultima": x[4],
        "sinal": x[5],
    }


def _par(dentro: list[Situacao], p: tuple) -> dict:
    i, j, f, decisao, nota = p
    return {"casos": [dentro[i].caso.slug, dentro[j].caso.slug], "forca": f, "decisao": decisao, "nota": nota}


def _chave(tipo: str, chave: str) -> dict:
    return {"tipo": tipo, "chave": chave, "exibir": exibir(tipo, chave), "uso": f"{tipo}:{chave}"}


def cruzar(
    inst: sqlite3.Connection,
    usuario: Mapping,
    *,
    casos: list[str] | None = None,
    tipos: list[str] | None = None,
    forca_min: str = "media",
    incluir_circulacao: bool = False,
    incluir_sugestoes: bool = False,
    limite: int = 30,
    offset: int = 0,
    forcas: list[str] | None = None,
    papeis: list[str] | None = None,
    decisao: str | None = None,
    foco: str | None = None,
    ordenar: str = "forca",
    direcao: str | None = None,
    facetas: bool = False,
    dispensar_autorizacao: bool = False,
    escopo: Collection[str] | None = None,
    barreira: Callable[[ConfigCaso], bool] | None = None,
    podar: Callable[[dict], None] | None = None,
    acao: str = "entre_casos_cruzar",
    extra: dict | None = None,
    ip: str | None = None,
) -> dict:
    """As chaves em comum entre dois ou mais casos, da mais forte para a mais fraca. ``limite=0``: só os totais.

    ``incluir_circulacao`` traz também o que foi oculto como serviço (bancos incluídos) ou em circulação.

    ``forcas`` (lista exata) substitui ``forca_min``; ``papeis``, ``decisao``, ``foco`` (só o que este caso tem em
    comum com outros) e a ordenação agem sobre o resultado, sem varrer os índices de novo. ``facetas``: quantas
    chaves cada valor de filtro daria, a ``matriz`` de cada par de casos e o ``periodo`` do resultado inteiro.
    ``totais`` e ``ocultos`` não mudam com esses filtros.

    ``escopo`` e ``barreira``: ver ``elegiveis.participantes``. ``podar`` encurta a resposta no lugar antes da
    auditoria, para ela registrar só o que de fato sai."""
    if forca_min not in FORCAS:
        raise ValueError(f"Força inválida: {forca_min}. Use: {', '.join(FORCAS)}.")
    if invalidos := sorted(set(tipos or ()) - set(TIPOS)):
        raise ValueError(f"Tipo inválido: {', '.join(invalidos)}. Use: {', '.join(TIPOS)}.")
    tipos_ = tuple(sorted(set(tipos or ())))
    if invalidas := sorted(set(forcas or ()) - set(FORCAS)):
        raise ValueError(f"Força inválida: {', '.join(invalidas)}. Use: {', '.join(FORCAS)}.")
    if invalidos := sorted(set(papeis or ()) - set(PAPEIS)):
        raise ValueError(f"Papel inválido: {', '.join(invalidos)}. Use: {', '.join(PAPEIS)}.")
    if decisao is not None and decisao not in DECISOES_FILTRO:
        raise ValueError(f"Decisão inválida: {decisao}. Use: {', '.join(DECISOES_FILTRO)}.")
    if ordenar not in ORDENS:
        raise ValueError(f"Ordenação inválida: {ordenar}. Use: {', '.join(ORDENS)}.")
    if direcao not in (None, "asc", "desc"):
        raise ValueError(f"Direção inválida: {direcao}. Use: asc, desc.")
    ranks = {FORCAS.index(f) for f in forcas} if forcas else set(range(FORCAS.index(forca_min), len(FORCAS)))
    limite, offset = max(0, min(limite, LIMITE_MAXIMO)), max(0, offset)
    filtros = {
        "tipos": list(tipos_),
        "forca_min": forca_min,
        "incluir_circulacao": incluir_circulacao,
        "incluir_sugestoes": incluir_sugestoes,
        "limite": limite,
        "offset": offset,
    }
    # na auditoria, os filtros novos só quando usados
    novos = {
        "forcas": sorted(set(forcas or ()), key=FORCAS.index),
        "papeis": sorted(set(papeis or ())),
        "decisao": decisao,
        "foco": foco,
        "ordenar": ordenar if ordenar != "forca" else None,
        "direcao": direcao,
    }
    filtros |= {k: v for k, v in novos.items() if v}
    with elegiveis.participantes(
        inst, usuario, casos, dispensar_autorizacao=dispensar_autorizacao, escopo=escopo, barreira=barreira
    ) as (dentro, fora):
        ids = [s.caso.id for s in dentro]
        ignoradas = decisoes.chaves_ignoradas(inst)
        decididos = decisoes.decisoes_entre(inst, ids) if ids else {}
        achados, escondidas, pares = [], Counter(), Counter()
        if len(dentro) > 1:
            opcoes = (incluir_circulacao, incluir_sugestoes)
            memo = (
                tuple((s.caso.id, str(s.caso.db_path), *s.versao_indice) for s in dentro),
                opcoes,
                frozenset(ignoradas),
                tuple(sorted(decididos.items())),
            )
            with _trava:
                guardado = _cache.get(memo)
                if guardado:
                    _cache.move_to_end(memo)
            if not guardado:
                guardado = _examinar_chaves(dentro, (), *opcoes, ignoradas, decididos, True)
                with _trava:
                    _cache[memo] = guardado
                    while len(_cache) > MAX_CACHE:
                        _cache.popitem(last=False)
            achados, escondidas, pares = guardado
        totais, ocultos = _contar(achados, escondidas, tipos_, min(ranks))
        if foco:
            posicao = next((i for i, s in enumerate(dentro) if s.caso.slug == foco), None)
            achados = [a for a in achados if posicao in a.casos]
        por_campo: dict[str, Callable[[Achado], bool]] = {"forcas": lambda a: a.forca in ranks}
        if tipos_:
            por_campo["tipos"] = lambda a: a.tipo in tipos_
        if papeis:
            por_campo["papeis"] = lambda a: not a.papeis.isdisjoint(papeis)
        if decisao:
            por_campo["decisoes"] = lambda a: DECISOES_FILTRO[a.confirmado] == decisao
        ordem = _ordenar(_filtrar(achados, por_campo), ordenar, direcao)

        pagina = [(a.tipo, a.chave) for a in ordem[offset : offset + limite]]
        formas: dict[tuple[int, str], dict] = {}
        for i, s in enumerate(dentro):
            for tipo in sorted({t for t, _ in pagina}):
                formas[i, tipo] = gravados(s.conn, tipo, [c for t, c in pagina if t == tipo])
        arquivos = [c for t, c in pagina if t == "arquivo"]
        miniaturas = [visuais.dos_arquivos(s.conn, arquivos) for s in dentro]
        chaves = []
        for tipo, chave in pagina:
            por_caso = _do_indice(dentro, tipo, chave)
            if not incluir_sugestoes:
                por_caso = _sem_sugestoes(tipo, por_caso)
            por_caso = _visiveis(tipo, por_caso, incluir_circulacao)
            r = _avaliar(tipo, chave, por_caso, ids, decididos)
            if not r:
                continue
            chaves.append(
                _chave(tipo, chave)
                | {
                    "forca": FORCAS[r[0]],
                    "casos": [
                        {
                            "slug": dentro[i].caso.slug,
                            "gravado": formas[i, tipo].get(chave, []),
                            "miniatura": miniaturas[i].get(chave) if tipo == "arquivo" else None,
                            "papeis": [_papel(tipo, x) for x in por_caso[i]],
                        }
                        for i in r[1]
                    ],
                    "pares": [_par(dentro, p) for p in r[2]],
                }
            )
        resposta = {
            "aviso": AVISO,
            "casos": [s.publico() for s in dentro],
            "fora": fora,
            "pares_mesma_extracao": _mesma_extracao(dentro),
            "total": len(ordem),
            "totais": dict(totais),
            "ocultos": dict(ocultos),
            "limite": limite,
            "offset": offset,
            "chaves": chaves,
        }
        if facetas:
            resposta["facetas"] = _facetas(achados, por_campo)
            resposta["matriz"] = _matriz(dentro, pares, ranks, tipos_, papeis, decisao, foco)
            resposta["periodo"] = _periodo(ordem)
        if podar:
            podar(resposta)
        saiu = {s.caso.slug: [] for s in dentro}
        for c in resposta["chaves"]:
            for k in c["casos"]:
                saiu[k["slug"]].append(c["uso"])
        auditoria.registrar(
            inst,
            usuario["login"],
            acao,
            [(s.caso, {"chaves": saiu[s.caso.slug]}) for s in dentro],
            {"filtros": filtros, "total": len(ordem), "chaves": [c["uso"] for c in resposta["chaves"]]},
            extra=extra,
            ip=ip,
        )
    return resposta


def onde_aparece(
    inst: sqlite3.Connection,
    usuario: Mapping,
    consulta: str,
    *,
    casos: list[str] | None = None,
    provas: int = 3,
    incluir_sugestoes: bool = False,
    dispensar_autorizacao: bool = False,
    escopo: Collection[str] | None = None,
    barreira: Callable[[ConfigCaso], bool] | None = None,
    podar: Callable[[dict], None] | None = None,
    acao: str = "entre_casos_chave",
    extra: dict | None = None,
    ip: str | None = None,
) -> dict:
    """Em que casos está o que foi digitado (um número, CPF, e-mail, placa, IMEI, SHA-256, grupo…), com que papel e
    com as provas lidas ao vivo (``provas`` por papel; 0: só o índice).

    Aqui nada some calado: o serviço vem com o sinal, o ignorado vem marcado (e sem força) e o par descartado vem
    com a decisão, para poder ser desfeita."""
    candidatas = ler_chave(consulta)
    provas = max(0, min(provas, 10))
    with elegiveis.participantes(
        inst, usuario, casos, dispensar_autorizacao=dispensar_autorizacao, escopo=escopo, barreira=barreira
    ) as (dentro, fora):
        ids = [s.caso.id for s in dentro]
        ignoradas = decisoes.chaves_ignoradas(inst)
        decididos = decisoes.decisoes_entre(inst, ids) if ids else {}
        chaves = []
        for tipo, chave in candidatas:
            por_caso = _do_indice(dentro, tipo, chave)
            if not incluir_sugestoes:
                por_caso = _sem_sugestoes(tipo, por_caso)
            if not por_caso:
                continue
            vivos: dict[int, list] = {}
            blocos = []
            for i, linhas in por_caso.items():
                s = dentro[i]
                papeis = []
                for x in linhas:
                    p = _papel(tipo, x) | {"vivo": None, "provas": []}
                    if provas:
                        p["provas"] = ler_provas(s.conn, tipo, chave, x[0], tz=s.fuso, limite=provas)
                        for v in p["provas"]:
                            if v["link"]:  # o mesmo #N existe em cada caso: o link diz em qual abrir
                                v["link"] += f"&caso={s.caso.slug}"
                        p["vivo"] = bool(p["provas"])
                    if p["vivo"] is not False:
                        vivos.setdefault(i, []).append(x)
                    papeis.append(p)
                blocos.append(
                    {
                        "slug": s.caso.slug,
                        "gravado": gravados(s.conn, tipo, [chave]).get(chave, []),
                        "papeis": papeis,
                        "aviso": None if i in vivos else SEM_PROVA,
                    }
                )
            ignorado = (tipo, chave) in ignoradas
            pares = _pares(tipo, chave, vivos, ids, decididos)
            validas = [FORCAS.index(p[2]) for p in pares if p[3] != "descartado" and not ignorado]
            chaves.append(
                _chave(tipo, chave)
                | {
                    "forca": FORCAS[max(validas)] if validas else None,
                    "ignorado": ignorado,
                    "casos": blocos,
                    "pares": [_par(dentro, p) for p in pares],
                }
            )
        resposta = {
            "aviso": AVISO,
            "consultadas": [f"{t}:{c}" for t, c in candidatas],
            "casos": [s.publico() for s in dentro],
            "fora": fora,
            "pares_mesma_extracao": _mesma_extracao(dentro),
            "chaves": chaves,
        }
        if podar:
            podar(resposta)
        saiu = {s.caso.slug: {"chaves": [], "itens": set()} for s in dentro}
        for c in resposta["chaves"]:
            for bloco in c["casos"]:
                x = saiu[bloco["slug"]]
                x["chaves"].append(c["uso"])
                x["itens"].update(v["item"] for p in bloco["papeis"] for v in p["provas"] if v["item"])
        auditoria.registrar(
            inst,
            usuario["login"],
            acao,
            [
                (s.caso, {"chaves": saiu[s.caso.slug]["chaves"], "itens": sorted(saiu[s.caso.slug]["itens"])})
                for s in dentro
            ],
            {"pesquisa": consulta, "encontradas": [c["uso"] for c in resposta["chaves"]]},
            extra=extra,
            ip=ip,
        )
    return resposta
