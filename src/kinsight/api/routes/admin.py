from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from kinsight import log as logs
from kinsight.api.deps import Audit, AuditGlobal, Cfg, CfgCaso, Conn, Filt, Inst, SoAdmin, User, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.admin import (
    AcessoCaso,
    AcessoDefinido,
    AcessoUsuario,
    Auditoria,
    Execucao,
    FusoInstalacao,
    LoginApagado,
    LogInstancia,
    UsuarioAdm,
    UsuarioCriado,
    UsuarioEditado,
)
from kinsight.auth import (
    LOGIN_RE,
    acao_acesso,
    alterar_senha,
    apagar_usuario,
    autenticar,
    criar_usuario,
    definir_acesso,
    editar_usuario,
    login_ja_apagado,
)
from kinsight.casos import CasoErro, definir_fuso_instancia, fuso_instancia, listar_casos, obter_caso
from kinsight.export import csv_bytes, iter_audios, texto_conversa, xlsx_bytes

router = APIRouter(prefix="/api", tags=["administração"])


# ─── Exportação ──────────────────────────────────────────────────────────────


@router.get("/export/audios.{formato}")
def exportar_audios(formato: Literal["csv", "xlsx"], conn: Conn, cc: CfgCaso, f: Filt, auditar: Audit) -> Response:
    linhas = iter_audios(conn, cc.timezone, f)
    nome = f"kinsight-audios-{datetime.now():%Y%m%d-%H%M%S}.{formato}"
    auditar("exportar", nome, str({k: v for k, v in f.__dict__.items() if v not in (None, [], "")}))
    if formato == "csv":
        dados, mime = csv_bytes(linhas), "text/csv; charset=utf-8"
    else:
        dados, mime = xlsx_bytes(linhas), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(dados, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/export/conversa/{conversa_id}.txt")
def exportar_conversa(conversa_id: int, conn: Conn, auditar: Audit) -> Response:
    txt, _ = texto_conversa(conn, conversa_id)
    auditar("exportar", f"conversa {conversa_id}")
    return Response(
        txt,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="conversa-{conversa_id}.txt"'},
    )


# ─── Usuários ────────────────────────────────────────────────────────────────


class NovoUsuario(BaseModel):
    login: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9._-]+$")
    nome: str | None = Field(default=None, max_length=120)
    senha: str = Field(min_length=10, max_length=200)
    papel: Literal["admin", "usuario"] = "usuario"


class EditaUsuario(BaseModel):
    login: str | None = Field(default=None, pattern=LOGIN_RE)
    nome: str | None = Field(default=None, max_length=120)
    papel: Literal["admin", "usuario"] | None = None
    ativo: bool | None = None
    senha: str | None = Field(default=None, min_length=10, max_length=200)


class ApagaUsuario(BaseModel):
    confirmacao: str = Field(description="O login do usuário, digitado para confirmar.")


class TrocaSenha(BaseModel):
    atual: str
    nova: str = Field(min_length=10, max_length=200)


@router.get("/usuarios", **contrato(list[UsuarioAdm]))
def usuarios(conn: Inst, _u=SoAdmin) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute("""
        SELECT u.id, u.login, u.nome, u.papel, u.ativo, u.criado_em,
               (SELECT count(*) FROM acessos_caso a WHERE a.usuario_id = u.id AND a.nivel = 'leitura') AS n_leitura,
               (SELECT count(*) FROM acessos_caso a WHERE a.usuario_id = u.id AND a.nivel = 'escrita') AS n_escrita
        FROM usuarios u ORDER BY u.login""")
    ]


@router.post("/usuarios", **contrato(UsuarioCriado))
def novo_usuario(body: NovoUsuario, conn: Inst, auditar: AuditGlobal, _u=SoAdmin) -> dict:
    if conn.execute("SELECT 1 FROM usuarios WHERE login = ?", (body.login.lower(),)).fetchone():
        raise HTTPException(409, "Login já existe.")
    uid = criar_usuario(conn, body.login, body.senha, body.papel, body.nome)
    auditar("usuario_criar", body.login, body.papel)
    return {"id": uid}


def _erro_gestao(e: Exception) -> HTTPException:
    codigo = {LookupError: 404, FileExistsError: 409, PermissionError: 400, ValueError: 422}
    return HTTPException(next(c for t, c in codigo.items() if isinstance(e, t)), str(e))


