"""Leitor de conversas (estilo app de mensagens): a página ao vivo, os dados e os pacotes gerados."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, Response
from starlette.background import BackgroundTask

from kinsight.api.deps import Acesso, Audit, CasoAtual, CfgCaso, Conn, User
from kinsight.api.respostas import ESTRITO, contrato
from kinsight.api.respostas.leitor import (
    ConversaLeitorDetalhe,
    InfoLeitor,
    ListaLeitor,
    MarcadoresDoLeitor,
    OpcoesLeitor,
    PacotesLeitor,
    Remetente,
)
from kinsight.casos import pastas_saida
from kinsight.export import achar_em, listar_em
from kinsight.export import leitor as lt
from kinsight.export.leitor import recorte as rc
from kinsight.midia.corte import LIMITE_TEXTO_TELA

router = APIRouter(tags=["leitor"])

_TIPOS = {"leitor.css": "text/css; charset=utf-8", "leitor.js": "text/javascript; charset=utf-8"}


# ─── Página (ao vivo) ────────────────────────────────────────────────────────


@router.get("/leitor", include_in_schema=False)
@router.get("/leitor/", include_in_schema=False)
def pagina() -> HTMLResponse:
    return HTMLResponse(lt.pagina(), headers={"Cache-Control": "no-store"})


@router.get("/leitor/{arquivo}", include_in_schema=False)
def estatico(arquivo: str) -> Response:
    if arquivo not in lt.ARQUIVOS_PAGINA:
        return HTMLResponse(lt.pagina(), headers={"Cache-Control": "no-store"})  # /leitor/<id da conversa>
    return Response(
        lt.texto_arquivo(arquivo),
        media_type=_TIPOS[arquivo],
        headers={"Cache-Control": "no-store"},
    )


# ─── Dados ───────────────────────────────────────────────────────────────────


@router.get("/api/leitor/info", **contrato(InfoLeitor))
def info(conn: Conn, cc: CfgCaso, caso: CasoAtual, acesso: Acesso, _u: User) -> dict:
    return lt.info(conn, cc) | {"slug": caso.slug, "acesso": acesso}


@router.get("/api/leitor/marcadores", **contrato(MarcadoresDoLeitor))
def marcadores_do_leitor(conn: Conn, _u: User) -> dict:
    """Painel de marcadores do leitor ao vivo: cada marcador com os seus itens (conversa, hora, prévia)."""
    return {"marcadores": lt.itens_dos_marcadores(conn)}


@router.get("/api/leitor/conversas", **contrato(ListaLeitor))
def conversas(conn: Conn, _u: User, q: str | None = Query(default=None, max_length=200)) -> dict:
    if q:  # a página já tem a lista e só usa os achados; remontá-la custava 1–2 s por busca nos casos grandes
        return {"itens": [], "achados": {str(k): v for k, v in lt.buscar(conn, q, so_dialogos=True).items()}}
    return {"itens": lt.lista_colecoes(conn) + lt.lista(conn, so_dialogos=True), "achados": None}


@router.get("/api/leitor/conversas/{conversa_id}", **contrato(ConversaLeitorDetalhe))
def conversa(conversa_id: str, conn: Conn, auditar: Audit) -> Any:
    try:
        d = lt.conversa(
            conn, int(conversa_id) if conversa_id.isdigit() else conversa_id, abrir=False, corte=LIMITE_TEXTO_TELA
        )
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    rc.camadas_ao_vivo(d["itens"])
    auditar("leitor_abrir", str(conversa_id))
    if ESTRITO:
        return d  # nos testes, o contrato valida o dicionário
    # Conversa enorme (a de 58 mil itens tem ~70 MB): sem isto o FastAPI percorre cada item em Python
    # (jsonable_encoder, ~3,5 s) antes de gerar o JSON (~1 s). O dicionário só tem tipos simples.
    return Response(
        json.dumps(d, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"),
        media_type="application/json",
    )


# ─── Recorte do pacote (assistente de exportação) ────────────────────────────


@router.get("/api/leitor/opcoes", **contrato(OpcoesLeitor))
def opcoes(_u: User) -> dict:
    """Modelos, camadas e tipos de mensagem do recorte."""
    return {
        "modelos": [{"id": k, **v} for k, v in rc.MODELOS.items()],
        "camadas": [
            {"id": k, "rotulo": r, "descricao": d}
            for k, (r, d) in rc.CAMADAS.items()
            if k not in rc.CAMADAS_SO_PORTATIL
        ],
        "tipos": [{"id": k, "rotulo": r} for k, r in rc.TIPOS.items()],
    }


@router.get("/api/leitor/remetentes", **contrato(list[Remetente]))
def remetentes(conn: Conn, _u: User, conversas: str = Query(default="", max_length=20000)) -> list[dict]:
    """Quem enviou mensagens nas conversas (ids separados por vírgula), para o filtro por remetente."""
    ids = [int(x) for x in conversas.split(",") if x.strip().isdigit()]
    return rc.remetentes(conn, ids[:2000])


# ─── Pacotes gerados ─────────────────────────────────────────────────────────


@router.get("/api/leitor/pacotes", **contrato(PacotesLeitor))
def pacotes(caso: CasoAtual, cc: CfgCaso, _u: User) -> dict:
    return {"itens": listar_em(pastas_saida(caso, cc), lt.listar)}


@router.get("/api/leitor/pacotes/{nome}.zip")
def baixar(nome: str, caso: CasoAtual, cc: CfgCaso, auditar: Audit) -> FileResponse:
    try:
        pasta = achar_em(pastas_saida(caso, cc), lambda base: lt.pasta_pacote(base, nome))
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    tmp = Path(tempfile.mkstemp(suffix=".zip", prefix="kinsight-leitor-")[1])
    lt.zipar(pasta, tmp)
    auditar("baixar_leitor", nome)
    return FileResponse(
        tmp,
        filename=f"{nome}.zip",
        media_type="application/zip",
        background=BackgroundTask(tmp.unlink, missing_ok=True),
    )
