"""Caso portátil: o módulo Rede de vínculos (a rede do recorte e as visões salvas, prontas).

A página Rede pede ``/api/rede?<filtros>`` ao servidor, que monta a rede para cada combinação de filtros, aparelhos e
contas. O pacote não tem servidor: leva **a rede inteira do recorte** (sem filtros) e **uma rede por visão salva** (cada
visão guarda os filtros, as contas juntas, separadas ou ocultas e as posições dos nós). O resto da figura (camadas,
mínimo de itens, rede de uma pessoa, comunidade destacada, cor) o navegador refaz sozinho, com o mesmo ``recortarRede``
da interface. Cada rede é recalculada **só sobre os itens que entraram no pacote** (``Filtros(ids=…)``), como o Painel.

Regras do recorte (``docs/caso-portatil.md``, seção 12, Rede):

1. **Camadas.** Sem a camada ``ia`` não há ligação por citação da IA; sem ``fatos``, não há ligação por fato; sem
   ``membros``, não há o membro calado do grupo. Tirada a aresta, o nó que ficou solto some e a intermediação, as
   comunidades e o período são refeitos (``rd.refazer``): a rede é a que o servidor montaria sem aquela camada. A
   camada ``google`` (conta e aparelho dos retornos do Google) nunca vai.
2. **Agenda.** Pacote parcial só leva a ligação "salvo na agenda" de quem já está na rede por outra camada: a agenda
   inteira do aparelho (e quem está salvo em dois aparelhos) descreve o caso, não o recorte.
3. **Visão.** Quem a criou não vai (``autor`` vazio). A visão que aponta para filtro de conta, fonte ou conversa de fora
   do pacote abre a rede do que sobrou.

4. **IA da rede e intermediários** (só com a camada ``ia``). Os intermediários são apontados por regra sobre a rede do
   pacote (cada variante tem os seus); entram a decisão e a nota do analista, sem o nome de quem decidiu, e saem os
   descartados e os que o recorte não aponta. O relacionamento de um par e o papel de uma pessoa descritos pela IA
   citam itens e leem o caso todo: só vão no pacote do caso inteiro, sem os descartados (o que o analista não revisou
   segue como sugestão, que é o que a página mostra) e sem o pedido de nova geração, que exigiria o servidor.

A chave do pedido de cada rede é o conjunto de parâmetros que a página manda ao abrir a visão (``params``), comparado
pelo navegador sem depender da ordem nem da codificação do endereço."""

from __future__ import annotations

import json
import sqlite3

from kinsight import rede as rd
from kinsight.api.respostas import conferir
from kinsight.api.respostas.rede import (
    IntermediariosRede,
    ListaRedeIA,
    PapelRede,
    Rede,
    RelacaoRede,
    ResumoVisaoRede,
    VisaoRede,
)
from kinsight.export.leitor.recorte import Recorte
from kinsight.ingest.paths import format_phone
from kinsight.query import filtros_de_parametros
from kinsight.rede import ia as ri
from kinsight.rede import intermediarios as rint
from kinsight.rede import saidas as rs
from kinsight.rede import visoes as rv

from .itens_pacote import TABELA, tabela

MAX_DIRETO = 3  # o padrão da página (a página não manda ``max_direto`` ao pedir a rede)


def _limitar(g: dict, r: Recorte, parcial: bool) -> dict:
    """A rede só com o que as camadas e o recorte do pacote deixam levar (regras 1 e 2 do módulo)."""
    fora = {
        c for c, tem in (("citacao", r.tem("ia")), ("fato", r.tem("fatos")), ("membro", r.tem("membros"))) if not tem
    } | {"google"}  # a conta e o aparelho do Google descrevem o caso, não o recorte (como os avisos do Cruzamento)
    arestas = [e for e in g["arestas"] if e["camada"] not in fora]
    if parcial:
        titulares = {n["id"] for n in g["nos"] if n.get("titular")}
        outras = {x for e in arestas if e["camada"] != "agenda" for x in (e["source"], e["target"])}

        def da_agenda_de_fora(e: dict) -> bool:
            if e["camada"] != "agenda":
                return False
            pessoa = e["target"] if e["source"] in titulares else e["source"]
            return pessoa not in outras

        arestas = [e for e in arestas if not da_agenda_de_fora(e)]
    nos = g["nos"] if r.tem("ia") else [{**n, "sugestao": None} for n in g["nos"]]
    if len(arestas) == len(g["arestas"]) and nos is g["nos"]:
        return g
    return rd.refazer({**g, "nos": nos, "arestas": arestas})


def _inteiros(texto: str) -> list[int]:
    return [int(x) for x in texto.split(",") if x.strip().isdigit()]


