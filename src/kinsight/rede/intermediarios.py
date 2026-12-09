"""Intermediários da rede: quem liga blocos, aparelhos ou pessoas que não se falam.

O programa só **aponta** por regra, com o motivo de cada apontamento (``detectar``); quem decide é o analista
(``revisar``). O que está confirmado vai para o relatório e para a exportação (``para_relatorio``); o descartado some
da lista. Nada aqui diz que a pessoa fez algo: é um indicador de posição na rede, para orientar a leitura.

Sinais (cada um com peso; entra na lista quem soma ``PESO_MINIMO`` ou mais):

- ``liga_aparelhos`` (3): conversa direta com titulares de dois ou mais aparelhos que não conversam entre si;
- ``ponte`` (2): tem ligação com outra comunidade;
- ``intermediacao`` (2): intermediação no décimo superior das pessoas, com menos itens do que a mediana: passa pelo
  caminho dos outros sem ser quem mais conversa;
- ``fatos`` (2): aparece em fatos extraídos pela IA com valor em dinheiro (soma);
- ``vizinhos_isolados`` (1): três ou mais vizinhos (pessoas, fora os titulares) e a maioria deles não se liga entre si;
- ``fronteira`` (1): a comunidade dele muda conforme a rodada do método (estabilidade abaixo de ``LIMIAR_FRONTEIRA``).
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from itertools import combinations
from statistics import median

from kinsight.db import now_iso
from kinsight.rede.base import LIMIAR_FRONTEIRA

PESO_MINIMO = 2
MAX_LISTA = 100
LIGACAO_ENTRE_PESSOAS = ("direta", "resposta", "repasse", "mencao", "citou")
PROPORCAO_ISOLADOS = 0.66  # fração dos pares de vizinhos sem ligação a partir da qual o sinal vale
ESTADOS = ("sugestao", "confirmado", "descartado")


def _real(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _sinal(sinais: list[dict], codigo: str, peso: int, texto: str) -> None:
    sinais.append({"codigo": codigo, "peso": peso, "texto": texto})


def detectar(g: dict) -> list[dict]:
    """Os candidatos a intermediário da rede ``g`` (a saída de ``rede.rede``), do mais indicado ao menos, cada um com
    os sinais e as métricas. Só pessoas (não titulares, grupos, arquivos nem nomes citados). Ordem determinística."""
    nos = {n["id"]: n for n in g["nos"]}
    pessoas = sorted(i for i, n in nos.items() if n["tipo"] == "pessoa")
    if not pessoas:
        return []
    titulares = {i for i, n in nos.items() if n.get("titular") or n["tipo"] == "titular"}
    cont: dict[str, set[str]] = defaultdict(set)  # nó → vizinhos por ligação entre pessoas
    com_titular: dict[str, set[str]] = defaultdict(set)
    valor: dict[str, float] = defaultdict(float)
    for e in g["arestas"]:
        a, b = e["source"], e["target"]
        if e["camada"] == "fato" and e.get("valor"):
            valor[a] += e["valor"]
            valor[b] += e["valor"]
        if e["camada"] not in LIGACAO_ENTRE_PESSOAS or a not in nos or b not in nos:
            continue
        for x, y in ((a, b), (b, a)):
            if y in titulares and x not in titulares:
                if e["camada"] == "direta":
                    com_titular[x].add(y)
            elif x not in titulares and nos[y]["tipo"] == "pessoa":
                cont[x].add(y)
    ligados_titulares = {
        frozenset((e["source"], e["target"]))
        for e in g["arestas"]
        if e["camada"] in LIGACAO_ENTRE_PESSOAS and e["source"] in titulares and e["target"] in titulares
    }
    pontes = {p["no"]: p["comunidades"] for k in g["comunidades"] for p in k["pontes"]}
    inter = sorted(nos[i]["intermediacao"] for i in pessoas if nos[i]["intermediacao"] > 0)
    corte = inter[int(len(inter) * 0.9)] if inter else None
    mediana = median(nos[i]["itens"] for i in pessoas)

    saida = []
    for i in pessoas:
        n = nos[i]
        sinais: list[dict] = []

        ts = sorted(com_titular.get(i, ()))
        if len(ts) >= 2 and any(frozenset(p) not in ligados_titulares for p in combinations(ts, 2)):
            _sinal(
                sinais,
                "liga_aparelhos",
                3,
                f"Conversa direta com {len(ts)} titulares que não conversam entre si: "
                + ", ".join(nos[t]["label"] for t in ts[:4])
                + ("…" if len(ts) > 4 else ""),
            )
        if cs := pontes.get(i):
            _sinal(
                sinais,
                "ponte",
                2,
                "Liga a comunidade " + f"{n['comunidade']} às comunidades " + ", ".join(map(str, cs)),
            )
        if corte is not None and n["intermediacao"] >= corte > 0 and n["itens"] < mediana:
            _sinal(
                sinais,
                "intermediacao",
                2,
                f"Intermediação alta ({n['intermediacao']:.2f}) com {n['itens']} itens, abaixo da mediana "
                f"({mediana:g}): está no caminho dos outros sem ser quem mais conversa",
            )
        if valor.get(i):
            _sinal(sinais, "fatos", 2, f"Aparece em fatos da IA com valores que somam {_real(valor[i])}")
        vs = sorted(cont.get(i, ()))
        if len(vs) >= 3:
            pares = list(combinations(vs, 2))
            sem = sum(1 for a, b in pares if b not in cont.get(a, ()))
            if sem / len(pares) >= PROPORCAO_ISOLADOS:
                _sinal(
                    sinais,
                    "vizinhos_isolados",
                    1,
                    f"{len(vs)} vizinhos e {sem} de {len(pares)} pares deles não se ligam entre si",
                )
        if (n.get("estabilidade") is not None) and n["estabilidade"] < LIMIAR_FRONTEIRA:
            _sinal(sinais, "fronteira", 1, f"Comunidade incerta (estabilidade {round(n['estabilidade'] * 100)}%)")
        pontos = sum(s["peso"] for s in sinais)
        if pontos < PESO_MINIMO:
            continue
        saida.append(
            {
                "no": i,
                "label": n["label"],
                "pontos": pontos,
                "sinais": sinais,
                "grau": n["grau"],
                "itens": n["itens"],
                "intermediacao": n["intermediacao"],
                "comunidade": n.get("comunidade"),
                "estabilidade": n.get("estabilidade"),
            }
        )
    saida.sort(key=lambda x: (-x["pontos"], -x["intermediacao"], x["no"]))
    return saida[:MAX_LISTA]


def decisoes(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {x["no"]: x for x in conn.execute("SELECT * FROM rede_intermediarios")}


def listar(conn: sqlite3.Connection, g: dict) -> dict:
    """Os candidatos do recorte com a decisão do analista (sugestão, confirmado, descartado) e, à parte, os já
    decididos que o recorte atual não aponta (``fora_do_recorte``): a decisão não some quando o filtro muda."""
    dec = decisoes(conn)
    itens = []
    vistos = set()
    for c in detectar(g):
        vistos.add(c["no"])
        d = dec.get(c["no"])
        itens.append({**c, **_decisao(d)})
    nos = {n["id"]: n for n in g["nos"]}
    fora = [
        {
            "no": no,
            "label": nos[no]["label"] if no in nos else (d["rotulo"] or no),
            "estado": d["estado"],
            "nota": d["nota"],
            "revisado_por": d["revisado_por"],
            "revisado_em": d["revisado_em"],
            "sinais": json.loads(d["sinais"] or "[]"),
        }
        for no, d in sorted(dec.items())
        if no not in vistos
    ]
    return {"itens": itens, "fora_do_recorte": fora}


def _decisao(d: sqlite3.Row | None) -> dict:
    if not d:
        return {"estado": "sugestao", "nota": None, "revisado_por": None, "revisado_em": None}
    return {
        "estado": d["estado"],
        "nota": d["nota"],
        "revisado_por": d["revisado_por"],
        "revisado_em": d["revisado_em"],
    }


def revisar(conn: sqlite3.Connection, g: dict, no: str, estado: str, nota: str | None, usuario: str) -> None:
    """Confirma, descarta ou volta a sugestão (e anota). Escolha de análise: sem auditoria. Guarda o rótulo e os
    sinais vistos na hora, para a decisão continuar legível se a pessoa sair do recorte."""
    if estado not in ESTADOS:
        raise ValueError(f"Estado inválido: {estado}")
    if estado == "sugestao":
        conn.execute("DELETE FROM rede_intermediarios WHERE no = ?", (no,))
        conn.commit()
        return
    nos = {n["id"]: n for n in g["nos"]}
    if no not in nos or nos[no]["tipo"] != "pessoa":
        raise KeyError("Só pessoas do recorte atual podem ser marcadas como intermediárias.")
    atual = next((c for c in detectar(g) if c["no"] == no), None)
    conn.execute(
        """INSERT INTO rede_intermediarios(no, rotulo, estado, sinais, nota, revisado_por, revisado_em)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(no) DO UPDATE SET rotulo = excluded.rotulo, estado = excluded.estado,
               sinais = coalesce(excluded.sinais, sinais), nota = excluded.nota,
               revisado_por = excluded.revisado_por, revisado_em = excluded.revisado_em""",
        (
            no,
            nos[no]["label"],
            estado,
            json.dumps(atual["sinais"], ensure_ascii=False) if atual else None,
            (nota or "").strip() or None,
            usuario,
            now_iso(),
        ),
    )
    conn.commit()


def para_relatorio(conn: sqlite3.Connection, g: dict, nos: set[str]) -> list[dict]:
    """Os intermediários **confirmados** entre ``nos``, com os sinais de agora (da rede ``g`` inteira) e a nota."""
    atuais = {c["no"]: c for c in detectar(g)}
    rotulo = {n["id"]: n["label"] for n in g["nos"]}
    saida = []
    for no, d in sorted(decisoes(conn).items()):
        if d["estado"] != "confirmado" or no not in nos:
            continue
        c = atuais.get(no)
        saida.append(
            {
                "no": no,
                "pessoa": rotulo.get(no, d["rotulo"] or no),
                "sinais": [s["texto"] for s in (c["sinais"] if c else json.loads(d["sinais"] or "[]"))],
                "itens": c["itens"] if c else None,
                "intermediacao": c["intermediacao"] if c else None,
                "comunidade": c["comunidade"] if c else None,
                "nota": d["nota"],
                "revisado_por": d["revisado_por"],
                "revisado_em": d["revisado_em"],
            }
        )
    return saida


def confirmados(conn: sqlite3.Connection) -> set[str]:
    return {no for no, d in decisoes(conn).items() if d["estado"] == "confirmado"}
