"""Página Atividade do aparelho: ligar/desligar, uso de apps, notificações, conexões e tráfego de rede do UFDR."""

from __future__ import annotations

from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query

from kinsight import atividade_aparelho
from kinsight.api.deps import CfgCaso, Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.atividade_aparelho import LinhaDoTempoAtividadeAparelho, PainelAtividadeAparelho

router = APIRouter(prefix="/api/atividade-aparelho", tags=["atividade-aparelho"])

Dia = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]


@router.get("", **contrato(PainelAtividadeAparelho))
def painel(
    conn: Conn,
    _u: User,
    cfg: CfgCaso,
    fonte: Annotated[int | None, Query(ge=1)] = None,
    de: Dia = None,
    ate: Dia = None,
    lacuna_h: Annotated[int, Query(ge=1, le=240)] = atividade_aparelho.LACUNA_PADRAO_H,
) -> dict:
    """Resumo, mapa de calor, apps, rede e lacunas. ``de``/``ate``: dias (inclusivos) no fuso do caso."""
    tz = ZoneInfo(cfg.timezone)
    filtro = {"fonte": fonte, "de": de, "ate": ate}
    r = atividade_aparelho.painel(conn, tz, **filtro)
    if lacuna_h != atividade_aparelho.LACUNA_PADRAO_H:
        r["lacunas"] = atividade_aparelho.lacunas(conn, tz, minimo_h=lacuna_h, **filtro)
    return r


@router.get("/eventos", **contrato(LinhaDoTempoAtividadeAparelho))
def eventos(
    conn: Conn,
    _u: User,
    cfg: CfgCaso,
    fonte: Annotated[int | None, Query(ge=1)] = None,
    grupo: Annotated[str | None, Query(max_length=30)] = None,
    app: Annotated[str | None, Query(max_length=200)] = None,
    de: Dia = None,
    ate: Dia = None,
    q: Annotated[str | None, Query(max_length=300)] = None,
    pagina: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=atividade_aparelho.MAX_LIMITE)] = 200,
) -> dict:
    """A linha do tempo: eventos do aparelho, do mais recente ao mais antigo."""
    return atividade_aparelho.listar(
        conn,
        ZoneInfo(cfg.timezone),
        pagina=pagina,
        limite=limite,
        grupo=grupo,
        app=app,
        q=q,
        fonte=fonte,
        de=de,
        ate=ate,
    )
