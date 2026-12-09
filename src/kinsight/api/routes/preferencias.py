"""Personalização da interface: o usuário lê e grava as próprias preferências de exibição; o admin define o
padrão da equipe (instalação), trava chaves e pode zerar as escolhas dos usuários."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from kinsight import preferencias
from kinsight.api.deps import Inst, SoAdmin, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.preferencias import PadraoInstalacao, Preferencias, PreferenciasGravadas, Zeradas

router = APIRouter(prefix="/api", tags=["preferencias"])


class Camada(BaseModel):
    dados: dict[str, Any]


@router.get("/preferencias", **contrato(Preferencias))
def ler(u: User, conn: Inst) -> dict:
    return preferencias.ler(conn, u["id"])


@router.put("/preferencias/{escopo}", **contrato(PreferenciasGravadas))
def gravar(escopo: Literal["usuario", "pc", "celular"], body: Camada, u: User, conn: Inst) -> dict:
    try:
        return {"dados": preferencias.gravar(conn, u["id"], escopo, body.dados)}
    except preferencias.PreferenciaInvalida as e:
        raise HTTPException(422, str(e)) from e


class Instalacao(BaseModel):
    dados: dict[str, Any]
    travas: list[str]


class Zerar(BaseModel):
    chaves: list[str]


# Sem auditoria, como as do usuário: muda só a exibição.
@router.put("/admin/preferencias", **contrato(PadraoInstalacao))
def gravar_instalacao(body: Instalacao, conn: Inst, _u=SoAdmin) -> dict:
    try:
        return preferencias.gravar_instalacao(conn, body.dados, body.travas)
    except preferencias.PreferenciaInvalida as e:
        raise HTTPException(422, str(e)) from e


@router.post("/admin/preferencias/zerar", **contrato(Zeradas))
def zerar(body: Zerar, conn: Inst, _u=SoAdmin) -> dict:
    try:
        return {"usuarios": preferencias.zerar(conn, body.chaves)}
    except preferencias.PreferenciaInvalida as e:
        raise HTTPException(422, str(e)) from e
