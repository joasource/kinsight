"""Vozes: agrupamento dos áudios pela voz, sugestões de identidade e decisões do analista."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from kinsight import entidades as ent
from kinsight import vozes as vz
from kinsight.api.deps import Conn, PodeEditar, User, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.vozes import FalanteAudio, FortesAceitas, VozDetalhe, VozesFortes, VozesSituacao

router = APIRouter(prefix="/api/vozes", tags=["vozes"])


def _404(e: KeyError) -> HTTPException:
    return HTTPException(404, str(e).strip("'\""))


@router.get("", **contrato(VozesSituacao))
def listar(conn: Conn, _u: User) -> dict:
    return vz.situacao(conn) | {"itens": vz.listar(conn)}


@router.get("/fortes", **contrato(VozesFortes))
def fortes(conn: Conn, _u: User) -> dict:
    """Sugestões "voz do remetente" fortes que podem ser aceitas em lote (prévia)."""
    return {"itens": vz.fortes(conn)}


class Lote(BaseModel):
    ids: list[int] | None = Field(default=None, description="Sugestões a aceitar; vazio = todas as fortes.")


@router.post("/fortes/aceitar", **contrato(FortesAceitas))
def aceitar_fortes(body: Lote, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        feitos = vz.aceitar_fortes(conn, body.ids, usuario=u["login"], ip=client_ip(request))
    except (KeyError, ValueError) as e:
        conn.rollback()
        raise HTTPException(422, str(e).strip("'\"")) from e
    return {"aceitas": len(feitos), "itens": feitos}


@router.get("/audio/{audio_id}", **contrato(FalanteAudio))
def falante(audio_id: int, conn: Conn, _u: User) -> dict:
    return {"falante": vz.falante(conn, audio_id)}


@router.get("/{voz_id}", **contrato(VozDetalhe))
def ver(voz_id: int, conn: Conn, _u: User) -> dict:
    try:
        return vz.ver(conn, voz_id)
    except KeyError as e:
        raise _404(e) from e


class Identificacao(BaseModel):
    entidade_id: int | None = None
    sugestao_id: int | None = None
    nova_pessoa: str | None = Field(
        default=None, max_length=200, description="Cadastra esta pessoa (com o telefone da sugestão) e associa."
    )


@router.post("/{voz_id}/identificar", **contrato(VozDetalhe))
def identificar(voz_id: int, body: Identificacao, request: Request, conn: Conn, u=PodeEditar) -> dict:
    ip = client_ip(request)
    eid = body.entidade_id
    try:
        if eid is None:
            if not body.nova_pessoa:
                raise HTTPException(400, "Escolha uma pessoa ou informe o nome de uma nova.")
            tel = None
            if body.sugestao_id:
                s = conn.execute(
                    "SELECT telefone FROM voz_sugestoes WHERE id = ? AND voz_id = ?", (body.sugestao_id, voz_id)
                ).fetchone()
                tel = s[0] if s else None
            eid = ent.criar(
                conn,
                "pessoa",
                body.nova_pessoa.strip(),
                usuario=u["login"],
                ip=ip,
                descricao="Cadastrada a partir da identificação de uma voz.",
                ids=[("telefone", tel)] if tel else [],
            )
        elif body.sugestao_id:
            s = conn.execute(
                "SELECT telefone FROM voz_sugestoes WHERE id = ? AND voz_id = ?", (body.sugestao_id, voz_id)
            ).fetchone()
            if s and s[0] and conn.execute("SELECT 1 FROM entidades WHERE id = ?", (eid,)).fetchone():
                ent.adicionar_id(conn, eid, "telefone", s[0], origem="analista", usuario=u["login"], ip=ip)
        vz.identificar(conn, voz_id, eid, usuario=u["login"], sugestao_id=body.sugestao_id, ip=ip)
    except KeyError as e:
        conn.rollback()
        raise _404(e) from e
    return vz.ver(conn, voz_id)


@router.post("/{voz_id}/desfazer", **contrato(VozDetalhe))
def desfazer(voz_id: int, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        vz.desfazer_identificacao(conn, voz_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return vz.ver(conn, voz_id)


class Rotulo(BaseModel):
    rotulo: str = Field(min_length=1, max_length=80)


@router.patch("/{voz_id}", **contrato(VozDetalhe))
def renomear(voz_id: int, body: Rotulo, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        vz.renomear(conn, voz_id, body.rotulo.strip(), usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return vz.ver(conn, voz_id)


@router.post("/sugestoes/{sugestao_id}/rejeitar", **contrato(Ok))
def rejeitar(sugestao_id: int, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        vz.rejeitar_sugestao(conn, sugestao_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return {"ok": True}


class Mover(BaseModel):
    voz_id: int | None = Field(default=None, description="Vazio: tira o áudio da voz atual.")


@router.post("/audio/{audio_id}", **contrato(FalanteAudio))
def mover(audio_id: int, body: Mover, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        if body.voz_id is None:
            vz.tirar_audio(conn, audio_id, usuario=u["login"], ip=client_ip(request))
        else:
            vz.mover_audio(conn, audio_id, body.voz_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return {"falante": vz.falante(conn, audio_id)}


class Fusao(BaseModel):
    origem: int = Field(description="Voz que deixa de existir; seus áudios passam para esta.")


@router.post("/{voz_id}/fundir", **contrato(VozDetalhe))
def fundir(voz_id: int, body: Fusao, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        vz.fundir(conn, body.origem, voz_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return vz.ver(conn, voz_id)


@router.post("/{voz_id}/separar", **contrato(VozDetalhe))
def separar(voz_id: int, request: Request, conn: Conn, u=PodeEditar) -> dict:
    """``voz_id`` é a voz fundida que volta a existir."""
    try:
        vz.separar(conn, voz_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return vz.ver(conn, voz_id)
