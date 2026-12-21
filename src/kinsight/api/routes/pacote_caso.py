"""Pacote do caso (.zip): exportar o caso inteiro e importar num caso novo; mover o caso para outra pasta.

Pelo identificador do caso na rota (não pelo caso aberto na interface), para exportar qualquer caso
da lista. Gerar, baixar e importar exigem o modo administrador; o motivo fica na auditoria do caso.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from kinsight import tarefas
from kinsight.api.deps import Cfg, Inst, SoAdmin
from kinsight.api.respostas import contrato
from kinsight.api.respostas.pacote_caso import PacoteImportado, PacotesCaso, PreviaMoverCaso, PreviaPacoteCaso
from kinsight.api.respostas.tarefas import Tarefa
from kinsight.api.routes.casos import _resumo
from kinsight.api.routes.controle import Modo
from kinsight.casos import (
    CasoErro,
    abrir_caso,
    criar_caso_para_pacote,
    descartar_caso_novo,
    ler_config,
    obter_caso,
    pastas_saida,
)
from kinsight.db import audit
from kinsight.export import achar_em, listar_em
from kinsight.export import pacote_caso as pc
from kinsight.mover_caso import destino_de
from kinsight.mover_caso import previa as previa_mover
from kinsight.tarefas.base import operacao

router = APIRouter(prefix="/api/admin/instancia", tags=["pacote do caso"])


def _caso(inst, slug: str):
    try:
        return obter_caso(inst, slug)
    except CasoErro as e:
        raise HTTPException(404, str(e)) from e


def _abrir(caso):
    try:
        return abrir_caso(caso)
    except CasoErro as e:
        raise HTTPException(503, str(e)) from e


def _acordar(request: Request) -> None:
    if desp := getattr(request.app.state, "despachante", None):
        desp.acordar()


class Opcoes(BaseModel):
    externos: bool = True
    exports: bool = True
    backups: bool = False
    indices: bool = True


class GerarPacote(Opcoes):
    motivo: str | None = Field(default=None, max_length=500, description="Vazio = motivo da sessão.")
    destino: str | None = Field(
        default=None,
        max_length=1000,
        description=(
            "Pasta (no servidor) onde gravar o .zip e o .sha256. "
            "Vazio: exports/pacotes-caso/ (ou pasta de saída do caso)."
        ),
    )


@router.post("/casos/{slug}/pacote/previa", **contrato(PreviaPacoteCaso))
def previa(slug: str, body: Opcoes, inst: Inst, _u=SoAdmin) -> dict:
    caso = _caso(inst, slug)
    conn = _abrir(caso)
    try:
        return pc.previa(conn, caso.pasta, **body.model_dump())
    finally:
        conn.close()


@router.post("/casos/{slug}/pacote", **contrato(Tarefa))
def gerar(slug: str, body: GerarPacote, request: Request, inst: Inst, m: Modo) -> dict:
    caso = _caso(inst, slug)
    conn = _abrir(caso)
    try:
        t = tarefas.criar(
            inst,
            caso,
            conn,
            "empacotar_caso",
            body.model_dump(exclude={"motivo"}) | {"motivo": m.motivo(body.motivo)},
            usuario=m.login,
            origem="web",
            ip=m.ip,
        )
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    finally:
        conn.close()
    _acordar(request)
    return t


class Mover(BaseModel):
    pasta_mae: str | None = Field(
        default=None, description="Pasta onde recriar a pasta do caso, com o mesmo nome (vazio: data/casos)."
    )


class MoverCaso(Mover):
    apagar_antiga: bool = False
    motivo: str | None = Field(default=None, max_length=500, description="Vazio = motivo da sessão.")


def _destino(cfg, caso, pasta_mae: str | None) -> Path:
    if not pasta_mae:
        cfg.dir_casos.mkdir(parents=True, exist_ok=True)
    try:
        return destino_de(caso, pasta_mae or cfg.dir_casos)
    except CasoErro as e:
        raise HTTPException(400, str(e)) from e


@router.post("/casos/{slug}/mover/previa", **contrato(PreviaMoverCaso))
def previa_mudanca(slug: str, body: Mover, cfg: Cfg, inst: Inst, _u=SoAdmin) -> dict:
    caso = _caso(inst, slug)
    return previa_mover(inst, caso, _destino(cfg, caso, body.pasta_mae))


@router.post("/casos/{slug}/mover", **contrato(Tarefa))
def mover(slug: str, body: MoverCaso, request: Request, cfg: Cfg, inst: Inst, m: Modo) -> dict:
    caso = _caso(inst, slug)
    destino = _destino(cfg, caso, body.pasta_mae)
    if problemas := previa_mover(inst, caso, destino)["problemas"]:
        raise HTTPException(400, " ".join(problemas))
    conn = _abrir(caso)
    try:
        t = tarefas.criar(
            inst,
            caso,
            conn,
            "mover_caso",
            {"pasta_mae": str(destino.parent), "apagar_antiga": body.apagar_antiga, "motivo": m.motivo(body.motivo)},
            usuario=m.login,
            origem="web",
            ip=m.ip,
        )
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    finally:
        conn.close()
    _acordar(request)
    return t


def _pastas(caso) -> list[Path]:
    conn = _abrir(caso)
    try:
        return pastas_saida(caso, ler_config(conn, caso.nome))
    finally:
        conn.close()


@router.get("/casos/{slug}/pacotes", **contrato(PacotesCaso))
def listar(slug: str, inst: Inst, _u=SoAdmin) -> dict:
    return {"itens": listar_em(_pastas(_caso(inst, slug)), pc.listar)}


@router.get("/casos/{slug}/pacotes/{nome}")
def baixar(slug: str, nome: str, inst: Inst, m: Modo) -> FileResponse:
    caso = _caso(inst, slug)
    try:
        arq = achar_em(_pastas(caso), lambda base: pc.arquivo_pacote(base, nome))
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    conn = _abrir(caso)
    try:
        audit(conn, m.login, "baixar_pacote_caso", nome, f"motivo: {m.motivo(None)}", m.ip)
    finally:
        conn.close()
    return FileResponse(arq, filename=nome, media_type="application/zip")


@router.get("/casos/{slug}/tarefas/{tid}", **contrato(Tarefa))
def tarefa(slug: str, tid: int, inst: Inst, _u=SoAdmin) -> dict:
    """Andamento de uma tarefa de pacote de qualquer caso (a tela de casos não depende do caso aberto)."""
    caso = _caso(inst, slug)
    t = inst.execute("SELECT * FROM tarefas WHERE id = ? AND caso_id = ?", (tid, caso.id)).fetchone()
    if t is None or not operacao(t["operacao"]).interna:
        raise HTTPException(404, "Tarefa não encontrada.")
    d = tarefas.publica(t)
    d["eventos"] = [
        dict(r)
        for r in inst.execute(
            "SELECT id, ts, nivel, mensagem FROM tarefa_eventos WHERE tarefa_id = ? ORDER BY id", (tid,)
        )
    ]
    return d


class ImportarPacote(BaseModel):
    arquivo: str = Field(min_length=1)
    pasta_mae: str | None = Field(default=None, description="Pasta onde criar a pasta do caso (padrão: data/casos).")
    motivo: str | None = Field(default=None, max_length=500, description="Vazio = motivo da sessão.")
    pasta_zips: str | None = Field(
        default=None, description="Onde estão, neste computador, os zips do retorno da Apple (não vão no pacote)."
    )


@router.post("/casos/importar-pacote", **contrato(PacoteImportado))
def importar(body: ImportarPacote, request: Request, cfg: Cfg, inst: Inst, m: Modo) -> dict:
    arquivo = str(Path(body.arquivo).expanduser())
    try:
        caso = criar_caso_para_pacote(
            cfg, inst, arquivo, pasta_mae=Path(body.pasta_mae) if body.pasta_mae else None, usuario=m.login, ip=m.ip
        )
    except (CasoErro, ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst,
            caso,
            conn,
            "importar_pacote_caso",
            {"arquivo": arquivo, "motivo": m.motivo(body.motivo), "pasta_zips": body.pasta_zips or None},
            usuario=m.login,
            origem="web",
            ip=m.ip,
        )
    except (ValueError, OSError) as e:
        conn.close()
        descartar_caso_novo(inst, caso)
        raise HTTPException(400, str(e)) from e
    conn.close()
    _acordar(request)
    return {"caso": _resumo(caso) | {"acesso": "escrita"}, "tarefa": t}
