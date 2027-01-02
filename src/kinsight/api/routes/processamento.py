"""Central de processamento: situação das etapas do caso e tarefas que completam o que falta (ou refazem tudo)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from kinsight import tarefas
from kinsight.api.deps import (
    Acesso,
    Audit,
    CasoAtual,
    Cfg,
    CfgCaso,
    Conn,
    Inst,
    PodeEditar,
    User,
    client_ip,
    lista_int,
)
from kinsight.api.respostas import contrato
from kinsight.api.respostas.processamento import Andamento, ArquivoProtegido, Requisito, SituacaoEtapas
from kinsight.api.respostas.tarefas import Tarefa

router = APIRouter(prefix="/api/processamento", tags=["processamento"])

# "midia" (a etapa única de antes) vale pelas três do texto das mídias: abas abertas antes da atualização.
Etapa = Literal[
    "transcricao",
    "midia",
    "texto_imagens",
    "texto_documentos",
    "fala_videos",
    "descricao",
    "classificacao",
    "rostos",
    "vozes",
    "identificadores",
    "busca",
    "sintese",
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


@router.get("/senhas", **contrato(list[ArquivoProtegido]))
def senhas(conn: Conn, auditar: Audit, _u=PodeEditar) -> list[dict]:
    """Os arquivos protegidos por senha e a senha que abriu cada um. Só para quem tem escrita no caso, e cada
    consulta fica na auditoria (sem as senhas)."""
    from kinsight.midia.protecao import listar

    linhas = listar(conn)
    auditar("senhas_ver", None, f'{{"arquivos": {len(linhas)}}}')
    return linhas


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
    """Põe na fila o que falta nas etapas pedidas: itens (transcrição, texto das imagens, dos documentos e da fala
    dos vídeos, descrição, classificação) numa tarefa "Processar itens" (cada etapa de texto só atende o seu tipo);
    rostos, vozes, identificadores e busca, cada uma na sua tarefa, depois; e, se pedido, os dossiês
    pendentes/desatualizados numa tarefa de síntese, por último (as tarefas do caso rodam na ordem da fila).
    ``refazer``: todos os elegíveis, sobrescrevendo; a classificação vira uma análise completa sem reaproveitar
    respostas (cada conversa lida em ordem), a síntese redige todos os dossiês e os rostos examinam de novo só os
    que deram erro."""
    from kinsight.processamento import lancar_etapas

    if acesso != "escrita":
        raise HTTPException(403, "Sem permissão para esta operação.")
    try:
        pedidos = lancar_etapas(
            conn,
            cfg,
            list(body.etapas),
            conversa=body.conversa,
            fontes=body.fontes,
            perfil=body.perfil,
            paralelo=body.paralelo,
            refazer=body.refazer,
            promocoes=body.promocoes,
            atividade=body.atividade,
            google_fotos=body.google_fotos,
        )
        criadas = [
            tarefas.criar(
                inst, caso, conn, operacao, parametros, usuario=u["login"], origem="web", ip=client_ip(request)
            )
            for operacao, parametros in pedidos
        ]
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    if not criadas:
        raise HTTPException(400, "Nada falta nas etapas escolhidas.")
    desp = getattr(request.app.state, "despachante", None)
    if desp:
        desp.acordar()
    return criadas
