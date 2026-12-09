"""Experimento: os mesmos pedidos que deram a nota dos itens da amostra, refeitos com outra variante do prompt.

Cada item da amostra guarda o bloco da análise que o classificou. O experimento remonta esse pedido (mesma
conversa, mesma memória, mesmos itens vizinhos), troca só o que a variante muda e compara a nova nota com o
rótulo do analista, ao lado da linha de base (a nota da IA no sorteio). Nada é gravado no resultado do caso.

Variantes:
- ``atual``: o prompt de hoje (briefing e categorias atuais), sem glossário. Mostra quanto a nota varia só por
  rodar de novo, e o efeito de mudanças no briefing.
- ``glossario``: o mesmo, com o glossário confirmado nos trechos em que os termos aparecem.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed

from kinsight.calibracao_ia import glossario as gl
from kinsight.calibracao_ia.amostra import amostra, metricas
from kinsight.casos import ConfigCaso
from kinsight.db import now_iso
from kinsight.llm.provedores import ErroDefinitivo, ErroLLM, Provedor

VARIANTES = ("atual", "glossario")
MARCA_GLOSSARIO = "\n## Glossário do caso"


def pedido_do_bloco(conn: sqlite3.Connection, bloco_id: int) -> tuple[list[dict], list[int]] | None:
    """Mensagens enviadas no bloco (seguindo o reaproveitamento até o pedido original) e os itens, na ordem das
    refs."""
    atual, vistos = bloco_id, set()
    while atual is not None and atual not in vistos:
        vistos.add(atual)
        b = conn.execute("SELECT pedido, reuso_de, audio_ids FROM analise_blocos WHERE id = ?", (atual,)).fetchone()
        if b is None:
            return None
        if b["pedido"]:
            return json.loads(b["pedido"]), json.loads(b["audio_ids"])
        atual = b["reuso_de"]
    return None


def sem_glossario(conteudo: str) -> str:
    i = conteudo.find(MARCA_GLOSSARIO)
    if i < 0:
        return conteudo
    j = conteudo.find("\n## Itens\n", i)
    return conteudo[:i] + (conteudo[j:] if j >= 0 else "")


def _sistema(conn: sqlite3.Connection, config: ConfigCaso) -> str:
    from kinsight.pipeline.conteudo import com_mensagens
    from kinsight.pipeline.prompt import mensagem_sistema

    com_falante = conn.execute("SELECT 1 FROM vozes WHERE estado = 'confirmada' LIMIT 1").fetchone() is not None
    return mensagem_sistema(config.briefing, config.categorias, com_falante, com_mensagens(conn))


def preparar(conn: sqlite3.Connection, amostra_id: int, parte: str = "todas") -> tuple[dict[int, dict], list[int]]:
    """Blocos a refazer → {bloco_id: {mensagens, audio_ids, alvo: {ref: audio_id}}} e itens sem pedido."""
    rows = conn.execute(
        "SELECT audio_id, bloco_id FROM ref_itens WHERE amostra_id = ? AND relevancia IS NOT NULL"
        + (" AND parte = 'teste'" if parte == "teste" else ""),
        (amostra_id,),
    ).fetchall()
    blocos: dict[int, dict] = {}
    sem_pedido: list[int] = []
    cache: dict[int, tuple | None] = {}
    for r in rows:
        bid = r["bloco_id"]
        if bid is not None and bid not in cache:
            cache[bid] = pedido_do_bloco(conn, bid)
        ped = cache.get(bid) if bid is not None else None
        if ped is None or r["audio_id"] not in ped[1]:
            sem_pedido.append(r["audio_id"])
            continue
        b = blocos.setdefault(bid, {"mensagens": ped[0], "audio_ids": ped[1], "alvo": {}})
        b["alvo"][ped[1].index(r["audio_id"]) + 1] = r["audio_id"]
    return blocos, sem_pedido


def mensagens_variante(mensagens: list[dict], sistema: str, variante: str, termos: list[gl.Termo]) -> list[dict]:
    user = sem_glossario(mensagens[-1]["content"])
    if variante == "glossario":
        user = gl.com_glossario(user, termos)
    return [{"role": "system", "content": sistema}, {"role": "user", "content": user}]


def executar(
    conn: sqlite3.Connection,
    prov: Provedor,
    config: ConfigCaso,
    amostra_id: int,
    *,
    variante: str = "glossario",
    parte: str = "todas",
    usuario: str | None = None,
    tarefa_uid: str | None = None,
    log: Callable[[str, str], None] | None = None,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    from kinsight.pipeline.prompt import esquema_saida

    if variante not in VARIANTES:
        raise ValueError(f"Variante desconhecida: {variante}")
    log = log or (lambda m, n="info": None)
    amostra(conn, amostra_id)
    termos = gl.carregar(conn) if variante == "glossario" else []
    if variante == "glossario" and not termos:
        raise ValueError(
            "O glossário não tem termos confirmados (nem há nomes e apelidos confirmados em Pessoas): "
            "confirme termos antes de testar a variante com glossário."
        )
    blocos, sem_pedido = preparar(conn, amostra_id, parte)
    if not blocos:
        raise ValueError(
            "Nenhum item rotulado da amostra tem o pedido original guardado: rotule itens antes "
            "(ou a análise que os classificou foi apagada)."
        )
    sistema = _sistema(conn, config)
    schema = esquema_saida(config.categorias)
    eid = conn.execute(
        "INSERT INTO ref_experimentos(amostra_id, criado_em, usuario, tarefa_uid, variante, parte, perfil, modelo, "
        "glossario_hash, estado) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            amostra_id,
            now_iso(),
            usuario,
            tarefa_uid,
            variante,
            parte,
            prov.nome,
            prov.perfil.modelo,
            gl.assinatura(termos),
            "executando",
        ),
    ).lastrowid
    conn.commit()
    if sem_pedido:
        log(f"{len(sem_pedido)} item(ns) sem o pedido original guardado ficam de fora.", "aviso")
    pedidos = {bid: mensagens_variante(b["mensagens"], sistema, variante, termos) for bid, b in blocos.items()}
    com_termos = sum(1 for bid, b in blocos.items() if MARCA_GLOSSARIO in pedidos[bid][-1]["content"])
    if variante == "glossario":
        log(
            f"{len(termos)} termo(s) no glossário · {com_termos} de {len(blocos)} pedido(s) recebem a seção do "
            "glossário (os demais ficam iguais à variante atual)"
        )
    estado, feitos, falhas, tin, tout = "concluido", 0, 0, 0, 0
    notas: dict[int, tuple[int | None, str | None]] = {}

    def um(bid: int):
        return bid, prov.gerar(pedidos[bid], schema, "triagem")

    try:
        conc = max(1, min(prov.perfil.max_concorrencia, len(pedidos)))
        with ThreadPoolExecutor(max_workers=conc, thread_name_prefix="kinsight-exp") as ex:
            futuros = [ex.submit(um, bid) for bid in pedidos]
            try:
                for f in as_completed(futuros):
                    try:
                        bid, r = f.result()
                    except ErroDefinitivo:
                        raise
                    except ErroLLM as e:
                        falhas += 1
                        log(f"Um pedido falhou: {e}", "aviso")
                    else:
                        tin, tout = tin + r.tokens_entrada, tout + r.tokens_saida
                        por_ref = {}
                        for x in (r.dados.get("itens") or []) if isinstance(r.dados, dict) else []:
                            if isinstance(x, dict):
                                por_ref.setdefault(x.get("ref"), x)
                        for ref, aid in blocos[bid]["alvo"].items():
                            x = por_ref.get(ref)
                            rel = x.get("relevancia") if x else None
                            rel = rel if isinstance(rel, int) and 0 <= rel <= 3 else None
                            notas[aid] = (rel, str(x.get("resumo") or "")[:500] or None if x else None)
                    feitos += 1
                    if progresso:
                        progresso(feitos, len(pedidos))
            except BaseException:
                for f in futuros:
                    f.cancel()
                raise
    except BaseException as e:
        estado = "falhou" if isinstance(e, (ErroLLM, ValueError)) else "cancelado"
        raise
    finally:
        conn.executemany(
            "INSERT OR REPLACE INTO ref_exp_itens(experimento_id, audio_id, relevancia, resumo) VALUES (?,?,?,?)",
            [(eid, a, rel, res) for a, (rel, res) in notas.items()],
        )
        res = resultado(conn, eid) if estado == "concluido" else None
        if res is not None:
            res |= {
                "blocos": len(pedidos),
                "blocos_com_glossario": com_termos,
                "falhas": falhas,
                "sem_pedido": len(sem_pedido),
                "tokens_entrada": tin,
                "tokens_saida": tout,
            }
        conn.execute(
            "UPDATE ref_experimentos SET estado = ?, finalizado_em = ?, resultado = ? WHERE id = ?",
            (estado, now_iso(), json.dumps(res) if res else None, eid),
        )
        conn.commit()
    return {"experimento_id": eid} | (res or {})


def resultado(conn: sqlite3.Connection, experimento_id: int) -> dict:
    """Linha de base × variante, contra o rótulo do analista, por parte da amostra; e os itens que mudaram."""
    e = conn.execute("SELECT * FROM ref_experimentos WHERE id = ?", (experimento_id,)).fetchone()
    if e is None:
        raise LookupError(f"Experimento #{experimento_id} não existe neste caso.")
    rows = conn.execute(
        """
        SELECT i.audio_id, i.parte, i.rel_ia, i.relevancia AS analista, x.relevancia AS nova, x.resumo
        FROM ref_exp_itens x JOIN ref_itens i ON i.audio_id = x.audio_id AND i.amostra_id = ?
        WHERE x.experimento_id = ? AND i.relevancia IS NOT NULL ORDER BY i.ordem""",
        (e["amostra_id"], experimento_id),
    ).fetchall()
    respondidos = [r for r in rows if r["nova"] is not None]
    out: dict = {"sem_resposta": len(rows) - len(respondidos), "partes": {}}
    for parte in ("todas", "ajuste", "teste"):
        rs = [r for r in respondidos if parte == "todas" or r["parte"] == parte]
        out["partes"][parte] = {
            "base": metricas([(r["rel_ia"], r["analista"]) for r in rs]),
            "variante": metricas([(r["nova"], r["analista"]) for r in rs]),
        }
    mudaram = []
    for r in respondidos:
        if r["nova"] == r["rel_ia"]:
            continue
        melhor = abs(r["nova"] - r["analista"]) < abs(r["rel_ia"] - r["analista"])
        pior = abs(r["nova"] - r["analista"]) > abs(r["rel_ia"] - r["analista"])
        mudaram.append(
            {
                "audio_id": r["audio_id"],
                "parte": r["parte"],
                "rel_ia": r["rel_ia"],
                "nova": r["nova"],
                "analista": r["analista"],
                "resumo": r["resumo"],
                "efeito": "melhorou" if melhor else "piorou" if pior else "neutro",
            }
        )
    out["mudaram"] = mudaram
    out["melhorou"] = sum(1 for m in mudaram if m["efeito"] == "melhorou")
    out["piorou"] = sum(1 for m in mudaram if m["efeito"] == "piorou")
    return out


def listar(conn: sqlite3.Connection, amostra_id: int | None = None) -> list[dict]:
    sql = "SELECT * FROM ref_experimentos" + (" WHERE amostra_id = ?" if amostra_id else "") + " ORDER BY id DESC"
    out = []
    for r in conn.execute(sql, (amostra_id,) if amostra_id else ()):
        d = dict(r)
        d["resultado"] = json.loads(d["resultado"]) if d["resultado"] else None
        out.append(d)
    return out
