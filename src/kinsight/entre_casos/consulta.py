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
from collections import OrderedDict
from collections.abc import Callable, Collection, Iterator, Mapping
from itertools import combinations, groupby
from operator import itemgetter

from kinsight.casos import ConfigCaso
from kinsight.db import get_meta
from kinsight.entre_casos import auditoria, decisoes, elegiveis
from kinsight.entre_casos.chaves import TIPOS, exibir, gravados, ler_chave
from kinsight.entre_casos.elegiveis import Situacao
from kinsight.entre_casos.forca import FORCAS, forca, peso
from kinsight.entre_casos.prova import provas as ler_provas
from kinsight.ingest.google.cruzar import imeis_ufdr
from kinsight.query import ativa

AVISO = "Coincidência não prova relação: confira cada chave nas provas de cada caso."
SEM_PROVA = "Índice desatualizado: nada encontrado ao vivo neste caso."
OCULTAVEIS = ("servico", "circulacao")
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


def _julgar(
    tipo: str,
    chave: str,
    linhas: list[tuple],
    ids: list[int],
    decididos: dict,
    minimo: int,
    circulacao: bool,
    sugestoes: bool,
) -> tuple[int | None, int, tuple[int, ...], str | None]:
    """Uma chave na varredura: ``(força, nº de casos, posições das linhas que contam, sinal que a ocultou)``."""
    por_caso: dict[int, list] = {}
    for x in linhas:
        por_caso.setdefault(x[2], []).append(x[3])
    if not sugestoes:
        por_caso = _sem_sugestoes(tipo, por_caso)
    visiveis = _visiveis(tipo, por_caso, circulacao)
    r = _avaliar(tipo, chave, visiveis, ids, decididos)
    if r and r[0] >= minimo:
        contam = {(i, x) for i in r[1] for x in visiveis[i]}
        return r[0], len(r[1]), tuple(n for n, x in enumerate(linhas) if (x[2], x[3]) in contam), None
    oculto = None
    if visiveis != por_caso:
        bruto = _avaliar(tipo, chave, por_caso, ids, decididos)
        if bruto and bruto[0] >= minimo:
            sinais = {x[5] for xs in por_caso.values() for x in xs}
            oculto = "circulacao" if "circulacao" in sinais else "servico"
    return (r[0] if r else None), 0, (), oculto


def _varrer(
    dentro: list[Situacao],
    tipos: tuple[str, ...],
    minimo: int,
    circulacao: bool,
    sugestoes: bool,
    ignoradas: set,
    decididos: dict,
) -> tuple[list[tuple], dict, dict]:
    ids = [s.caso.id for s in dentro]
    ordem: list[tuple] = []
    totais = dict.fromkeys(FORCAS, 0)
    ocultos = dict.fromkeys(OCULTAVEIS, 0)
    decididas = {k[2:] for k in decididos}
    # fora as chaves com decisão, o julgamento só depende do tipo e de (caso, papel, sinal) de cada linha, que se
    # repetem aos milhares: julgar uma vez por combinação poupa a maior parte do tempo em casos grandes
    julgados: dict[tuple, tuple] = {}
    juntas = heapq.merge(*(_linhas(s.conn, i, tipos) for i, s in enumerate(dentro)))
    for par, grupo in groupby(juntas, key=itemgetter(0, 1)):
        linhas = list(grupo)
        if linhas[0][2] == linhas[-1][2] or par in ignoradas:  # de um caso só (a ordem é por caso)
            continue
        tipo, chave = par
        padrao = (tipo, *[(x[2], x[3][0], x[3][5]) for x in linhas])
        v = None if par in decididas else julgados.get(padrao)
        if v is None:
            v = _julgar(tipo, chave, linhas, ids, decididos, minimo, circulacao, sugestoes)
            if par not in decididas:
                julgados[padrao] = v
        rank, n_casos, contam, oculto = v
        if rank is not None:
            totais[FORCAS[rank]] += 1
        if contam:
            ordem.append((-rank, -n_casos, -sum(linhas[n][3][1] for n in contam), tipo, chave))
        elif oculto:
            ocultos[oculto] += 1
    ordem.sort()
    return ordem, totais, ocultos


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
    dispensar_autorizacao: bool = False,
    escopo: Collection[str] | None = None,
    barreira: Callable[[ConfigCaso], bool] | None = None,
    podar: Callable[[dict], None] | None = None,
    acao: str = "entre_casos_cruzar",
    extra: dict | None = None,
    ip: str | None = None,
) -> dict:
    """As chaves em comum entre dois ou mais casos, da mais forte para a mais fraca. ``limite=0``: só os totais.

    ``incluir_circulacao`` traz também o que foi oculto como serviço ou em circulação.

    ``escopo`` e ``barreira``: ver ``elegiveis.participantes``. ``podar`` encurta a resposta no lugar antes da
    auditoria, para ela registrar só o que de fato sai."""
    if forca_min not in FORCAS:
        raise ValueError(f"Força inválida: {forca_min}. Use: {', '.join(FORCAS)}.")
    if invalidos := sorted(set(tipos or ()) - set(TIPOS)):
        raise ValueError(f"Tipo inválido: {', '.join(invalidos)}. Use: {', '.join(TIPOS)}.")
    tipos_ = tuple(sorted(set(tipos or ())))
    limite, offset = max(0, min(limite, LIMITE_MAXIMO)), max(0, offset)
    filtros = {
        "tipos": list(tipos_),
        "forca_min": forca_min,
        "incluir_circulacao": incluir_circulacao,
        "incluir_sugestoes": incluir_sugestoes,
        "limite": limite,
        "offset": offset,
    }
    with elegiveis.participantes(
        inst, usuario, casos, dispensar_autorizacao=dispensar_autorizacao, escopo=escopo, barreira=barreira
    ) as (dentro, fora):
        ids = [s.caso.id for s in dentro]
        ignoradas = decisoes.chaves_ignoradas(inst)
        decididos = decisoes.decisoes_entre(inst, ids) if ids else {}
        ordem, totais, ocultos = [], dict.fromkeys(FORCAS, 0), dict.fromkeys(OCULTAVEIS, 0)
        if len(dentro) > 1:
            minimo = FORCAS.index(forca_min)
            opcoes = (tipos_, minimo, incluir_circulacao, incluir_sugestoes)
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
                guardado = _varrer(dentro, *opcoes, ignoradas, decididos)
                with _trava:
                    _cache[memo] = guardado
                    while len(_cache) > MAX_CACHE:
                        _cache.popitem(last=False)
            ordem, totais, ocultos = guardado

        pagina = [(t, c) for *_, t, c in ordem[offset : offset + limite]]
        formas: dict[tuple[int, str], dict] = {}
        for i, s in enumerate(dentro):
            for tipo in sorted({t for t, _ in pagina}):
                formas[i, tipo] = gravados(s.conn, tipo, [c for t, c in pagina if t == tipo])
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
