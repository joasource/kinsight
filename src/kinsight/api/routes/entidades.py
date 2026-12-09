"""Pessoas e entidades: cadastro, perfil, sugestões (regras/IA) e decisões do analista."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from kinsight import entidades as ent
from kinsight.api.deps import Conn, PodeEditar, User, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.entidades import (
    Decididas,
    EntidadePerfil,
    EntidadesLista,
    NaoIdentificados,
    Sugestoes,
    TipoEntidade,
    TipoIdentificador,
)

router = APIRouter(prefix="/api/entidades", tags=["entidades"])


def _erro(e: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(e, KeyError) else 400, str(e).strip("'\""))


@router.get("", **contrato(EntidadesLista))
def listar(
    conn: Conn, _u: User, tipo: TipoEntidade | None = None, busca: str | None = None, sugeridas: bool = False
) -> dict:
    """``sugeridas``: inclui as pessoas ainda sugeridas (para associar a elas, p.ex. uma voz)."""
    estados = ("ativa", "sugerida") if sugeridas else ("ativa",)
    return {
        "itens": ent.listar(conn, tipo=tipo, busca=busca, estados=estados),
        "pendentes": conn.execute(
            "SELECT (SELECT count(*) FROM resolucoes WHERE estado = 'sugerido') + "
            "(SELECT count(*) FROM entidades WHERE estado = 'sugerida') + "
            "(SELECT count(*) FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id "
            "WHERE i.estado = 'sugerido' AND e.estado = 'ativa')"
        ).fetchone()[0],
    }


@router.get("/sugestoes", **contrato(Sugestoes))
def sugestoes(conn: Conn, _u: User) -> dict:
    return ent.sugestoes(conn)


@router.get("/nao-identificados", **contrato(NaoIdentificados))
def nao_identificados(
    conn: Conn,
    _u: User,
    tipo: Literal["pessoa", "telefone", "empresa", "veiculo", "local", "conta_financeira"] = "pessoa",
) -> dict:
    return {"itens": ent.nao_identificados(conn, tipo)}


@router.get("/{entidade_id}", **contrato(EntidadePerfil))
def perfil(entidade_id: int, conn: Conn, _u: User) -> dict:
    try:
        return ent.perfil(conn, entidade_id)
    except KeyError as e:
        raise _erro(e) from e


class NovaEntidade(BaseModel):
    tipo: TipoEntidade = "pessoa"
    nome: str = Field(min_length=1, max_length=200)
    descricao: str | None = Field(default=None, max_length=2000)
    alvo: bool = False
    ids: list[tuple[TipoIdentificador, Annotated[str, Field(max_length=200)]]] = Field(
        default_factory=list, max_length=50
    )


@router.post("", **contrato(EntidadePerfil))
def criar(body: NovaEntidade, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        eid = ent.criar(
            conn,
            body.tipo,
            body.nome,
            usuario=u["login"],
            descricao=body.descricao,
            alvo=body.alvo,
            ids=body.ids,
            ip=client_ip(request),
        )
    except ValueError as e:
        raise _erro(e) from e
    conn.commit()
    return ent.perfil(conn, eid)


class Edicao(BaseModel):
    nome: str | None = Field(default=None, max_length=200)
    descricao: str | None = Field(default=None, max_length=2000)
    alvo: bool | None = None
    tipo: TipoEntidade | None = None


@router.patch("/{entidade_id}", **contrato(EntidadePerfil))
def editar(entidade_id: int, body: Edicao, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        ent.atualizar(conn, entidade_id, body.model_dump(exclude_unset=True), usuario=u["login"], ip=client_ip(request))
    except (KeyError, ValueError) as e:
        raise _erro(e) from e
    conn.commit()
    return ent.perfil(conn, entidade_id)


class NovoId(BaseModel):
    tipo: TipoIdentificador
    valor: str = Field(min_length=1, max_length=200)


@router.post("/{entidade_id}/ids", **contrato(EntidadePerfil))
def adicionar_id(entidade_id: int, body: NovoId, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        ent._entidade(conn, entidade_id)
        ent.adicionar_id(
            conn, entidade_id, body.tipo, body.valor, origem="analista", usuario=u["login"], ip=client_ip(request)
        )
    except (KeyError, ValueError) as e:
        raise _erro(e) from e
    conn.commit()
    return ent.perfil(conn, entidade_id)


@router.delete("/ids/{id_}", **contrato(Ok))
def remover_id(id_: int, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        ent.remover_id(conn, id_, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _erro(e) from e
    conn.commit()
    return {"ok": True}


class Mescla(BaseModel):
    outra: int


@router.post("/{entidade_id}/mesclar", **contrato(EntidadePerfil))
def mesclar(entidade_id: int, body: Mescla, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        ent.mesclar(conn, entidade_id, body.outra, usuario=u["login"], ip=client_ip(request))
    except (KeyError, ValueError) as e:
        raise _erro(e) from e
    conn.commit()
    return ent.perfil(conn, entidade_id)


class Resolucao(BaseModel):
    mencao_tipo: Literal["pessoa", "telefone", "empresa", "veiculo", "local", "conta_financeira"] = "pessoa"
    mencao_valor: str = Field(min_length=1, max_length=200)
    conversa_id: int = Field(default=0, ge=0, description="0 = vale para todas as conversas")


@router.post("/{entidade_id}/resolucoes", **contrato(EntidadePerfil))
def resolver(entidade_id: int, body: Resolucao, request: Request, conn: Conn, u=PodeEditar) -> dict:
    """O analista afirma que a menção (nesta conversa, ou em todas) designa esta entidade."""
    try:
        ent._entidade(conn, entidade_id)
        ent.resolver(
            conn,
            entidade_id,
            body.mencao_tipo,
            body.mencao_valor,
            body.conversa_id,
            origem="analista",
            estado="confirmado",
            usuario=u["login"],
            ip=client_ip(request),
        )
    except KeyError as e:
        raise _erro(e) from e
    conn.commit()
    return ent.perfil(conn, entidade_id)


class Decisao(BaseModel):
    objeto: Literal["entidade", "id", "resolucao"]
    id: int
    decisao: Literal["confirmar", "rejeitar"]
    outra_entidade: int | None = Field(default=None, description="Resolução: a menção é desta outra entidade")


class Decisoes(BaseModel):
    itens: list[Decisao] = Field(min_length=1, max_length=500)


@router.post("/decidir", **contrato(Decididas))
def decidir(body: Decisoes, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        for d in body.itens:
            ent.decidir(
                conn,
                d.objeto,
                d.id,
                d.decisao,
                usuario=u["login"],
                outra_entidade=d.outra_entidade,
                ip=client_ip(request),
            )
    except (KeyError, ValueError) as e:
        conn.rollback()
        raise _erro(e) from e
    conn.commit()
    return {"ok": True, "n": len(body.itens)}
