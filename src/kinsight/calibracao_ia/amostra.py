"""Amostra de referência: sorteio por faixa da nota da IA, rotulagem às cegas e relatório de concordância.

- **Sorteio**: ``n`` itens divididos igualmente entre as faixas 3, 2, 1 e 0 da nota da IA (a faixa que faltar
  é completada pelas outras), no máximo ``max_por_conversa`` por conversa, só itens analisados de fato (os que
  herdam o resultado de outra ocorrência ficam de fora). Em cada faixa, ``FRACAO_TESTE`` dos itens fica
  reservada para medir (parte "teste"); o resto pode orientar ajustes (parte "ajuste"). A ordem de
  apresentação é embaralhada e a semente fica gravada.
- **Rotulagem às cegas**: o analista vê o item e o contexto da conversa, nunca a nota da IA. O rótulo também
  vale como revisão do item quando ele ainda não tinha uma (a revisão do analista sempre prevalece).
- **Relatório**: quadro IA × analista, itens relevantes perdidos, falsos alarmes e, como a amostra é sorteada
  por faixa, a estimativa para o caso inteiro (cada faixa pesa pelo seu tamanho no caso).
"""

from __future__ import annotations

import json
import math
import random
import sqlite3

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.db import now_iso

FAIXAS = (3, 2, 1, 0)
FRACAO_TESTE = 0.3
N_PADRAO, MAX_POR_CONVERSA = 120, 8
RELEVANTE = 2  # rótulo a partir do qual o item é relevante


# ─── Sorteio ─────────────────────────────────────────────────────────────────


def candidatos(conn: sqlite3.Connection, excluir: set[int] | None = None) -> dict[int, list[sqlite3.Row]]:
    """Itens classificados pela própria IA (não herdados), com o bloco que deu a nota, por faixa."""
    excluir = excluir or set()
    out: dict[int, list[sqlite3.Row]] = {f: [] for f in FAIXAS}
    for r in conn.execute("""
            SELECT l.audio_id, l.relevancia, l.bloco_id, a.conversa_id FROM llm_itens l
            JOIN audios a ON a.id = l.audio_id JOIN analise_blocos b ON b.id = l.bloco_id
            WHERE l.herdado_de IS NULL AND a.conversa_id IS NOT NULL AND b.resposta IS NOT NULL
            ORDER BY l.audio_id"""):
        if r["audio_id"] not in excluir and r["relevancia"] in out:
            out[r["relevancia"]].append(r)
    return out


