"""Central de processamento: situação das etapas do caso e tarefas que completam o que falta (ou refazem tudo)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from kinsight import tarefas
from kinsight.api.deps import Acesso, CasoAtual, Cfg, CfgCaso, Conn, Inst, User, client_ip, lista_int
from kinsight.api.respostas import contrato
from kinsight.api.respostas.processamento import Andamento, Requisito, SituacaoEtapas
from kinsight.api.respostas.tarefas import Tarefa

router = APIRouter(prefix="/api/processamento", tags=["processamento"])

Etapa = Literal[
    "transcricao", "midia", "descricao", "classificacao", "rostos", "vozes", "identificadores", "busca", "sintese"
]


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


@router.get("/requisitos", **contrato(list[Requisito]))
def requisitos(cfg: Cfg, cc: CfgCaso, _u: User) -> list[dict]:
    """Ollama, modelo da busca, Whisper, rostos e GPU: o que falta na máquina e o comando que resolve. Só lista os
    modelos do Ollama (não carrega nenhum); o perfil remoto do caso não é consultado."""
    from kinsight.requisitos import requisitos as req

    return req(cfg, cc.llm_perfil)


@router.get("/andamento", **contrato(Andamento))
def andamento(conn: Conn, inst: Inst, caso: CasoAtual, cfg: Cfg, _u: User) -> dict:
    """Última execução e ritmo de cada etapa, e as etapas que cada tarefa ativa do caso atende."""
    from kinsight.andamento import andamento as and_

    ativas = [
        dict(r)
        for r in inst.execute(
            "SELECT id, operacao, parametros FROM tarefas WHERE caso_id = ? AND estado IN ('fila', 'executando') "
            "ORDER BY id",
            (caso.id,),
        )
    ]
    return and_(conn, inst, caso.id, cfg, ativas)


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
    google_fotos: bool = False  # incluir o Google Fotos (texto, descrição, classificação e rostos)


@router.post("/lancar", **contrato(list[Tarefa]))
def lancar(
    body: Lancamento, request: Request, caso: CasoAtual, conn: Conn, inst: Inst, cfg: Cfg, u: User, acesso: Acesso
) -> list[dict]:
    """Põe na fila o que falta nas etapas pedidas: itens (transcrição, texto, descrição, classificação) numa
    tarefa "Processar itens"; rostos, vozes, identificadores e busca, cada uma na sua tarefa, depois; e, se pedido,
    os dossiês pendentes/desatualizados numa tarefa de síntese, por último (as tarefas do caso rodam na ordem da
    fila). ``refazer``: todos os elegíveis, sobrescrevendo; a classificação vira uma análise completa sem
    reaproveitar respostas (cada conversa lida em ordem), a síntese redige todos os dossiês e os rostos examinam de
    novo só os que deram erro."""
    from kinsight.processamento import ETAPAS_TAREFA, conversas_das_fontes, itens_da_etapa, tarefas_das_etapas
    from kinsight.processamento import situacao as sit

    if acesso != "escrita":
        raise HTTPException(403, "Sem permissão para esta operação.")
    das_tarefas = [e for e in body.etapas if e in ETAPAS_TAREFA]
    if body.conversa and das_tarefas:
        # Rodam no caso todo ou por fonte; numa conversa, rodariam no caso todo sem ninguém perceber.
        raise HTTPException(400, "Busca, vozes, rostos e identificadores não rodam numa conversa só.")
    conversas = [body.conversa] if body.conversa else None
    criadas: list[dict] = []

    def criar(operacao: str, parametros: dict) -> None:
        criadas.append(
            tarefas.criar(
                inst, caso, conn, operacao, parametros, usuario=u["login"], origem="web", ip=client_ip(request)
            )
        )

    try:
        # Antes de pôr qualquer coisa na fila: uma recusa (busca por fonte com o índice a refazer) não deixa a
        # sequência pela metade.
        extras = tarefas_das_etapas(
            conn, cfg, das_tarefas, fontes=body.fontes, refazer=body.refazer, google_fotos=body.google_fotos
        )
        de_itens = [
            e
            for e in body.etapas
            if e != "sintese" and e not in ETAPAS_TAREFA and not (body.refazer and e == "classificacao")
        ]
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
        for operacao, parametros in extras:
            criar(operacao, parametros)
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
