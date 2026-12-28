"""Administração › Tokens: criar, editar, pausar e revogar os tokens do MCP, ver quem lê o quê e registrar a
autorização para LLM externo de um caso. A chave só sai na resposta de criar e de trocar."""

from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from kinsight.api.deps import AuditGlobal, AuditorGlobal, Cfg, Inst, SoAdmin, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.tokens import (
    ChaveToken,
    PainelTokens,
    TokensApagados,
    TotalUso,
    UsoApagado,
    UsoToken,
)
from kinsight.api.routes.auth import _bloqueado, _falhou
from kinsight.api.routes.controle import Acao, Modo
from kinsight.auth import (
    MANTER,
    PERMISSOES_TOKEN,
    acessos_visiveis,
    apagar_tokens,
    apagar_uso,
    autenticar,
    casos_do_token,
    contar_uso,
    criar_token,
    editar_token,
    listar_tokens,
    listar_uso,
    obter_token,
    pausar_token,
    permissoes_do_token,
    revogar_token,
    suspender_tokens,
    token_e_admin,
    tokens_suspensos_em,
    trocar_chave,
)
from kinsight.casos import Caso, CasoErro, abrir_caso, atualizar_config, ler_config, listar_casos, obter_caso
from kinsight.db import now_iso

router = APIRouter(prefix="/api/tokens", tags=["tokens"])


def _erro(e: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(e, LookupError) else 400, str(e))


def _conferir_senha(request: Request, inst: sqlite3.Connection, u, senha: str | None, auditar: AuditorGlobal) -> None:
    """Dar (ou refazer) a chave de um token que alcança tudo pede a senha de novo: sessão aberta não basta. Mesma
    proteção contra tentativas da ativação do modo administrador."""
    ip = client_ip(request) or "?"
    if _bloqueado(ip):
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    if not senha:
        raise HTTPException(400, "Informe a sua senha: o token admin alcança todos os casos.")
    if autenticar(inst, u["login"], senha) is None:
        _falhou(ip)
        auditar("token_senha_falhou", u["login"])
        raise HTTPException(400, "Senha incorreta.")