def _params(estado: dict, aparelhos: list[dict]) -> dict[str, str]:
    """O que a página manda a ``/api/rede`` ao abrir a visão: os filtros da barra, mais ``separar`` (os aparelhos de
    contas separáveis que a visão não juntou) e ``contas`` (o estado escolhido de cada conta). Espelha ``abrirVisao``
    em ``web/src/pages/Rede.tsx``; o teste confere o resultado com o que o navegador pede."""
    params = {k: str(v) for k, v in (estado.get("filtros") or {}).items() if v}
    juntas = set(rs.juntar_do_estado(estado))
    if separar := sorted(a["fonte_id"] for a in aparelhos if a["nos"] > 1 and a["fonte_id"] not in juntas):
        params["separar"] = ",".join(map(str, separar))
    if contas := rs.contas_do_estado(estado):
        params["contas"] = ",".join(f"{c}:{e}" for c, e in sorted(contas.items()))
    return params


def _rede(
    conn: sqlite3.Connection,
    tz: str,
    itens: list[int],
    params: dict[str, str],
    r: Recorte,
    parcial: bool,
    fontes: set[int] | None = None,
) -> dict:
    """A rede que ``GET /api/rede?<params>`` devolveria, sobre os itens do pacote e com as camadas dele."""
    filtros = {k: v for k, v in params.items() if k not in ("separar", "contas")}
    f = filtros_de_parametros(filtros)
    f.ids = itens
    f.principal_so_nos_ids = True
    f.identificadores_so_texto = not r.transcricao_inteira
    separar = set(_inteiros(params.get("separar", "")))
    juntar = [a for a in rd.aparelhos_separaveis(conn) if a not in separar]
    contas = {}
    for parte in params.get("contas", "").split(","):
        if ":" in parte:
            cid, estado = parte.split(":", 1)
            contas[int(cid)] = estado
    g = _limitar(rd.rede(conn, tz, f, MAX_DIRETO, juntar, contas), r, parcial)
    if fontes is not None:  # o aparelho sem item no pacote (rótulo e contas) não é descrito em lugar nenhum dele
        g = {**g, "aparelhos": [a for a in g["aparelhos"] if a["fonte_id"] in fontes]}
    conferir(Rede, g)
    return g


def _conversas(conn: sqlite3.Connection, redes: dict[str, dict]) -> dict[str, dict[str, object]]:
    """O nome de cada conversa que sustenta alguma ligação das redes gravadas: é a prova que o pacote leva (o servidor
    lista os itens de cada ligação; o pacote só diz em quais conversas eles estão, com link para o leitor, que já tem
    os itens). Sem texto de mensagem aqui: a prova mora no leitor, com o recorte e o hash dele."""
    ids = sorted({c for g in redes.values() for e in g["arestas"] for c in e["conversas"]})
    saida: dict[str, dict[str, object]] = {}
    for x in conn.execute(
        "SELECT id, tipo, rotulo, nome, numero, jid FROM conversas WHERE id IN (SELECT value FROM json_each(?))",
        (json.dumps(ids),),
    ):
        nome = x["rotulo"] or x["nome"] or format_phone(x["numero"]) or x["jid"]
        saida[str(x["id"])] = {"nome": nome, "grupo": x["tipo"] == "grupo"}
    return saida


def _intermediarios(conn: sqlite3.Connection, g: dict) -> dict:
    """Os intermediários da rede ``g`` como a página os lê: sem descartados, sem o nome de quem decidiu e sem o que o
    recorte não aponta (``fora_do_recorte`` descreve decisões sobre o caso, não sobre o pacote)."""
    lista = rint.listar(conn, g)
    itens = [{**c, "revisado_por": None} for c in lista["itens"] if c["estado"] != "descartado"]
    saida = {"itens": itens, "fora_do_recorte": []}
    conferir(IntermediariosRede, saida)
    return saida


