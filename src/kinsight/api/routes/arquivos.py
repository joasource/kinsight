"""Página Arquivos: raízes, pastas e arquivos dos acervos "arquivos". Marcar usa ``/api/marcadores/aplicar``."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from kinsight import arquivos
from kinsight.api.deps import Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.acervo_arquivos import LocalArquivos, PastaArquivos, RaizesArquivos
from kinsight.api.respostas.itens import PaginaItens
from kinsight.api.routes.audios import CAMPOS_LISTA, com_anexos, formatar
from kinsight.query import BASE_FROM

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


# antes de qualquer ``/{...}``: a ordem das rotas importa
@router.get("/itens", **contrato(PaginaItens))
def itens(conn: Conn, _u: User, ids: Annotated[str, Query(max_length=2000)]) -> dict:
    """Os itens (no formato da Análise, com os anexos) que o visualizador abre, na ordem pedida."""
    pedidos = [int(x) for x in ids.split(",") if x.strip().isdigit()][:200]
    validos = arquivos.ids_validos(conn, pedidos)
    linhas = {
        r["id"]: formatar(r)
        for r in conn.execute(
            f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.id IN (SELECT value FROM json_each(?))", (json.dumps(validos),)
        )
    }
    lista = com_anexos(conn, [linhas[i] for i in validos if i in linhas])
    return {"total": len(lista), "offset": 0, "itens": lista}


@router.get("/localizar", **contrato(LocalArquivos))
def localizar(conn: Conn, _u: User, item: int | None = None, conversa: int | None = None) -> dict:
    """Para onde vai um link de ``/conversas/<id>`` (ou de um item) que é de acervo de arquivos."""
    r = arquivos.localizar(conn, item=item, conversa=conversa)
    if r is None:
        raise HTTPException(404, "Arquivo ou pasta não encontrado.")
    return r
