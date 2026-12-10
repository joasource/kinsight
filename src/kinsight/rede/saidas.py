"""Saídas da rede de vínculos: o recorte da figura, GraphML/CSV para o Gephi e o i2 (o do i2 em ``rede.i2``), a figura e
o anexo do relatório.

O recorte é o mesmo da página Rede (``web/src/lib/rede.ts``, ``recortarRede``), conferido pelos dois lados com o
mesmo caso de teste (``web/src/lib/rede_recorte.fixture.json``):

- só as camadas escolhidas; nas de conversa (direta, grupo, resposta) só as ligações com ao menos ``minimo`` itens;
- o arquivo compartilhado (estrela) só aparece se ligar ao menos duas pessoas visíveis; o titular aparece sempre;
- com foco numa pessoa, só quem está a até 1 ou 2 passos dela pelas ligações visíveis (o grupo conta como um
  passo; o 2º passo não atravessa o titular do aparelho, que é vizinho de todos, a não ser que se peça);
- com uma comunidade destacada, só os membros dela (na página, os outros ficam apagados).
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable

from kinsight import rede as rd
from kinsight.query import Filtros, filtros_de_parametros

# Padrão da página: as camadas observadas de conversa, arquivo e Pix (agenda, membro e IA ficam desligadas).
CAMADAS_PADRAO = ("direta", "grupo", "resposta", "mencao", "repasse", "conteudo", "pix")
COM_MINIMO = frozenset(("direta", "grupo", "resposta"))


def estado_padrao() -> dict:
    return {
        "filtros": {},
        "camadas": list(CAMADAS_PADRAO),
        "minimo": 1,
        "foco": None,
        "cor": "tipo",
        "comunidade": None,
    }


def recortar(
    g: dict,
    camadas: list[str] | tuple[str, ...] | None = None,
    minimo: int = 1,
    foco: dict | None = None,
    comunidade: int | None = None,
) -> dict:
    """O pedaço da rede (``kinsight.rede.rede``) que a figura mostra, com o período e as comunidades visíveis."""
    usar = set(camadas or CAMADAS_PADRAO)
    arestas = [e for e in g["arestas"] if e["camada"] in usar and (e["camada"] not in COM_MINIMO or e["n"] >= minimo)]
    usados = {x for e in arestas for x in (e["source"], e["target"])}
    pontas: dict[str, int] = {}
    for e in arestas:
        if e["source"].startswith("h:"):
            pontas[e["source"]] = pontas.get(e["source"], 0) + 1
    nos = [
        n
        for n in g["nos"]
        if (pontas.get(n["id"], 0) >= 2 if n["tipo"] == "conteudo" else n["id"] in usados or n.get("titular"))
    ]
    ids = {n["id"] for n in nos}
    arestas = [e for e in arestas if e["source"] in ids and e["target"] in ids]
    if foco:
        titular = {n["id"] for n in nos if n.get("titular")}
        viz: dict[str, list[str]] = {}
        for e in arestas:
            viz.setdefault(e["source"], []).append(e["target"])
            viz.setdefault(e["target"], []).append(e["source"])
        dist = {foco["no"]: 0}
        borda = [foco["no"]]
        for d in range(1, int(foco.get("saltos") or 1) + 1):
            prox = []
            for x in borda:
                if foco.get("titular") or x == foco["no"] or x not in titular:
                    for y in viz.get(x, ()):
                        if y not in dist:
                            dist[y] = d
                            prox.append(y)
            borda = prox
        nos = [n for n in nos if n["id"] in dist]
        arestas = [e for e in arestas if e["source"] in dist and e["target"] in dist]
    if comunidade is not None:
        nos = [n for n in nos if n.get("comunidade") == comunidade]
        ids = {n["id"] for n in nos}
        arestas = [e for e in arestas if e["source"] in ids and e["target"] in ids]
    visiveis = {n.get("comunidade") for n in nos}
    datas = [x for e in arestas for x in (e.get("primeiro"), e.get("ultimo")) if x]
    return {
        "nos": nos,
        "arestas": arestas,
        "periodo": {"primeiro": min(datas, default=None), "ultimo": max(datas, default=None)},
        "max_direto": g.get("max_direto"),
        "comunidades": [c for c in g.get("comunidades", []) if c["id"] in visiveis],
    }


def recortar_estado(g: dict, estado: dict) -> dict:
    """``recortar`` com o estado de uma visão salva (``EstadoVisaoRede``)."""
    return recortar(
        g, estado.get("camadas"), int(estado.get("minimo") or 1), estado.get("foco"), estado.get("comunidade")
    )


def juntar_do_estado(estado: dict) -> list[int]:
    """Os aparelhos com as contas juntadas num titular só na visão."""
    return [int(x) for x in estado.get("juntar") or []]


def contas_do_estado(estado: dict) -> dict[int, str]:
    """O estado escolhido de cada conta na visão (junta, separada, oculta); vale sobre o do aparelho."""
    return {int(k): v for k, v in (estado.get("contas") or {}).items()}


def filtros_do_estado(estado: dict) -> Filtros:
    return filtros_de_parametros(estado.get("filtros") or {})


def rede_do_estado(conn: sqlite3.Connection, tz: str, estado: dict, max_direto: int = 3) -> dict:
    """A rede do recorte de uma visão: os filtros dela (período, fontes…) e o recorte da figura."""
    g = rd.rede(conn, tz, filtros_do_estado(estado), max_direto, juntar_do_estado(estado), contas_do_estado(estado))
    return recortar_estado(g, estado)


# ─── Texto ───────────────────────────────────────────────────────────────────

ROTULO_CAMADA = {
    "direta": "Conversa direta",
    "grupo": "Escreveu no grupo",
    "resposta": "Respondeu em grupo",
    "membro": "Membro sem mensagens",
    "conteudo": "Mesmo arquivo",
    "circulacao": "Arquivo em circulação (encaminhado)",
    "repasse": "Repasse de conteúdo",
    "mencao": "Marcou no grupo (@)",
    "citou": "Escreveu o telefone/documento",
    "agenda": "Salvo na agenda",
    "pix": "Chave Pix do telefone",
    "google": "Conta e aparelho do Google",
    "citacao": "Fala de (citação, IA)",
    "fato": "Fato com as duas partes (IA)",
}
ROTULO_TIPO = {
    "alvo": "Investigado",
    "titular": "Titular de aparelho",
    "pessoa": "Pessoa",
    "grupo": "Grupo",
    "conteudo": "Arquivo em várias conversas",
    "financeiro": "Titular Pix (CPF/CNPJ)",
    "citado": "Nome citado, sem identificação",
    "conta_google": "Conta Google",
    "aparelho_android": "Aparelho Android (Google)",
}
_OUTROS_FILTROS = {
    "fontes": "fontes",
    "contas": "contas",
    "conversas": "conversas",
    "itens": "tipos de item",
    "q": "busca",
}


def _data(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) >= 10 else "—"


def descrever(estado: dict, rotulo: dict[str, str], aparelhos: list[dict] | None = None) -> list[str]:
    """O recorte em palavras (como a página mostra na lista de visões), uma parte por elemento. Com os ``aparelhos``
    da rede montada, diz também as contas separadas do titular juntado e as ocultas."""
    f = estado.get("filtros") or {}
    r = []
    if f.get("de") or f.get("ate"):
        r.append(
            f"período de {_data(f['de']) if f.get('de') else 'início'} a {_data(f['ate']) if f.get('ate') else 'fim'}"
        )
    r += [f"filtro de {nome}" for k, nome in _OUTROS_FILTROS.items() if f.get(k)]
    camadas = estado.get("camadas") or CAMADAS_PADRAO
    r.append("camadas: " + ", ".join(ROTULO_CAMADA.get(c, c) for c in camadas))
    if int(estado.get("minimo") or 1) > 1:
        r.append(f"mínimo de {estado['minimo']} itens nas ligações de conversa")
    if foco := estado.get("foco"):
        passos = "1 passo" if int(foco.get("saltos") or 1) == 1 else "2 passos"
        r.append(f"rede de {rotulo.get(foco['no'], foco['no'])} ({passos})")
    if estado.get("comunidade"):
        r.append(f"só a comunidade {estado['comunidade']}")
    if aparelhos is None:
        for f in juntar_do_estado(estado):
            r.append(f"contas de {rotulo.get(f'a:{f}', f'aparelho {f}')} juntadas num titular só")
        return r
    for a in aparelhos:
        por = {e: [c["conta"] for c in a["contas"] if c.get("estado") == e] for e in ("junta", "separada", "oculta")}
        if a["junto"]:
            r.append(f"contas de {a['rotulo']} juntadas num titular só ({', '.join(por['junta'])})")
            if por["separada"]:
                r.append(f"separadas do titular de {a['rotulo']}: {', '.join(por['separada'])}")
        if por["oculta"]:
            r.append(f"contas ocultas de {a['rotulo']} (fora da rede): {', '.join(por['oculta'])}")
    return r


# ─── GraphML e CSV ───────────────────────────────────────────────────────────


def graphml(g: dict) -> bytes:
    from kinsight.export import grafo_graphml

    return grafo_graphml(g)


def _tipo_no(n: dict) -> str:
    return "alvo" if n.get("alvo") else n["tipo"]


def linhas_nos(g: dict, intermediarios: set[str] = frozenset()) -> list[dict]:
    """Uma linha por nó; ``intermediarios``: os nós que o analista confirmou como intermediários."""
    return [
        {
            "Id": n["id"],
            "Label": n["label"],
            "Tipo": ROTULO_TIPO.get(_tipo_no(n), n["tipo"]),
            "Titular": "sim" if n.get("titular") else "",
            "Investigado": "sim" if n.get("alvo") else "",
            "Telefones": "; ".join(n.get("telefones") or []),
            "Documento": n.get("documento") or "",
            "Comunidade": n.get("comunidade") or "",
            "Grau": n.get("grau", 0),
            "Itens": n.get("itens", 0),
            "Ligacoes": n.get("ligacoes", 0),
            "Intermediacao": n.get("intermediacao", 0),
            "Intermediario": "confirmado" if n["id"] in intermediarios else "",
            "Fontes": "; ".join(map(str, n.get("fontes") or [])),
        }
        for n in g["nos"]
    ]


def linhas_arestas(g: dict) -> list[dict]:
    rotulo = {n["id"]: n["label"] for n in g["nos"]}
    return [
        {
            "Source": e["source"],
            "Target": e["target"],
            "Type": "Undirected",
            "Weight": max(1, e["n"]),
            "Label": ROTULO_CAMADA.get(e["camada"], e["camada"]),
            "Camada": e["camada"],
            "Origem": "IA (sugestão)" if e.get("origem") == "ia" else "observado",
            "Itens": e["n"],
            "De_Source": e.get("ab", 0),
            "De_Target": e.get("ba", 0),
            "Ligacoes": e.get("ligacoes", 0),
            "Primeiro": e.get("primeiro") or "",
            "Ultimo": e.get("ultimo") or "",
            "Valor": e.get("valor") or "",
            "Via": "; ".join(rotulo.get(v["no"], v["no"]) for v in e.get("via") or []),
        }
        for e in g["arestas"]
    ]


def _csv(linhas: list[dict], colunas: list[str]) -> bytes:
    import csv
    import io

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=colunas, lineterminator="\n")
    w.writeheader()
    w.writerows(linhas)
    return buf.getvalue().encode("utf-8")


def csv_zip(g: dict, sobre: list[tuple[str, str]], intermediarios: list[dict] | None = None) -> bytes:
    """``nos.csv`` e ``arestas.csv`` no formato de planilha do Gephi (Id/Label; Source/Target/Type/Weight), ``i2.csv``
    para o Importer do i2 (com ``kinsight.ximp`` e a formatação condicional ``kinsight.cfs``) e ``LEIAME.txt`` com o
    recorte, as colunas e o passo a passo do i2. ``intermediarios`` (os confirmados pelo analista, de
    ``rede.intermediarios.para_relatorio``): coluna ``Intermediario`` em ``nos.csv`` e o ``intermediarios.csv``."""
    import io
    import zipfile

    from kinsight.rede.i2 import COLUNAS_I2, cfs_i2, leiame, linhas_i2, ximp_i2

    nos, arestas = linhas_nos(g, {x["no"] for x in intermediarios or ()}), linhas_arestas(g)
    col_nos = list(nos[0]) if nos else list(linhas_nos({"nos": [{"id": "", "label": "", "tipo": ""}]})[0])
    col_ar = list(arestas[0]) if arestas else ["Source", "Target", "Type", "Weight", "Label"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("nos.csv", _csv(nos, col_nos))
        z.writestr("arestas.csv", _csv(arestas, col_ar))
        # Sem linha de títulos (a especificação lê as colunas pelo número; a ordem está no LEIAME) e sem a quebra
        # de linha no fim, que o i2 avisa como linha vazia.
        z.writestr("i2.csv", b"\xef\xbb\xbf" + _csv(linhas_i2(g), COLUNAS_I2).split(b"\n", 1)[1].rstrip(b"\n"))
        z.writestr("kinsight.ximp", ximp_i2())
        z.writestr("kinsight.cfs", cfs_i2())
        if intermediarios:
            colunas = ["Id", "Nome", "Sinais", "Itens", "Intermediacao", "Comunidade", "Nota", "Confirmado_por"]
            linhas = [
                {
                    "Id": x["no"],
                    "Nome": x["pessoa"],
                    "Sinais": " | ".join(x["sinais"]),
                    "Itens": x["itens"] if x["itens"] is not None else "",
                    "Intermediacao": x["intermediacao"] if x["intermediacao"] is not None else "",
                    "Comunidade": x["comunidade"] or "",
                    "Nota": x["nota"] or "",
                    "Confirmado_por": x["revisado_por"] or "",
                }
                for x in intermediarios
            ]
            z.writestr("intermediarios.csv", _csv(linhas, colunas))
        z.writestr("LEIAME.txt", leiame(sobre, bool(intermediarios)))
    return buf.getvalue()


# ─── Provas ──────────────────────────────────────────────────────────────────


def provas(
    conn: sqlite3.Connection,
    tz: str,
    f: Filtros | None,
    arestas: list[dict],
    n: int = 3,
    max_direto: int = 3,
    juntar: Iterable[int] = (),
    contas: dict[int, str] | None = None,
) -> dict[tuple[str, str, str], list[dict]]:
    """Os primeiros ``n`` itens (em ordem de tempo) de cada ligação, com a referência curta de origem."""
    chaves = [(e["source"], e["target"], e["camada"]) for e in arestas]
    return rd.provas_das_arestas(conn, tz, f, chaves, n, max_direto, juntar, contas)


def ref_curta(it: dict) -> str:
    """``#123 · 12/03/2024 14:05 · fonte 1 · UFDR 4567`` — o item, quando, e onde está no material de origem."""
    ts = it.get("ts_local") or ""
    quando = f"{_data(ts)} {ts[11:16]}".strip() if ts else "sem data"
    if it.get("origem_id"):
        onde = f"UFDR {it['origem_id']}"
    elif it.get("iped_id"):
        onde = f"IPED {it['iped_id']}"
    else:
        onde = "sem id de origem"
    return f"#{it['id']} · {quando} · fonte {it.get('fonte_id') or '?'} · {onde}"