def _ia(conn: sqlite3.Connection, g: dict, ids: list[int]) -> dict[str, object]:
    """O que a IA já descreveu na rede: ``relacoes`` (por ``a|b``, no formato de ``/rede/relacao``), ``papeis`` (por nó,
    no de ``/rede/papel``) e ``lista`` (``/rede/ia``). Só pares e pessoas da rede do pacote, sem os descartados, sem
    ``revisado_por`` e sem o material do próximo pedido (``material`` zerado: o pacote não gera). Os itens citados
    são os do pacote, para a página abrir cada um no leitor."""
    rotulo = {n["id"]: n["label"] for n in g["nos"]}
    no_pacote = set(ids)

    def registro(x: sqlite3.Row) -> dict:
        reg = ri.consulta._linha_registro(x)
        reg["revisado_por"] = None
        return reg

    def refs(listas) -> dict[int, dict]:
        pedidos = {i for itens in listas for i in itens if i in no_pacote}
        return ri.consulta._itens_ref(conn, pedidos)

    relacoes: dict[str, dict] = {}
    resumo_rel = []
    for x in conn.execute("SELECT * FROM rede_relacoes WHERE estado != 'descartado' ORDER BY a, b"):
        if x["a"] not in rotulo or x["b"] not in rotulo:
            continue
        reg = registro(x)
        c = reg["conteudo"]
        relacoes[f"{x['a']}|{x['b']}"] = {
            "a": x["a"],
            "b": x["b"],
            "rotulos": {"a": rotulo[x["a"]], "b": rotulo[x["b"]]},
            "relacao": reg,
            "desatualizado": False,
            "material": {"itens": 0, "total": 0, "ligacoes": 0, "contexto": [], "chamadas": 0},
            "itens": refs(e.get("itens") or [] for s in ri.SECOES_RELACAO for e in c.get(s) or []),
        }
        resumo_rel.append(
            {
                "a": x["a"],
                "b": x["b"],
                "rotulos": {"a": rotulo[x["a"]], "b": rotulo[x["b"]]},
                "natureza": [n["tipo"] for n in c.get("natureza") or []],
                "estado": x["estado"],
                "gerado_em": x["gerado_em"],
                "modelo": x["modelo"],
                "desatualizado": None,
                "existe": True,
            }
        )
    papeis: dict[str, dict] = {}
    resumo_pap = []
    for x in conn.execute("SELECT * FROM rede_papeis WHERE estado != 'descartado' ORDER BY no"):
        if x["no"] not in rotulo:
            continue
        reg = registro(x)
        c = reg["conteudo"]
        papeis[x["no"]] = {
            "no": x["no"],
            "rotulo": rotulo[x["no"]],
            "papel": reg,
            "desatualizado": False,
            "material": None,
            "motivo": "O pacote não gera novas sugestões.",
            "metricas": c.get("metricas"),
            "itens": refs(ev.get("itens") or [] for ev in (c.get("evidencias") or {}).values()),
        }
        cand = (c.get("candidatos") or [None])[0]
        resumo_pap.append(
            {
                "no": x["no"],
                "rotulo": rotulo[x["no"]],
                "papel": cand["papel"] if cand else None,
                "confianca": cand["confianca"] if cand else None,
                "estado": x["estado"],
                "gerado_em": x["gerado_em"],
                "modelo": x["modelo"],
                "desatualizado": None,
                "existe": True,
            }
        )
    lista = {"relacoes": resumo_rel, "papeis": resumo_pap}
    conferir(ListaRedeIA, lista)
    for v in relacoes.values():
        conferir(RelacaoRede, v)
    for v in papeis.values():
        conferir(PapelRede, v)
    return {"relacoes": relacoes, "papeis": papeis, "lista": lista}


def gerar(
    conn: sqlite3.Connection, tz: str, itens: list[int], r: Recorte, parcial: bool
) -> tuple[dict[str, object], dict[str, object], dict[str, int]]:
    """``(dados da lista de visões, uma rede por arquivo, resumo)``. Os dados vão inline (``/rede/visoes``,
    ``/rede/visoes/<id>``, ``/portatil/rede`` com as variantes e a chave de cada uma, ``/portatil/rede/conversas`` com
    o nome das conversas); cada rede vai em arquivo próprio, lido quando a página a pede (``/rede#<n>``)."""
    redes: dict[str, dict] = {}
    variantes: list[dict] = []
    visto: dict[str, str] = {}
    with tabela(conn, itens):
        fontes = {
            x[0] for x in conn.execute(f"SELECT DISTINCT a.fonte_id FROM audios a JOIN temp.{TABELA} t ON t.id = a.id")
        }

    def rede_de(params: dict[str, str]) -> str:
        canon = json.dumps(params, sort_keys=True)
        if canon not in visto:
            chave = f"/rede#{len(visto)}"
            visto[canon] = chave
            redes[chave] = _rede(conn, tz, itens, params, r, parcial, fontes)
            variantes.append({"p": params, "k": chave})
        return visto[canon]

    base = rede_de({})
    aparelhos = redes[base]["aparelhos"]
    dados: dict[str, object] = {}
    resumos = []
    for v in (rv.obter(conn, x["id"]) for x in rv.listar(conn)):
        v["autor"] = None
        rede_de(_params(v["estado"], aparelhos))
        conferir(VisaoRede, v)
        dados[f"/rede/visoes/{v['id']}"] = v
        resumos.append({k: x for k, x in v.items() if k != "posicoes"})
    conferir(list[ResumoVisaoRede], resumos)
    dados["/rede/visoes"] = resumos
    dados["/portatil/rede"] = variantes
    dados["/portatil/rede/conversas"] = _conversas(conn, redes)
    if r.tem("ia"):
        dados["/portatil/rede/intermediarios"] = {v["k"]: _intermediarios(conn, redes[v["k"]]) for v in variantes}
        if not parcial:
            redes["/portatil/rede-ia#ia"] = _ia(conn, redes[base], itens)
    g = redes[base]
    return dados, redes, {"nos": len(g["nos"]), "arestas": len(g["arestas"]), "visoes": len(resumos)}
