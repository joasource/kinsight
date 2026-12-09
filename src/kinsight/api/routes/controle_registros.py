"""Controle total do administrador (etapa 4): auditoria, tarefas, apagar caso e o registro de operações
da instância (``data/admin.db``). Consultar exige admin; alterar exige o modo administrador."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import Field, field_validator

from kinsight import controle
from kinsight.api.deps import Cfg, Conn, Inst, SoAdmin
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.controle import (
    AuditoriaApagada,
    AuditoriaContada,
    CasoApagado,
    Conflitos,
    Descartadas,
    Desfeita,
    OperacaoAdmin,
    OperacaoAdminDetalhe,
    Restaurado,
    ResultadoAcao,
    TarefasApagadas,
)
from kinsight.api.routes.controle import _ERROS, Acao, Esvaziar, Modo, _erro
from kinsight.casos import CasoErro, fuso_valido, obter_caso
from kinsight.controle import registros
from kinsight.db import audit

router = APIRouter(prefix="/api/admin", tags=["controle do admin: registros e instância"])

_ERROS_REG = (*_ERROS, CasoErro, FileExistsError)


def _rodar(fn, conn, m: Modo, body: Acao, *args, forcada: bool = False, **kw) -> dict:
    try:
        return fn(
            conn,
            *args,
            usuario=m.login,
            motivo=m.motivo(body.motivo),
            ip=m.ip,
            sem_rastro=body.sem_rastro,
            forcada=forcada,
            **kw,
        )
    except _ERROS_REG as e:
        raise _erro(e) from e


# ─── Auditoria ───────────────────────────────────────────────────────────────


class ApagarAuditoria(Acao):
    ids: list[int] | None = Field(default=None, max_length=100_000)
    usuario: str | None = None
    acao: str | None = None
    de: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}")
    ate: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}")
    fuso: str | None = Field(default=None, max_length=64, description="Fuso das datas de/até (vazio: UTC).")
    simular: bool = Field(default=False, description="Só conta quantos registros seriam apagados.")

    @field_validator("fuso")
    @classmethod
    def _fuso(cls, v: str | None) -> str | None:
        return fuso_valido(v) if v else None


def _apagar_auditoria(conn, m: Modo | None, body: ApagarAuditoria) -> dict:
    filtro = {
        "ids": body.ids,
        "filtro_usuario": body.usuario or None,
        "acao": body.acao or None,
        "de": body.de,
        "ate": body.ate,
        "fuso": body.fuso or None,
    }
    if body.simular:
        return registros.apagar_auditoria(conn, simular=True, **filtro)
    return _rodar(registros.apagar_auditoria, conn, m, body, **filtro)


@router.post("/auditoria/contar", **contrato(AuditoriaContada))
def contar_auditoria(body: ApagarAuditoria, conn: Conn, _u=SoAdmin) -> dict:
    body.simular = True
    return _apagar_auditoria(conn, None, body)


@router.post("/auditoria/apagar", **contrato(AuditoriaApagada))
def apagar_auditoria(body: ApagarAuditoria, conn: Conn, m: Modo) -> dict:
    """Auditoria do caso selecionado."""
    return _apagar_auditoria(conn, m, body)


@router.post("/instancia/auditoria/contar", **contrato(AuditoriaContada))
def contar_auditoria_instancia(body: ApagarAuditoria, inst: Inst, _u=SoAdmin) -> dict:
    body.simular = True
    return _apagar_auditoria(inst, None, body)


@router.post("/instancia/auditoria/apagar", **contrato(AuditoriaApagada))
def apagar_auditoria_instancia(body: ApagarAuditoria, inst: Inst, m: Modo) -> dict:
    """Auditoria da instância (logins, usuários, casos, modo administrador)."""
    return _apagar_auditoria(inst, m, body)


# ─── Tarefas ─────────────────────────────────────────────────────────────────


class ApagarTarefas(Acao):
    ids: list[int] | None = None
    caso: str | None = Field(default=None, description="Slug: só as tarefas deste caso.")


@router.post("/instancia/tarefas/apagar", **contrato(TarefasApagadas))
def apagar_tarefas(body: ApagarTarefas, inst: Inst, m: Modo) -> dict:
    try:
        caso_id = obter_caso(inst, body.caso).id if body.caso else None
    except CasoErro as e:
        raise _erro(LookupError(str(e))) from e
    return _rodar(registros.apagar_tarefas, inst, m, body, caso_id=caso_id, ids=body.ids)


@router.post("/instancia/tarefas/{tid}/destravar", **contrato(ResultadoAcao))
def destravar_tarefa(tid: int, body: Acao, inst: Inst, m: Modo) -> dict:
    return _rodar(registros.destravar_tarefa, inst, m, body, tid)


# ─── Casos ───────────────────────────────────────────────────────────────────


class ApagarCaso(Acao):
    confirmacao: str = Field(description="O identificador (slug) do caso, digitado para confirmar.")


@router.post("/instancia/casos/{slug}/apagar", **contrato(CasoApagado))
def apagar_caso(slug: str, body: ApagarCaso, inst: Inst, cfg: Cfg, m: Modo) -> dict:
    if body.confirmacao.strip() != slug:
        raise _erro(ValueError("Confirmação não confere: digite o identificador do caso."))
    try:
        caso = obter_caso(inst, slug)
        forcada = controle.exigir_sem_tarefas(inst, caso.id, body.forcar)
    except _ERROS_REG as e:
        raise _erro(e) from e
    return _rodar(registros.apagar_caso, inst, m, body, slug, dir_dados=cfg.dir_dados, forcada=forcada)


# ─── Registro de operações da instância ──────────────────────────────────────


@router.get("/instancia/operacoes", **contrato(list[OperacaoAdmin]))
def operacoes_instancia(inst: Inst, _u=SoAdmin, lixeira: bool = False, limit: int = 300) -> list[dict]:
    return controle.listar(inst, min(limit, 2000), so_lixeira=lixeira)


@router.get("/instancia/operacoes/{op_id}", **contrato(OperacaoAdminDetalhe))
def operacao_instancia(op_id: int, inst: Inst, _u=SoAdmin, limit: int = 300) -> dict:
    try:
        return controle.detalhe(inst, op_id, min(limit, 5000))
    except LookupError as e:
        raise _erro(e) from e


@router.get("/instancia/operacoes/{op_id}/conflitos", **contrato(Conflitos))
def conflitos_instancia(op_id: int, inst: Inst, _u=SoAdmin) -> dict:
    achados, total = controle.conflitos(inst, op_id)
    return {"total": total, "conflitos": achados}


@router.post("/instancia/operacoes/{op_id}/desfazer", **contrato(Desfeita | Restaurado))
def desfazer_instancia(op_id: int, body: Acao, inst: Inst, m: Modo) -> dict:
    try:
        return controle.desfazer(
            inst,
            op_id,
            usuario=m.login,
            motivo=m.motivo(body.motivo),
            ip=m.ip,
            forcar=body.forcar,
            sem_rastro=body.sem_rastro,
        )
    except _ERROS_REG as e:
        raise _erro(e) from e


@router.post("/instancia/operacoes/{op_id}/apagar-registro", **contrato(Ok))
def apagar_registro_instancia(op_id: int, body: Acao, inst: Inst, m: Modo) -> dict:
    try:
        controle.apagar_registro(
            inst, op_id, usuario=m.login, motivo=m.motivo(body.motivo), ip=m.ip, sem_rastro=body.sem_rastro
        )
    except _ERROS_REG as e:
        raise _erro(e) from e
    return {"ok": True}


@router.post("/instancia/lixeira/esvaziar", **contrato(Descartadas))
def esvaziar_instancia(body: Esvaziar, inst: Inst, m: Modo) -> dict:
    """Descarta instantâneos da instância — pastas de casos apagados na lixeira somem de vez."""
    controle.anexar(inst)
    if body.ids:
        n = controle.expurgar(inst, f"id IN ({','.join('?' * len(body.ids))})", tuple(body.ids))
    else:
        n = controle.expurgar(inst, "1=1")
    inst.execute("VACUUM adm")
    if not body.sem_rastro:
        audit(inst, m.login, "admin_esvaziar_lixeira", f"{n} operação(ões) da instância", m.motivo(body.motivo), m.ip)
    return {"descartadas": n}
