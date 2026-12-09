"""Síntese do caso: dossiês, fatos, linha do tempo, temas e fios abertos (e as decisões do analista)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from kinsight import sintese as st
from kinsight.api.deps import Audit, CasoAtual, CfgCaso, Conn, Inst, PodeEditar, User, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.sintese import (
    DossieDetalhe,
    DossiesLista,
    Fato,
    FatosLista,
    FiosLista,
    LinhaDoTempo,
    RelatoriosLista,
    SintesePanorama,
    TemaDetalhe,
    TemasLista,
)
from kinsight.casos import atualizar_config, pastas_saida
from kinsight.export import achar_em, listar_em
from kinsight.export import relatorio as rel

router = APIRouter(prefix="/api/sintese", tags=["sintese"])

TipoFato = Literal["transacao", "bem", "vinculo", "evento"]


def _404(e: KeyError) -> HTTPException:
    return HTTPException(404, str(e).strip("'\""))


@router.get("", **contrato(SintesePanorama))
def panorama(conn: Conn, _u: User) -> dict:
    return st.panorama(conn)


@router.get("/dossies", **contrato(DossiesLista))
def dossies(conn: Conn, _u: User) -> dict:
    return {"itens": st.listar_dossies(conn)}


@router.get("/dossies/{conversa_id}", **contrato(DossieDetalhe))
def dossie(conversa_id: int, conn: Conn, _u: User) -> dict:
    try:
        return st.ver_dossie(conn, conversa_id)
    except KeyError as e:
        raise _404(e) from e


class RevisaoDossie(BaseModel):
    revisado: bool
    nota: str | None = Field(default=None, max_length=4000)


@router.post("/dossies/{conversa_id}/revisao", **contrato(DossieDetalhe))
def revisar_dossie(conversa_id: int, body: RevisaoDossie, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        st.revisar_dossie(conn, conversa_id, body.revisado, body.nota, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return st.ver_dossie(conn, conversa_id)


@router.get("/fatos", **contrato(FatosLista))
def fatos(
    conn: Conn,
    _u: User,
    tipo: TipoFato | None = None,
    estado: Literal["sugerido", "confirmado", "descartado"] | None = None,
    conversa_id: int | None = None,
    busca: str | None = Query(default=None, max_length=200),
) -> dict:
    return st.listar_fatos(conn, tipo=tipo, estado=estado, conversa_id=conversa_id, busca=busca)


class DecisaoFato(BaseModel):
    estado: Literal["sugerido", "confirmado", "descartado"]
    nota: str | None = Field(default=None, max_length=2000)


@router.post("/fatos/{fato_id}", **contrato(Fato))
def decidir_fato(fato_id: int, body: DecisaoFato, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        return st.decidir_fato(conn, fato_id, body.estado, body.nota, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e


@router.get("/linha-do-tempo", **contrato(LinhaDoTempo))
def linha_do_tempo(
    conn: Conn,
    _u: User,
    conversa_id: int | None = None,
    tipos: str | None = Query(default=None, description="Tipos de fato separados por vírgula."),
    audios: bool = True,
    so_confirmados: bool = False,
) -> dict:
    lista = [t for t in (tipos or "").split(",") if t]
    if any(t not in TipoFato.__args__ for t in lista):
        raise HTTPException(422, f"Tipo de fato inválido; use {', '.join(TipoFato.__args__)}.")
    return st.linha_do_tempo(
        conn, conversa_id=conversa_id, tipos=lista or None, incluir_audios=audios, so_confirmados=so_confirmados
    )


@router.get("/temas", **contrato(TemasLista))
def temas(conn: Conn, _u: User) -> dict:
    return {"itens": st.listar_temas(conn)}


@router.get("/temas/{tema_id}", **contrato(TemaDetalhe))
def tema(tema_id: int, conn: Conn, _u: User) -> dict:
    try:
        return st.tema(conn, tema_id)
    except KeyError as e:
        raise _404(e) from e


class NomeTema(BaseModel):
    nome: str = Field(min_length=1, max_length=80)
    descricao: str | None = Field(default=None, max_length=400)


@router.patch("/temas/{tema_id}", **contrato(TemaDetalhe))
def renomear_tema(tema_id: int, body: NomeTema, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        st.renomear_tema(conn, tema_id, body.nome.strip(), body.descricao, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return st.tema(conn, tema_id)


@router.get("/fios", **contrato(FiosLista))
def fios(
    conn: Conn,
    _u: User,
    situacao: Literal["aberto", "encerrado"] | None = None,
    estado: Literal["pendente", "acompanhar", "resolvido", "descartado"] | None = None,
    conversa_id: int | None = None,
) -> dict:
    return {"itens": st.listar_fios(conn, situacao=situacao, estado=estado, conversa_id=conversa_id)}


class DecisaoFio(BaseModel):
    estado: Literal["pendente", "acompanhar", "resolvido", "descartado"]
    nota: str | None = Field(default=None, max_length=2000)


@router.post("/fios/{fio_id}", **contrato(Ok))
def decidir_fio(fio_id: int, body: DecisaoFio, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        st.decidir_fio(conn, fio_id, body.estado, body.nota, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return {"ok": True}


# ─── Relatórios gerados (Etapa 3d) ───────────────────────────────────────────


@router.get("/relatorios", **contrato(RelatoriosLista))
def relatorios(caso: CasoAtual, cc: CfgCaso, _u: User) -> dict:
    return {"itens": listar_em(pastas_saida(caso, cc), rel.listar)}


class Conclusao(BaseModel):
    conclusao: str | None = Field(max_length=10000)


@router.put("/relatorios/conclusao", **contrato(Ok))
def salvar_conclusao(body: Conclusao, request: Request, caso: CasoAtual, conn: Conn, inst: Inst, u=PodeEditar) -> dict:
    """Quem gera o relatório grava a conclusão dele: não precisa ser administrador como em Configurar caso."""
    texto = (body.conclusao or "").strip() or None
    atualizar_config(inst, caso, conn, {"conclusao": texto}, u["login"], client_ip(request))
    return {"ok": True}


@router.get("/relatorios/{nome}/{arquivo}")
def baixar_relatorio(nome: str, arquivo: str, caso: CasoAtual, cc: CfgCaso, auditar: Audit) -> FileResponse:
    try:
        alvo = achar_em(pastas_saida(caso, cc), lambda base: rel.arquivo(base, nome, arquivo))
    except KeyError as e:
        raise _404(e) from e
    auditar("baixar_relatorio", f"{nome}/{arquivo}")
    return FileResponse(alvo, filename=f"{nome}-{alvo.name}")
