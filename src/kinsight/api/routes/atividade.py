"""Página Atividade: linha do tempo da Minha Atividade do Google. Marcar usa ``/api/marcadores/aplicar``."""

from __future__ import annotations

from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query

from kinsight import atividade
from kinsight.api.deps import CfgCaso, Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.acervo_atividade import LocalAtividade, PaginaAtividade

router = APIRouter(prefix="/api/atividade", tags=["atividade"])

Dia = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]


@router.get("", **contrato(PaginaAtividade))
def listar(
    conn: Conn,
    _u: User,
    cfg: CfgCaso,
    produto: Annotated[str | None, Query(max_length=100)] = None,
    grupo: Annotated[str | None, Query(max_length=30)] = None,
    de: Dia = None,
    ate: Dia = None,
    q: Annotated[str | None, Query(max_length=300)] = None,
    so_lugares: bool = False,
    todos: bool = False,
    pagina: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=atividade.MAX_LIMITE)] = 200,
) -> dict:
    """``de``/``ate``: dias (AAAA-MM-DD, inclusivos) no fuso do caso. ``todos`` tira o corte da triagem (navegação,
    uso de apps e vídeos escondidos por padrão)."""
    return atividade.listar(
        conn,
        ZoneInfo(cfg.timezone),
        pagina=pagina,
        limite=limite,
        produto=produto,
        grupo=grupo,
        de=de,
        ate=ate,
        q=q,
        so_lugares=so_lugares,
        todos=todos,
    )


@router.get("/localizar", **contrato(LocalAtividade))
def localizar(conn: Conn, _u: User, cfg: CfgCaso, item: int | None = None, conversa: int | None = None) -> dict:
    """Para onde vai um link de ``/conversas/<id>`` (ou de um item) que é de atividade."""
    r = atividade.localizar(conn, ZoneInfo(cfg.timezone), item=item, conversa=conversa)
    if r is None:
        raise HTTPException(404, "Atividade não encontrada.")
    return r
