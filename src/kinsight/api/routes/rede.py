from __future__ import annotations

import gzip
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

from kinsight import rede as rd
from kinsight.api.deps import Audit, CfgCaso, Conn, Filt, PodeEditar, User
from kinsight.api.respostas import ESTRITO, Ok, contrato
from kinsight.api.respostas.rede import (
    Camada,
    CaminhosRede,
    EstadoIA,
    EstadoVisaoRede,
    IdentidadeRede,
    IntermediariosRede,
    ItensVinculo,
    ListaRedeIA,
    PapelRede,
    Rede,
    RelacaoRede,
    ResumoVisaoRede,
    VisaoRede,
)
from kinsight.rede import ia as ri
from kinsight.rede import intermediarios as rint
from kinsight.rede import saidas as rs
from kinsight.rede import visoes as rv

router = APIRouter(prefix="/api/rede", tags=["rede"])

MaxDireto = Annotated[int, Query(ge=1, le=50, description="Arquivo em até tantas pessoas vira aresta direta")]
Juntar = Annotated[
    str | None,
    Query(
        description="Aparelhos (ids das fontes, separados por vírgula) com as contas num titular só; sem ele, "
        "todos os aparelhos ficam juntos, menos os de ``separar``"
    ),
]
Separar = Annotated[
    str | None, Query(description="Aparelhos (ids das fontes, separados por vírgula) com as contas em nós separados")
]
Contas = Annotated[
    str | None,
    Query(
        description="Estado escolhido de cada conta, ``id:estado`` separados por vírgula (estado: junta, separada ou "
        "oculta); vale sobre o do aparelho. Oculta: os itens da conta ficam fora da rede"
    ),
]


def _ids(nome: str, valor: str | None) -> list[int]:
    try:
        return [int(x) for x in (valor or "").split(",") if x.strip()]
    except ValueError:
        raise HTTPException(422, f"{nome}: ids de fontes separados por vírgula.") from None


def _juntar(conn: sqlite3.Connection, juntar: str | None, separar: str | None = None) -> list[int]:
    """Os aparelhos com as contas juntadas: os de ``juntar``, ou (padrão) todos menos os de ``separar``."""
    if juntar is not None:
        return _ids("juntar", juntar)
    fora = set(_ids("separar", separar))
    return [f for f in rd.aparelhos_separaveis(conn) if f not in fora]


def _contas(contas: str | None) -> dict[int, str]:
    """``12:separada,15:oculta`` → {12: "separada", 15: "oculta"}."""
    saida: dict[int, str] = {}
    for parte in (contas or "").split(","):
        if not parte.strip():
            continue
        cid, _, estado = parte.partition(":")
        if not cid.strip().isdigit() or estado.strip() not in rd.ESTADOS_CONTA:
            raise HTTPException(
                422,
                f"contas: use id:estado separados por vírgula (estado: {', '.join(rd.ESTADOS_CONTA)}).",
            )
        saida[int(cid)] = estado.strip()
    return saida


@router.get("", **contrato(Rede))
def obter(
    request: Request,
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    max_direto: MaxDireto = 3,
    juntar: Juntar = None,
    separar: Separar = None,
    contas: Contas = None,
) -> dict:
    """Rede de vínculos no recorte dos filtros: pessoas, grupos e arquivos, com as arestas por camada."""
    pedido = (conn, cc.timezone, f, max_direto, _juntar(conn, juntar, separar), _contas(contas))
    if ESTRITO:  # nos testes a resposta passa pelo modelo do contrato
        return rd.rede(*pedido)
    corpo = rd.rede_compactada(*pedido)
    if "gzip" not in request.headers.get("accept-encoding", ""):
        return Response(gzip.decompress(corpo), media_type="application/json")
    return Response(
        corpo, media_type="application/json", headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"}
    )


@router.get("/vinculo", **contrato(ItensVinculo))
def vinculo(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    a: str,
    b: str,
    camada: Camada,
    max_direto: MaxDireto = 3,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    juntar: Juntar = None,
    separar: Separar = None,
    contas: Contas = None,
) -> dict:
    """Os itens que sustentam a ligação entre ``a`` e ``b`` na camada (a prova), em ordem de tempo."""
    return rd.itens_do_vinculo(
        conn,
        cc.timezone,
        f,
        a,
        b,
        camada,
        max_direto=max_direto,
        limite=limite,
        offset=offset,
        juntar=_juntar(conn, juntar, separar),
        contas=_contas(contas),
    )