def _autorizacao(caso: Caso) -> str:
    """Lê a autorização sem ``abrir_caso``: listar tokens não pode migrar o banco de um caso nem falhar porque o
    disco dele está desligado."""
    try:
        if not caso.db_path.is_file():
            return "indisponivel"
        conn = sqlite3.connect(f"{caso.db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            cc = ler_config(conn, caso.nome)
        finally:
            conn.close()
    except (sqlite3.Error, OSError, ValueError):
        return "indisponivel"
    return "registrada" if (cc.autorizacao_llm_externo or "").strip() else "falta"


def _estado(r: dict, suspensos: str | None) -> str:
    if r["revogado_em"]:
        return "revogado"
    if r["expira_em"] and r["expira_em"] <= now_iso():
        return "expirado"
    if not r["dono_ativo"]:
        return "dono_inativo"
    if suspensos:
        return "suspenso"
    return "pausado" if r["pausado_em"] else "ativo"


@router.get("", **contrato(PainelTokens))
def painel(inst: Inst, cfg: Cfg, _u=SoAdmin) -> dict:
    casos = listar_casos(inst, incluir_arquivados=False)
    suspensos = tokens_suspensos_em(inst)
    donos = {r["id"]: r for r in inst.execute("SELECT * FROM usuarios")}
    tokens = []
    for r in listar_tokens(inst):
        dono = donos[r["usuario_id"]]
        admin = token_e_admin(dono, r)
        visiveis = acessos_visiveis(inst, dono)
        do_dono = [c.slug for c in casos if visiveis is None or c.id in visiveis]
        escopo = None if admin else casos_do_token(r)
        tokens.append(
            {
                "id": r["id"],
                "login": r["login"],
                "nome": r["nome"],
                "tipo": r["tipo"],
                "admin": admin,
                "casos": casos_do_token(r),
                "casos_efetivos": [s for s in do_dono if escopo is None or s in escopo],
                "casos_do_dono": do_dono,
                "permissoes": list(PERMISSOES_TOKEN if admin else permissoes_do_token(r)),
                "criado_em": r["criado_em"],
                "criado_por": r["criado_por"],
                "expira_em": r["expira_em"],
                "ultimo_uso_em": r["ultimo_uso_em"],
                "final": r["final"],
                "estado": _estado(r, suspensos),
                "pausado": bool(r["pausado_em"]),
            }
        )
    return {
        "mcp": {"habilitado": cfg.mcp.habilitado, "allow_remote": cfg.mcp.allow_remote, "suspensos_em": suspensos},
        "permissoes": [{"chave": k, "nome": v} for k, v in PERMISSOES_TOKEN.items()],
        "usuarios": [
            {"login": d["login"], "nome": d["nome"], "papel": d["papel"]}
            for d in sorted(donos.values(), key=lambda d: d["login"])
            if d["ativo"]
        ],
        "casos": [{"slug": c.slug, "nome": c.nome, "autorizacao": _autorizacao(c)} for c in casos],
        "tokens": tokens,
    }


@router.get("/uso", **contrato(list[UsoToken]))
def uso(
    inst: Inst,
    _u=SoAdmin,
    token: int | None = None,
    recusados: bool = False,
    limite: int = Query(100, ge=1, le=1000),
) -> list[dict]:
    return listar_uso(inst, token, recusados, limite)


@router.get("/uso/total", **contrato(TotalUso))
def total_uso(inst: Inst, _u=SoAdmin, token: int | None = None, recusados: bool = False) -> dict:
    """Quantos registros há no filtro (a lista mostra só os mais recentes)."""
    return {"registros": contar_uso(inst, token, recusados)}


# ─── Apagar de vez (modo administrador) ──────────────────────────────────────
# Estas rotas vêm antes de "/{token_id}/…": senão "uso" seria lido como número de token.


class ApagarUso(Acao):
    ids: list[int] | None = Field(default=None, min_length=1, max_length=1000)
    token: int | None = None
    recusados: bool = False


def _apagar(fn, inst: sqlite3.Connection, m: Modo, body: Acao, **kw):
    try:
        return fn(inst, usuario=m.login, motivo=m.motivo(body.motivo), ip=m.ip, sem_rastro=body.sem_rastro, **kw)
    except (LookupError, ValueError) as e:
        raise _erro(e) from e


@router.post("/uso/apagar", **contrato(UsoApagado))
def apagar_registros(body: ApagarUso, inst: Inst, m: Modo) -> dict:
    return {"apagados": _apagar(apagar_uso, inst, m, body, ids=body.ids, token_id=body.token, recusados=body.recusados)}


@router.post("/apagar-inativos", **contrato(TokensApagados))
def apagar_inativos(body: Acao, inst: Inst, m: Modo) -> dict:
    """Todos os revogados e expirados."""
    return _apagar(apagar_tokens, inst, m, body)


@router.post("/{token_id}/apagar", **contrato(TokensApagados))
def apagar(token_id: int, body: Acao, inst: Inst, m: Modo) -> dict:
    return _apagar(apagar_tokens, inst, m, body, token_id=token_id)


class NovoToken(BaseModel):
    usuario: str
    nome: str = Field(max_length=100)
    tipo: str = "limitado"
    casos: list[str] | None = None
    permissoes: list[str] | None = None
    dias: int | None = Field(default=90, ge=1, le=36500, description="None = sem validade.")
    senha: str | None = None


@router.post("", **contrato(ChaveToken))
def criar(body: NovoToken, request: Request, inst: Inst, auditar: AuditGlobal, u=SoAdmin) -> dict:
    if body.tipo == "admin":
        _conferir_senha(request, inst, u, body.senha, auditar)
    try:
        tid, chave = criar_token(
            inst,
            body.usuario,
            body.nome,
            body.casos,
            body.dias,
            u["login"],
            tipo=body.tipo,
            permissoes=body.permissoes,
        )
    except ValueError as e:
        raise _erro(e) from e
    auditar(
        "token_criar",
        body.usuario.strip().lower(),
        json.dumps(body.model_dump(exclude={"senha", "usuario"}) | {"id": tid}, ensure_ascii=False),
    )
    return {"id": tid, "chave": chave}


class Suspensao(BaseModel):
    suspender: bool


@router.post("/suspender", **contrato(Ok))
def suspender(body: Suspensao, inst: Inst, auditar: AuditGlobal, _u=SoAdmin) -> dict:
    if suspender_tokens(inst, body.suspender):
        auditar("tokens_suspender" if body.suspender else "tokens_retomar")
    return {"ok": True}


class Autorizacao(BaseModel):
    texto: str = Field(max_length=2000)


@router.post("/casos/{slug}/autorizacao", **contrato(Ok))
def autorizar(slug: str, body: Autorizacao, request: Request, inst: Inst, auditar: AuditGlobal, u=SoAdmin) -> dict:
    texto = body.texto.strip()
    if not texto:
        raise HTTPException(400, "Descreva o fundamento da autorização.")
    try:
        caso = obter_caso(inst, slug)
    except CasoErro as e:
        raise HTTPException(404, str(e)) from e
    try:
        conn = abrir_caso(caso)
    except CasoErro as e:
        raise HTTPException(503, str(e)) from e
    try:
        atualizar_config(inst, caso, conn, {"autorizacao_llm_externo": texto}, u["login"], client_ip(request))
    finally:
        conn.close()
    auditar("caso_autorizar_llm", slug)
    return {"ok": True}


class EdicaoToken(BaseModel):
    nome: str | None = Field(default=None, max_length=100)
    tipo: str | None = None
    casos: list[str] | None = None  # omitido não muda; null = todos os que o dono enxerga
    permissoes: list[str] | None = None
    dias: int | None = Field(default=None, ge=1, le=36500)  # omitido mantém a validade; null = sem validade
    senha: str | None = None


def _token(inst: sqlite3.Connection, token_id: int) -> sqlite3.Row:
    try:
        return obter_token(inst, token_id)
    except LookupError as e:
        raise _erro(e) from e


@router.patch("/{token_id}", **contrato(Ok))
def editar(token_id: int, body: EdicaoToken, request: Request, inst: Inst, auditar: AuditGlobal, u=SoAdmin) -> dict:
    t = _token(inst, token_id)
    if "admin" in (t["tipo"], body.tipo):
        _conferir_senha(request, inst, u, body.senha, auditar)
    try:
        mud = editar_token(
            inst,
            token_id,
            nome=body.nome,
            tipo=body.tipo,
            casos=body.casos if "casos" in body.model_fields_set else MANTER,
            permissoes=body.permissoes,
            dias=body.dias if "dias" in body.model_fields_set else MANTER,
        )
    except (LookupError, ValueError) as e:
        raise _erro(e) from e
    if mud:
        auditar("token_editar", t["login"], json.dumps({"id": token_id} | mud, ensure_ascii=False))
    return {"ok": True}


class Pausa(BaseModel):
    pausar: bool


@router.post("/{token_id}/pausar", **contrato(Ok))
def pausar(token_id: int, body: Pausa, inst: Inst, auditar: AuditGlobal, _u=SoAdmin) -> dict:
    try:
        mudou = pausar_token(inst, token_id, body.pausar)
    except (LookupError, ValueError) as e:
        raise _erro(e) from e
    if mudou:
        t = _token(inst, token_id)
        auditar("token_pausar" if body.pausar else "token_retomar", t["login"], json.dumps({"id": token_id}))
    return {"ok": True}


class TrocaChave(BaseModel):
    senha: str | None = None


@router.post("/{token_id}/trocar-chave", **contrato(ChaveToken))
def trocar(token_id: int, body: TrocaChave, request: Request, inst: Inst, auditar: AuditGlobal, u=SoAdmin) -> dict:
    t = _token(inst, token_id)
    if t["tipo"] == "admin":
        _conferir_senha(request, inst, u, body.senha, auditar)
    try:
        chave = trocar_chave(inst, token_id)
    except (LookupError, ValueError) as e:
        raise _erro(e) from e
    auditar("token_trocar_chave", t["login"], json.dumps({"id": token_id}))
    return {"id": token_id, "chave": chave}


@router.post("/{token_id}/revogar", **contrato(Ok))
def revogar(token_id: int, inst: Inst, auditar: AuditGlobal, _u=SoAdmin) -> dict:
    t = _token(inst, token_id)
    if not revogar_token(inst, token_id):
        raise HTTPException(400, "Token já revogado.")
    auditar("token_revogar", t["login"], json.dumps({"id": token_id}))
    return {"ok": True}
