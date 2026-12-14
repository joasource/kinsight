"""Rostos: situação do exame, rostos de um anexo, recortes e quadros (JPEGs guardados em midia/rostos do caso),
grupos ("Rosto N"), sugestões de identidade e decisões do analista."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from kinsight import entidades as ent
from kinsight import rostos as rs
from kinsight.api.deps import Conn, PodeEditar, User, client_ip, lista_int
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.rostos import (
    BuscaDetalhe,
    BuscasRostos,
    FiltroRostos,
    FotoEnviada,
    GrupoDetalhe,
    GruposRostos,
    Marcados,
    RostoNoGrupo,
    RostosDoAnexo,
    RostosSituacao,
)
from kinsight.config import get_config
from kinsight.rostos import busca as bs
from kinsight.rostos import filtro as fr
from kinsight.rostos import grupos as gr

router = APIRouter(prefix="/api/rostos", tags=["rostos"])
_CABECALHOS = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}


@router.get("/situacao", **contrato(RostosSituacao))
def situacao(conn: Conn, _u: User) -> dict:
    return rs.situacao(conn)


@router.get("/anexo/{anexo_id}", **contrato(RostosDoAnexo))
def do_anexo(anexo_id: int, conn: Conn, _u: User) -> dict:
    """Rostos achados no arquivo do anexo, com a caixa em fração da imagem (para desenhar sobre ela)."""
    return {"exame": rs.exame_do_anexo(conn, anexo_id), "rostos": rs.do_anexo(conn, anexo_id), "aviso": rs.AVISO}


def _404(e: KeyError) -> HTTPException:
    return HTTPException(404, str(e).strip("'\""))


@router.get("/grupos", **contrato(GruposRostos))
def grupos(conn: Conn, _u: User) -> dict:
    return gr.situacao(conn) | {"itens": gr.listar(conn), "aviso": rs.AVISO}


@router.get("/grupos/{grupo_id}", **contrato(GrupoDetalhe))
def grupo(grupo_id: int, conn: Conn, _u: User) -> dict:
    try:
        return gr.ver(conn, grupo_id)
    except KeyError as e:
        raise _404(e) from e


class Identificacao(BaseModel):
    entidade_id: int | None = None
    sugestao_id: int | None = None
    nova_pessoa: str | None = Field(
        default=None, max_length=200, description="Cadastra esta pessoa (com o telefone da sugestão) e associa."
    )


@router.post("/grupos/{grupo_id}/identificar", **contrato(GrupoDetalhe))
def identificar(grupo_id: int, body: Identificacao, request: Request, conn: Conn, u=PodeEditar) -> dict:
    ip = client_ip(request)
    eid = body.entidade_id
    s = (
        conn.execute(
            "SELECT telefone FROM rosto_sugestoes WHERE id = ? AND grupo_id = ?", (body.sugestao_id, grupo_id)
        ).fetchone()
        if body.sugestao_id
        else None
    )
    tel = s[0] if s else None
    try:
        if eid is None:
            if not body.nova_pessoa:
                raise HTTPException(400, "Escolha uma pessoa ou informe o nome de uma nova.")
            eid = ent.criar(
                conn,
                "pessoa",
                body.nova_pessoa.strip(),
                usuario=u["login"],
                ip=ip,
                descricao="Cadastrada a partir da identificação de um grupo de rostos.",
                ids=[("telefone", tel)] if tel else [],
            )
        elif tel and conn.execute("SELECT 1 FROM entidades WHERE id = ?", (eid,)).fetchone():
            ent.adicionar_id(conn, eid, "telefone", tel, origem="analista", usuario=u["login"], ip=ip)
        gr.identificar(conn, grupo_id, eid, usuario=u["login"], sugestao_id=body.sugestao_id, ip=ip)
    except KeyError as e:
        conn.rollback()
        raise _404(e) from e
    return gr.ver(conn, grupo_id)


@router.post("/grupos/{grupo_id}/desfazer", **contrato(GrupoDetalhe))
def desfazer(grupo_id: int, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        gr.desfazer_identificacao(conn, grupo_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return gr.ver(conn, grupo_id)


class Rotulo(BaseModel):
    rotulo: str = Field(min_length=1, max_length=80)


@router.patch("/grupos/{grupo_id}", **contrato(GrupoDetalhe))
def renomear(grupo_id: int, body: Rotulo, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        gr.renomear(conn, grupo_id, body.rotulo.strip(), usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return gr.ver(conn, grupo_id)


@router.post("/sugestoes/{sugestao_id}/rejeitar", **contrato(Ok))
def rejeitar(sugestao_id: int, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        gr.rejeitar_sugestao(conn, sugestao_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return {"ok": True}


class Fusao(BaseModel):
    origem: int = Field(description="Grupo que deixa de existir; seus rostos passam para este.")


@router.post("/grupos/{grupo_id}/fundir", **contrato(GrupoDetalhe))
def fundir(grupo_id: int, body: Fusao, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        gr.fundir(conn, body.origem, grupo_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return gr.ver(conn, grupo_id)


@router.post("/grupos/{grupo_id}/separar", **contrato(GrupoDetalhe))
def separar(grupo_id: int, request: Request, conn: Conn, u=PodeEditar) -> dict:
    """``grupo_id`` é o grupo fundido que volta a existir."""
    try:
        gr.separar(conn, grupo_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return gr.ver(conn, grupo_id)


Marca = Literal["nao_e_rosto", "irrelevante", "menor"]


class MarcaGrupo(BaseModel):
    marca: Marca


@router.post("/grupos/{grupo_id}/marcar", **contrato(Marcados))
def marcar_grupo(grupo_id: int, body: MarcaGrupo, request: Request, conn: Conn, u=PodeEditar) -> dict:
    """Marca todos os rostos do grupo (ex.: "irrelevante" para um artista de vídeos da internet)."""
    try:
        n = gr.marcar_grupo(conn, grupo_id, body.marca, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    return {"marcados": n}


class NovoGrupo(BaseModel):
    rostos: list[int] = Field(min_length=1, max_length=2000)
    rotulo: str | None = Field(default=None, max_length=80)


@router.post("/grupos", **contrato(GrupoDetalhe))
def novo_grupo(body: NovoGrupo, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        gid = gr.novo_grupo(conn, body.rostos, rotulo=body.rotulo, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        conn.rollback()
        raise _404(e) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return gr.ver(conn, gid)


class Marcacao(BaseModel):
    rostos: list[int] = Field(min_length=1, max_length=2000)
    marca: Marca | None = Field(default=None, description="Vazio: tira a marca.")


@router.post("/marcar", **contrato(Marcados))
def marcar(body: Marcacao, request: Request, conn: Conn, u=PodeEditar) -> dict:
    return {"marcados": gr.marcar(conn, body.rostos, body.marca, usuario=u["login"], ip=client_ip(request))}


class Mover(BaseModel):
    grupo_id: int | None = Field(default=None, description="Vazio: tira o rosto do grupo atual.")


@router.get("/{rosto_id}/grupo", **contrato(RostoNoGrupo))
def do_rosto(rosto_id: int, conn: Conn, _u: User) -> dict:
    return {"grupo": gr.do_rosto(conn, rosto_id)}


@router.post("/{rosto_id}/grupo", **contrato(RostoNoGrupo))
def mover(rosto_id: int, body: Mover, request: Request, conn: Conn, u=PodeEditar) -> dict:
    try:
        if body.grupo_id is None:
            gr.tirar_rosto(conn, rosto_id, usuario=u["login"], ip=client_ip(request))
        else:
            gr.mover_rosto(conn, rosto_id, body.grupo_id, usuario=u["login"], ip=client_ip(request))
    except KeyError as e:
        raise _404(e) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"grupo": gr.do_rosto(conn, rosto_id)}


# ─── Busca por rosto ─────────────────────────────────────────────────────────


def _motor_busca():
    from kinsight.rostos.motor import FaltaModelo

    cfg = get_config()
    try:
        return bs.motor_da_busca(cfg.rostos, cfg.base_dir)
    except FaltaModelo as e:
        raise HTTPException(503, f"Modelos de rosto indisponíveis: {e}") from e
    except ImportError as e:
        raise HTTPException(503, "onnxruntime não instalado (veja kinsight rostos preparar).") from e


@router.post("/busca/foto", **contrato(FotoEnviada))
async def enviar_foto(
    request: Request,
    conn: Conn,
    _u=PodeEditar,
    nome: str | None = Query(default=None, max_length=255, description="Nome do arquivo enviado"),
) -> dict:
    """O corpo é a foto como está no disco (o SHA-256 registrado é o do arquivo). Guarda a foto no caso e devolve
    os rostos achados nela, para escolher qual buscar."""
    dados = await request.body()
    motor = await run_in_threadpool(_motor_busca)
    try:
        return await run_in_threadpool(bs.enviar_foto, conn, motor, dados, nome)
    except bs.ErroBusca as e:
        raise HTTPException(422, str(e)) from e


@router.get("/busca/foto/{sha}/{seq}")
def recorte_enviado(sha: str, seq: int, conn: Conn, _u: User) -> FileResponse:
    p = bs.recorte_enviado(conn, sha, seq)
    if p is None:
        raise HTTPException(404, "Recorte indisponível.")
    return FileResponse(p, media_type="image/jpeg", headers=_CABECALHOS)


class Busca(BaseModel):
    origem: Literal["foto", "rosto", "grupo"]
    sha256: str | None = Field(default=None, description="Foto enviada (origem foto).")
    nome: str | None = Field(default=None, max_length=255)
    seq: int | None = Field(default=None, ge=1, description="Qual rosto da foto, se tiver mais de um.")
    rosto_id: int | None = None
    grupo_id: int | None = None
    incluir_membros: bool = False
    minimo: float | None = Field(default=None, ge=0.1, le=0.99)
    limite: int = Field(default=bs.LIMITE, ge=1, le=2000)
    tipos: list[Literal["imagem", "video", "perfil"]] = Field(default_factory=lambda: list(bs.TIPOS), min_length=1)
    conversas: list[int] = Field(default_factory=list)
    desde: str | None = Field(default=None, max_length=19)
    ate: str | None = Field(default=None, max_length=19)
    incluir_marcados: bool = False
    motivo: str | None = Field(default=None, max_length=2000, description="Por que a busca foi feita (registro).")


@router.post("/busca", **contrato(BuscaDetalhe))
async def buscar(body: Busca, request: Request, conn: Conn, u=PodeEditar) -> dict:
    cfg = get_config().rostos
    f = bs.Filtros(
        minimo=body.minimo,
        limite=body.limite,
        tipos=list(body.tipos),
        conversas=body.conversas,
        desde=body.desde,
        ate=body.ate,
        incluir_marcados=body.incluir_marcados,
    )
    kw = {"usuario": u["login"], "motivo": (body.motivo or "").strip() or None, "ip": client_ip(request)}
    try:
        if body.origem == "foto":
            if not body.sha256:
                raise HTTPException(400, "Envie a foto antes (sha256).")
            motor = await run_in_threadpool(_motor_busca)
            bid = await run_in_threadpool(
                bs.buscar_foto, conn, motor, cfg, body.sha256, body.seq, f, nome=body.nome, **kw
            )
        elif body.origem == "rosto":
            if body.rosto_id is None:
                raise HTTPException(400, "Informe o rosto.")
            bid = bs.buscar_rosto(conn, cfg, body.rosto_id, f, **kw)
        else:
            if body.grupo_id is None:
                raise HTTPException(400, "Informe o grupo.")
            bid = bs.buscar_grupo(conn, cfg, body.grupo_id, f, incluir_membros=body.incluir_membros, **kw)
    except KeyError as e:
        raise _404(e) from e
    except bs.ErroBusca as e:
        raise HTTPException(422, str(e)) from e
    return bs.ver(conn, bid)


class FotoDoFiltro(BaseModel):
    sha256: str = Field(description="Foto já enviada (POST /busca/foto).")
    nome: str | None = Field(default=None, max_length=255)
    seqs: list[int] = Field(min_length=1, max_length=fr.MAX_ROSTOS, description="Rostos da foto escolhidos.")


class NovoFiltro(BaseModel):
    rostos: list[int] = Field(default_factory=list, max_length=fr.MAX_ROSTOS, description="Rostos do caso.")
    foto: FotoDoFiltro | None = None
    minimo: float | None = Field(default=None, ge=0.1, le=0.99)
    motivo: str | None = Field(default=None, max_length=2000, description="Por que a busca foi feita (registro).")


@router.post("/filtro", **contrato(FiltroRostos))
async def criar_filtro(body: NovoFiltro, request: Request, conn: Conn, u=PodeEditar) -> dict:
    """Registra uma busca por rosto escolhido; a Análise filtra por elas (``rostos`` ou ``e_rostos`` = os ids)."""
    cfg = get_config().rostos
    kw = {
        "minimo": body.minimo,
        "usuario": u["login"],
        "motivo": (body.motivo or "").strip() or None,
        "ip": client_ip(request),
    }
    try:
        if body.foto:
            motor = await run_in_threadpool(_motor_busca)
            ft = body.foto
            ids = await run_in_threadpool(
                fr.registrar, conn, cfg, sha=ft.sha256, seqs=ft.seqs, nome=ft.nome, motor=motor, **kw
            )
        else:
            ids = fr.registrar(conn, cfg, rostos=body.rostos, **kw)
    except KeyError as e:
        raise _404(e) from e
    except bs.ErroBusca as e:
        raise HTTPException(422, str(e)) from e
    return fr.referencias(conn, ids)


@router.get("/filtro", **contrato(FiltroRostos))
def ver_filtro(conn: Conn, _u: User, ids: str = Query(max_length=1200)) -> dict:
    """O que o chip do filtro por rosto mostra de cada busca."""
    return fr.referencias(conn, lista_int(ids)[: 2 * fr.MAX_ROSTOS])


@router.get("/buscas", **contrato(BuscasRostos))
def buscas(conn: Conn, _u: User) -> dict:
    return {"itens": bs.listar(conn), "aviso": rs.AVISO}


@router.get("/buscas/{busca_id}", **contrato(BuscaDetalhe))
def ver_busca(busca_id: int, conn: Conn, _u: User) -> dict:
    try:
        return bs.ver(conn, busca_id)
    except KeyError as e:
        raise _404(e) from e


@router.get("/buscas/{busca_id}/{qual}")
def foto_da_busca(busca_id: int, qual: Literal["foto", "recorte"], conn: Conn, _u: User) -> FileResponse:
    """A foto enviada (como está, com o SHA-256 registrado) ou o recorte do rosto buscado."""
    p = bs.caminho(conn, busca_id, qual)
    if p is None:
        raise HTTPException(404, "Imagem indisponível.")
    return FileResponse(p, media_type="image/jpeg" if qual == "recorte" else None, headers=_CABECALHOS)


def _jpeg(conn, rosto_id: int, qual: str) -> FileResponse:
    p = rs.caminho(conn, rosto_id, qual)
    if p is None:
        raise HTTPException(404, "Imagem do rosto indisponível.")
    return FileResponse(p, media_type="image/jpeg", headers=_CABECALHOS)


@router.get("/{rosto_id}/recorte")
def recorte(rosto_id: int, conn: Conn, _u: User) -> FileResponse:
    return _jpeg(conn, rosto_id, "recorte")


@router.get("/{rosto_id}/quadro")
def quadro(rosto_id: int, conn: Conn, _u: User) -> FileResponse:
    """Vídeo: o quadro inteiro em que o rosto aparece melhor."""
    return _jpeg(conn, rosto_id, "quadro")
