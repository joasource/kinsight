"""Página Notas: lista e nota aberta. Marcar usa ``/api/marcadores/aplicar``."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from kinsight import notas
from kinsight.api.deps import Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.acervo_notas import ContasNotas, ListaNotas, LocalNota, NotaCompleta

router = APIRouter(prefix="/api/notas", tags=["notas"])


@router.get("/contas", **contrato(ContasNotas))
def contas(conn: Conn, _u: User) -> dict:
    return {"contas": notas.contas(conn)}


@router.get("", **contrato(ListaNotas))
def listar(
    conn: Conn,
    _u: User,
    conta: int | None = None,
    q: Annotated[str | None, Query(max_length=300)] = None,
    pagina: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=notas.MAX_LIMITE)] = 100,
) -> dict:
    return notas.listar(conn, conta=conta, q=q, pagina=pagina, limite=limite)


# antes de ``/{item}``: a ordem das rotas importa
@router.get("/localizar", **contrato(LocalNota))
def localizar(conn: Conn, _u: User, item: int | None = None, conversa: int | None = None) -> dict:
    """Para onde vai um link de ``/conversas/<id>`` (ou de um item) que é de notas."""
    r = notas.localizar(conn, item=item, conversa=conversa)
    if r is None:
        raise HTTPException(404, "Nota não encontrada.")
    return r


@router.get("/{item}", **contrato(NotaCompleta))
def abrir(conn: Conn, _u: User, item: int) -> dict:
    r = notas.abrir(conn, item)
    if r is None:
        raise HTTPException(404, "Nota não encontrada.")
    return r