@router.get("/usuarios/login-apagado", **contrato(LoginApagado))
def login_apagado(login: str, conn: Inst, _u=SoAdmin) -> dict:
    """Aviso ao reutilizar o login de um usuário apagado (a auditoria antiga vai misturar os dois)."""
    return {"apagado": login_ja_apagado(conn, login)}


@router.patch("/usuarios/{uid}", **contrato(UsuarioEditado))
def editar(uid: int, body: EditaUsuario, conn: Inst, auditar: AuditGlobal, u=SoAdmin) -> dict:
    try:
        mud = editar_usuario(conn, uid, ator_id=u["id"], **body.model_dump(exclude_unset=True))
    except (LookupError, FileExistsError, PermissionError, ValueError) as e:
        raise _erro_gestao(e) from e
    if {"papel", "ativo", "login", "senha"} & set(mud):
        from kinsight.controle import modo

        modo.encerrar_usuario(uid)
    if mud:
        alvo = (
            mud["login"][0]
            if "login" in mud
            else conn.execute("SELECT login FROM usuarios WHERE id=?", (uid,)).fetchone()[0]
        )
        auditar("usuario_editar", alvo, json.dumps(mud, ensure_ascii=False))
    return {"ok": True, "mudancas": mud}


@router.post("/usuarios/{uid}/apagar", **contrato(Ok))
def apagar(uid: int, body: ApagaUsuario, conn: Inst, auditar: AuditGlobal, u=SoAdmin) -> dict:
    alvo = conn.execute("SELECT login FROM usuarios WHERE id=?", (uid,)).fetchone()
    if alvo is None:
        raise HTTPException(404, "Usuário não encontrado.")
    if body.confirmacao.strip().lower() != alvo["login"]:
        raise HTTPException(400, "Confirmação não confere: digite o login do usuário.")
    try:
        r = apagar_usuario(conn, uid, ator_id=u["id"])
    except (LookupError, PermissionError) as e:
        raise _erro_gestao(e) from e
    from kinsight.controle import modo

    modo.encerrar_usuario(uid)
    auditar(
        "usuario_apagar",
        r["login"],
        json.dumps({"nome": r["nome"], "papel": r["papel"], "criado_em": r["criado_em"]}, ensure_ascii=False),
    )
    return {"ok": True}


@router.post("/usuarios/minha-senha", **contrato(Ok))
def minha_senha(body: TrocaSenha, conn: Inst, u: User, auditar: AuditGlobal) -> dict:
    if autenticar(conn, u["login"], body.atual) is None:
        raise HTTPException(400, "Senha atual incorreta.")
    alterar_senha(conn, u["login"], body.nova)
    auditar("senha_alterada", u["login"])
    return {"ok": True}


def _auditoria(conn, limit: int, usuario: str | None, acao: str | None) -> list[dict]:
    w, p = ["1=1"], []
    if usuario:
        w.append("usuario = ?")
        p.append(usuario)
    if acao:
        w.append("acao = ?")
        p.append(acao)
    return [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM auditoria WHERE {' AND '.join(w)} ORDER BY id DESC LIMIT ?", [*p, min(limit, 5000)]
        )
    ]


# ─── Acesso aos casos ────────────────────────────────────────────────────────


@router.get("/usuarios/{uid}/acessos", **contrato(list[AcessoUsuario]))
def acessos_do_usuario(uid: int, conn: Inst, _u=SoAdmin) -> list[dict]:
    """Todos os casos da instância, com o nível do usuário em cada um (None = não enxerga)."""
    niveis = {
        r["caso_id"]: r
        for r in conn.execute(
            "SELECT caso_id, nivel, concedido_por, concedido_em FROM acessos_caso WHERE usuario_id=?", (uid,)
        )
    }
    return [
        {
            "slug": c.slug,
            "nome": c.nome,
            "arquivado": c.arquivado,
            "nivel": niveis[c.id]["nivel"] if c.id in niveis else None,
            "concedido_por": niveis[c.id]["concedido_por"] if c.id in niveis else None,
            "concedido_em": niveis[c.id]["concedido_em"] if c.id in niveis else None,
        }
        for c in listar_casos(conn)
    ]


