"""Marcadores do caso: listar, criar, editar (nome, cor, comentário, tecla), apagar e pôr/tirar dos itens."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Response
from pydantic import BaseModel, Field

from kinsight import marcadores as mk
from kinsight import marcadores_importar as imp
from kinsight.api.deps import Audit, CasoAtual, Conn, PodeEditar, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.marcadores import (
    ArquivoMarcas,
    ListaMarcadores,
    MarcadorApagado,
    MarcadoresAplicados,
    MarcadoresImportados,
    MarcadorSalvo,
    MarcasDoCaso,
    PreviaImportarMarcas,
)

router = APIRouter(prefix="/api/marcadores", tags=["marcadores"])

Nome = Annotated[str, Path(min_length=1, max_length=mk.MAX_NOME)]
Cor = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
Tecla = Field(default=None, pattern=r"^[0-9]?$", description="0 a 9; vazio tira a tecla")


class NovoMarcador(BaseModel):
    nome: str = Field(min_length=1, max_length=mk.MAX_NOME)
    cor: str | None = Cor
    comentario: str | None = Field(default=None, max_length=2000)
    tecla: str | None = Tecla


class MudarMarcador(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=mk.MAX_NOME)
    cor: str | None = Cor
    comentario: str | None = Field(default=None, max_length=2000)
    tecla: str | None = Tecla


class Aplicar(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=50_000)
    marcadores: list[Annotated[str, Field(min_length=1, max_length=mk.MAX_NOME)]] = Field(min_length=1, max_length=50)
    remover: bool = False


class ImportarPrevia(BaseModel):
    arquivo: dict = Field(description="O arquivo de marcações (v2), como foi baixado")


class DecisaoImportar(BaseModel):
    acao: str = Field(pattern=r"^(criar|juntar|renomear|pular)$")
    novo_nome: str | None = Field(default=None, max_length=mk.MAX_NOME)


class Importar(ImportarPrevia):
    decisoes: dict[str, DecisaoImportar]


def _erro(e: Exception) -> HTTPException:
    if isinstance(e, mk.MarcadorInexistente):
        return HTTPException(404, e.args[0])
    return HTTPException(400, str(e))


@router.get("", **contrato(ListaMarcadores))
def listar(conn: Conn, _u: User) -> dict:
    return {"marcadores": mk.listar(conn), "paleta": [*mk.PALETA, *mk.CINZAS]}


@router.get("/marcas", **contrato(MarcasDoCaso))
def marcas(conn: Conn, _u: User) -> dict:
    """Todas as marcas do caso de uma vez (barato: só os itens marcados). O Leitor e Conversas chamam ao voltar para
    a aba, para refletir o que foi marcado em outra tela."""
    return {"marcadores": mk.listar(conn), "marcas": {str(i): n for i, n in mk.marcas_por_item(conn).items()}}


@router.get("/exportar", **contrato(ArquivoMarcas))
def exportar(resposta: Response, caso: CasoAtual, conn: Conn, auditar: Audit, _u=PodeEditar) -> dict:
    """Baixa as marcas do caso em arquivo ("Levar marcas"). É dado saindo do caso: fica na auditoria."""
    arquivo = imp.exportar(conn)
    auditar(
        "marcador_exportar",
        caso.slug,
        json.dumps({"marcadores": len(arquivo["marcadores"]), "itens": len(arquivo["itens"])}),
    )
    nome = f"marcacoes-{caso.slug}-{arquivo['gerado_em'][:10]}.json"
    resposta.headers["Content-Disposition"] = f'attachment; filename="{nome}"'
    return arquivo


@router.post("", **contrato(MarcadorSalvo))
def criar(body: NovoMarcador, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        m = mk.criar(conn, body.nome, u["login"], body.cor, body.comentario, body.tecla)
    except (mk.MarcadorInvalido, mk.MarcadorInexistente) as e:
        raise _erro(e) from None
    auditar("marcador_criar", m["nome"], body.model_dump_json(exclude_none=True))
    return m


@router.patch("/{nome}", **contrato(MarcadorSalvo))
def editar(nome: Nome, body: MudarMarcador, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    mudancas = body.model_dump(exclude_unset=True)
    try:
        m, antes = mk.editar(conn, nome, mudancas, u["login"])
    except (mk.MarcadorInvalido, mk.MarcadorInexistente) as e:
        raise _erro(e) from None
    acao = "marcador_renomear" if m["nome"] != nome else "marcador_editar"
    antes = {k: antes[k] for k in mudancas if k in antes}
    auditar(acao, nome, json.dumps({"antes": antes, "depois": mudancas, "itens": m["n"]}, ensure_ascii=False))
    return m


@router.delete("/{nome}", **contrato(MarcadorApagado))
def apagar(nome: Nome, conn: Conn, auditar: Audit, _u=PodeEditar) -> dict:
    try:
        antes = mk.obter(conn, nome)
        n = mk.apagar(conn, nome)
    except mk.MarcadorInexistente as e:
        raise _erro(e) from None
    auditar("marcador_apagar", nome, json.dumps({"cor": antes["cor"], "itens": n}, ensure_ascii=False))
    return {"ok": True, "n": n}


@router.post("/aplicar", **contrato(MarcadoresAplicados))
def aplicar(body: Aplicar, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        ids = mk.aplicar(conn, body.ids, body.marcadores, body.remover, u["login"])
    except mk.MarcadorInvalido as e:
        raise _erro(e) from None
    auditar(
        "marcador_tirar" if body.remover else "marcador_por",
        ",".join(body.marcadores),
        json.dumps({"itens": len(ids), "pedidos": len(body.ids)}),
    )
    return {"ok": True, "ids": ids}


@router.post("/importar/previa", **contrato(PreviaImportarMarcas))
def importar_previa(body: ImportarPrevia, conn: Conn, _u=PodeEditar) -> dict:
    try:
        return imp.previa(conn, body.arquivo)
    except imp.ArquivoInvalido as e:
        raise HTTPException(400, str(e)) from None


@router.post("/importar", **contrato(MarcadoresImportados))
def importar(body: Importar, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        r = imp.aplicar(conn, body.arquivo, {k: v.model_dump() for k, v in body.decisoes.items()}, u["login"])
    except (imp.ArquivoInvalido, mk.MarcadorInvalido) as e:
        raise HTTPException(400, str(e)) from None
    for m in r["marcadores"]:
        if m["marcador"]:
            auditar(
                "marcador_importar",
                m["marcador"],
                json.dumps(
                    {
                        "origem": m["nome"],
                        "acao": m["acao"],
                        "criado": m["criado"],
                        "itens": len(m["ids"]),
                        "pacote": str(body.arquivo.get("pacote") or ""),
                    },
                    ensure_ascii=False,
                ),
            )
    return r
