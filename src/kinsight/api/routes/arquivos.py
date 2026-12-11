"""Página Arquivos: raízes, pastas e arquivos dos acervos "arquivos". Marcar usa ``/api/marcadores/aplicar``."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from kinsight import arquivos
from kinsight.api.deps import Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.acervo_arquivos import LocalArquivos, PastaArquivos, RaizesArquivos

router = APIRouter(prefix="/api/arquivos", tags=["arquivos"])


@router.get("/raizes", **contrato(RaizesArquivos))
def raizes(conn: Conn, _u: User) -> dict:
    return {"raizes": arquivos.raizes(conn)}


@router.get("/pasta", **contrato(PastaArquivos))
def pasta(
    conn: Conn,
    _u: User,
    raiz: Annotated[str, Query(max_length=60)],
    caminho: Annotated[str, Query(max_length=1000)] = "",
    q: Annotated[str | None, Query(max_length=300)] = None,
    tipo: Annotated[str | None, Query(max_length=30)] = None,
    ordem: Annotated[str, Query(max_length=20)] = "nome",
    pagina: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=0, le=arquivos.MAX_LIMITE)] = 100,
) -> dict:
    """``limite=0`` devolve só as subpastas (a árvore). Ordem: nome, tamanho, data ou tipo; ``-`` na frente inverte."""
    r = arquivos.pasta(conn, raiz, caminho, q=q, tipo=tipo, ordem=ordem, pagina=pagina, limite=limite)
    if r is None:
        raise HTTPException(404, "Pasta não encontrada.")
    return r


@router.get("/localizar", **contrato(LocalArquivos))
def localizar(conn: Conn, _u: User, item: int | None = None, conversa: int | None = None) -> dict:
    """Para onde vai um link de ``/conversas/<id>`` (ou de um item) que é de acervo de arquivos."""
    r = arquivos.localizar(conn, item=item, conversa=conversa)
    if r is None:
        raise HTTPException(404, "Arquivo ou pasta não encontrado.")
    return r
