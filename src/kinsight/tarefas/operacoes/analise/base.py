"""Parâmetros e auxiliares compartilhados pelas operações de análise com IA."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field

from kinsight.casos import ConfigCaso
from kinsight.tarefas.base import Contexto


class ParamsAnalise(BaseModel):
    perfil: str | None = Field(
        default=None,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso (ou o perfil ativo da instalação).",
        json_schema_extra={"formato": "perfil_llm"},
    )
    conversas: list[int] = Field(
        default_factory=list,
        title="Conversas",
        description="IDs das conversas. Vazio: todas.",
        json_schema_extra={"formato": "conversas"},
    )
    contas: list[int] = Field(
        default_factory=list,
        title="Contas",
        description="IDs das contas. Vazio: todas.",
        json_schema_extra={"formato": "contas"},
    )
    itens: list[int] = Field(
        default_factory=list,
        max_length=100_000,
        title="Itens (IDs)",
        description="Classifica só estes itens (avulsos), cada um com as mensagens anteriores "
        "da conversa como contexto. Vazio: as conversas/contas acima.",
    )
    limite_itens: int | None = Field(
        default=None,
        ge=1,
        title="Limite de itens",
        description="Analisa só os primeiros N itens (para calibrar o prompt).",
    )
    reanalisar: bool = Field(
        default=False,
        title="Ignorar resultados anteriores",
        description="Chama o modelo de novo mesmo para blocos já respondidos com o mesmo "
        "pedido (útil para comparar execuções).",
    )
    paralelo: int | None = Field(
        default=None,
        ge=1,
        le=64,
        title="Em paralelo",
        description="Conversas analisadas ao mesmo tempo. Vazio: o valor do perfil (max_concorrencia). Baixe "
        "quando o provedor responde 429 (limite de tokens por minuto).",
    )
    incluir_promocoes: bool = Field(
        default=False,
        title="Incluir Promoções e Social do Gmail",
        description="Por padrão os e-mails dessas duas categorias ficam fora da triagem (Atualizações entram).",
    )
    incluir_atividade: bool = Field(
        default=False,
        title="Incluir navegação, apps e vídeos da Minha Atividade",
        description="Por padrão ficam fora da triagem; pesquisas, Maps, Gemini e Assistente entram.",
    )
    incluir_google_fotos: bool = Field(
        default=False,
        title="Incluir o Google Fotos",
        description="Por padrão as mídias do Google Fotos ficam fora da triagem (numa conversa escolhida, entram).",
    )
    tokens_por_bloco: int = Field(
        default=2500,
        ge=300,
        le=20000,
        title="Tokens por bloco",
        description="Tamanho aproximado do trecho de conversa enviado em cada chamada.",
    )


def _log_janela(ctx: Contexto, prov) -> None:
    """Início de tarefa de IA: janela do perfil × a do modelo, e vigia da GPU na primeira resposta."""
    from kinsight.llm.provedores import aviso_janela

    if aviso := aviso_janela(prov, ctx.inst):
        ctx.log(aviso)
    prov.ao_avisar = lambda m: ctx.log(m, "aviso")


def provedor_da_analise(p: ParamsAnalise, config: ConfigCaso):
    from kinsight.config import get_config
    from kinsight.llm.provedores import criar_provedor, perfil_por_nome, verificar_envio

    nome, perfil = perfil_por_nome(get_config(), p.perfil or config.llm_perfil)
    prov = criar_provedor(nome, perfil)
    try:
        verificar_envio(prov, config.autorizacao_llm_externo)
        if perfil.api_key_env and not prov.chave:
            raise ValueError(
                f"A chave do perfil {nome} não está definida: coloque {perfil.api_key_env}=... no "
                "arquivo .env ao lado do config.yaml e reinicie o servidor."
            )
    except BaseException:
        prov.fechar()
        raise
    return prov


def _plano(conn: sqlite3.Connection, p: ParamsAnalise):
    from kinsight.pipeline.blocos import planejar, planejar_itens

    if p.itens:
        return planejar_itens(conn, p.itens, tokens_por_bloco=p.tokens_por_bloco)
    return planejar(
        conn,
        conversas=p.conversas or None,
        contas=p.contas or None,
        limite_itens=p.limite_itens,
        tokens_por_bloco=p.tokens_por_bloco,
        incluir_promocoes=p.incluir_promocoes,
        incluir_atividade=p.incluir_atividade,
        incluir_google_fotos=p.incluir_google_fotos,
    )


def _cfg_embeddings():
    from kinsight.config import get_config

    return get_config().llm.embeddings
