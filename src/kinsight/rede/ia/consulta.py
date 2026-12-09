"""Consulta, revisão, lista e o que vai para o relatório."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from typing import Literal

from kinsight import rede as rd
from kinsight.db import now_iso
from kinsight.rede.ia.comum import (
    CAMADAS_RELACAO,
    ESTADOS,
    NATUREZAS,
    PAPEIS,
    SECOES_RELACAO,
    SemMaterial,
    montar_rede,
    par,
)
from kinsight.rede.ia.papel import evidencias_no_pedido, material_papel
from kinsight.rede.ia.relacao import chamadas_relacao, material_relacao

# ─── Consulta e revisão ──────────────────────────────────────────────────────


def _itens_ref(conn: sqlite3.Connection, ids) -> dict[int, dict]:
    """O mínimo para mostrar a referência a um item (data, tipo, conversa, começo do texto)."""
    ids = sorted({i for i in ids if isinstance(i, int)})
    if not ids:
        return {}
    return {
        x["id"]: dict(x)
        for x in conn.execute(
            """SELECT a.id, a.tipo, a.ts_local, a.conversa_id, a.fonte_id, a.origem_id, a.iped_id,
                      coalesce(c.rotulo, c.nome, c.numero, c.jid) AS conversa,
                      substr(coalesce(a.texto, a.transcricao, a.nome), 1, 200) AS texto
               FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id
               WHERE a.id IN (SELECT value FROM json_each(?))""",
            (json.dumps(ids),),
        )
    }


def _linha_registro(x: sqlite3.Row | None) -> dict | None:
    if x is None:
        return None
    d = dict(x)
    d["conteudo"] = json.loads(d["conteudo"])
    d.pop("entrada_hash", None)
    return d


def ver_relacao(conn: sqlite3.Connection, r: rd._Rede, a: str, b: str, perfil=None) -> dict:
    a, b = par(a, b)
    x = conn.execute("SELECT * FROM rede_relacoes WHERE a = ? AND b = ?", (a, b)).fetchone()
    m = material_relacao(conn, r, a, b)
    reg = _linha_registro(x)
    conteudo = reg["conteudo"] if reg else {}
    refs = {i for s in SECOES_RELACAO for e in conteudo.get(s) or [] for i in e.get("itens") or []}
    return {
        "a": a,
        "b": b,
        "rotulos": {"a": m.rotulo_a, "b": m.rotulo_b},
        "relacao": reg,
        "desatualizado": bool(x) and (x["entrada_hash"] != m.hash()),
        "material": {
            "itens": len(m.linhas),
            "total": m.total,
            "ligacoes": m.ligacoes,
            "contexto": m.contexto,
            "chamadas": chamadas_relacao(m, perfil),
        },
        "itens": _itens_ref(conn, refs),
    }


def ver_papel(conn: sqlite3.Connection, r: rd._Rede, no: str, perfil=None) -> dict:
    x = conn.execute("SELECT * FROM rede_papeis WHERE no = ?", (no,)).fetchone()
    reg = _linha_registro(x)
    motivo = None
    try:
        m = material_papel(conn, r, no)
        material = {
            "evidencias": len(evidencias_no_pedido(m, perfil)),
            "total": m.total,
            "chamadas": 1 if m.evidencias else 0,
            "por_tipo": dict(Counter(e.tipo for e in m.evidencias)),
        }
        desat = bool(x) and x["entrada_hash"] != m.hash()
        rotulo, met = m.rotulo, m.metricas
    except (KeyError, SemMaterial) as e:
        motivo = str(e.args[0] if e.args else e)
        material, desat = None, bool(x)
        rotulo, met = (reg["conteudo"].get("rotulo") if reg else None) or no, None
    refs = (
        {i for ev in (reg["conteudo"].get("evidencias") or {}).values() for i in ev.get("itens") or []} if reg else ()
    )
    return {
        "no": no,
        "rotulo": rotulo,
        "papel": reg,
        "desatualizado": desat,
        "material": material,
        "motivo": motivo,
        "metricas": met,
        "itens": _itens_ref(conn, refs),
    }


def revisar(
    conn: sqlite3.Connection, tabela: Literal["rede_relacoes", "rede_papeis"], chave: dict, estado: str, nota, usuario
) -> None:
    """Confirma, descarta ou volta a sugestão (e anota). Escolha de análise: sem auditoria."""
    if estado not in ESTADOS:
        raise ValueError(f"Estado inválido: {estado}")
    w = " AND ".join(f"{k} = ?" for k in chave)
    revisado = estado != "sugestao"
    cur = conn.execute(
        f"UPDATE {tabela} SET estado = ?, nota = ?, revisado_por = ?, revisado_em = ? WHERE {w}",
        (
            estado,
            (nota or "").strip() or None,
            usuario if revisado else None,
            now_iso() if revisado else None,
            *chave.values(),
        ),
    )
    if not cur.rowcount:
        raise KeyError("Ainda não há análise da IA para isto.")
    conn.commit()


def listar(conn: sqlite3.Connection, tz: str | None = None) -> dict:
    """Todas as relações e papéis já gerados, com o estado (e, com ``tz``, se ficaram desatualizados — na rede com as
    contas juntadas que cada um pede)."""

    def rede_de(*nos: str) -> rd._Rede | None:
        return montar_rede(conn, tz, *nos) if tz else None

    rels = []
    for x in conn.execute("SELECT * FROM rede_relacoes ORDER BY gerado_em DESC"):
        c = json.loads(x["conteudo"])
        r = rede_de(x["a"], x["b"])
        rot = {k: v["label"] for k, v in r.nos.items()} if r else {}
        desat = None
        if r is not None:
            desat = material_relacao(conn, r, x["a"], x["b"]).hash() != x["entrada_hash"]
        rels.append(
            {
                "a": x["a"],
                "b": x["b"],
                "rotulos": {
                    "a": rot.get(x["a"]) or c.get("rotulos", {}).get("a") or x["a"],
                    "b": rot.get(x["b"]) or c.get("rotulos", {}).get("b") or x["b"],
                },
                "natureza": [n["tipo"] for n in c.get("natureza") or []],
                "estado": x["estado"],
                "gerado_em": x["gerado_em"],
                "modelo": x["modelo"],
                "desatualizado": desat,
                "existe": None if r is None else (x["a"] in r.nos and x["b"] in r.nos),
            }
        )
    pap = []
    for x in conn.execute("SELECT * FROM rede_papeis ORDER BY gerado_em DESC"):
        c = json.loads(x["conteudo"])
        r = rede_de(x["no"])
        rot = {k: v["label"] for k, v in r.nos.items()} if r else {}
        desat = None
        if r is not None:
            try:
                desat = material_papel(conn, r, x["no"]).hash() != x["entrada_hash"]
            except (KeyError, SemMaterial):
                desat = True
        cand = (c.get("candidatos") or [None])[0]
        pap.append(
            {
                "no": x["no"],
                "rotulo": rot.get(x["no"]) or c.get("rotulo") or x["no"],
                "papel": cand["papel"] if cand else None,
                "confianca": cand["confianca"] if cand else None,
                "estado": x["estado"],
                "gerado_em": x["gerado_em"],
                "modelo": x["modelo"],
                "desatualizado": desat,
                "existe": None if r is None else x["no"] in r.nos,
            }
        )
    return {"relacoes": rels, "papeis": pap}


def pares_mais_fortes(r: rd._Rede, n: int) -> list[tuple[str, str]]:
    """Os ``n`` pares de pessoas com mais itens nas camadas que a relação lê."""
    soma: Counter = Counter()
    for e in r.arestas.values():
        if e.camada in CAMADAS_RELACAO and e.n and not any(x.startswith(("g:", "h:", "f:", "n:")) for x in (e.a, e.b)):
            soma[(e.a, e.b)] += e.n
    return [p for p, _ in soma.most_common(n)]


def pessoas_da_comunidade(r: rd._Rede, comunidade: int) -> list[str]:
    saida = rd._saida(r, 3)
    return [
        n["id"]
        for n in sorted(saida["nos"], key=lambda n: -n["itens"])
        if n["comunidade"] == comunidade and n["tipo"] in ("pessoa", "titular")
    ]


# ─── Relatório ───────────────────────────────────────────────────────────────


def para_relatorio(conn: sqlite3.Connection, r: rd._Rede, nos: set[str], so_revisado: bool = False) -> dict:
    """Relacionamentos (os dois nós em ``nos``) e papéis (o nó em ``nos``) para o anexo da rede: os confirmados e,
    sem ``so_revisado``, também as sugestões (marcadas); os descartados nunca."""
    from kinsight.rede.saidas import ref_curta

    estados = ("confirmado",) if so_revisado else ("confirmado", "sugestao")
    q = ",".join("?" * len(estados))
    rot = {k: v["label"] for k, v in r.nos.items()}
    rels = [
        x
        for x in conn.execute(f"SELECT * FROM rede_relacoes WHERE estado IN ({q}) ORDER BY id", estados)
        if x["a"] in nos and x["b"] in nos
    ]
    paps = [
        x
        for x in conn.execute(f"SELECT * FROM rede_papeis WHERE estado IN ({q}) ORDER BY id", estados)
        if x["no"] in nos
    ]
    citados: set[int] = set()
    conts = {}
    for x in rels:
        c = conts[("r", x["id"])] = json.loads(x["conteudo"])
        citados |= {i for s in SECOES_RELACAO for e in c.get(s) or [] for i in e.get("itens", [])[:3]}
    for x in paps:
        c = conts[("p", x["id"])] = json.loads(x["conteudo"])
        citados |= {i for e in (c.get("evidencias") or {}).values() for i in e.get("itens", [])[:3]}
    itens = _itens_ref(conn, citados)

    def refs(ids: list[int]) -> list[str]:
        return [ref_curta(itens[i]) for i in ids[:3] if i in itens]

    def entradas(c: dict, s: str) -> list[dict]:
        return [
            {
                "texto": (f"{NATUREZAS.get(e.get('tipo'), e.get('tipo'))}: " if s == "natureza" else "") + e["texto"],
                "data": e.get("data"),
                "provas": refs(e.get("itens") or []),
                "sem_fonte": bool(e.get("sem_fonte")),
            }
            for e in c.get(s) or []
        ]

    relacoes = []
    for x in rels:
        c = conts[("r", x["id"])]
        relacoes.append(
            {
                "a": rot.get(x["a"], x["a"]),
                "b": rot.get(x["b"], x["b"]),
                "revisado": x["estado"] == "confirmado",
                "revisado_por": x["revisado_por"],
                "nota": x["nota"],
                "desatualizado": material_relacao(conn, r, x["a"], x["b"]).hash() != x["entrada_hash"],
                "modelo": x["modelo"],
                "gerado_em": x["gerado_em"],
                "periodo": c.get("periodo"),
                "amostra": c.get("amostra"),
                **{s: entradas(c, s) for s in SECOES_RELACAO},
                "naturezas": [NATUREZAS.get(n.get("tipo"), n.get("tipo")) for n in c.get("natureza") or []],
            }
        )
    papeis = []
    for x in paps:
        c = conts[("p", x["id"])]
        evs = c.get("evidencias") or {}
        try:
            desat = material_papel(conn, r, x["no"]).hash() != x["entrada_hash"]
        except (KeyError, SemMaterial):
            desat = True
        papeis.append(
            {
                "pessoa": rot.get(x["no"], c.get("rotulo") or x["no"]),
                "revisado": x["estado"] == "confirmado",
                "revisado_por": x["revisado_por"],
                "nota": x["nota"],
                "desatualizado": desat,
                "modelo": x["modelo"],
                "candidatos": [
                    {
                        "papel": PAPEIS.get(k["papel"], k["papel"]),
                        "confianca": {"media": "média"}.get(k["confianca"], k["confianca"]),
                        "detalhe": k.get("detalhe") or "",
                        "justificativa": k.get("justificativa") or "",
                        "contradiz": k.get("contradiz") or "",
                        "provas": [
                            p
                            for n in k.get("evidencias") or []
                            for p in refs((evs.get(str(n)) or {}).get("itens") or [])
                        ][:4],
                        "sem_fonte": bool(k.get("sem_fonte")),
                    }
                    for k in c.get("candidatos") or []
                ],
            }
        )
    return {"relacoes": relacoes, "papeis": papeis}
