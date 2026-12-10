"""Acessos às contas Google do caso (retorno do Google): consulta, IPs em comum e planilha."""

from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from kinsight.api.deps import Audit, CfgCaso, Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.google import Acessos, IpsComuns, RetornosGoogle
from kinsight.ingest.google import acessos, cruzar, retornos

router = APIRouter(prefix="/api/google", tags=["google"])


def _filtros(
    fonte: int | None = None,
    tipo: Literal["login", "logout", "falha", "outro", "email", "drive", "fotos"] | None = None,
    ip: Annotated[str | None, Query(max_length=80)] = None,
    aparelho: Annotated[str | None, Query(max_length=40)] = None,
    de: date | None = None,
    ate: date | None = None,
) -> dict:
    return {
        "fonte": fonte,
        "tipo": tipo,
        "ip": ip,
        "aparelho": aparelho,
        "de": de.isoformat() if de else None,
        "ate": ate.isoformat() if ate else None,
    }


Filtros = Annotated[dict, Depends(_filtros)]


@router.get("/acessos", **contrato(Acessos))
def listar(
    conn: Conn,
    cfg_caso: CfgCaso,
    _u: User,
    filtros: Filtros,
    inicio: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=5000)] = 1000,
) -> dict:
    total, itens = acessos.listar(conn, ZoneInfo(cfg_caso.timezone), limite=limite, inicio=inicio, **filtros)
    return {"total": total, "itens": itens, "aviso": acessos.AVISO} | acessos.opcoes(conn)


@router.get("/acessos/ips-comuns", **contrato(IpsComuns))
def ips_comuns(conn: Conn, _u: User) -> dict:
    return {"itens": cruzar.ips_comuns(conn), "aviso": acessos.AVISO}


@router.get("/retornos", **contrato(RetornosGoogle))
def listar_retornos(conn: Conn, _u: User) -> dict:
    """Ofícios do retorno de dados cadastrais e os identificadores consultados (aparelhos por IMEI, contas)."""
    return retornos.listar(conn)


@router.get("/acessos.xlsx")
def planilha(conn: Conn, cfg_caso: CfgCaso, _u: User, auditar: Audit, filtros: Filtros) -> FileResponse:
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        destino = Path(f.name)
    total = acessos.gravar_xlsx(conn, ZoneInfo(cfg_caso.timezone), destino, **filtros)
    auditar("exportar_acessos_google", str(filtros["fonte"] or "todas"), f"{total} acessos")
    return FileResponse(
        destino,
        filename="acessos-google.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        background=BackgroundTask(destino.unlink, missing_ok=True),
    )
