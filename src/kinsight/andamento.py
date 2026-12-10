"""Andamento das etapas da Central: que etapa cada tarefa atende, a última execução de cada etapa e o ritmo (segundos
por item) para estimar o tempo do botão.

As etapas 1 a 4 rodam pela mesma operação (``processar_itens``, que a Central lança com os itens que faltam), e o
passo "texto" serve tanto à transcrição (áudios) quanto ao texto das mídias. Por isso a etapa de uma tarefa vem dos
parâmetros e dos tipos dos itens, não só do nome da operação. O mapa fica só aqui: a tela recebe as etapas prontas.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

# Operações que atendem uma etapa só (ou duas, sempre juntas).
ETAPAS_DA_OPERACAO: dict[str, tuple[str, ...]] = {
    "transcrever": ("transcricao",),
    "extrair_midia": ("midia", "descricao"),
    "analise_llm": ("classificacao",),
    "detectar_rostos": ("rostos",),
    "agrupar_vozes": ("vozes",),
    "extrair_identificadores": ("identificadores",),
    "indexar_busca": ("busca",),
    "sintese": ("sintese",),
}
OPERACOES = (*ETAPAS_DA_OPERACAO, "processar_itens")

PASSO_DA_ETAPA = {"transcricao": "texto", "midia": "texto", "descricao": "descricao", "classificacao": "classificar"}

# Quantos itens uma execução andou, lido do resultado (só as operações que dizem; as outras ficam sem ritmo).
_ITENS_DO_RESULTADO = {
    "detectar_rostos": lambda r: (r.get("examinados") or 0) + (r.get("herdados") or 0) + (r.get("sem_arquivo") or 0),
    "agrupar_vozes": lambda r: sum(
        (r.get("vetores") or {}).get(k) or 0 for k in ("processados", "herdados", "sem_arquivo")
    ),
}

# Execuções recentes que entram no ritmo: as últimas, porque a máquina (GPU, modelo) pode ter mudado.
RECENTES = 5


def _tipos(conn: sqlite3.Connection, parametros: str) -> set[str]:
    return {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT tipo FROM audios WHERE id IN (SELECT value FROM json_each(?, '$.itens'))", (parametros,)
        )
    }


def _params(parametros: str | None) -> dict:
    try:
        p = json.loads(parametros or "{}")
    except ValueError:
        return {}
    return p if isinstance(p, dict) else {}


def etapas_da_tarefa(conn: sqlite3.Connection, operacao: str, parametros: str | None) -> list[str]:
    """Etapas da Central que uma tarefa (ativa ou já registrada em ``execucoes``) atende."""
    if operacao in ETAPAS_DA_OPERACAO:
        return list(ETAPAS_DA_OPERACAO[operacao])
    if operacao != "processar_itens":
        return []
    passos = set(_params(parametros).get("passos") or ())
    out = []
    if "texto" in passos:
        tipos = _tipos(conn, parametros or "{}")
        if "audio" in tipos:
            out.append("transcricao")
        if tipos - {"audio"}:
            out.append("midia")
    if "descricao" in passos:
        out.append("descricao")
    if "classificar" in passos:
        out.append("classificacao")
    return out


def _segundos(ini: str | None, fim: str | None) -> float | None:
    if not ini or not fim:
        return None
    try:
        return (
            datetime.fromisoformat(fim.replace("Z", "+00:00")) - datetime.fromisoformat(ini.replace("Z", "+00:00"))
        ).total_seconds()
    except ValueError:
        return None


def _itens_da_execucao(conn: sqlite3.Connection, etapa: str, r: sqlite3.Row) -> int | None:
    """Itens que a execução andou nesta etapa, só quando ela atendeu essa etapa sozinha (uma Sequência que faz
    texto, descrição e classificação juntos não diz quanto tempo cada uma levou)."""
    if r["tipo"] == "processar_itens":
        p = _params(r["parametros"])
        if set(p.get("passos") or ()) != {PASSO_DA_ETAPA[etapa]}:
            return None
        if etapas_da_tarefa(conn, "processar_itens", r["parametros"]) != [etapa]:
            return None
        return len(p.get("itens") or ())
    contar = _ITENS_DO_RESULTADO.get(r["tipo"])
    if contar is None:
        return None
    return contar(_params(r["resultado"]))


def _constante(etapa: str, cfg) -> float | None:
    """Segundos por item das prévias das operações, quando o caso ainda não tem execução que sirva de base."""
    from kinsight.tarefas.operacoes.midia import SEGUNDOS_OCR, SEGUNDOS_VISAO
    from kinsight.tarefas.operacoes.rostos import SEGUNDOS_ROSTO

    if etapa == "rostos":
        return SEGUNDOS_ROSTO["gpu" if str(cfg.rostos.device).startswith("cuda") else "cpu"]
    if etapa == "descricao":
        return SEGUNDOS_VISAO
    if etapa == "midia":
        return SEGUNDOS_OCR / 4  # a prévia do texto das mídias conta 4 processos de OCR em paralelo
    return None


def andamento(conn: sqlite3.Connection, inst: sqlite3.Connection, caso_id: int, cfg, ativas: list[dict]) -> dict:
    """Última execução e ritmo de cada etapa (de ``execucoes``, no banco do caso) e as etapas de cada tarefa ativa."""
    uid_para_id = {r[0]: r[1] for r in inst.execute("SELECT uid, id FROM tarefas WHERE caso_id = ?", (caso_id,))}
    marcadores = ",".join("?" * len(OPERACOES))
    linhas = conn.execute(
        "SELECT id, tipo, iniciado_em, finalizado_em, parametros, resultado, estado, usuario, tarefa_uid "
        f"FROM execucoes WHERE tipo IN ({marcadores}) ORDER BY iniciado_em DESC, id DESC",
        OPERACOES,
    )
    etapas: dict[str, dict] = {}
    amostras: dict[str, list[tuple[float, int]]] = {}
    for r in linhas:
        for e in etapas_da_tarefa(conn, r["tipo"], r["parametros"]):
            if e not in etapas:
                p = _params(r["parametros"])
                etapas[e] = {
                    "tarefa_id": uid_para_id.get(r["tarefa_uid"]),
                    "operacao": r["tipo"],
                    "estado": r["estado"] or "concluida",
                    "iniciado_em": r["iniciado_em"],
                    "finalizado_em": r["finalizado_em"],
                    "usuario": r["usuario"],
                    "fontes": sorted(int(f) for f in p.get("fontes") or ()),
                }
            if r["estado"] not in ("concluida", "parcial") or len(amostras.get(e, ())) >= RECENTES:
                continue
            dur, n = _segundos(r["iniciado_em"], r["finalizado_em"]), _itens_da_execucao(conn, e, r)
            if dur is not None and dur > 0 and n:
                amostras.setdefault(e, []).append((dur, n))
    ritmo = {}
    for e in (*PASSO_DA_ETAPA, *(x for v in ETAPAS_DA_OPERACAO.values() for x in v)):
        if e in ritmo:
            continue
        if a := amostras.get(e):
            ritmo[e] = {"segundos_por_item": sum(d for d, _ in a) / sum(n for _, n in a), "base": "historico"}
        elif (c := _constante(e, cfg)) is not None:
            ritmo[e] = {"segundos_por_item": c, "base": "previa"}
    return {
        "etapas": {
            e: {"ultima": etapas.get(e), "ritmo": ritmo.get(e)}
            for e in dict.fromkeys((*PASSO_DA_ETAPA, *(x for v in ETAPAS_DA_OPERACAO.values() for x in v)))
        },
        "ativas": [
            {"tarefa_id": t["id"], "etapas": etapas_da_tarefa(conn, t["operacao"], t["parametros"])} for t in ativas
        ],
    }
