"""Classificação por LLM (triagem)."""

from __future__ import annotations

import sqlite3

from kinsight.api.respostas.operacoes import analise as resp
from kinsight.casos import ConfigCaso
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.analise.base import (
    ParamsAnalise,
    _log_janela,
    _plano,
    provedor_da_analise,
)


@registrar
class AnaliseLLM(Operacao):
    nome = "analise_llm"
    titulo = "Análise por LLM"
    descricao = (
        "Classifica cada áudio (e, nos casos com mensagens, cada mensagem de texto e mídia com texto) "
        "por relevância (0 a 3) e categoria, com resumo, citações literais e "
        "entidades para os relevantes, lendo cada conversa em ordem com memória dos assuntos em aberto. "
        "O resultado é uma triagem: a decisão final é do analista."
    )
    Params = ParamsAnalise
    Previa = resp.EstimativaAnalise
    Resultado = resp.ResultadoAnalise
    tem_previa = True
    exclusiva = False  # grava só nas próprias tabelas, bloco a bloco

    def rotulo(self, p: ParamsAnalise) -> str:
        alvo = (
            f"{len(p.itens)} item(ns) avulso(s)"
            if p.itens
            else f"{len(p.conversas)} conversa(s)"
            if p.conversas
            else f"{len(p.contas)} conta(s)"
            if p.contas
            else "todo o caso"
        )
        return f"Análise por LLM · {alvo}" + (f" · até {p.limite_itens} itens" if p.limite_itens else "")

    def validar(self, p: ParamsAnalise, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config

        provedor_da_analise(p, ler_config(conn)).fechar()
        if not _plano(conn, p).blocos:
            raise ValueError(
                "Nenhum dos itens escolhidos tem texto para classificar: transcreva ou extraia o texto antes."
                if p.itens
                else "Nenhum item com transcrição no escopo escolhido."
            )

    def prever(self, p: ParamsAnalise, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.pipeline.analise import estimar

        prov = provedor_da_analise(p, config)
        try:
            return estimar(_plano(conn, p), prov, config, p.paralelo) | {
                "briefing": bool((config.briefing or "").strip()),
                "categorias": len(config.categorias),
            }
        finally:
            prov.fechar()

    def parcial(self, resultado: dict) -> str | None:
        if n := resultado.get("blocos_falha"):
            return (
                f"{n} bloco(s) falharam e {resultado.get('itens_faltando', 0)} item(ns) ficaram sem classificação: "
                'rode de novo (só o que falta é refeito) ou baixe o "Em paralelo" se o provedor limitou o uso (429).'
            )
        return None

    def executar(self, ctx: Contexto, p: ParamsAnalise) -> dict:
        from kinsight.pipeline.analise import Analisador, estimar

        prov = provedor_da_analise(p, ctx.config)
        try:
            ctx.etapa("Planejando blocos")
            plano = _plano(ctx.conn, p)
            est = estimar(plano, prov, ctx.config, p.paralelo)
            ctx.log(
                f"Perfil {prov.nome} · {prov.perfil.tipo} · {prov.perfil.modelo} · "
                f"{est['concorrencia']} conversa(s) em paralelo" + (" · PROVEDOR EXTERNO" if prov.remoto else ""),
                "aviso" if prov.remoto else "info",
            )
            _log_janela(ctx, prov)
            if prov.remoto:
                ctx.log(f"Autorização registrada no caso: {ctx.config.autorizacao_llm_externo}", "aviso")
            if not (ctx.config.briefing or "").strip():
                ctx.log("O caso não tem briefing: a relevância será avaliada de forma genérica.", "aviso")
            ctx.log(
                f"{plano.itens} itens em {plano.blocos} blocos de {len(plano.conversas)} conversas · "
                f"{plano.repetidos} repetidos herdam o resultado · "
                + (
                    f"{plano.contexto} linhas só de contexto · "
                    + " · ".join(f"{n} {t}" for t, n in sorted(plano.por_tipo.items(), key=lambda x: -x[1]))
                    if plano.com_mensagens
                    else f"{plano.sem_texto} sem transcrição"
                )
            )
            an = Analisador(
                ctx.conn,
                prov,
                ctx.config,
                reanalisar=p.reanalisar,
                usuario=ctx.usuario,
                tarefa_uid=ctx.inst.execute("SELECT uid FROM tarefas WHERE id=?", (ctx.tarefa_id,)).fetchone()[0],
                escopo=p.model_dump(exclude={"perfil"}),
                log=ctx.log,
                paralelo=p.paralelo,
            )
            if plano.fora:
                ctx.log(
                    f"{len(plano.fora)} item(ns) sem texto ficaram de fora (transcreva ou extraia o texto "
                    f"antes): {', '.join(f'#{i}' for i in plano.fora[:20])}",
                    "aviso",
                )
            ctx.log(f"Análise #{an.analise_id}")
            ctx.etapa("Analisando blocos", plano.blocos)
            s = an.executar(
                plano,
                lambda feito, total: ctx.progresso(
                    feito,
                    total,
                    f"{an.stats.itens} itens · {an.stats.blocos_cache} reaproveitados · {an.stats.blocos_falha} falhas",
                ),
            )
            custo = prov.custo(s.tokens_entrada, s.tokens_saida)
            ctx.log(
                f"Relevância: 3 → {s.relevancia[3]} · 2 → {s.relevancia[2]} · 1 → {s.relevancia[1]} · "
                f"0 → {s.relevancia[0]}"
            )
            ctx.log(
                f"Tokens: {s.tokens_entrada} entrada · {s.tokens_saida} saída"
                + (f" · custo estimado US$ {custo:.2f}" if custo is not None else "")
            )
            if s.itens_faltando:
                ctx.log(f"{s.itens_faltando} itens ficaram sem resposta do modelo (rode de novo para tentar).", "aviso")
            if s.blocos_falha:
                ctx.log(f"{s.blocos_falha} bloco(s) falharam: a tarefa termina como parcial.", "aviso")
            if s.trechos_ajustados:
                ctx.log(
                    f"{s.trechos_ajustados} citações quase literais foram trocadas pela redação exata da "
                    "transcrição (a versão do modelo fica registrada)."
                )
            if s.trechos_divergentes:
                ctx.log(
                    f"{s.trechos_divergentes} citações não conferem literalmente com a transcrição "
                    "(marcadas para revisão).",
                    "aviso",
                )
            return {
                "analise_id": an.analise_id,
                "perfil": prov.nome,
                "modelo": prov.perfil.modelo,
                "remoto": prov.remoto,
                "conversas": len(plano.conversas),
                "blocos": s.blocos,
                "blocos_cache": s.blocos_cache,
                "blocos_falha": s.blocos_falha,
                "itens": s.itens,
                "itens_faltando": s.itens_faltando,
                "herdados": plano.repetidos,
                "relevancia": s.relevancia,
                "trechos_divergentes": s.trechos_divergentes,
                "trechos_ajustados": s.trechos_ajustados,
                "tokens_entrada": s.tokens_entrada,
                "tokens_saida": s.tokens_saida,
                "custo_usd": custo,
            }
        finally:
            prov.fechar()
