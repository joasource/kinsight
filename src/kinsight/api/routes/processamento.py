"""Central de processamento: situação das etapas do caso e tarefas que completam o que falta (ou refazem tudo)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from kinsight import tarefas
from kinsight.api.deps import Acesso, CasoAtual, Cfg, Conn, Inst, User, client_ip, lista_int
from kinsight.api.respostas import contrato
from kinsight.api.respostas.processamento import SituacaoEtapas
from kinsight.api.respostas.tarefas import Tarefa

router = APIRouter(prefix="/api/processamento", tags=["processamento"])

Etapa = Literal["transcricao", "midia", "descricao", "classificacao", "sintese"]


@router.get("", **contrato(SituacaoEtapas))
def situacao(
    conn: Conn,
    cfg: Cfg,
    _u: User,
    conversa: int | None = None,
    fontes: Annotated[str | None, Query(max_length=2000, description="IDs das fontes, separados por vírgula")] = None,
    promocoes: bool = False,
    atividade: bool = False,
    google_fotos: bool = False,
) -> dict:
    """Situação no caso todo (com a de cada fonte, se houver mais de uma), numa conversa ou só nas fontes escolhidas."""
    from kinsight.processamento import situacao as sit

    return sit(
        conn,
        cfg,
        conversas=[conversa] if conversa else None,
        fontes=lista_int(fontes),
        promocoes=promocoes,
        atividade=atividade,
        google_fotos=google_fotos,
    )


class Lancamento(BaseModel):
    # Campo desconhecido é recusado: uma aba aberta antes da atualização mandava ``fonte``, e ignorá-lo faria o
    # "Refazer" de uma fonte valer para o caso todo.
    model_config = ConfigDict(extra="forbid")

    etapas: list[Etapa] = Field(min_length=1)
    conversa: int | None = None
    fontes: list[int] = Field(default_factory=list, max_length=500)  # vazio: todas; senão só os itens delas
    perfil: str | None = None
    paralelo: int | None = Field(default=None, ge=1, le=64)  # conversas ao mesmo tempo na classificação
    refazer: bool = False  # todos os elegíveis, sobrescrevendo o resultado anterior
    promocoes: bool = False  # classificar também Promoções e Social do Gmail
    atividade: bool = False  # classificar também navegação, apps e vídeos da Minha Atividade
    google_fotos: bool = False  # incluir o Google Fotos (texto, descrição e classificação)


@router.post("/lancar", **contrato(list[Tarefa]))
def lancar(
    body: Lancamento, request: Request, caso: CasoAtual, conn: Conn, inst: Inst, cfg: Cfg, u: User, acesso: Acesso
) -> list[dict]:
    """Põe na fila o que falta nas etapas pedidas: itens (transcrição, texto, descrição, classificação) numa
    tarefa "Processar itens" e, se pedido, os dossiês pendentes/desatualizados numa tarefa de síntese, depois.
    ``refazer``: todos os elegíveis, sobrescrevendo; a classificação vira uma análise completa sem reaproveitar
    respostas (cada conversa lida em ordem) e a síntese redige todos os dossiês."""
    from kinsight.processamento import conversas_das_fontes, itens_da_etapa
    from kinsight.processamento import situacao as sit

    if acesso != "escrita":
        raise HTTPException(403, "Sem permissão para esta operação.")
    conversas = [body.conversa] if body.conversa else None
    criadas: list[dict] = []

    def criar(operacao: str, parametros: dict) -> None:
        criadas.append(
            tarefas.criar(
                inst, caso, conn, operacao, parametros, usuario=u["login"], origem="web", ip=client_ip(request)
            )
        )

    try:
        de_itens = [e for e in body.etapas if e != "sintese" and not (body.refazer and e == "classificacao")]
        if de_itens:
            itens, passos = itens_da_etapa(
                conn,
                cfg,
                de_itens,
                conversas=conversas,
                fontes=body.fontes,
                refazer=body.refazer,
                promocoes=body.promocoes,
                atividade=body.atividade,
                google_fotos=body.google_fotos,
            )
            if itens:
                criar(
                    "processar_itens",
                    {
                        "itens": itens,
                        "passos": passos,
                        "refazer": body.refazer,
                        "perfil": body.perfil,
                        "perfil_visao": body.perfil,
                        "paralelo": body.paralelo,
                    },
                )
        if body.refazer and "classificacao" in body.etapas:
            # Cada conversa é de uma fonte só: refazer em fontes escolhidas é a análise completa das conversas delas.
            alvo = conversas or (conversas_das_fontes(conn, body.fontes, body.google_fotos) if body.fontes else [])
            if alvo or not body.fontes:
                criar(
                    "analise_llm",
                    {
                        "perfil": body.perfil,
                        "conversas": alvo,
                        "reanalisar": True,
                        "paralelo": body.paralelo,
                        "incluir_promocoes": body.promocoes,
                        "incluir_atividade": body.atividade,
                        "incluir_google_fotos": body.google_fotos,
                    },
                )
        if "sintese" in body.etapas:
            si = sit(conn, cfg, conversas=conversas, fontes=body.fontes, ids=True, por_fonte=False)["sintese"]
            convs = si["todas_ids" if body.refazer else "conversas_ids"]
            if convs:
                criar("sintese", {"conversas": convs, "temas": False, "perfil": body.perfil, "refazer": body.refazer})
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    if not criadas:
        raise HTTPException(400, "Nada falta nas etapas escolhidas.")
    desp = getattr(request.app.state, "despachante", None)
    if desp:
        desp.acordar()
    return criadas
