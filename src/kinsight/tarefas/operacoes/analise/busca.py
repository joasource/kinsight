"""Busca semântica e identificadores citados no texto."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import analise as resp
from kinsight.api.respostas.processamento import EtapaBusca
from kinsight.casos import ConfigCaso
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.analise.base import (
    _cfg_embeddings,
)

CAMPO_FONTES = {
    "title": "Só estas fontes",
    "description": "IDs das fontes; vazio: o caso todo (a Central manda as fontes escolhidas ou a da linha).",
}


def nas_fontes(titulo: str, fontes: list[int]) -> str:
    """Título da tarefa com as fontes escolhidas, para distinguir na fila a de uma fonte da do caso todo."""
    if not fontes:
        return titulo
    return f"{titulo} · fonte #{fontes[0]}" if len(fontes) == 1 else f"{titulo} · {len(fontes)} fontes"


class ParamsIndexacao(BaseModel):
    reindexar: bool = Field(
        default=False,
        title="Refazer tudo",
        description="Recalcula os vetores de todos os áudios, mesmo os já indexados.",
    )
    fontes: list[int] = Field(default_factory=list, max_length=500, **CAMPO_FONTES)


@registrar
class IndexarBusca(Operacao):
    nome = "indexar_busca"
    titulo = "Indexar busca semântica"
    descricao = (
        "Calcula os vetores de significado (embeddings) das transcrições com o modelo local, para a "
        "busca por significado e para achar áudios parecidos. Só processa o que mudou; pode rodar ao "
        "mesmo tempo que a análise por LLM."
    )
    Params = ParamsIndexacao
    Previa = EtapaBusca
    Resultado = resp.ResultadoIndexacao
    tem_previa = True
    exclusiva = False

    def prever(self, p: ParamsIndexacao, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.semantica import situacao

        s = situacao(conn, _cfg_embeddings(), reindexar=p.reindexar, fontes=p.fontes)
        s.pop("ids_pendentes")
        return s

    def rotulo(self, p: ParamsIndexacao) -> str:
        return nas_fontes(self.titulo, p.fontes)

    def validar(self, p: ParamsIndexacao, conn: sqlite3.Connection) -> None:
        from kinsight.semantica import PARAMETROS_MUDARAM, ClienteEmbeddings, situacao

        ClienteEmbeddings(_cfg_embeddings()).fechar()  # recusa endpoint remoto
        if p.fontes and situacao(conn, _cfg_embeddings(), fontes=p.fontes)["parametros_mudaram"]:
            raise ValueError(PARAMETROS_MUDARAM)

    def executar(self, ctx: Contexto, p: ParamsIndexacao) -> dict:
        from kinsight.semantica import ClienteEmbeddings, indexar

        cfg = _cfg_embeddings()
        cliente = ClienteEmbeddings(cfg)
        try:
            ctx.log(
                f"Modelo {cfg.modelo} em {cfg.base_url} · trechos de {cfg.palavras_por_trecho} palavras "
                f"(sobreposição {cfg.sobreposicao})"
            )
            ctx.etapa("Calculando vetores")
            r = indexar(
                ctx.conn,
                cliente,
                cfg,
                reindexar=p.reindexar,
                fontes=p.fontes or None,
                progresso=lambda feito, total: ctx.progresso(feito, total, f"{feito} de {total} áudios"),
            )
            ctx.log(
                f"{r['indexados']} áudios indexados ({r['trechos']} trechos) · {r['reaproveitados']} com "
                f"transcrição repetida · {r['total_indexado']} no índice"
            )
            return r
        finally:
            cliente.fechar()


class ParamsIdentificadores(BaseModel):
    refazer: bool = Field(
        default=False,
        title="Refazer tudo",
        description="Lê de novo todos os itens, mesmo os já lidos (as decisões do analista ficam).",
    )
    fontes: list[int] = Field(default_factory=list, max_length=500, **CAMPO_FONTES)


@registrar
class ExtrairIdentificadores(Operacao):
    nome = "extrair_identificadores"
    titulo = "Ler identificadores citados"
    descricao = (
        "Procura no texto das mensagens, nas transcrições e no texto das mídias os telefones, CPF/CNPJ, chaves "
        "PIX aleatórias, e-mails, placas, códigos de rastreio, links e IMEIs citados, para cruzar entre conversas "
        "e aparelhos. Só regras, sem IA; só lê o que mudou. Rápido."
    )
    Params = ParamsIdentificadores
    Previa = resp.SituacaoIdentificadores
    Resultado = resp.ResultadoIdentificadores
    tem_previa = True
    exclusiva = False

    def prever(self, p: ParamsIdentificadores, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight import identificadores

        s = identificadores.situacao(conn, p.fontes or None)
        if p.refazer:
            s["pendentes"], s["lidos"] = s["com_texto"], 0
        return s

    def rotulo(self, p: ParamsIdentificadores) -> str:
        return nas_fontes(self.titulo, p.fontes)

    def executar(self, ctx: Contexto, p: ParamsIdentificadores) -> dict:
        from kinsight import identificadores

        ctx.etapa("Lendo os itens")
        r = identificadores.atualizar(
            ctx.conn,
            lambda feito, total: ctx.progresso(feito, total, f"{feito} de {total} itens"),
            refazer=p.refazer,
            fontes=p.fontes or None,
        )
        ctx.log(f"{r['lidos_agora']} itens lidos · {r['ocorrencias_agora']} ocorrências · {r['ocorrencias']} no caso")
        return r
