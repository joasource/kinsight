"""Página Calendário: calendários e eventos (lista por dia e mês). Marcar usa ``/api/marcadores/aplicar``."""

from __future__ import annotations

from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query

from kinsight import calendario
from kinsight.api.deps import CfgCaso, Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.acervo_calendario import Calendarios, ListaEventos, LocalEvento

router = APIRouter(prefix="/api/calendario", tags=["calendario"])

Dia = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]


@router.get("/calendarios", **contrato(Calendarios))
def calendarios(conn: Conn, _u: User, cfg: CfgCaso) -> dict:
    return calendario.calendarios(conn, ZoneInfo(cfg.timezone))


@router.get("/eventos", **contrato(ListaEventos))
def eventos(
    conn: Conn,
    _u: User,
    cfg: CfgCaso,
    de: Dia = None,
    ate: Dia = None,
    calendario_id: Annotated[int | None, Query(alias="calendario")] = None,
    q: Annotated[str | None, Query(max_length=300)] = None,
    item: int | None = None,
    pagina: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=calendario.MAX_LIMITE)] = 200,
) -> dict:
    """``de``/``ate``: dias (AAAA-MM-DD, inclusivos) no fuso do caso; o dia inteiro não depende do fuso.
    ``item`` traz só aquele evento."""
    return calendario.eventos(
        conn,
        ZoneInfo(cfg.timezone),
        de=de,
        ate=ate,
        calendario=calendario_id,
        q=q,
        item=item,
        pagina=pagina,
        limite=limite,
    )


@router.get("/localizar", **contrato(LocalEvento))
def localizar(conn: Conn, _u: User, cfg: CfgCaso, item: int | None = None, conversa: int | None = None) -> dict:
    """Para onde vai um link de ``/conversas/<id>`` (ou de um item) que é de calendário."""
    r = calendario.localizar(conn, ZoneInfo(cfg.timezone), item=item, conversa=conversa)
    if r is None:
        raise HTTPException(404, "Evento ou calendário não encontrado.")
    return r