# ─── Exportar ────────────────────────────────────────────────────────────────

FORMATOS = {"graphml": ("application/graphml+xml", "graphml"), "csv": ("application/zip", "zip")}


def exportar(
    conn: sqlite3.Connection,
    tz: str,
    formato: str,
    estado: dict,
    *,
    f: Filtros | None = None,
    caso: str | None = None,
    visao: dict | None = None,
    max_direto: int = 3,
) -> tuple[bytes, str, str]:
    """A figura (o recorte do ``estado``) em GraphML ou CSV: (dados, nome do arquivo, tipo). ``f`` substitui os
    filtros do estado (a barra de filtros da página, quando não é uma visão salva)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    filtros = f if f is not None else filtros_do_estado(estado)
    completa = rd.rede(conn, tz, filtros, max_direto, juntar_do_estado(estado), contas_do_estado(estado))
    g = recortar_estado(completa, estado)
    mime, ext = FORMATOS[formato]
    nome = f"rede-de-vinculos-{datetime.now():%Y%m%d-%H%M%S}.{ext}"
    if formato == "graphml":
        return graphml(g), nome, mime
    rotulo = {n["id"]: n["label"] for n in g["nos"]}
    sobre = [
        ("Caso", caso or "—"),
        ("Gerado em", f"{datetime.now(ZoneInfo(tz)):%d/%m/%Y %H:%M:%S} ({tz})"),
        *([("Visão salva", f"{visao['nome']} (#{visao['id']})")] if visao else []),
        ("Recorte", "; ".join(descrever(estado, rotulo, completa["aparelhos"]))),
        ("Tamanho", f"{len(g['nos'])} nós, {len(g['arestas'])} ligações"),
    ]
    from kinsight.rede import intermediarios as rint

    confirmados = rint.para_relatorio(conn, completa, {n["id"] for n in g["nos"]})
    return csv_zip(g, sobre, confirmados), nome, mime


# ─── Figura ──────────────────────────────────────────────────────────────────

# Paleta para papel (fundo branco): os mesmos papéis de cor da página, em tons que imprimem bem.
COR_TIPO = {
    "alvo": "#DC2626",
    "titular": "#D97706",
    "pessoa": "#0891B2",
    "grupo": "#059669",
    "conteudo": "#4F46E5",
    "financeiro": "#0284C7",
    "citado": "#94A3B8",
    "conta_google": "#7C3AED",
    "aparelho_android": "#475569",
}
# Sem o âmbar do titular e o vermelho do investigado, que mantêm a cor do tipo.
PALETA_COMUNIDADE = ("#0891B2", "#7C3AED", "#65A30D", "#DB2777", "#1D4ED8", "#92400E", "#0F766E", "#A21CAF")
_MARCADOR = {"grupo": "s", "conteudo": "D", "financeiro": "h", "conta_google": "p", "aparelho_android": "^"}
# camada → (cor, traço, opacidade)
ESTILO_CAMADA = {
    "direta": ("#64748B", "solid", 0.7),
    "grupo": ("#059669", "solid", 0.45),
    "resposta": ("#0891B2", "solid", 0.6),
    "membro": ("#059669", "dotted", 0.35),
    "conteudo": ("#4F46E5", "dashed", 0.4),
    "circulacao": ("#4F46E5", "dotted", 0.3),
    "repasse": ("#DC2626", "solid", 0.75),
    "mencao": ("#0891B2", "dotted", 0.7),
    "citou": ("#0891B2", "dashed", 0.55),
    "agenda": ("#64748B", "dotted", 0.4),
    "pix": ("#0284C7", "solid", 0.8),
    "google": ("#7C3AED", "solid", 0.6),
    "citacao": ("#D97706", "dashed", 0.55),
    "fato": ("#D97706", "solid", 0.7),
}
MAX_ROTULOS = 40


def cor_comunidade(c: int | None) -> str:
    return PALETA_COMUNIDADE[(c - 1) % len(PALETA_COMUNIDADE)] if c else "#94A3B8"


def posicionar(g: dict, posicoes: dict[str, list[float]] | None) -> tuple[dict[str, tuple[float, float]], int]:
    """As posições salvas na visão (o eixo y da tela cresce para baixo); quem não tem posição salva (entrou na rede
    depois) é posicionado em volta dos outros. Devolve as posições e quantos nós foram posicionados assim."""
    import networkx as nx

    salvas = {no: (float(xy[0]), -float(xy[1])) for no, xy in (posicoes or {}).items() if len(xy) >= 2}
    pos = {n["id"]: salvas[n["id"]] for n in g["nos"] if n["id"] in salvas}
    faltam = [n["id"] for n in g["nos"] if n["id"] not in pos]
    if not faltam:
        return pos, 0
    h = nx.Graph()
    h.add_nodes_from(n["id"] for n in g["nos"])
    h.add_edges_from((e["source"], e["target"]) for e in g["arestas"])
    calc = nx.spring_layout(h, pos=pos, fixed=list(pos), k=90, seed=0, iterations=100) if pos else _arranjo(h)
    return {no: (float(x), float(y)) for no, (x, y) in calc.items()}, (len(faltam) if pos else 0)


def _arranjo(h) -> dict:
    """Sem posições salvas: cada pedaço da rede arranjado à parte (ForceAtlas2, o do Gephi), o maior no centro e
    os pedaços menores empilhados em colunas à direita dele, sem espaço vazio entre eles."""
    import math

    import networkx as nx

    partes = sorted(nx.connected_components(h), key=lambda p: (-len(p), min(p)))
    saida: dict = {}
    caixas = []
    for p in partes:
        sub = h.subgraph(p)
        if len(p) == 1:
            local = {next(iter(p)): (0.0, 0.0)}
        elif len(p) <= 3:
            local = nx.circular_layout(sub)
        else:
            local = nx.forceatlas2_layout(sub, max_iter=300, gravity=1.0, scaling_ratio=2.0, seed=0)
        xs = [float(v[0]) for v in local.values()]
        ys = [float(v[1]) for v in local.values()]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        lado = max(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
        escala = math.sqrt(len(p)) / lado  # o pedaço ocupa um lado proporcional à raiz do número de nós
        caixas.append({no: ((float(v[0]) - cx) * escala, (float(v[1]) - cy) * escala) for no, v in local.items()})
    principal = caixas[0]
    saida.update(principal)
    raio = max((max(abs(x), abs(y)) for x, y in principal.values()), default=0.0)
    x0, y, largura_col, passo = raio + 2.0, raio, 0.0, 1.2
    for caixa in caixas[1:]:
        meia = max((max(abs(x), abs(y)) for x, y in caixa.values()), default=0.0)
        if y - 2 * meia < -raio and largura_col:
            x0, y, largura_col = x0 + largura_col + passo, raio, 0.0
        cx, cy = x0 + meia, y - meia
        saida.update({no: (x + cx, yy + cy) for no, (x, yy) in caixa.items()})
        y -= 2 * meia + passo
        largura_col = max(largura_col, 2 * meia)
    return saida


_RE_EMOJI = re.compile("[\U0001f000-\U0010ffff\ufe00-\ufe0f\u200d\u20e3]+")


def _sem_emoji(texto: str) -> str:
    """Sem os emojis, que a fonte da figura não tem (sairiam como quadrados); a tabela traz o nome completo."""
    return " ".join(_RE_EMOJI.sub(" ", texto).split())


def figura_png(
    g: dict, posicoes: dict[str, list[float]] | None = None, cor: str = "tipo", largura_cm: float = 16.5
) -> tuple[bytes, dict]:
    """A figura da rede em PNG (fundo branco), nas posições da visão: tamanho do nó pelos itens, cor pelo tipo ou
    pela comunidade, traço pela camada, nomes dos titulares, investigados e dos nós maiores. Devolve a imagem e
    ``{"sem_posicao": n, "rotulados": n}``."""
    import math

    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D

    pos, sem_posicao = posicionar(g, posicoes)
    pol = largura_cm / 2.54
    fig = Figure(figsize=(pol, pol * 0.78), dpi=250, facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.add_axes((0.01, 0.13, 0.98, 0.86))
    ax.set_axis_off()
    ax.set_aspect("equal", adjustable="datalim")
    camadas = []
    for camada, (cor_l, traco, alfa) in ESTILO_CAMADA.items():
        es = [e for e in g["arestas"] if e["camada"] == camada and e["source"] in pos and e["target"] in pos]
        if not es:
            continue
        camadas.append(camada)
        ax.add_collection(
            LineCollection(
                [(pos[e["source"]], pos[e["target"]]) for e in es],
                linewidths=[min(3.0, 0.35 + 0.45 * math.log2(e["n"] + 1)) for e in es],
                colors=cor_l,
                linestyles=traco,
                alpha=alfa,
                zorder=1,
            )
        )
    max_itens = max([n.get("itens", 0) for n in g["nos"]] + [1])
    tam = {
        n["id"]: 14 if n["tipo"] == "conteudo" else 14 + 46 * math.sqrt(n.get("itens", 0) / max_itens) for n in g["nos"]
    }
    tipos = []
    for marcador in ("o", "s", "D", "h", "p", "^"):
        ns = [n for n in g["nos"] if _MARCADOR.get(n["tipo"], "o") == marcador and n["id"] in pos]
        if not ns:
            continue
        destaque = [n.get("titular") or n.get("alvo") for n in ns]
        ax.scatter(
            [pos[n["id"]][0] for n in ns],
            [pos[n["id"]][1] for n in ns],
            s=[(tam[n["id"]] * 0.5) ** 2 for n in ns],
            c=[
                COR_TIPO[_tipo_no(n)]
                if cor != "comunidade" or n.get("titular")
                else cor_comunidade(n.get("comunidade"))
                for n in ns
            ],
            marker=marcador,
            edgecolors=["#0F172A" if d else "white" for d in destaque],
            linewidths=[1.1 if d else 0.5 for d in destaque],
            zorder=3,
        )
        tipos += [_tipo_no(n) for n in ns]
    fixos = [n for n in g["nos"] if n.get("titular") or n.get("alvo") or n["tipo"] in ("financeiro", *rd.TIPOS_GOOGLE)]
    outros = sorted((n for n in g["nos"] if n not in fixos and tam[n["id"]] >= 24), key=lambda n: -tam[n["id"]])
    rotulados = (fixos + outros)[: max(MAX_ROTULOS, len(fixos))]
    ax.autoscale_view()
    renderer = fig.canvas.get_renderer()
    ocupado = []
    n_rotulos = 0
    for n in rotulados:
        if n["id"] not in pos:
            continue
        rot = _sem_emoji(n["label"]) or n["id"].split(":", 1)[-1]
        rot = rot if len(rot) <= 28 else rot[:27] + "…"
        forte = n.get("titular") or n.get("alvo")
        txt = ax.annotate(
            rot,
            pos[n["id"]],
            xytext=(0, -(tam[n["id"]] * 0.25 + 3)),
            textcoords="offset points",
            ha="center",
            va="top",
            fontsize=5.5 if forte else 4.8,
            fontweight="bold" if forte else "normal",
            color="#0F172A" if forte else "#334155",
            bbox={"boxstyle": "round,pad=0.12", "fc": "white", "ec": "none", "alpha": 0.7},
            zorder=4,
        )
        caixa = txt.get_window_extent(renderer)
        if not forte and any(caixa.overlaps(o) for o in ocupado):
            txt.remove()  # cobriria outro nome: fica só o do nó mais importante
            continue
        ocupado.append(caixa)
        n_rotulos += 1
    legenda = []
    if cor == "comunidade":
        for c in sorted({n.get("comunidade") for n in g["nos"] if n.get("comunidade")})[:8]:
            legenda.append(Line2D([], [], marker="o", ls="", color=cor_comunidade(c), label=f"Comunidade {c}"))
    else:
        for t in COR_TIPO:
            if t in tipos:
                m = _MARCADOR.get(t, "o")
                legenda.append(Line2D([], [], marker=m, ls="", color=COR_TIPO[t], label=ROTULO_TIPO[t]))
    for camada in camadas:
        cor_l, traco, _ = ESTILO_CAMADA[camada]
        legenda.append(Line2D([], [], color=cor_l, ls=traco, lw=1.2, label=ROTULO_CAMADA[camada]))
    if legenda:
        fig.legend(handles=legenda, loc="lower center", ncol=4, fontsize=5.5, frameon=False, handlelength=2.2)
    import io

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    return buf.getvalue(), {"sem_posicao": sem_posicao, "rotulados": n_rotulos}


# ─── Anexo do relatório ──────────────────────────────────────────────────────

MAX_LIGACOES_RELATORIO = 80


def _detalhe(e: dict, rotulo: dict[str, str]) -> str:
    """O que a ligação mostra além dos itens (camadas sem itens de prova e dados próprios da camada)."""
    partes = []
    if e["camada"] == "membro":
        papel = "ex-membro do grupo" if e.get("saiu") else "membro do grupo"
        partes.append(papel + (" (administrador)" if e.get("admin") else ""))
    for x in e.get("nomes") or []:
        partes.append(f"salvo por {rotulo.get(x['de'], x['de'])} como “{x.get('nome') or '—'}” ({x.get('app')})")
    for x in e.get("pix") or []:
        partes.append(f"chave Pix {x['chave']} em nome de {x.get('nome') or x['documento']}")
    partes += [x["texto"] for x in e.get("google") or []]
    if e.get("via"):
        partes.append("ponte: " + ", ".join(f"{rotulo.get(v['no'], v['no'])} ({v['n']})" for v in e["via"]))
    if e.get("valor"):
        partes.append(f"valores somados: R$ {e['valor']:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    return "; ".join(partes)


def _linhas_csv(g: dict, rotulo: dict[str, str]) -> list[dict]:
    return [
        {
            "pessoa_a": rotulo.get(e["source"], e["source"]),
            "pessoa_b": rotulo.get(e["target"], e["target"]),
            "camada": ROTULO_CAMADA.get(e["camada"], e["camada"]),
            "origem": "IA (sugestão)" if e.get("origem") == "ia" else "observado",
            "itens": e["n"],
            "de_a": e.get("ab", 0),
            "de_b": e.get("ba", 0),
            "ligacoes_telefonicas": e.get("ligacoes", 0),
            "primeiro": e.get("primeiro") or "",
            "ultimo": e.get("ultimo") or "",
            "detalhe": _detalhe(e, rotulo),
            "no_a": e["source"],
            "no_b": e["target"],
        }
        for e in sorted(g["arestas"], key=lambda e: (-e["n"], e["camada"], e["source"], e["target"]))
    ]


def para_relatorio(
    conn: sqlite3.Connection, tz: str, visoes: list[int], max_direto: int = 3, *, so_revisado: bool = False
) -> list[dict]:
    """Uma entrada por visão salva escolhida: o recorte em palavras, a figura, as comunidades visíveis, as ligações
    mais fortes com até 3 itens de prova cada, a lista completa (CSV) e o que a IA sugeriu sobre as pessoas da figura
    (relacionamentos e papéis; com ``so_revisado``, só os confirmados). Visão inexistente: ``ValueError``."""
    import json

    from kinsight.export import csv_bytes
    from kinsight.rede import ia as ri
    from kinsight.rede import intermediarios as rint
    from kinsight.rede import visoes as rv

    redes: dict[str, dict] = {}  # a rede de cada conjunto de filtros e contas juntadas, montada uma vez
    saida = []
    for vid in visoes:
        try:
            v = rv.obter(conn, vid)
        except rv.VisaoNaoEncontrada:
            raise ValueError(f"A visão #{vid} da rede não existe mais (foi apagada?); tire-a do relatório.") from None
        estado = v["estado"]
        f = filtros_do_estado(estado)
        juntar = juntar_do_estado(estado)
        contas = contas_do_estado(estado)
        chave = json.dumps([estado.get("filtros") or {}, sorted(juntar), sorted(contas.items())], sort_keys=True)
        if chave not in redes:
            redes[chave] = rd.rede(conn, tz, f, max_direto, juntar, contas)
        g = recortar_estado(redes[chave], estado)
        rotulo = {n["id"]: n["label"] for n in redes[chave]["nos"]}
        figura, info = figura_png(g, v.get("posicoes"), estado.get("cor") or "tipo")
        fortes = sorted(g["arestas"], key=lambda e: (-e["n"], e["camada"], e["source"], e["target"]))
        fortes = fortes[:MAX_LIGACOES_RELATORIO]
        pv = provas(conn, tz, f, fortes, 3, max_direto, juntar, contas)
        saida.append(
            {
                "visao": {k: v[k] for k in ("id", "nome", "descricao", "autor", "criada_em", "alterada_em")},
                "recorte": descrever(estado, rotulo, redes[chave]["aparelhos"]),
                "cor": estado.get("cor") or "tipo",
                "nos": len(g["nos"]),
                "pessoas": sum(1 for n in g["nos"] if n["tipo"] in ("pessoa", "titular")),
                "grupos": sum(1 for n in g["nos"] if n["tipo"] == "grupo"),
                "n_ligacoes": len(g["arestas"]),
                "ia": sum(1 for e in g["arestas"] if e.get("origem") == "ia"),
                "periodo": g["periodo"],
                "figura": figura,
                "sem_posicao": info["sem_posicao"],
                "comunidades": g["comunidades"],
                "ligacoes": [
                    {
                        "a": rotulo.get(e["source"], e["source"]),
                        "b": rotulo.get(e["target"], e["target"]),
                        "camada": ROTULO_CAMADA.get(e["camada"], e["camada"]),
                        "ia": e.get("origem") == "ia",
                        "n": e["n"],
                        "primeiro": e.get("primeiro"),
                        "ultimo": e.get("ultimo"),
                        "provas": [ref_curta(it) for it in pv.get((e["source"], e["target"], e["camada"]), [])],
                        "detalhe": _detalhe(e, rotulo),
                    }
                    for e in fortes
                ],
                "csv": csv_bytes(iter(_linhas_csv(g, rotulo))),
                # só os que o analista confirmou; os sinais são os de agora, calculados na rede do caso todo
                "intermediarios": rint.para_relatorio(conn, redes[chave], {n["id"] for n in g["nos"]}),
                # a IA analisa o caso todo (não o recorte), com as contas juntadas como na visão
                "sugestoes": ri.para_relatorio(
                    conn,
                    ri.montar_rede(conn, tz, juntar=juntar, contas=contas),
                    {n["id"] for n in g["nos"]},
                    so_revisado,
                ),
            }
        )
    return saida
