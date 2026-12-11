"""Página Fotos: filtros, galeria em páginas e os itens do visualizador. Marcar usa ``/api/marcadores/aplicar``.

O prefixo é ``/api/fotos-acervo``: ``/api/fotos`` é das fotos de perfil do WhatsApp."""

from __future__ import annotations

import json
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query

from kinsight import fotos_acervo
from kinsight.api.deps import CfgCaso, Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.acervo_fotos import FiltrosFotos, LocalFotos, PaginaFotos
from kinsight.api.respostas.itens import PaginaItens
from kinsight.api.routes.audios import CAMPOS_LISTA, com_anexos, formatar
from kinsight.query import BASE_FROM

router = APIRouter(prefix="/api/fotos-acervo", tags=["fotos-acervo"])

Dia = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]


@router.get("/filtros", **contrato(FiltrosFotos))
def filtros(conn: Conn, _u: User) -> dict:
    return fotos_acervo.filtros(conn)


@router.get("", **contrato(PaginaFotos))
def listar(
    conn: Conn,
    _u: User,
    cfg: CfgCaso,
    origem: Literal["fotos_icloud", "google_fotos"] | None = None,
    conta: int | None = None,
    album: Annotated[str | None, Query(max_length=300)] = None,
    tipo: Literal["foto", "video", "live"] | None = None,
    de: Dia = None,
    ate: Dia = None,
    com_gps: bool = False,
    com_lugar: bool = False,
    apagadas: bool = False,
    q: Annotated[str | None, Query(max_length=300)] = None,
    ordem: Literal["recentes", "antigas"] = "recentes",
    pagina: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=fotos_acervo.MAX_LIMITE)] = 120,
) -> dict:
    """``de``/``ate``: dias (AAAA-MM-DD, inclusivos) no fuso do caso."""
    return fotos_acervo.listar(
        conn,
        ZoneInfo(cfg.timezone),
        ordem=ordem,
        pagina=pagina,
        limite=limite,
        origem=origem,
        conta=conta,
        album=album,
        tipo=tipo,
        de=de,
        ate=ate,
        com_gps=com_gps,
        com_lugar=com_lugar,
        apagadas=apagadas,
        q=q,
    )


# antes de ``/{...}``: a ordem das rotas importa
@router.get("/itens", **contrato(PaginaItens))
def itens(conn: Conn, _u: User, ids: Annotated[str, Query(max_length=2000)]) -> dict:
    """Os itens (no formato da Análise, com os anexos) que o visualizador abre, na ordem pedida."""
    pedidos = [int(x) for x in ids.split(",") if x.strip().isdigit()][:200]
    validos = fotos_acervo.ids_validos(conn, pedidos)
    linhas = {
        r["id"]: formatar(r)
        for r in conn.execute(
            f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.id IN (SELECT value FROM json_each(?))", (json.dumps(validos),)
        )
    }
    lista = com_anexos(conn, [linhas[i] for i in validos if i in linhas])
    return {"total": len(lista), "offset": 0, "itens": lista}


@router.get("/localizar", **contrato(LocalFotos))
def localizar(conn: Conn, _u: User, item: int | None = None, conversa: int | None = None) -> dict:
    """Para onde vai um link de ``/conversas/<id>`` (ou de um item) que é de fotos."""
    r = fotos_acervo.localizar(conn, item=item, conversa=conversa)
    if r is None:
        raise HTTPException(404, "Foto não encontrada.")
    return r
