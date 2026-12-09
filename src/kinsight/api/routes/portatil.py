"""Caso portátil: os pacotes gerados (a geração é a operação ``portatil``, com prévia, na fila de tarefas)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from kinsight.api.deps import Audit, CasoAtual, CfgCaso, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.portatil import PacotesPortatil
from kinsight.casos import pastas_saida
from kinsight.export import achar_em, listar_em
from kinsight.export import portatil as pt

router = APIRouter(tags=["portatil"])


@router.get("/api/portatil/pacotes", **contrato(PacotesPortatil))
def pacotes(caso: CasoAtual, cc: CfgCaso, _u: User) -> dict:
    return {"itens": listar_em(pastas_saida(caso, cc), pt.listar)}


@router.get("/api/portatil/pacotes/{nome}.zip")
def baixar(nome: str, caso: CasoAtual, cc: CfgCaso, auditar: Audit) -> FileResponse:
    try:
        pasta = achar_em(pastas_saida(caso, cc), lambda base: pt.pasta_pacote(base, nome))
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    tmp = Path(tempfile.mkstemp(suffix=".zip", prefix="kinsight-portatil-")[1])
    pt.zipar(pasta, tmp)
    auditar("baixar_portatil", nome)
    return FileResponse(
        tmp,
        filename=f"{nome}.zip",
        media_type="application/zip",
        background=BackgroundTask(tmp.unlink, missing_ok=True),
    )
