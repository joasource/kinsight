"""Controle total do administrador: modo administrador, operações (desfazer), lixeira, backups e pendências.

Consultar é livre para admin; qualquer ação que altere algo exige o modo administrador ativo (senha +
motivo, expira por inatividade). Sem ele a API responde 423 e a interface pede para ativá-lo.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from kinsight import controle
from kinsight.api.deps import COOKIE, AuditGlobal, CasoAtual, Conn, Inst, SoAdmin, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.controle import (
    Backup,
    BackupCriado,
    Conflitos,
    Descartadas,
    Desfeita,
    EstadoModo,
    ModoEncerrado,
    OperacaoAdmin,
    OperacaoAdminDetalhe,
    Pendencia,
    PreviaBackup,
    Restaurado,
)
from kinsight.api.routes.auth import _bloqueado, _falhou
from kinsight.auth import _hash_token, autenticar
from kinsight.controle import backups, modo
from kinsight.db import audit, now_iso

router = APIRouter(prefix="/api/admin", tags=["controle do admin"])


def _token(request: Request) -> str | None:
    t = request.cookies.get(COOKIE)
    return _hash_token(t) if t else None


class ModoAtivo:
    """Ação do modo administrador: exige a sessão elevada e fornece usuário, IP e motivo padrão."""

    def __init__(self, request: Request, u=SoAdmin):
        s = modo.obter(_token(request), u["id"], tocar=True)
        if s is None:
            raise HTTPException(423, "Ative o modo administrador para esta ação.")
        self.u, self.sessao, self.ip = u, s, client_ip(request)

    @property
    def login(self) -> str:
        return self.u["login"]

    def motivo(self, m: str | None) -> str:
        return (m or "").strip() or self.sessao.motivo


Modo = Annotated[ModoAtivo, Depends(ModoAtivo)]


def _erro(e: Exception) -> HTTPException:
    if isinstance(e, controle.Conflito):
        return HTTPException(409, {"tipo": "conflitos", "mensagem": str(e), "total": e.total, "conflitos": e.conflitos})
    if isinstance(e, controle.TarefasEmAndamento):
        return HTTPException(409, {"tipo": "tarefas", "mensagem": str(e), "tarefas": e.tarefas})
    if isinstance(e, LookupError):
        return HTTPException(404, str(e))
    return HTTPException(400, str(e))


_ERROS = (controle.Conflito, controle.TarefasEmAndamento, LookupError, ValueError)


class Acao(BaseModel):
    motivo: str | None = Field(default=None, max_length=500, description="Vazio = motivo da sessão.")
    forcar: bool = False
    sem_rastro: bool = False


# ─── Modo administrador ──────────────────────────────────────────────────────


class EntrarModo(BaseModel):
    senha: str
    motivo: str = Field(min_length=5, max_length=500)


class TrocaMotivo(BaseModel):
    motivo: str = Field(min_length=5, max_length=500)


@router.get("/modo", **contrato(EstadoModo))
def estado_modo(request: Request, u=SoAdmin) -> dict:
    s = modo.obter(_token(request), u["id"])
    return s.publica() if s else {"ativo": False, "inatividade_min": modo.INATIVIDADE_S // 60}


@router.post("/modo", **contrato(EstadoModo))
def entrar_modo(body: EntrarModo, request: Request, inst: Inst, auditar: AuditGlobal, u=SoAdmin) -> dict:
    ip = client_ip(request) or "?"
    if _bloqueado(ip):
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    if autenticar(inst, u["login"], body.senha) is None:
        _falhou(ip)
        auditar("modo_admin_falhou", u["login"])
        raise HTTPException(400, "Senha incorreta.")
    s = modo.ativar(_token(request), u["id"], u["login"], body.motivo)
    auditar("modo_admin_entrar", u["login"], body.motivo)
    return s.publica()


@router.post("/modo/motivo", **contrato(EstadoModo))
def trocar_motivo(body: TrocaMotivo, request: Request, m: Modo, auditar: AuditGlobal) -> dict:
    modo.trocar_motivo(_token(request), body.motivo)
    auditar("modo_admin_motivo", m.login, body.motivo)
    return modo.obter(_token(request), m.u["id"]).publica()


@router.post("/modo/sair", **contrato(ModoEncerrado))
def sair_modo(request: Request, auditar: AuditGlobal, u=SoAdmin) -> dict:
    if modo.encerrar(_token(request)):
        auditar("modo_admin_sair", u["login"])
    return {"ativo": False}


# ─── Operações e lixeira ─────────────────────────────────────────────────────


@router.get("/operacoes", **contrato(list[OperacaoAdmin]))
def operacoes(conn: Conn, _u=SoAdmin, lixeira: bool = False, limit: int = 300) -> list[dict]:
    return controle.listar(conn, min(limit, 2000), so_lixeira=lixeira)


@router.get("/operacoes/{op_id}", **contrato(OperacaoAdminDetalhe))
def operacao(op_id: int, conn: Conn, _u=SoAdmin, limit: int = 300) -> dict:
    try:
        return controle.detalhe(conn, op_id, min(limit, 5000))
    except LookupError as e:
        raise _erro(e) from e


@router.get("/operacoes/{op_id}/conflitos", **contrato(Conflitos))
def conflitos(op_id: int, conn: Conn, _u=SoAdmin) -> dict:
    achados, total = controle.conflitos(conn, op_id)
    return {"total": total, "conflitos": achados}


@router.post("/operacoes/{op_id}/desfazer", **contrato(Desfeita | Restaurado))
def desfazer(op_id: int, body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    try:
        controle.exigir_sem_tarefas(inst, caso.id, body.forcar)
        return controle.desfazer(
            conn,
            op_id,
            usuario=m.login,
            motivo=m.motivo(body.motivo),
            ip=m.ip,
            forcar=body.forcar,
            sem_rastro=body.sem_rastro,
        )
    except _ERROS as e:
        raise _erro(e) from e


@router.post("/operacoes/{op_id}/apagar-registro", **contrato(Ok))
def apagar_registro(op_id: int, body: Acao, conn: Conn, m: Modo) -> dict:
    try:
        controle.apagar_registro(
            conn, op_id, usuario=m.login, motivo=m.motivo(body.motivo), ip=m.ip, sem_rastro=body.sem_rastro
        )
    except _ERROS as e:
        raise _erro(e) from e
    return {"ok": True}


class Esvaziar(Acao):
    ids: list[int] | None = Field(default=None, description="Operações a descartar; vazio = toda a lixeira.")


@router.post("/lixeira/esvaziar", **contrato(Descartadas))
def esvaziar(body: Esvaziar, conn: Conn, m: Modo) -> dict:
    controle.anexar(conn)
    if body.ids:
        n = controle.expurgar(conn, f"id IN ({','.join('?' * len(body.ids))})", tuple(body.ids))
    else:
        n = controle.expurgar(conn, "1=1")
    conn.execute("VACUUM adm")
    if not body.sem_rastro:
        audit(conn, m.login, "admin_esvaziar_lixeira", f"{n} operação(ões)", m.motivo(body.motivo), m.ip)
    return {"descartadas": n}


# ─── Backups ─────────────────────────────────────────────────────────────────


@router.get("/backups", **contrato(list[Backup]))
def listar_backups(conn: Conn, _u=SoAdmin) -> list[dict]:
    return backups.listar_backups(conn)


@router.post("/backups", **contrato(BackupCriado))
def criar_backup(body: Acao, conn: Conn, m: Modo) -> dict:
    b = backups.criar_backup(conn, "manual", usuario=m.login, motivo=m.motivo(body.motivo))
    if not body.sem_rastro:
        audit(conn, m.login, "admin_backup", b["arquivo"], m.motivo(body.motivo), m.ip)
    return b


class CaminhoBackup(Acao):
    caminho: str = Field(max_length=4096, description="Caminho absoluto de um caso.db no servidor.")


@router.post("/backups/inspecionar", **contrato(PreviaBackup))
def inspecionar_backup(body: CaminhoBackup, _u=SoAdmin) -> dict:
    """Prévia de um arquivo do servidor (versão do esquema, integridade, contagens). Não altera nada."""
    try:
        return backups.inspecionar_banco(body.caminho)
    except _ERROS as e:
        raise _erro(e) from e


@router.post("/backups/importar", **contrato(BackupCriado))
def importar_backup(body: CaminhoBackup, conn: Conn, m: Modo) -> dict:
    try:
        return backups.importar_backup(
            conn, body.caminho, usuario=m.login, motivo=m.motivo(body.motivo), ip=m.ip, sem_rastro=body.sem_rastro
        )
    except _ERROS as e:
        raise _erro(e) from e


@router.post("/backups/{arquivo}/restaurar", **contrato(Restaurado))
def restaurar(arquivo: str, body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    try:
        forcada = controle.exigir_sem_tarefas(inst, caso.id, body.forcar)
        return backups.restaurar_backup(
            conn,
            arquivo,
            usuario=m.login,
            motivo=m.motivo(body.motivo),
            ip=m.ip,
            forcada=forcada,
            sem_rastro=body.sem_rastro,
        )
    except _ERROS as e:
        raise _erro(e) from e


@router.post("/backups/{arquivo}/apagar", **contrato(Ok))
def apagar_backup(arquivo: str, body: Acao, conn: Conn, m: Modo) -> dict:
    try:
        backups.apagar_backup(
            conn, arquivo, usuario=m.login, motivo=m.motivo(body.motivo), ip=m.ip, sem_rastro=body.sem_rastro
        )
    except _ERROS as e:
        raise _erro(e) from e
    return {"ok": True}


# ─── Pendências (dados derivados desatualizados) ─────────────────────────────


@router.get("/pendencias", **contrato(list[Pendencia]))
def pendencias(conn: Conn, _u=SoAdmin, abertas: bool = True) -> list[dict]:
    controle.anexar(conn)
    w = "WHERE resolvida_em IS NULL" if abertas else ""
    return [dict(r) for r in conn.execute(f"SELECT * FROM adm.pendencias {w} ORDER BY id DESC LIMIT 2000")]


@router.post("/pendencias/{pid}/resolver", **contrato(Ok))
def resolver_pendencia(pid: int, conn: Conn, m: Modo) -> dict:
    controle.anexar(conn)
    n = conn.execute(
        "UPDATE adm.pendencias SET resolvida_em=?, resolvida_por=? WHERE id=? AND resolvida_em IS NULL",
        (now_iso(), m.login, pid),
    ).rowcount
    conn.commit()
    if not n:
        raise HTTPException(404, "Pendência não encontrada ou já resolvida.")
    return {"ok": True}
