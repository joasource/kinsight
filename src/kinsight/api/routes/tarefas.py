from __future__ import annotations

import asyncio
import json
from typing import Any, Union

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError

from kinsight import tarefas
from kinsight.api.deps import Acesso, CasoAtual, Cfg, CfgCaso, Conn, Inst, User, client_ip
from kinsight.api.respostas import conferir, contrato
from kinsight.api.respostas.operacoes import mapas
from kinsight.api.respostas.tarefas import Operacao, Tarefa
from kinsight.db import connect
from kinsight.tarefas.base import ESTADOS_FINAIS, operacao, operacoes_disponiveis

router = APIRouter(prefix="/api", tags=["tarefas"])


def _pode(u, op, acesso: str) -> None:
    if (op.papel == "admin" and u["papel"] != "admin") or acesso != "escrita":
        raise HTTPException(403, "Sem permissão para esta operação.")


def _op(nome: str):
    try:
        op = operacao(nome)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    if op.interna:  # tem rota própria (modo administrador, motivo…)
        raise HTTPException(404, f"Operação desconhecida: {nome}")
    return op


@router.get("/operacoes", **contrato(list[Operacao]))
def listar_operacoes(_u: User) -> list[dict]:
    return [op.descrever() for op in operacoes_disponiveis() if not op.interna]


def _previas() -> list[type]:
    mapa = mapas()[0]
    return list(dict.fromkeys(f.annotation for f in mapa.model_fields.values()))


class Pedido(BaseModel):
    operacao: str
    parametros: dict[str, Any] = {}


# A prévia de cada operação tem o seu modelo (MapaPrevias, no contrato publicado pelo app); a rota documenta a união.
@router.post("/operacoes/previa", responses={200: {"model": Union[tuple(_previas())]}})  # noqa: UP007
def previa(body: Pedido, conn: Conn, cc: CfgCaso, u: User, acesso: Acesso) -> dict:
    """Valida e resume o que a operação faria, sem gravar nada."""
    op = _op(body.operacao)
    _pode(u, op, acesso)
    if not op.tem_previa:
        raise HTTPException(400, "Esta operação não tem pré-visualização.")
    try:
        params = op.Params.model_validate(body.parametros)
        r = op.prever(params, conn, cc)
    except ValidationError as e:
        raise HTTPException(422, "; ".join(err["msg"] for err in e.errors())) from e
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    conferir(op.Previa, r)
    return r


@router.post("/tarefas", **contrato(Tarefa))
def criar_tarefa(
    body: Pedido, request: Request, caso: CasoAtual, conn: Conn, inst: Inst, u: User, acesso: Acesso
) -> dict:
    op = _op(body.operacao)
    _pode(u, op, acesso)
    try:
        t = tarefas.criar(
            inst, caso, conn, op.nome, body.parametros, usuario=u["login"], origem="web", ip=client_ip(request)
        )
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    desp = getattr(request.app.state, "despachante", None)
    if desp:
        desp.acordar()
    return t


@router.get("/tarefas", **contrato(list[Tarefa]))
def listar_tarefas(caso: CasoAtual, inst: Inst, _u: User, ativas: bool = False, limit: int = 100) -> list[dict]:
    sql = "SELECT * FROM tarefas WHERE caso_id = ?"
    if ativas:
        sql += " AND estado IN ('fila', 'executando')"
    rows = inst.execute(sql + " ORDER BY id DESC LIMIT ?", (caso.id, min(limit, 1000))).fetchall()
    return [tarefas.publica(r) for r in rows]


def _tarefa(inst, caso, tid: int):
    t = inst.execute("SELECT * FROM tarefas WHERE id = ? AND caso_id = ?", (tid, caso.id)).fetchone()
    if t is None:
        raise HTTPException(404, "Tarefa não encontrada.")
    return t


@router.get("/tarefas/{tid}", **contrato(Tarefa))
def detalhe_tarefa(tid: int, caso: CasoAtual, inst: Inst, _u: User) -> dict:
    t = tarefas.publica(_tarefa(inst, caso, tid))
    t["eventos"] = [
        dict(r)
        for r in inst.execute(
            "SELECT id, ts, nivel, mensagem FROM tarefa_eventos WHERE tarefa_id = ? ORDER BY id", (tid,)
        )
    ]
    return t


@router.post("/tarefas/{tid}/cancelar", **contrato(Tarefa))
def cancelar_tarefa(
    tid: int, caso: CasoAtual, inst: Inst, conn: Conn, u: User, acesso: Acesso, request: Request
) -> dict:
    t = _tarefa(inst, caso, tid)
    if acesso != "escrita" or (u["papel"] != "admin" and t["usuario"] != u["login"]):
        raise HTTPException(403, "Só quem iniciou a tarefa (ou um administrador) pode cancelá-la.")
    from kinsight.db import audit

    audit(conn, u["login"], "tarefa_cancelar", f"{t['operacao']} #{tid}", ip=client_ip(request))
    return tarefas.cancelar(inst, tid)


@router.get("/tarefas/{tid}/eventos")
async def eventos(tid: int, caso: CasoAtual, inst: Inst, cfg: Cfg, _u: User, request: Request) -> StreamingResponse:
    """Server-Sent Events: estado da tarefa e novas linhas de log até ela terminar."""
    _tarefa(inst, caso, tid)

    async def fluxo():
        ultimo_evento, ultimo_estado, ociosos = 0, None, 0
        conn = connect(cfg.instancia_db)
        try:
            while not await request.is_disconnected():
                t = conn.execute("SELECT * FROM tarefas WHERE id = ?", (tid,)).fetchone()
                novos = conn.execute(
                    "SELECT id, ts, nivel, mensagem FROM tarefa_eventos WHERE tarefa_id = ? AND id > ? ORDER BY id",
                    (tid, ultimo_evento),
                ).fetchall()
                for e in novos:
                    ultimo_evento = e["id"]
                    yield f"event: log\ndata: {json.dumps(dict(e), ensure_ascii=False)}\n\n"
                estado = tarefas.publica(t)
                chave = (estado["estado"], estado["etapa"], estado["feito"], estado["total"], estado["cancelar"])
                if chave != ultimo_estado:
                    ultimo_estado, ociosos = chave, 0
                    yield f"event: tarefa\ndata: {json.dumps(estado, ensure_ascii=False, default=str)}\n\n"
                else:
                    ociosos += 1
                    if ociosos % 30 == 0:
                        yield ": ping\n\n"
                if estado["estado"] in ESTADOS_FINAIS:
                    yield "event: fim\ndata: {}\n\n"
                    return
                await asyncio.sleep(0.5)
        finally:
            conn.close()

    return StreamingResponse(
        fluxo(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )
