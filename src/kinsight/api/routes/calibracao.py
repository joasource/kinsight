"""Calibração da IA: amostra de referência (rotulagem às cegas), relatório, experimentos e glossário do caso."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from kinsight.api.deps import Audit, CfgCaso, Conn, PodeEditar, SoAdmin, User
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.calibracao import (
    AmostraRef,
    ExemploTermo,
    ExperimentoRef,
    Glossario,
    ParaRotular,
    RelatorioRef,
    RotuloSalvo,
    TermoGlossario,
    VizinhosRef,
)
from kinsight.calibracao_ia import amostra as am
from kinsight.calibracao_ia import experimento as ex
from kinsight.calibracao_ia import glossario as gl

router = APIRouter(prefix="/api/calibracao", tags=["calibracao"])


def _404(e: LookupError) -> HTTPException:
    return HTTPException(404, str(e).strip("'\""))


# ─── Amostra de referência ───────────────────────────────────────────────────


@router.get("/amostras", **contrato(list[AmostraRef]))
def amostras(conn: Conn, _u: User) -> list[dict]:
    return am.listar(conn)


class NovaAmostra(BaseModel):
    n: int = Field(default=am.N_PADRAO, ge=8, le=1000)
    max_por_conversa: int = Field(default=am.MAX_POR_CONVERSA, ge=1, le=200)


@router.post("/amostras", **contrato(AmostraRef))
def sortear(body: NovaAmostra, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        aid = am.sortear(conn, body.n, max_por_conversa=body.max_por_conversa, usuario=u["login"])
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    auditar("calibracao_amostra", f"amostra #{aid}", body.model_dump_json())
    return next(a for a in am.listar(conn) if a["id"] == aid)


@router.delete("/amostras/{amostra_id}", **contrato(Ok))
def apagar_amostra(amostra_id: int, conn: Conn, auditar: Audit, _u=SoAdmin) -> dict:
    """Apaga a amostra, os rótulos e os experimentos (as revisões gravadas pelos rótulos ficam)."""
    try:
        am.amostra(conn, amostra_id)
    except LookupError as e:
        raise _404(e) from e
    n = conn.execute(
        "SELECT count(*) FROM ref_itens WHERE amostra_id = ? AND relevancia IS NOT NULL", (amostra_id,)
    ).fetchone()[0]
    conn.execute("DELETE FROM ref_amostras WHERE id = ?", (amostra_id,))
    conn.commit()
    auditar("calibracao_amostra_apagar", f"amostra #{amostra_id}", f"{n} rótulos")
    return {"ok": True}


@router.get("/amostras/{amostra_id}/item", **contrato(ParaRotular | None))
def item(amostra_id: int, conn: Conn, _u: User, ordem: int | None = None, contexto: int = 6) -> dict | None:
    """Item para rotular, sem a nota da IA (``ordem`` vazio: o próximo pendente; null: acabou)."""
    try:
        am.amostra(conn, amostra_id)
    except LookupError as e:
        raise _404(e) from e
    return am.item(conn, amostra_id, ordem=ordem, contexto=max(0, min(contexto, 40)))


@router.get("/itens/{audio_id}/vizinhos", **contrato(VizinhosRef))
def vizinhos(audio_id: int, conn: Conn, _u: User, antes: int = 15, depois: int = 15) -> dict:
    """Mais contexto da conversa em volta do item (até 100 de cada lado)."""
    return am.vizinhos(conn, audio_id, max(0, min(antes, 100)), max(0, min(depois, 100)))


class Rotulo(BaseModel):
    relevancia: int | None = Field(default=None, ge=0, le=3)
    incerto: bool = False
    nota: str | None = Field(default=None, max_length=2000)


@router.put("/amostras/{amostra_id}/itens/{audio_id}", **contrato(RotuloSalvo))
def rotular(amostra_id: int, audio_id: int, body: Rotulo, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        r = am.rotular(
            conn,
            amostra_id,
            audio_id,
            relevancia=body.relevancia,
            incerto=body.incerto,
            nota=body.nota,
            usuario=u["login"],
        )
    except LookupError as e:
        raise _404(e) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    auditar(
        "calibracao_rotulo",
        str(audio_id),
        json.dumps(
            {"amostra": amostra_id, "relevancia": body.relevancia, "incerto": body.incerto, "revisao": r["revisao"]},
            ensure_ascii=False,
        ),
    )
    return r


@router.get("/amostras/{amostra_id}/relatorio", **contrato(RelatorioRef))
def relatorio(amostra_id: int, conn: Conn, _u: User) -> dict:
    try:
        return am.relatorio(conn, amostra_id)
    except LookupError as e:
        raise _404(e) from e


# ─── Experimentos ────────────────────────────────────────────────────────────


@router.get("/experimentos", **contrato(list[ExperimentoRef]))
def experimentos(conn: Conn, _u: User, amostra: int | None = None) -> list[dict]:
    return ex.listar(conn, amostra)


@router.get("/experimentos/{experimento_id}", **contrato(ExperimentoRef))
def experimento(experimento_id: int, conn: Conn, _u: User) -> dict:
    """Resultado (recalculado com os rótulos atuais) e os itens cuja nota mudou, com o texto."""
    e = next((x for x in ex.listar(conn) if x["id"] == experimento_id), None)
    if e is None:
        raise HTTPException(404, "Experimento não encontrado.")
    r = ex.resultado(conn, experimento_id)
    ids = [m["audio_id"] for m in r["mudaram"]]
    if ids:
        rows = conn.execute(
            f"SELECT {am._COLS} FROM audios a WHERE a.id IN ({','.join('?' * len(ids))})", ids
        ).fetchall()
        convs = {row["id"]: row["conversa_id"] for row in rows}
        desc = am._descrever(conn, rows)
        for m in r["mudaram"]:
            d = desc.get(m["audio_id"], {})
            m |= {
                "conversa_id": convs.get(m["audio_id"]),
                "texto": (d.get("texto") or "")[:600],
                "tipo": d.get("tipo"),
                "de": d.get("de"),
                "ts": d.get("ts"),
            }
    return e | {"atual": r}


# ─── Glossário ───────────────────────────────────────────────────────────────


@router.get("/glossario", **contrato(Glossario))
def glossario(conn: Conn, cc: CfgCaso, _u: User, estado: str | None = None) -> dict:
    pessoas = [
        {"termo": t.termo, "tipo": t.tipo, "significado": t.significado}
        for t in gl.carregar(conn)
        if t.origem == "pessoas"
    ]
    contagem = dict(conn.execute("SELECT estado, count(*) FROM glossario GROUP BY estado").fetchall())
    return {
        "termos": gl.listar(conn, estado),
        "pessoas": pessoas,
        "contagem": contagem,
        "na_analise": cc.glossario_na_analise,
        "na_transcricao": cc.glossario_na_transcricao,
        "assinatura": gl.assinatura(gl.carregar(conn)),
    }


class Termo(BaseModel):
    termo: str | None = Field(default=None, max_length=120)
    tipo: str | None = Field(default=None, max_length=20)
    significado: str | None = Field(default=None, max_length=300)
    variantes: list[str] | None = Field(default=None, max_length=20)
    entidade_id: int | None = None
    limpar_entidade: bool = False
    estado: str | None = Field(default=None, max_length=20)


@router.post("/glossario", **contrato(TermoGlossario))
def criar_termo(body: Termo, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        t = gl.salvar(conn, **body.model_dump(exclude={"limpar_entidade"}), usuario=u["login"])
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    auditar("glossario_criar", t["termo"], body.model_dump_json(exclude_none=True))
    return t


@router.put("/glossario/{termo_id}", **contrato(TermoGlossario))
def alterar_termo(termo_id: int, body: Termo, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        t = gl.salvar(conn, termo_id=termo_id, **body.model_dump(exclude_unset=True), usuario=u["login"])
    except LookupError as e:
        raise _404(e) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    auditar("glossario_alterar", t["termo"], body.model_dump_json(exclude_unset=True))
    return t


@router.delete("/glossario/{termo_id}", **contrato(Ok))
def apagar_termo(termo_id: int, conn: Conn, auditar: Audit, _u=PodeEditar) -> dict:
    r = conn.execute("SELECT termo FROM glossario WHERE id = ?", (termo_id,)).fetchone()
    if r is None:
        raise HTTPException(404, "Termo não encontrado.")
    gl.apagar(conn, termo_id)
    auditar("glossario_apagar", r["termo"])
    return {"ok": True}


@router.get("/glossario/{termo_id}/exemplos", **contrato(list[ExemploTermo]))
def exemplos(termo_id: int, conn: Conn, _u: User) -> list[dict]:
    try:
        return gl.exemplos(conn, termo_id, limite=3)
    except LookupError as e:
        raise _404(e) from e
