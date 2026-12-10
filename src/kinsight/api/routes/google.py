"""Acessos às contas Google do caso (retorno do Google): consulta, IPs em comum e planilha."""

from __future__ import annotations

import json
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from kinsight import identificadores
from kinsight.api.deps import Audit, CasoAtual, CfgCaso, Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.google import Acessos, CertidaoGoogle, IpsComuns, NoCasoGoogle, RetornosGoogle
from kinsight.export import google_cadastral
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


@router.get("/no-caso", **contrato(NoCasoGoogle))
def no_caso(conn: Conn, _u: User) -> dict:
    """O que bate no caso, para a aba Conta: cada telefone e e-mail das contas Google com as ligações e os itens que o
    citam. À parte de ``/api/fontes`` (que toda página pede): as ligações percorrem os itens do caso."""
    return {"contas": [{"fonte_id": k, "itens": v} for k, v in sorted(identificadores.contas_google(conn).items())]}


@router.get("/retornos", **contrato(RetornosGoogle))
def listar_retornos(conn: Conn, _u: User) -> dict:
    """Ofícios do retorno de dados cadastrais e os identificadores consultados (aparelhos por IMEI, contas)."""
    return retornos.listar(conn)


Curto = Annotated[str, Field(max_length=200)]


class Certificante(BaseModel):
    """Quem certifica: a interface lembra nas preferências do usuário; o servidor só usa o que vem aqui."""

    nome: Curto = ""
    cargo: Curto = ""
    matricula: Curto = ""
    lotacao: Curto = ""
    cidade: Curto = ""


class PedidoCertidao(BaseModel):
    retornos: Annotated[list[int] | None, Field(max_length=500)] = None  # None = todos os ofícios do caso
    fuso: Annotated[str | None, Field(max_length=64)] = None  # None ou "UTC" = como o Google entrega
    recebimento: date | None = None  # padrão: a data da carta mais recente
    meio: Annotated[str | None, Field(max_length=300)] = None
    certificante: Certificante = Certificante()


@router.post("/retornos/certidao", **contrato(CertidaoGoogle))
def certidao(body: PedidoCertidao, conn: Conn, caso: CasoAtual, cfg_caso: CfgCaso, _u: User, auditar: Audit) -> dict:
    """Texto da certidão de recebimento dos ofícios escolhidos. Não grava no caso; registra na auditoria."""
    fuso = (body.fuso or "").strip() or None
    if fuso and fuso != "UTC":
        try:
            ZoneInfo(fuso)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise HTTPException(422, f"Fuso desconhecido: {fuso}.") from e
    try:
        hoje = datetime.now(ZoneInfo(cfg_caso.timezone)).date()
    except (ZoneInfoNotFoundError, ValueError):
        hoje = date.today()
    try:
        c = google_cadastral.gerar(
            conn,
            caso=caso.nome,
            procedimento=cfg_caso.procedimento,
            ids=body.retornos,
            fuso=fuso,
            recebimento=body.recebimento,
            meio=body.meio,
            certificante=body.certificante.model_dump(),
            hoje=hoje,
        )
    except KeyError as e:
        raise HTTPException(404, e.args[0]) from e
    refs = [o["ref_interna"] for o in c.oficios]
    auditar(
        "certidao_google",
        ", ".join(refs),
        json.dumps({"oficios": refs, "fuso": fuso or "UTC"}, ensure_ascii=False),
    )
    return {"texto": c.texto(), "oficios": c.oficios, "fuso": google_cadastral.rotulo_fuso(fuso)}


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
