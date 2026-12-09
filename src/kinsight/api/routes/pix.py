from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from kinsight import pix
from kinsight.api.deps import Conn, PodeEditar, User, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.pix import PixDetalhe, PixEscolha, PixImportacao, PixImportado, PixUsados

router = APIRouter(prefix="/api/pix", tags=["pix"])


@router.post("/importar", **contrato(PixImportado))
async def importar(
    request: Request,
    conn: Conn,
    u=PodeEditar,
    arquivo: str = Query(..., max_length=255, description="Nome do arquivo enviado"),
) -> dict:
    """O corpo da requisição é o CSV como está no disco (o SHA-256 registrado é o do arquivo)."""
    dados = await request.body()
    try:
        return pix.importar(conn, dados, arquivo, usuario=u["login"], ip=client_ip(request))
    except pix.PixErro as e:
        raise HTTPException(422, str(e)) from e


@router.get("/importacoes", **contrato(list[PixImportacao]))
def importacoes(conn: Conn, _u: User) -> list[dict]:
    return pix.importacoes(conn)


@router.get("/numero/{numero}", **contrato(PixDetalhe))
def detalhe(numero: str, conn: Conn, _u: User) -> dict:
    periodo = conn.execute(
        "SELECT min(a.ts_local), max(a.ts_local) FROM audios a JOIN conversas c "
        "ON c.id = a.conversa_id WHERE c.numero = ?",
        (numero,),
    ).fetchone()
    d = pix.detalhe(conn, numero, periodo[0], periodo[1])
    if not d["chaves"]:
        raise HTTPException(404, "Nenhuma consulta PIX para este número.")
    return d


class Titular(BaseModel):
    cpf_cnpj: str = Field(min_length=11, max_length=20)
    nome: str | None = Field(default=None, max_length=200)
    observacao: str | None = Field(default=None, max_length=2000)


@router.put("/numero/{numero}/titular", **contrato(PixEscolha))
def escolher_titular(numero: str, body: Titular, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        return pix.escolher_titular(
            conn,
            numero,
            body.cpf_cnpj,
            nome=body.nome,
            observacao=body.observacao,
            usuario=u["login"],
            ip=client_ip(request),
        )
    except pix.PixErro as e:
        raise HTTPException(422, str(e)) from e


@router.delete("/numero/{numero}/titular", **contrato(Ok))
def desfazer_titular(numero: str, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        pix.desfazer_titular(conn, numero, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise HTTPException(404, str(e.args[0])) from e
    return {"ok": True}


class Lote(BaseModel):
    numeros: list[str] = Field(min_length=1, max_length=5000)


@router.post("/usar", **contrato(PixUsados))
def usar_em_lote(body: Lote, request: Request, conn: Conn, u=PodeEditar) -> dict:
    """Rótulo = nome do titular e titular confirmado, nos números sem advertência (ou já escolhidos)."""
    return pix.usar_em_lote(conn, body.numeros, usuario=u["login"], ip=client_ip(request))