@router.get("/caminho", **contrato(CaminhosRede))
def caminho(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    a: str,
    b: str,
    camadas: Annotated[str | None, Query(description="Camadas separadas por vírgula")] = None,
    max_direto: MaxDireto = 3,
    k: Annotated[int, Query(ge=1, le=6)] = 4,
    juntar: Juntar = None,
    separar: Separar = None,
    contas: Contas = None,
) -> dict:
    """Como ``a`` chega a ``b``: o caminho mais curto e alternativos, com as camadas e a prova de cada passo."""
    lista = [c for c in (camadas or "").split(",") if c] or None
    return rd.caminhos(
        conn,
        cc.timezone,
        f,
        a,
        b,
        lista,
        max_direto=max_direto,
        k=k,
        juntar=_juntar(conn, juntar, separar),
        contas=_contas(contas),
    )


@router.get("/identidade", **contrato(IdentidadeRede))
def identidade(conn: Conn, _u: User, no: str, contas: Contas = None) -> dict:
    """Por que o nó é uma pessoa só: contas, telefones, entidade confirmada, vozes, rostos, Pix e nomes."""
    return rd.identidade(conn, no, _contas(contas))


@router.get("/exportar", response_class=Response)
def exportar(
    conn: Conn,
    cc: CfgCaso,
    f: Filt,
    auditar: Audit,
    formato: Literal["graphml", "csv"],
    visao: Annotated[int | None, Query(description="Visão salva (vale o recorte dela, não os filtros)")] = None,
    camadas: Annotated[str | None, Query(description="Camadas separadas por vírgula")] = None,
    minimo: Annotated[int, Query(ge=1)] = 1,
    foco: Annotated[str | None, Query(description="Rede de uma pessoa: o nó")] = None,
    saltos: Annotated[int, Query(ge=1, le=2)] = 1,
    foco_titular: bool = False,
    comunidade: int | None = None,
    max_direto: MaxDireto = 3,
    juntar: Juntar = None,
    separar: Separar = None,
    contas: Contas = None,
) -> Response:
    """A figura da rede em GraphML (Gephi) ou CSV (zip com nós e ligações, Gephi e i2): o recorte da página ou o
    de uma visão salva."""
    v = None
    if visao is not None:
        v = _achar(rv.obter, conn, visao)
        estado, filtros = v["estado"], None
    else:
        lista = [c for c in (camadas or "").split(",") if c in rd.CAMADAS]
        estado = {
            "camadas": lista or list(rs.CAMADAS_PADRAO),
            "minimo": minimo,
            "foco": {"no": foco, "saltos": saltos, "titular": foco_titular} if foco else None,
            "comunidade": comunidade,
            "juntar": _juntar(conn, juntar, separar),
            "contas": _contas(contas),
        }
        filtros = f
    dados, nome, mime = rs.exportar(
        conn, cc.timezone, formato, estado, f=filtros, caso=cc.nome, visao=v, max_direto=max_direto
    )
    auditar("exportar", nome, f"rede de vínculos{f' · visão #{visao}' if visao else ''}")
    return Response(dados, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{nome}"'})


# ─── Visões salvas ───────────────────────────────────────────────────────────


class NovaVisao(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    descricao: str | None = Field(None, max_length=2000)
    estado: EstadoVisaoRede
    posicoes: dict[str, list[float]] | None = None


class AlteraVisao(BaseModel):
    nome: str | None = Field(None, min_length=1, max_length=120)
    descricao: str | None = Field(None, max_length=2000)
    estado: EstadoVisaoRede | None = None
    posicoes: dict[str, list[float]] | None = None


def _achar(f, *args, **kw):
    try:
        return f(*args, **kw)
    except rv.VisaoNaoEncontrada:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Visão não encontrada.") from None


@router.get("/visoes", **contrato(list[ResumoVisaoRede]))
def visoes(conn: Conn, _u: User) -> list[dict]:
    """As visões salvas da rede do caso, a mais recente primeiro (sem as posições)."""
    return rv.listar(conn)


@router.get("/visoes/{visao_id}", **contrato(VisaoRede))
def visao(visao_id: int, conn: Conn, _u: User) -> dict:
    """Uma visão salva, com as posições dos nós."""
    return _achar(rv.obter, conn, visao_id)


@router.post("/visoes", **contrato(VisaoRede))
def salvar_visao(body: NovaVisao, conn: Conn, u=PodeEditar) -> dict:
    """Salva o recorte e a posição dos nós da rede como uma visão."""
    estado = body.estado.model_dump()
    return rv.criar(conn, body.nome, estado, body.posicoes, body.descricao, u["login"])


@router.patch("/visoes/{visao_id}", **contrato(VisaoRede))
def alterar_visao(visao_id: int, body: AlteraVisao, conn: Conn, _u=PodeEditar) -> dict:
    """Renomeia a visão ou troca o recorte e as posições (o que vier no corpo)."""
    estado = body.estado.model_dump() if body.estado else None
    return _achar(
        rv.alterar, conn, visao_id, nome=body.nome, descricao=body.descricao, estado=estado, posicoes=body.posicoes
    )


@router.delete("/visoes/{visao_id}", **contrato(Ok))
def apagar_visao(visao_id: int, conn: Conn, _u=PodeEditar) -> dict:
    """Apaga a visão salva (o material do caso não muda)."""
    _achar(rv.apagar, conn, visao_id)
    return {"ok": True}


# ─── IA na rede (sugestão): relacionamento de um par e papel provável ───────


def _perfil(cc):
    """O perfil de LLM do caso, para prever as chamadas (None se não houver um válido)."""
    from kinsight.config import get_config
    from kinsight.llm.provedores import perfil_por_nome

    try:
        return perfil_por_nome(get_config(), cc.llm_perfil)[1]
    except ValueError:
        return None


class RevisaRelacao(BaseModel):
    a: str
    b: str
    estado: EstadoIA
    nota: str | None = Field(None, max_length=4000)


class RevisaPapel(BaseModel):
    no: str
    estado: EstadoIA
    nota: str | None = Field(None, max_length=4000)


@router.get("/ia", **contrato(ListaRedeIA))
def ia_lista(conn: Conn, cc: CfgCaso, _u: User) -> dict:
    """Os relacionamentos e papéis já sugeridos pela IA, com o estado e se o material mudou desde então."""
    return ri.listar(conn, cc.timezone)


@router.get("/relacao", **contrato(RelacaoRede))
def relacao(conn: Conn, cc: CfgCaso, _u: User, a: str, b: str, contas: Contas = None) -> dict:
    """O relacionamento de ``a`` e ``b`` descrito pela IA (ou None) e o material que ela leria agora."""
    try:
        r = ri.montar_rede(conn, cc.timezone, a, b, contas=_contas(contas))
        return ri.ver_relacao(conn, r, a, b, _perfil(cc))
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None


@router.patch("/relacao", **contrato(Ok))
def revisar_relacao(body: RevisaRelacao, conn: Conn, u=PodeEditar) -> dict:
    """Confirma, descarta ou volta a sugestão do relacionamento (com nota). Sem auditoria: escolha de análise."""
    try:
        ri.revisar(
            conn,
            "rede_relacoes",
            dict(zip(("a", "b"), ri.par(body.a, body.b), strict=True)),
            body.estado,
            body.nota,
            u["login"],
        )
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    except KeyError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.args[0]) from None
    return {"ok": True}


@router.get("/papel", **contrato(PapelRede))
def papel(conn: Conn, cc: CfgCaso, _u: User, no: str, contas: Contas = None) -> dict:
    """O papel provável da pessoa sugerido pela IA (ou None), as métricas e as evidências que ela leria agora."""
    return ri.ver_papel(conn, ri.montar_rede(conn, cc.timezone, no, contas=_contas(contas)), no, _perfil(cc))


@router.patch("/papel", **contrato(Ok))
def revisar_papel(body: RevisaPapel, conn: Conn, u=PodeEditar) -> dict:
    """Confirma, descarta ou volta a sugestão do papel (com nota). Sem auditoria: escolha de análise."""
    try:
        ri.revisar(conn, "rede_papeis", {"no": body.no}, body.estado, body.nota, u["login"])
    except KeyError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.args[0]) from None
    return {"ok": True}