def sortear(
    conn: sqlite3.Connection,
    n: int = N_PADRAO,
    *,
    max_por_conversa: int = MAX_POR_CONVERSA,
    semente: int | None = None,
    usuario: str | None = None,
) -> int:
    """Cria a amostra e devolve o id. Itens de amostras anteriores não entram de novo."""
    ja = {r[0] for r in conn.execute("SELECT audio_id FROM ref_itens")}
    cand = candidatos(conn, ja)
    if not any(cand.values()):
        if ja:
            raise ValueError("Nenhum item disponível para a amostra (todos já estão em amostras anteriores).")
        raise ValueError("Não há itens classificados pela IA para sortear: rode antes a análise por LLM.")
    semente = semente if semente is not None else random.SystemRandom().randrange(1, 2**31)
    rng = random.Random(semente)
    for f in FAIXAS:
        rng.shuffle(cand[f])
    por_conversa: dict[int, int] = {}
    escolhidos: dict[int, list[sqlite3.Row]] = {f: [] for f in FAIXAS}
    pos = dict.fromkeys(FAIXAS, 0)

    def pegar(f: int) -> bool:
        lista = cand[f]
        while pos[f] < len(lista):
            r = lista[pos[f]]
            pos[f] += 1
            if por_conversa.get(r["conversa_id"], 0) < max_por_conversa:
                por_conversa[r["conversa_id"]] = por_conversa.get(r["conversa_id"], 0) + 1
                escolhidos[f].append(r)
                return True
        return False

    cota = {f: n // len(FAIXAS) + (1 if i < n % len(FAIXAS) else 0) for i, f in enumerate(FAIXAS)}
    for f in FAIXAS:
        while len(escolhidos[f]) < cota[f] and pegar(f):
            pass
    # Faixas sem itens suficientes: o que faltou vem das outras, alternando.
    vivas = [f for f in FAIXAS if pos[f] < len(cand[f])]
    while sum(len(v) for v in escolhidos.values()) < n and vivas:
        vivas = [f for f in vivas if pegar(f)]

    itens = []
    for f in FAIXAS:
        n_teste = round(len(escolhidos[f]) * FRACAO_TESTE)
        itens += [(r, "teste" if i < n_teste else "ajuste") for i, r in enumerate(escolhidos[f])]
    rng.shuffle(itens)
    populacao = {str(f): 0 for f in FAIXAS}
    for rel, q in conn.execute("SELECT relevancia, count(*) FROM llm_itens GROUP BY relevancia"):
        if str(rel) in populacao:
            populacao[str(rel)] = q
    params = {
        "n": n,
        "max_por_conversa": max_por_conversa,
        "fracao_teste": FRACAO_TESTE,
        "populacao": populacao,
        "por_faixa": {str(f): len(escolhidos[f]) for f in FAIXAS},
    }
    aid = conn.execute(
        "INSERT INTO ref_amostras(criada_em, criada_por, semente, parametros) VALUES (?,?,?,?)",
        (now_iso(), usuario, semente, json.dumps(params)),
    ).lastrowid
    conn.executemany(
        "INSERT INTO ref_itens(amostra_id, audio_id, ordem, parte, rel_ia, bloco_id) VALUES (?,?,?,?,?,?)",
        [(aid, r["audio_id"], i + 1, parte, r["relevancia"], r["bloco_id"]) for i, (r, parte) in enumerate(itens)],
    )
    conn.commit()
    return aid


def listar(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for r in conn.execute("""
            SELECT s.*, count(i.audio_id) AS itens,
                   sum(i.relevancia IS NOT NULL OR i.incerto = 1) AS rotulados, sum(i.incerto) AS incertos
            FROM ref_amostras s LEFT JOIN ref_itens i ON i.amostra_id = s.id GROUP BY s.id ORDER BY s.id DESC"""):
        d = dict(r)
        d["parametros"] = json.loads(d["parametros"])
        d["rotulados"], d["incertos"] = d["rotulados"] or 0, d["incertos"] or 0
        out.append(d)
    return out


def amostra(conn: sqlite3.Connection, amostra_id: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM ref_amostras WHERE id = ?", (amostra_id,)).fetchone()
    if r is None:
        raise LookupError(f"Amostra #{amostra_id} não existe neste caso.")
    return r


# ─── Rotulagem às cegas ──────────────────────────────────────────────────────


def _rotulo_conversa(r: sqlite3.Row) -> dict:
    from kinsight.ingest.paths import format_phone

    return {
        "id": r["conversa_id"],
        "conversa_rotulo": r["c_rotulo"],
        "conversa_nome": r["c_nome"],
        "conversa_telefone": format_phone(r["c_numero"]) if r["c_numero"] else None,
        "conversa_tipo": r["c_tipo"],
        "jid": r["c_jid"],
    }


_COLS = (
    "a.id, a.tipo, a.transcricao, a.texto, a.ts_local, a.ts_epoch, a.duracao, a.status_transcricao, "
    "a.remetente, a.remetente_nome, a.de_titular, a.encaminhada, a.conversa_id, a.arquivo_local, a.contentor_id"
)


def _descrever(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> dict[int, dict]:
    from kinsight.pipeline.conteudo import Remetentes, conteudos

    conts = conteudos(conn, rows)
    rem = Remetentes(conn)
    out = {}
    for r in rows:
        c = conts[r["id"]]
        texto = c.citavel or c.descricao
        out[r["id"]] = {
            "id": r["id"],
            "tipo": r["tipo"] or "audio",
            "ts": r["ts_local"],
            "duracao": r["duracao"],
            "de": rem.rotulo(r["remetente"], r["remetente_nome"], r["de_titular"]),
            "encaminhada": bool(r["encaminhada"]),
            "texto": texto,
            "partes": [{"rotulo": a, "texto": b} for a, b in c.partes],
            "descricao": c.descricao,
            "duvidosa": r["status_transcricao"] == "baixa_confianca",
            "tem_arquivo": bool(r["arquivo_local"] or r["contentor_id"]),
        }
    return out


def vizinhos(conn: sqlite3.Connection, audio_id: int, antes: int = 2, depois: int = 2) -> dict:
    """Itens da mesma conversa logo antes e logo depois (contexto para o analista)."""
    a = conn.execute("SELECT conversa_id, ts_epoch, id FROM audios WHERE id = ?", (audio_id,)).fetchone()
    if a is None or a["conversa_id"] is None:
        return {"antes": [], "depois": []}
    ordem = "(a.ts_epoch IS NULL), a.ts_epoch, a.id"
    chave = "(a.ts_epoch IS NULL, coalesce(a.ts_epoch, 0), a.id)"
    marco = (a["ts_epoch"] is None, a["ts_epoch"] or 0, a["id"])
    sql = f"SELECT {_COLS} FROM audios a WHERE a.conversa_id = ? AND a.tipo != 'figurinha' AND {chave} {{op}} (?,?,?) "
    ant = (
        conn.execute(
            sql.format(op="<") + f"ORDER BY {ordem.replace(', ', ' DESC, ')} DESC LIMIT ?",
            (a["conversa_id"], *marco, antes),
        ).fetchall()
        if antes
        else []
    )
    dep = (
        conn.execute(sql.format(op=">") + f"ORDER BY {ordem} LIMIT ?", (a["conversa_id"], *marco, depois)).fetchall()
        if depois
        else []
    )
    desc = _descrever(conn, [*ant, *dep])
    return {"antes": [desc[r["id"]] for r in reversed(ant)], "depois": [desc[r["id"]] for r in dep]}


def item(conn: sqlite3.Connection, amostra_id: int, *, ordem: int | None = None, contexto: int = 2) -> dict | None:
    """Item para rotular, SEM a nota da IA. ``ordem`` None: o próximo pendente (None se acabou)."""
    if ordem is None:
        ri = conn.execute(
            "SELECT * FROM ref_itens WHERE amostra_id = ? AND relevancia IS NULL AND incerto = 0 "
            "ORDER BY ordem LIMIT 1",
            (amostra_id,),
        ).fetchone()
    else:
        ri = conn.execute("SELECT * FROM ref_itens WHERE amostra_id = ? AND ordem = ?", (amostra_id, ordem)).fetchone()
    if ri is None:
        return None
    r = conn.execute(
        f"""
        SELECT {_COLS}, c.rotulo AS c_rotulo, c.nome AS c_nome, c.numero AS c_numero, c.tipo AS c_tipo,
               c.jid AS c_jid FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id WHERE a.id = ?""",
        (ri["audio_id"],),
    ).fetchone()
    total, feitos = conn.execute(
        "SELECT count(*), sum(relevancia IS NOT NULL OR incerto = 1) FROM ref_itens WHERE amostra_id = ?", (amostra_id,)
    ).fetchone()
    anexos = [
        dict(x)
        for x in conn.execute(
            f"SELECT id, tipo, mime, nome FROM anexos WHERE audio_id = ? AND {tem_arquivo_sql('anexos')} ORDER BY seq",
            (ri["audio_id"],),
        )
    ]
    return {
        "amostra_id": amostra_id,
        "ordem": ri["ordem"],
        "total": total,
        "rotulados": feitos or 0,
        "rotulo": {"relevancia": ri["relevancia"], "incerto": bool(ri["incerto"]), "nota": ri["nota"]},
        "item": _descrever(conn, [r])[r["id"]] | {"anexos": anexos},
        "conversa": _rotulo_conversa(r),
        **vizinhos(conn, r["id"], contexto, contexto),
    }


def rotular(
    conn: sqlite3.Connection,
    amostra_id: int,
    audio_id: int,
    *,
    relevancia: int | None,
    incerto: bool = False,
    nota: str | None = None,
    usuario: str | None = None,
) -> dict:
    """Grava o rótulo. O rótulo vale também como revisão do item se ele não tinha revisão (ou se a revisão
    foi gravada por este mesmo rótulo); "não sei" desfaz a revisão que o rótulo tinha gravado."""
    ri = conn.execute(
        "SELECT * FROM ref_itens WHERE amostra_id = ? AND audio_id = ?", (amostra_id, audio_id)
    ).fetchone()
    if ri is None:
        raise LookupError("O item não pertence a esta amostra.")
    if not incerto and (relevancia is None or not 0 <= relevancia <= 3):
        raise ValueError('Informe a relevância (0 a 3) ou marque "não sei".')
    agora = now_iso()
    rev = conn.execute("SELECT * FROM revisoes WHERE audio_id = ?", (audio_id,)).fetchone()
    propria = bool(ri["revisao_propria"])
    livre = rev is None or rev["relevancia"] is None or propria
    if incerto:
        if propria and rev is not None:
            conn.execute(
                "UPDATE revisoes SET relevancia = NULL, verificado = 0, usuario = ?, atualizado_em = ? "
                "WHERE audio_id = ?",
                (usuario, agora, audio_id),
            )
            conn.execute(
                "UPDATE llm_itens SET triagem = NULL, triagem_por = NULL, triagem_em = NULL WHERE audio_id = ?",
                (audio_id,),
            )
        propria = False
    elif livre:
        conn.execute(
            """
            INSERT INTO revisoes(audio_id, relevancia, verificado, usuario, atualizado_em) VALUES (?,?,1,?,?)
            ON CONFLICT(audio_id) DO UPDATE SET relevancia = excluded.relevancia, verificado = 1,
                usuario = excluded.usuario, atualizado_em = excluded.atualizado_em""",
            (audio_id, relevancia, usuario, agora),
        )
        llm = conn.execute("SELECT relevancia, triagem FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone()
        if llm is not None and (llm["triagem"] is None or propria):
            estado = (
                "confirmado" if llm["relevancia"] == relevancia else "descartado" if relevancia == 0 else "ajustado"
            )
            conn.execute(
                "UPDATE llm_itens SET triagem = ?, triagem_por = ?, triagem_em = ? WHERE audio_id = ?",
                (estado, usuario, agora, audio_id),
            )
        propria = True
    conn.execute(
        "UPDATE ref_itens SET relevancia = ?, incerto = ?, nota = ?, usuario = ?, rotulado_em = ?, "
        "revisao_propria = ? WHERE amostra_id = ? AND audio_id = ?",
        (
            None if incerto else relevancia,
            int(incerto),
            (nota or "").strip() or None,
            usuario,
            agora,
            int(propria),
            amostra_id,
            audio_id,
        ),
    )
    conn.commit()
    return {"revisao": propria}


# ─── Métricas ────────────────────────────────────────────────────────────────


def _razao(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def metricas(pares: list[tuple[int, int]]) -> dict:
    """``pares``: (nota da IA, rótulo do analista). Relevante = 2 ou 3."""
    matriz = [[0] * 4 for _ in range(4)]
    for ia, an in pares:
        matriz[ia][an] += 1
    rel_an = sum(1 for _, an in pares if an >= RELEVANTE)
    rel_ia = sum(1 for ia, _ in pares if ia >= RELEVANTE)
    acertos = sum(1 for ia, an in pares if ia >= RELEVANTE and an >= RELEVANTE)
    perdidos = sum(1 for ia, an in pares if ia < RELEVANTE <= an)
    alarmes = sum(1 for ia, an in pares if an < RELEVANTE <= ia)
    ia3 = sum(1 for ia, _ in pares if ia == 3)
    return {
        "n": len(pares),
        "matriz": matriz,
        "exata": _razao(sum(1 for ia, an in pares if ia == an), len(pares)),
        "perto": _razao(sum(1 for ia, an in pares if abs(ia - an) <= 1), len(pares)),
        "relevantes_analista": rel_an,
        "relevantes_ia": rel_ia,
        "perdidos": perdidos,
        "perdidos_graves": sum(1 for ia, an in pares if ia == 0 and an == 3),
        "falsos_alarmes": alarmes,
        "sensibilidade": _razao(acertos, rel_an),
        "precisao": _razao(acertos, rel_ia),
        "exagero_3": sum(1 for ia, an in pares if ia == 3 and an < 3),
        "ia_3": ia3,
    }


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if not n:
        return 0.0, 1.0
    p = k / n
    centro = (p + z * z / (2 * n)) / (1 + z * z / n)
    meia = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centro - meia), min(1.0, centro + meia)


def estimativa_caso(populacao: dict[str, int], pares: list[tuple[int, int]]) -> dict:
    """Projeção para o caso inteiro: cada faixa da IA pesa pelo seu tamanho no caso (a amostra é estratificada)."""
    faixas = {}
    rel_est = {}
    for f in FAIXAS:
        rots = [an for ia, an in pares if ia == f]
        k = sum(1 for an in rots if an >= RELEVANTE)
        n_pop = int(populacao.get(str(f), 0))
        lo, hi = _wilson(k, len(rots))
        rel_est[f] = n_pop * k / len(rots) if rots else None
        faixas[str(f)] = {
            "populacao": n_pop,
            "rotulados": len(rots),
            "relevantes": k,
            "fracao": _razao(k, len(rots)),
            "estimados": None if rel_est[f] is None else round(rel_est[f]),
            "intervalo": [round(n_pop * lo), round(n_pop * hi)] if rots else None,
        }
    conhecidas = [f for f in FAIXAS if rel_est[f] is not None]
    perdidos = sum(rel_est[f] for f in (0, 1) if rel_est[f] is not None)
    achados = sum(rel_est[f] for f in (2, 3) if rel_est[f] is not None)
    total = perdidos + achados
    marcados = sum(int(populacao.get(str(f), 0)) for f in (2, 3) if rel_est[f] is not None)
    return {
        "faixas": faixas,
        "completa": len(conhecidas) == len(FAIXAS),
        "perdidos": round(perdidos),
        "perdidos_intervalo": [
            sum(faixas[str(f)]["intervalo"][i] for f in (0, 1) if faixas[str(f)]["intervalo"]) for i in (0, 1)
        ],
        "relevantes": round(total),
        "sensibilidade": _razao(round(achados), round(total)),
        "precisao": _razao(round(achados), marcados),
    }


def _pares(rows) -> list[tuple[int, int]]:
    return [(r["rel_ia"], r["relevancia"]) for r in rows if r["relevancia"] is not None]


def relatorio(conn: sqlite3.Connection, amostra_id: int, *, erros: int = 200) -> dict:
    a = amostra(conn, amostra_id)
    params = json.loads(a["parametros"])
    rows = conn.execute(
        """
        SELECT i.*, l.resumo, l.categorias, l.relevancia AS rel_atual FROM ref_itens i
        LEFT JOIN llm_itens l ON l.audio_id = i.audio_id WHERE i.amostra_id = ? ORDER BY i.ordem""",
        (amostra_id,),
    ).fetchall()
    rot = [r for r in rows if r["relevancia"] is not None]
    partes = {
        "todas": metricas(_pares(rot)),
        "ajuste": metricas(_pares([r for r in rot if r["parte"] == "ajuste"])),
        "teste": metricas(_pares([r for r in rot if r["parte"] == "teste"])),
    }
    # Erros: primeiro os relevantes que a IA deixou em 0/1 (do mais grave), depois os falsos alarmes.
    divergentes = [
        r
        for r in rot
        if (r["rel_ia"] >= RELEVANTE) != (r["relevancia"] >= RELEVANTE) or abs(r["rel_ia"] - r["relevancia"]) >= 2
    ]
    divergentes.sort(
        key=lambda r: (
            r["relevancia"] < RELEVANTE,
            -(r["relevancia"] - r["rel_ia"]),
            -abs(r["relevancia"] - r["rel_ia"]),
            r["ordem"],
        )
    )
    desc = (
        _descrever(
            conn,
            conn.execute(
                f"SELECT {_COLS} FROM audios a WHERE a.id IN ({','.join('?' * len(divergentes[:erros]))})",
                [r["audio_id"] for r in divergentes[:erros]],
            ).fetchall(),
        )
        if divergentes
        else {}
    )
    lista = []
    for r in divergentes[:erros]:
        d = desc.get(r["audio_id"], {})
        lista.append(
            {
                "audio_id": r["audio_id"],
                "ordem": r["ordem"],
                "parte": r["parte"],
                "rel_ia": r["rel_ia"],
                "relevancia": r["relevancia"],
                "nota": r["nota"],
                "resumo_ia": r["resumo"],
                "categorias_ia": json.loads(r["categorias"] or "[]"),
                "tipo": d.get("tipo"),
                "texto": (d.get("texto") or "")[:600],
                "de": d.get("de"),
                "ts": d.get("ts"),
                "conversa_id": None,
                "rel_atual": r["rel_atual"],
            }
        )
    if lista:
        conv = dict(
            conn.execute(
                f"SELECT id, conversa_id FROM audios WHERE id IN ({','.join('?' * len(lista))})",
                [x["audio_id"] for x in lista],
            ).fetchall()
        )
        for x in lista:
            x["conversa_id"] = conv.get(x["audio_id"])
    return {
        "amostra": dict(a) | {"parametros": params},
        "itens": len(rows),
        "rotulados": len(rot),
        "incertos": sum(1 for r in rows if r["incerto"]),
        "pendentes": sum(1 for r in rows if r["relevancia"] is None and not r["incerto"]),
        "reanalisados": sum(1 for r in rows if r["rel_atual"] is not None and r["rel_atual"] != r["rel_ia"]),
        "partes": partes,
        "estimativa": estimativa_caso(params["populacao"], _pares(rot)),
        "divergentes": len(divergentes),
        "erros": lista,
    }
