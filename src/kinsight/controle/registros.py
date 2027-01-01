"""Controle total do administrador sobre registros e sobre a instância: auditoria (do caso ou da
instância), tarefas, e apagar um caso inteiro.

Na instância, o motor de operações funciona igual ao do caso: o registro fica em ``data/admin.db``
(ao lado da instancia.db), com instantâneo, lixeira de 30 dias e desfazer. Um caso apagado tem a pasta
movida para ``data/lixeira/``: desfazer a devolve; quando o instantâneo expira (ou a lixeira é
esvaziada), ela é apagada de vez. Sem rastro, a pasta é apagada na hora.
"""

from __future__ import annotations

import shutil
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from kinsight.controle import anexar
from kinsight.controle.acervo import _op, _resultado
from kinsight.db import now_iso

ESTADOS_ATIVOS = ("fila", "executando")


# ─── Auditoria (caso ou instância: as duas têm a mesma tabela) ───────────────


def _inicio_do_dia(dia: str, fuso: str | None, *, depois: bool = False) -> str:
    """Instante UTC ("…Z") do começo do dia ``AAAA-MM-DD`` no fuso (ou do dia seguinte, com ``depois``)."""
    d = datetime.fromisoformat(dia[:10]).replace(tzinfo=ZoneInfo(fuso or "UTC")) + timedelta(days=depois)
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _filtro_auditoria(
    *,
    ids: list[int] | None,
    usuario: str | None,
    acao: str | None,
    de: str | None,
    ate: str | None,
    fuso: str | None = None,
) -> tuple[str, list, str]:
    """``de``/``ate`` só com a data são dias inteiros no ``fuso`` (sem ele, em UTC); com hora, instantes UTC."""
    w, p, partes = ["1=1"], [], []
    if ids:
        w.append(f"id IN ({','.join('?' * len(ids))})")
        p += ids
        partes.append(f"{len(ids)} selecionado(s)")
    if usuario:
        w.append("usuario = ?")
        p.append(usuario)
        partes.append(f"usuário {usuario}")
    if acao:
        w.append("acao = ?")
        p.append(acao)
        partes.append(f"ação {acao}")
    if de:
        w.append("ts >= ?")
        p.append(de if "T" in de else _inicio_do_dia(de, fuso))
        partes.append(f"de {de[:10]}")
    if ate:
        w.append("ts < ?")
        p.append(ate if "T" in ate else _inicio_do_dia(ate, fuso, depois=True))
        partes.append(f"até {ate[:10]}")
    return " AND ".join(w), p, ", ".join(partes) or "todos"


def apagar_auditoria(
    conn: sqlite3.Connection,
    *,
    ids: list[int] | None = None,
    filtro_usuario: str | None = None,
    acao: str | None = None,
    de: str | None = None,
    ate: str | None = None,
    fuso: str | None = None,
    simular: bool = False,
    **ctx,
) -> dict:
    """Apaga registros da trilha de auditoria.

    Por padrão fica uma linha nova registrando a remoção (quantos, por quem, com que motivo) e o
    instantâneo permite desfazer; ``sem_rastro`` não deixa nem essa linha nem o instantâneo.
    """
    w, p, desc = _filtro_auditoria(ids=ids, usuario=filtro_usuario, acao=acao, de=de, ate=ate, fuso=fuso)
    n = conn.execute(f"SELECT count(*) FROM auditoria WHERE {w}", p).fetchone()[0]
    if simular:
        return {"registros": n}
    if not n:
        raise LookupError("Nenhum registro de auditoria atende ao filtro.")
    anexar(conn)
    with _op(
        conn, "apagar", f"Apagou {n} registro(s) da auditoria ({desc})", alvo="auditoria", estimativa=n, **ctx
    ) as op:
        op.apagar("auditoria", w, tuple(p))
    return _resultado(op, registros=n)


# ─── Tarefas (instância) ─────────────────────────────────────────────────────


def apagar_tarefas(
    inst: sqlite3.Connection, *, caso_id: int | None = None, ids: list[int] | None = None, **ctx
) -> dict:
    """Apaga tarefas do histórico (com os eventos). As em andamento ficam: destrave-as antes."""
    w, p = [f"estado NOT IN ({','.join('?' * len(ESTADOS_ATIVOS))})"], list(ESTADOS_ATIVOS)
    if caso_id is not None:
        w.append("caso_id = ?")
        p.append(caso_id)
    if ids:
        w.append(f"id IN ({','.join('?' * len(ids))})")
        p += ids
    cond = " AND ".join(w)
    n = inst.execute(f"SELECT count(*) FROM tarefas WHERE {cond}", p).fetchone()[0]
    if not n:
        raise LookupError(
            "Nenhuma tarefa finalizada corresponde à seleção (as em andamento precisam ser destravadas antes)."
        )
    anexar(inst)
    alvo = f"tarefa #{ids[0]}" if ids and len(ids) == 1 else f"{n} tarefa(s)"
    with _op(inst, "apagar", f"Apagou {alvo} do histórico", alvo=alvo, **ctx) as op:
        op.apagar("tarefas", cond, tuple(p))
    return _resultado(op, tarefas=n)


def destravar_tarefa(inst: sqlite3.Connection, tarefa_id: int, **ctx) -> dict:
    """Marca como interrompida uma tarefa presa (e pede ao processo, se ainda vivo, que pare)."""
    t = inst.execute("SELECT * FROM tarefas WHERE id=?", (tarefa_id,)).fetchone()
    if t is None:
        raise LookupError(f"Tarefa #{tarefa_id} não encontrada.")
    if t["estado"] not in ESTADOS_ATIVOS:
        raise ValueError(f"A tarefa #{tarefa_id} já terminou ({t['estado']}).")
    anexar(inst)
    with _op(
        inst, "editar", f"Destravou a tarefa #{tarefa_id} ({t['titulo']})", alvo=f"tarefa #{tarefa_id}", **ctx
    ) as op:
        op.alterar(
            "tarefas",
            "id=?",
            (tarefa_id,),
            {
                "estado": "interrompida",
                "cancelar": 1,
                "finalizado_em": now_iso(),
                "erro": f"Destravada pelo administrador ({op.motivo}).",
            },
        )
    return _resultado(op)


# ─── Casos (instância) ───────────────────────────────────────────────────────


def apagar_caso(inst: sqlite3.Connection, slug: str, *, dir_dados: Path, **ctx) -> dict:
    """Apaga o caso: tira do registro (com as tarefas) e move a pasta inteira para a lixeira.

    Sem rastro, a pasta é apagada de vez na hora.
    """
    from kinsight.casos import obter_caso
    from kinsight.rede import disco

    caso = obter_caso(inst, slug)
    disco.apagar(caso.db_path)
    anexar(inst)
    lixeira = dir_dados / "lixeira" / f"{slug}-{datetime.now():%Y%m%d-%H%M%S}"
    sem_rastro = bool(ctx.get("sem_rastro"))
    with _op(inst, "apagar", f"Apagou o caso {caso.nome} ({slug})", alvo=f"caso {slug}", **ctx) as op:
        op.apagar("meta", "chave='caso_padrao' AND valor=?", (slug,))
        op.apagar("casos", "id=?", (caso.id,))
        if caso.pasta.exists() and not sem_rastro:
            op.mover(caso.pasta, lixeira, descartar=True)
    if sem_rastro and caso.pasta.exists():
        shutil.rmtree(caso.pasta)
    return _resultado(op, caso=slug, lixeira=None if sem_rastro else str(lixeira))