class RevisaIntermediario(BaseModel):
    no: str
    estado: EstadoIA
    nota: str | None = Field(None, max_length=4000)


@router.get("/intermediarios", **contrato(IntermediariosRede))
def intermediarios(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    max_direto: MaxDireto = 3,
    juntar: Juntar = None,
    separar: Separar = None,
    contas: Contas = None,
) -> dict:
    """Quem liga blocos, aparelhos ou pessoas que não se falam, por regra (com o motivo), e a decisão do analista."""
    g = rd.rede(conn, cc.timezone, f, max_direto, _juntar(conn, juntar, separar), _contas(contas))
    return rint.listar(conn, g)


@router.patch("/intermediarios", **contrato(Ok))
def revisar_intermediario(
    body: RevisaIntermediario,
    conn: Conn,
    cc: CfgCaso,
    f: Filt,
    u=PodeEditar,
    max_direto: MaxDireto = 3,
    juntar: Juntar = None,
    separar: Separar = None,
    contas: Contas = None,
) -> dict:
    """Confirma, descarta ou volta a sugestão (com nota). Sem auditoria: escolha de análise."""
    g = rd.rede(conn, cc.timezone, f, max_direto, _juntar(conn, juntar, separar), _contas(contas))
    try:
        rint.revisar(conn, g, body.no, body.estado, body.nota, u["login"])
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    except KeyError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.args[0]) from None
    return {"ok": True}
