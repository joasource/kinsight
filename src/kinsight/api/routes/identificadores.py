from __future__ import annotations

import json
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from kinsight import identificadores as idf
from kinsight.api.deps import Audit, Conn, PodeEditar, User
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.identificadores import IdentificadoresDoItem, ListaIdentificadores
from kinsight.api.routes.audios import CAMPOS_LISTA, com_anexos, formatar
from kinsight.query import BASE_FROM

router = APIRouter(prefix="/api/identificadores", tags=["identificadores"])


@router.get("", **contrato(ListaIdentificadores))
def listar(
    conn: Conn,
    _u: User,
    tipos: Annotated[str | None, Query(description="Tipos separados por vírgula (padrão: todos)")] = None,
    min_fontes: Annotated[int, Query(ge=1, le=100)] = 1,
    min_conversas: Annotated[int, Query(ge=1, le=10_000)] = 1,
    q: Annotated[str | None, Query(max_length=200)] = None,
    decisao: Literal["confirmado", "descartado", "pendente"] | None = None,
    ligados: bool = False,
    servico: Annotated[bool, Query(description="Inclui os que só aparecem em mensagens de serviço")] = False,
    limite: Annotated[int, Query(ge=1, le=2000)] = idf.LIMITE_LISTA,
) -> dict:
    """Identificadores citados no caso, agrupados pelo valor: em quantos itens, conversas e aparelhos, e a que se
    ligam (conta, conversa, membro de grupo, agenda, chave PIX, pessoa)."""
    lista = [t for t in (tipos or "").split(",") if t in idf.TIPOS]
    r = idf.listar(
        conn,
        tipos=lista or None,
        min_fontes=min_fontes,
        min_conversas=min_conversas,
        q=q,
        decisao=decisao,
        ligados=ligados,
        servico=servico,
        limite=limite,
    )
    return r | {"rotulos": idf.ROTULOS}


@router.get("/item/{audio_id}", **contrato(IdentificadoresDoItem))
def do_item(audio_id: int, conn: Conn, _u: User) -> dict:
    """Os identificadores do item, onde mais aparecem e os outros itens que citam algum deles."""
    if not conn.execute("SELECT 1 FROM audios WHERE id = ?", (audio_id,)).fetchone():
        raise HTTPException(404, "Item não encontrado.")
    r = idf.do_item(conn, audio_id)
    linhas = {
        x["id"]: formatar(x)
        for x in conn.execute(
            f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.id IN (SELECT value FROM json_each(?))",
            (json.dumps(r["itens"]),),
        )
    }
    itens = [linhas[i] | {"marca": r["marcas"][i]} for i in r["itens"] if i in linhas]
    lido = conn.execute("SELECT 1 FROM identificadores_lidos WHERE audio_id = ?", (audio_id,)).fetchone() is not None
    return {
        "lido": lido,
        "identificadores": r["identificadores"],
        "itens": com_anexos(conn, itens),
        "cortado": r["cortado"],
    }


class Decidir(BaseModel):
    tipo: str = Field(max_length=40)
    valor_norm: str = Field(min_length=1, max_length=300)
    decisao: Literal["confirmado", "descartado"] | None  # None: volta a pendente
    nota: str | None = Field(default=None, max_length=1000)


@router.post("/decisao", **contrato(Ok))
def decidir(body: Decidir, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    """Confirma ou descarta o identificador (vale para todas as ocorrências; só os confirmados vão ao relatório)."""
    try:
        idf.decidir(conn, body.tipo, body.valor_norm, body.decisao, body.nota, u["login"])
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    auditar("identificador_decidir", f"{body.tipo}:{body.valor_norm}", json.dumps({"decisao": body.decisao}))
    return {"ok": True}
