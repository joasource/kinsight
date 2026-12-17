"""Pacote de markdown do caso para outra IA generativa."""

from __future__ import annotations

import json
import sqlite3

from kinsight.api.respostas.operacoes import entregas as resp
from kinsight.casos import ConfigCaso, conferir_pasta_saida, pasta_saida
from kinsight.export.markdown import ParamsMarkdown, gerar, previa
from kinsight.tarefas.base import Contexto, Operacao, registrar

# Mesma redação de ``llm.provedores.verificar_envio``: a barreira para o conteúdo do caso sair da instituição.
RECUSA_SEM_AUTORIZACAO = (
    "Este caso não tem autorização registrada para envio de conteúdo a provedor externo. "
    'Registre-a na configuração do caso (campo "Autorização para LLM externo").'
)


def conferir_destino(p: ParamsMarkdown, config: ConfigCaso) -> None:
    """IA externa só com a autorização registrada no caso. O kinsight não envia nada: o pacote é levado pelo analista,
    mas o destino declarado é auditado e a barreira vale igual à da triagem."""
    if p.destino == "ia_externa" and not (config.autorizacao_llm_externo or "").strip():
        raise ValueError(RECUSA_SEM_AUTORIZACAO)


@registrar
class ExportarMarkdown(Operacao):
    nome = "exportar_markdown"
    titulo = "Pacote de markdown para IA"
    descricao = (
        "Reúne textos, transcrições, texto de imagens e documentos do caso em arquivos markdown (índice, resumo da "
        "IA rotulado, conversas e acervos em ordem cronológica, manifesto com SHA-256), para servir de entrada a "
        "outra IA generativa. Você escolhe conversas, tipos, acervos, conteúdo e recorte."
    )
    Params = ParamsMarkdown
    Previa = resp.PreviaMarkdown
    Resultado = resp.ResultadoMarkdown
    tem_previa = True
    exclusiva = False  # só lê o caso (e grava a auditoria)

    def rotulo(self, p: ParamsMarkdown) -> str:
        quais = f"{len(p.conversas)} conversa(s)" if p.conversas else "todas as conversas"
        return f"Pacote de markdown · {quais}" + (f" + {', '.join(p.acervos)}" if p.acervos else "")

    def validar(self, p: ParamsMarkdown, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config
        from kinsight.export.leitor.recorte import validar_marcadores

        conferir_pasta_saida(p.pasta_destino)
        conferir_destino(p, ler_config(conn))
        validar_marcadores(conn, p.marcadores)
        if p.conversas:
            achadas = {
                r[0]
                for r in conn.execute(
                    "SELECT id FROM conversas WHERE id IN (SELECT value FROM json_each(?))",
                    (json.dumps(sorted(set(p.conversas))),),
                )
            }
            if faltam := sorted(set(p.conversas) - achadas):
                raise ValueError(f"Conversas inexistentes: {', '.join(map(str, faltam[:20]))}.")

    def prever(self, p: ParamsMarkdown, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        # A prévia nunca recusa: mostra o aviso de autorização para o analista decidir antes de gerar.
        return previa(conn, config, p)

    def executar(self, ctx: Contexto, p: ParamsMarkdown) -> dict:
        conferir_destino(p, ctx.config)
        r = gerar(
            ctx.conn,
            ctx.config,
            pasta_saida(ctx.caso, ctx.config, p.pasta_destino),
            usuario=ctx.usuario,
            p=p,
            etapa=lambda nome, total=None: ctx.etapa(nome, total),
            progresso=lambda f, t: ctx.progresso(f, t),
        )
        ctx.log(
            f"{r['conversas']} conversas · {r['itens']} itens · {r['arquivos']} arquivos · "
            f"~{r['tokens_estimados']} tokens → {r['pasta']}"
        )
        if r["itens_maiores_que_o_limite"]:
            ctx.log(
                f"{r['itens_maiores_que_o_limite']} item(ns) passam sozinhos do limite de tokens: cada um foi para "
                "um arquivo próprio (sem cortar o texto).",
                "aviso",
            )
        ctx.log(f"SHA-256 do manifesto: {r['manifesto_sha256']}")
        return r