@router.get("/casos/{slug}/acessos", **contrato(list[AcessoCaso]))
def acessos_do_caso(slug: str, conn: Inst, _u=SoAdmin) -> list[dict]:
    """Todos os usuários, com o nível de cada um no caso (admins: "admin", acessam todos)."""
    try:
        caso = obter_caso(conn, slug)
    except CasoErro as e:
        raise HTTPException(404, str(e)) from e
    return [
        dict(r)
        for r in conn.execute(
            """
        SELECT u.id, u.login, u.nome, u.papel, u.ativo,
               CASE WHEN u.papel = 'admin' THEN 'admin' ELSE a.nivel END AS nivel, a.concedido_por, a.concedido_em
        FROM usuarios u LEFT JOIN acessos_caso a ON a.usuario_id = u.id AND a.caso_id = ?
        ORDER BY u.papel = 'admin' DESC, u.login""",
            (caso.id,),
        )
    ]


class MudaAcesso(BaseModel):
    nivel: Literal["leitura", "escrita"] | None = Field(description="None remove o acesso.")


@router.put("/usuarios/{uid}/acessos/{slug}", **contrato(AcessoDefinido))
def definir(uid: int, slug: str, body: MudaAcesso, conn: Inst, auditar: AuditGlobal, u=SoAdmin) -> dict:
    try:
        caso = obter_caso(conn, slug)
        antes = definir_acesso(conn, uid, caso.id, body.nivel, u["login"])
    except CasoErro as e:
        raise HTTPException(404, str(e)) from e
    except (LookupError, ValueError) as e:
        raise _erro_gestao(e) from e
    if antes != body.nivel:
        login = conn.execute("SELECT login FROM usuarios WHERE id=?", (uid,)).fetchone()[0]
        auditar(
            acao_acesso(antes, body.nivel),
            f"{login} @ {slug}",
            json.dumps({"antes": antes, "depois": body.nivel}, ensure_ascii=False),
        )
    return {"ok": True, "antes": antes, "nivel": body.nivel}


@router.get("/auditoria", **contrato(list[Auditoria]))
def auditoria(
    conn: Conn, _u=SoAdmin, limit: int = 500, usuario: str | None = None, acao: str | None = None
) -> list[dict]:
    """Trilha do caso selecionado: acesso ao acervo, revisões, exportações, importações."""
    return _auditoria(conn, limit, usuario, acao)


@router.get("/auditoria/instancia", **contrato(list[Auditoria]))
def auditoria_instancia(
    inst: Inst, _u=SoAdmin, limit: int = 500, usuario: str | None = None, acao: str | None = None
) -> list[dict]:
    """Trilha da instância: logins, usuários, criação e configuração de casos."""
    return _auditoria(inst, limit, usuario, acao)


@router.get("/execucoes", **contrato(list[Execucao]))
def execucoes(conn: Conn, _u: User) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM execucoes ORDER BY id DESC LIMIT 200")]


# ─── Fuso da instalação ──────────────────────────────────────────────────────


class NovoFuso(BaseModel):
    fuso: str = Field(min_length=1, max_length=64)


@router.get("/instancia/fuso", **contrato(FusoInstalacao))
def ver_fuso(inst: Inst, cfg: Cfg, _u: User) -> dict:
    return {"fuso": fuso_instancia(cfg, inst)}


@router.put("/instancia/fuso", **contrato(FusoInstalacao))
def definir_fuso(body: NovoFuso, request: Request, inst: Inst, cfg: Cfg, u=SoAdmin) -> dict:
    """Fuso de exibição da auditoria da instância, usuários e tarefas; padrão dos casos novos."""
    try:
        _, fuso = definir_fuso_instancia(cfg, inst, body.fuso, u["login"], client_ip(request))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"fuso": fuso}


# ─── Log técnico da instância ────────────────────────────────────────────────


@router.get("/admin/log", **contrato(LogInstancia))
def ver_log(
    cfg: Cfg,
    _u=SoAdmin,
    nivel: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO",
    linhas: int = Query(500, ge=1, le=5000),
) -> dict:
    """Últimas entradas do log (sem conteúdo do caso: só ids, tipos de erro e rotas)."""
    arq = logs.caminho(cfg)
    return {
        "arquivo": str(arq),
        "tamanho": arq.stat().st_size if arq.exists() else 0,
        "entradas": logs.ultimas(cfg, linhas, nivel),
    }


@router.get("/admin/log/arquivo.zip")
def baixar_log(cfg: Cfg, _u=SoAdmin) -> Response:
    """O arquivo atual e os rotacionados, num .zip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(logs.pasta(cfg).glob(logs.ARQUIVO + "*")):
            z.write(f, f.name)
    nome = f"kinsight-log-{datetime.now():%Y%m%d-%H%M}.zip"
    return Response(
        buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{nome}"'}
    )
