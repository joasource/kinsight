from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel

from kinsight.api.deps import COOKIE, Cfg, Inst, User, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.casos import Usuario
from kinsight.auth import autenticar, criar_sessao, encerrar_sessao
from kinsight.db import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Limite simples de tentativas por IP: 8 falhas em 5 minutos.
_FALHAS: dict[str, deque] = {}
_JANELA, _MAX = 300, 8
_TRAVA = threading.Lock()  # as rotas síncronas rodam em várias threads


class Login(BaseModel):
    login: str
    senha: str


def _bloqueado(ip: str) -> bool:
    """Também descarta os IPs cuja última falha já saiu da janela: sem isso, cada IP que errou e não voltou
    ficaria na memória até o servidor reiniciar."""
    agora = time.monotonic()
    with _TRAVA:
        for vencido in [k for k, q in _FALHAS.items() if agora - q[-1] > _JANELA]:
            del _FALHAS[vencido]
        q = _FALHAS.get(ip)
        if q is None:
            return False
        while agora - q[0] > _JANELA:
            q.popleft()
        return len(q) >= _MAX


def _falhou(ip: str) -> None:
    with _TRAVA:
        _FALHAS.setdefault(ip, deque()).append(time.monotonic())


def usuario_publico(u) -> dict:
    return {"id": u["id"], "login": u["login"], "nome": u["nome"], "papel": u["papel"]}


@router.post("/login", **contrato(Usuario))
def login(body: Login, request: Request, response: Response, conn: Inst, cfg: Cfg) -> dict:
    ip = client_ip(request) or "?"
    if _bloqueado(ip):
        audit(conn, body.login, "login_bloqueado", ip=ip)
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Muitas tentativas. Aguarde alguns minutos.")
    u = autenticar(conn, body.login, body.senha)
    if u is None:
        _falhou(ip)
        audit(conn, body.login, "login_falhou", ip=ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuário ou senha inválidos.")
    with _TRAVA:
        _FALHAS.pop(ip, None)
    token = criar_sessao(conn, u["id"], cfg.servidor.sessao_horas, ip, request.headers.get("user-agent"))
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=cfg.servidor.cookie_secure,
        max_age=cfg.servidor.sessao_horas * 3600,
        path="/",
    )
    audit(conn, u["login"], "login", ip=ip)
    return usuario_publico(u)


@router.post("/logout", **contrato(Ok))
def logout(request: Request, response: Response, conn: Inst) -> dict:
    from kinsight.auth import _hash_token
    from kinsight.controle import modo

    if request.cookies.get(COOKIE):
        modo.encerrar(_hash_token(request.cookies[COOKIE]))
    encerrar_sessao(conn, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me", **contrato(Usuario))
def me(u: User) -> dict:
    return usuario_publico(u)
