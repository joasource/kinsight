"""Ações do administrador sobre os produtos da análise: análise por LLM, síntese, pessoas, vozes e PIX.

Mesmas garantias do acervo (instantâneo, desfazer, auditoria, backup automático nas grandes). Apagar o
que a IA produziu não mexe no acervo; o que ficar faltando pode ser refeito rodando a tarefa de novo.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight.controle import anexar
from kinsight.controle.acervo import _op, _pendencia, _resultado
from kinsight.controle.refazer import descartar_pastas, pasta_do_banco

# ─── Análise por LLM ─────────────────────────────────────────────────────────


def _escopo_conversa(conversa_id: int | None) -> tuple[str, tuple]:
    """Condição sobre audio_id para "todo o caso" (None) ou uma conversa."""
    if conversa_id is None:
        return "1=1", ()
    return "audio_id IN (SELECT id FROM audios WHERE conversa_id=?)", (conversa_id,)


def zerar_analise(conn: sqlite3.Connection, conversa_id: int | None = None, **ctx) -> dict:
    """Apaga o resultado da análise por LLM (itens, categorias, menções, memória e blocos) de uma conversa
    ou do caso inteiro. As execuções (histórico em ``analises``) só saem quando é o caso inteiro."""
    anexar(conn)
    cond, p = _escopo_conversa(conversa_id)
    n = conn.execute(f"SELECT count(*) FROM llm_itens WHERE {cond}", p).fetchone()[0]
    onde = "de todo o caso" if conversa_id is None else f"da conversa #{conversa_id}"
    with _op(conn, "apagar", f"Zerou a análise por IA {onde} ({n} itens)", alvo=onde, estimativa=n * 3, **ctx) as op:
        op.apagar("llm_itens", cond, p)
        op.apagar("mencoes", cond, p)
        if conversa_id is None:
            op.apagar("memorias_conversa", "1=1")
            op.apagar("analises", "1=1")  # blocos saem em cascata
        else:
            op.apagar("memorias_conversa", "conversa_id=?", (conversa_id,))
            op.apagar("analise_blocos", "conversa_id=?", (conversa_id,))
        _pendencia(
            op,
            "analise",
            "caso" if conversa_id is None else f"conversa:{conversa_id}",
            "Análise por IA apagada pelo administrador: rode a análise de novo.",
        )
    return _resultado(op, itens=n)


def apagar_analise(conn: sqlite3.Connection, analise_id: int, *, com_resultados: bool = False, **ctx) -> dict:
    """Apaga uma execução da análise. ``com_resultados``: também os itens, menções e memórias que ela gravou
    (os que outra execução regravou depois continuam)."""
    anexar(conn)
    a = conn.execute("SELECT * FROM analises WHERE id=?", (analise_id,)).fetchone()
    if a is None:
        raise LookupError(f"Análise #{analise_id} não encontrada.")
    blocos = "SELECT id FROM analise_blocos WHERE analise_id=?"
    n = conn.execute("SELECT count(*) FROM llm_itens WHERE analise_id=?", (analise_id,)).fetchone()[0]
    desc = f"Apagou a análise #{analise_id} ({a['modelo']}, {a['iniciado_em'][:10]})"
    with _op(
        conn,
        "apagar",
        desc + (" com os resultados" if com_resultados else ""),
        alvo=f"análise #{analise_id}",
        estimativa=n * 3 if com_resultados else a["blocos"] or 0,
        **ctx,
    ) as op:
        if com_resultados:
            op.apagar("llm_itens", "analise_id=?", (analise_id,))
            op.apagar("mencoes", f"bloco_id IN ({blocos})", (analise_id,))
            op.apagar("memorias_conversa", f"bloco_id IN ({blocos})", (analise_id,))
        op.apagar("analises", "id=?", (analise_id,))
        if com_resultados and n:
            _pendencia(op, "analise", "caso", f"Resultados da análise #{analise_id} apagados.")
    return _resultado(op, itens=n if com_resultados else 0)


def editar_item_llm(conn: sqlite3.Connection, audio_id: int, campos: dict, **ctx) -> dict:
    """Edita o resultado da IA de um áudio; ``categorias`` (lista) mantém o índice de categorias em dia."""
    anexar(conn)
    if conn.execute("SELECT 1 FROM llm_itens WHERE audio_id=?", (audio_id,)).fetchone() is None:
        raise LookupError(f"O áudio #{audio_id} não tem resultado da análise por IA.")
    campos = dict(campos)
    cats = campos.get("categorias")
    if isinstance(cats, str):
        try:
            cats = json.loads(cats)
        except json.JSONDecodeError as e:
            raise ValueError('categorias: informe uma lista JSON, ex.: ["financeiro", "logistica"].') from e
    if cats is not None:
        if not isinstance(cats, list) or not all(isinstance(c, str) for c in cats):
            raise ValueError("categorias: informe uma lista de nomes.")
        campos["categorias"] = json.dumps(sorted(set(cats)), ensure_ascii=False)
    with _op(
        conn,
        "editar",
        f"Editou o resultado da IA do áudio #{audio_id} ({', '.join(sorted(campos))})",
        alvo=f"áudio #{audio_id}",
        **ctx,
    ) as op:
        op.alterar("llm_itens", "audio_id=?", (audio_id,), campos)
        if cats is not None:
            op.apagar("llm_item_categorias", "audio_id=?", (audio_id,))
            for c in sorted(set(cats)):
                op.inserir("llm_item_categorias", {"audio_id": audio_id, "categoria": c})
    return _resultado(op)


# ─── Síntese ─────────────────────────────────────────────────────────────────


def zerar_sintese(conn: sqlite3.Connection, conversa_id: int | None = None, **ctx) -> dict:
    """Apaga fatos, dossiês e fios (e, no caso inteiro, temas e o cache de pedidos à IA)."""
    anexar(conn)
    onde = "de todo o caso" if conversa_id is None else f"da conversa #{conversa_id}"
    w, p = ("1=1", ()) if conversa_id is None else ("conversa_id=?", (conversa_id,))
    n = sum(conn.execute(f"SELECT count(*) FROM {t} WHERE {w}", p).fetchone()[0] for t in ("fatos", "dossies", "fios"))
    if conversa_id is None:
        n += conn.execute("SELECT (SELECT count(*) FROM tema_audios) + (SELECT count(*) FROM sintese_ia)").fetchone()[0]
    with _op(conn, "apagar", f"Zerou a síntese {onde}", alvo=onde, estimativa=n, **ctx) as op:
        for t in ("fatos", "dossies", "fios"):
            op.apagar(t, w, p)
        if conversa_id is None:
            op.apagar("temas", "1=1")
            op.apagar("sintese_ia", "1=1")
        _pendencia(
            op,
            "sintese",
            "caso" if conversa_id is None else f"conversa:{conversa_id}",
            "Síntese apagada pelo administrador: rode a síntese de novo.",
        )
    return _resultado(op)


# ─── Vozes ───────────────────────────────────────────────────────────────────


def zerar_vozes(conn: sqlite3.Connection, *, com_vetores: bool = False, **ctx) -> dict:
    """Apaga o agrupamento de vozes (vozes, vínculos, exclusões, separações e sugestões). ``com_vetores``
    apaga também as impressões de voz (caras de recalcular)."""
    anexar(conn)
    n = conn.execute("SELECT count(*) FROM voz_audios").fetchone()[0]
    if com_vetores:
        n += conn.execute("SELECT count(*) FROM voz_vetores").fetchone()[0]
    with _op(
        conn,
        "apagar",
        "Zerou o agrupamento de vozes" + (" e as impressões de voz" if com_vetores else ""),
        alvo="vozes",
        estimativa=n,
        **ctx,
    ) as op:
        op.apagar("vozes", "1=1")
        op.apagar("voz_separacoes", "1=1")
        if com_vetores:
            op.apagar("voz_vetores", "1=1")
        _pendencia(op, "vozes", "caso", "Agrupamento de vozes apagado: rode “Agrupar vozes”.")
    return _resultado(op)


# ─── Rostos ──────────────────────────────────────────────────────────────────


def zerar_rostos(conn: sqlite3.Connection, *, com_deteccao: bool = False, **ctx) -> dict:
    """Apaga o agrupamento de rostos (grupos, membros, exclusões, separações e sugestões). ``com_deteccao`` apaga
    também os rostos detectados, com os recortes e as marcas do analista (as fotos das buscas ficam)."""
    from kinsight.rostos.deteccao import PASTA_ROSTOS

    anexar(conn)
    pasta = pasta_do_banco(conn) if com_deteccao else None
    n = conn.execute("SELECT count(*) FROM rosto_membros").fetchone()[0]
    if com_deteccao:
        n += conn.execute("SELECT count(*) FROM rostos").fetchone()[0]
    with _op(
        conn,
        "apagar",
        "Zerou o agrupamento de rostos" + (" e os rostos detectados" if com_deteccao else ""),
        alvo="rostos",
        estimativa=n,
        registra_ajustes=False,
        **ctx,
    ) as op:
        op.apagar("rosto_grupos", "1=1")
        op.apagar("rosto_separacoes", "1=1")
        if com_deteccao:
            op.apagar("rosto_arquivos", "1=1")
            descartar_pastas(op, pasta, PASTA_ROSTOS, menos=("buscas",))
        _pendencia(
            op,
            "rostos",
            "caso",
            "Rostos apagados: rode “Detectar rostos”."
            if com_deteccao
            else "Agrupamento de rostos apagado: rode “Agrupar rostos”.",
        )
    return _resultado(op)


# ─── Pessoas ─────────────────────────────────────────────────────────────────

_DECISOES = {
    "entidade_ids": "sugerido",
    "resolucoes": "sugerido",
    "voz_sugestoes": "sugerida",
    "rosto_sugestoes": "sugerida",
    "fatos": "sugerido",
    "fios": "pendente",
    "rede_relacoes": "sugestao",
    "rede_papeis": "sugestao",
    "glossario": "sugerido",
}


def reabrir_decisoes(conn: sqlite3.Connection, tabela: str, ids: list[int] | None = None, **ctx) -> dict:
    """Volta decisões do analista a pendentes (todas da tabela ou só ``ids``)."""
    if tabela not in _DECISOES:
        raise ValueError(f"Tabela sem decisões: {tabela}")
    anexar(conn)
    cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{tabela}")')}
    pendente = _DECISOES[tabela]
    w, p = "estado <> ?", [pendente]
    if ids:
        w += f" AND id IN ({','.join('?' * len(ids))})"
        p += ids
    valores = {"estado": pendente} | {
        c: None for c in ("decidido_por", "decidido_em", "revisado_por", "revisado_em") if c in cols
    }
    with _op(conn, "editar", f"Reabriu decisões em {tabela}", alvo=tabela, **ctx) as op:
        n = op.alterar(tabela, w, tuple(p), valores)
        op.descricao = f"Reabriu {n} decisão(ões) em {tabela}"
    return _resultado(op, reabertas=n)


# ─── PIX ─────────────────────────────────────────────────────────────────────


def apagar_importacao_pix(conn: sqlite3.Connection, importacao_id: int, **ctx) -> dict:
    """Desfaz uma importação de consulta PIX: as fotos das chaves daquela importação saem, e a titularidade
    passa a vir das outras importações. Escolhas de titular e sugestões já feitas não são tocadas."""
    anexar(conn)
    i = conn.execute("SELECT * FROM pix_importacoes WHERE id=?", (importacao_id,)).fetchone()
    if i is None:
        raise LookupError(f"Importação PIX #{importacao_id} não encontrada.")
    with _op(
        conn,
        "apagar",
        f"Desfez a importação PIX #{importacao_id} ({i['arquivo']}, {i['registros']} chaves)",
        alvo=f"importação PIX #{importacao_id}",
        estimativa=i["registros"],
        **ctx,
    ) as op:
        op.apagar("pix_importacoes", "id=?", (importacao_id,))
        _pendencia(op, "identificacao", "caso", f"Importação PIX #{importacao_id} desfeita: revise as sugestões.")
    return _resultado(op)
