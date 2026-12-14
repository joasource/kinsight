"""Controle total do administrador: produtos da análise (IA, síntese, pessoas, vozes, PIX) e o navegador
de dados de qualquer tabela do caso. Consultar exige admin; alterar exige o modo administrador."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import Field

from kinsight.api.deps import CasoAtual, CfgCaso, Conn, Inst, SoAdmin
from kinsight.api.respostas import contrato
from kinsight.api.respostas.controle import (
    ContagensProdutos,
    DecisoesReabertas,
    ItensZerados,
    LinhasApagadas,
    MidiaZerada,
    PaginaDados,
    ResultadoAcao,
    TabelaDados,
    TranscricoesZeradas,
    VideosZerados,
)
from kinsight.api.routes.controle import _ERROS, Acao, Modo, _erro
from kinsight.api.routes.controle_acervo import _executar
from kinsight.controle import dados, produtos, refazer

router = APIRouter(prefix="/api/admin", tags=["controle do admin: dados"])


# ─── Produtos da análise ─────────────────────────────────────────────────────


class Escopo(Acao):
    conversa_id: int | None = Field(default=None, description="Vazio = todo o caso.")


@router.post("/produtos/analise/zerar", **contrato(ItensZerados))
def zerar_analise(body: Escopo, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(produtos.zerar_analise, conn, inst, caso, m, body, body.conversa_id)


class ApagarAnalise(Acao):
    com_resultados: bool = False


@router.post("/produtos/analises/{analise_id}/apagar", **contrato(ItensZerados))
def apagar_analise(analise_id: int, body: ApagarAnalise, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(produtos.apagar_analise, conn, inst, caso, m, body, analise_id, com_resultados=body.com_resultados)


@router.post("/produtos/sintese/zerar", **contrato(ResultadoAcao))
def zerar_sintese(body: Escopo, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(produtos.zerar_sintese, conn, inst, caso, m, body, body.conversa_id)


class ZerarVozes(Acao):
    com_vetores: bool = False


@router.post("/produtos/vozes/zerar", **contrato(ResultadoAcao))
def zerar_vozes(body: ZerarVozes, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(produtos.zerar_vozes, conn, inst, caso, m, body, com_vetores=body.com_vetores)


class ZerarRostos(Acao):
    com_deteccao: bool = False


@router.post("/produtos/rostos/zerar", **contrato(ResultadoAcao))
def zerar_rostos(body: ZerarRostos, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(produtos.zerar_rostos, conn, inst, caso, m, body, com_deteccao=body.com_deteccao)


@router.get("/produtos/contagens", **contrato(ContagensProdutos))
def contagens(conn: Conn, _u=SoAdmin) -> dict:
    return refazer.contagens(conn)


@router.post("/produtos/transcricoes/zerar", **contrato(TranscricoesZeradas))
def zerar_transcricoes(body: Escopo, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.zerar_transcricoes, conn, inst, caso, m, body, body.conversa_id)


class ZerarMidia(Escopo):
    tipos: list[Literal["ocr", "documento", "fala", "descricao"]] = Field(min_length=1)


@router.post("/produtos/midia/zerar", **contrato(MidiaZerada))
def zerar_midia(body: ZerarMidia, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.zerar_midia, conn, inst, caso, m, body, body.tipos, body.conversa_id)


@router.post("/produtos/busca/zerar", **contrato(ItensZerados))
def zerar_busca(body: Escopo, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.zerar_busca, conn, inst, caso, m, body, body.conversa_id)


@router.post("/produtos/identificadores/zerar", **contrato(ItensZerados))
def zerar_identificadores(body: Escopo, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.zerar_identificadores, conn, inst, caso, m, body, body.conversa_id)


@router.post("/produtos/videos/zerar", **contrato(VideosZerados))
def zerar_videos(body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.zerar_videos, conn, inst, caso, m, body)


@router.post("/produtos/identificacao/zerar", **contrato(ItensZerados))
def zerar_identificacao(body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.zerar_identificacao, conn, inst, caso, m, body)


class ZerarRede(Acao):
    com_revisadas: bool = False


@router.post("/produtos/rede/zerar", **contrato(ItensZerados))
def zerar_rede(body: ZerarRede, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.zerar_rede_ia, conn, inst, caso, m, body, com_revisadas=body.com_revisadas)


@router.post("/produtos/perguntas/apagar", **contrato(ItensZerados))
def apagar_perguntas(body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.apagar_perguntas, conn, inst, caso, m, body)


@router.post("/produtos/calibracao/zerar", **contrato(ItensZerados))
def zerar_calibracao(body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(refazer.zerar_calibracao, conn, inst, caso, m, body)


class Reabrir(Acao):
    ids: list[int] | None = None


@router.post("/produtos/decisoes/{tabela}/reabrir", **contrato(DecisoesReabertas))
def reabrir(
    tabela: Literal[
        "entidade_ids",
        "resolucoes",
        "voz_sugestoes",
        "rosto_sugestoes",
        "fatos",
        "fios",
        "rede_relacoes",
        "rede_papeis",
        "glossario",
    ],
    body: Reabrir,
    conn: Conn,
    inst: Inst,
    caso: CasoAtual,
    m: Modo,
) -> dict:
    return _executar(produtos.reabrir_decisoes, conn, inst, caso, m, body, tabela, body.ids)


@router.post("/produtos/pix/importacoes/{importacao_id}/apagar", **contrato(ResultadoAcao))
def apagar_importacao_pix(importacao_id: int, body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(produtos.apagar_importacao_pix, conn, inst, caso, m, body, importacao_id)


# ─── Navegador de dados ──────────────────────────────────────────────────────


@router.get("/dados", **contrato(list[TabelaDados]))
def tabelas(conn: Conn, _u=SoAdmin) -> list[dict]:
    return dados.tabelas(conn)


@router.get("/dados/{tabela}", **contrato(PaginaDados))
def linhas(
    tabela: str,
    conn: Conn,
    _u=SoAdmin,
    campo: str | None = None,
    valor: str | None = None,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> dict:
    try:
        return dados.listar(
            conn, tabela, campo=campo, valor=valor, busca=busca, offset=max(offset, 0), limit=min(max(limit, 1), 1000)
        )
    except _ERROS as e:
        raise _erro(e) from e


class EdicaoLinha(Acao):
    chave: dict[str, Any]
    campos: dict[str, Any] = Field(min_length=1)


@router.patch("/dados/{tabela}", **contrato(ResultadoAcao))
def editar_linha(tabela: str, body: EdicaoLinha, conn: Conn, inst: Inst, caso: CasoAtual, cc: CfgCaso, m: Modo) -> dict:
    return _executar(dados.editar, conn, inst, caso, m, body, tabela, body.chave, body.campos, tz=cc.timezone)


class ApagarLinhas(Acao):
    chaves: list[dict[str, Any]] | None = Field(default=None, max_length=100_000)
    todas_do_filtro: bool = False
    campo: str | None = None
    valor: str | None = None
    busca: str | None = None


@router.post("/dados/{tabela}/apagar", **contrato(LinhasApagadas))
def apagar_linhas(tabela: str, body: ApagarLinhas, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(
        dados.apagar,
        conn,
        inst,
        caso,
        m,
        body,
        tabela,
        chaves=body.chaves,
        todas_do_filtro=body.todas_do_filtro,
        campo=body.campo,
        valor=body.valor,
        busca=body.busca,
    )
