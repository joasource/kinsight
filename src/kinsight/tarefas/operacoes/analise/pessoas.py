"""Pessoas e entidades."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import analise as resp
from kinsight.casos import ConfigCaso
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.analise.base import (
    ParamsAnalise,
    provedor_da_analise,
)


class ParamsIdentificacao(BaseModel):
    usar_ia: bool = Field(
        default=True,
        title="Usar a IA",
        description="Pede ao modelo uma sugestão, com justificativa, para cada nome citado. Sem a "
        "IA, só as regras (mesmo telefone, mesmo nome já confirmado).",
    )
    perfil: str | None = Field(
        default=None,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso.",
        json_schema_extra={"formato": "perfil_llm"},
    )
    min_mencoes: int = Field(
        default=2,
        ge=1,
        le=100,
        title="Mínimo de citações",
        description="Só consulta a IA sobre nomes citados pelo menos esse número de vezes na mesma conversa.",
    )
    limite: int | None = Field(
        default=None,
        ge=1,
        title="Limite de consultas",
        description="Para testar: consulta a IA só sobre os N nomes mais citados.",
    )


@registrar
class IdentificarPessoas(Operacao):
    nome = "identificar_pessoas"
    titulo = "Identificar pessoas"
    descricao = (
        "Cadastra os titulares das contas, extrai do briefing os alvos e sugere quem é cada nome citado "
        "nos áudios (regras e IA, com justificativa). Tudo fica como sugestão até um analista confirmar "
        "na página Pessoas."
    )
    Params = ParamsIdentificacao
    Previa = resp.PreviaIdentificacao
    Resultado = resp.ResultadoIdentificacao
    tem_previa = True
    exclusiva = False

    def _prov(self, p: ParamsIdentificacao, config: ConfigCaso):
        return provedor_da_analise(ParamsAnalise(perfil=p.perfil), config) if p.usar_ia else None

    def validar(self, p: ParamsIdentificacao, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config

        prov = self._prov(p, ler_config(conn))
        if prov:
            prov.fechar()

    def prever(self, p: ParamsIdentificacao, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.entidades.resolucao import candidatos, para_ia

        cands = candidatos(conn)
        n_ia = len(para_ia(cands, set(), p.min_mencoes, p.limite)) if p.usar_ia else 0
        return {
            "mencoes_sem_identificacao": len(cands),
            "consultas_ia": n_ia,
            "segundos": n_ia * 8,
            "briefing": bool((config.briefing or "").strip()),
        }

    def executar(self, ctx: Contexto, p: ParamsIdentificacao) -> dict:
        from kinsight.entidades import resolucao as rz

        prov = self._prov(p, ctx.config)
        try:
            ctx.etapa("Titulares das contas")
            n_contas = rz.semear_contas(ctx.conn, ctx.usuario)
            ctx.conn.commit()
            ia = rz.ConsultaIA(ctx.conn, prov) if prov else None
            n_brief = 0
            if ia and (ctx.config.briefing or "").strip():
                ctx.etapa("Pessoas do briefing")
                n_brief = rz.extrair_do_briefing(ctx.conn, ia, ctx.config, ctx.usuario)
                ctx.conn.commit()
            ctx.etapa("Regras")
            cands = rz.candidatos(ctx.conn)
            feitos = rz.aplicar_regras(ctx.conn, cands)
            ctx.conn.commit()
            ctx.log(
                f"{n_contas} titular(es) de conta cadastrado(s) · {n_brief} pessoa(s) sugerida(s) do briefing · "
                f"{len(cands)} menções sem identificação · {len(feitos)} sugestões por regra"
            )
            r = rz.ResultadoIA()
            if ia:
                fila = rz.para_ia(cands, feitos, p.min_mencoes, p.limite)
                ctx.log(f"Perfil {prov.nome} · {prov.perfil.modelo} · {len(fila)} consultas")
                ctx.etapa("Sugestões da IA", len(fila))
                r = rz.sugerir_com_ia(
                    ctx.conn, ia, ctx.config, fila, ctx.usuario, progresso=lambda f, t: ctx.progresso(f, t), log=ctx.log
                )
                ctx.log(
                    f"IA: {r.associados} associadas a pessoas cadastradas · {r.novas} pessoas novas sugeridas · "
                    f"{r.sem_sugestao} sem sugestão · {ia.reaproveitadas} respostas reaproveitadas"
                    + (f" · {r.falhas} falhas" if r.falhas else "")
                )
            pend = ctx.conn.execute("SELECT count(*) FROM resolucoes WHERE estado = 'sugerido'").fetchone()[0]
            return {
                "titulares": n_contas,
                "briefing": n_brief,
                "regras": len(feitos),
                "ia_associadas": r.associados,
                "ia_novas": r.novas,
                "ia_sem_sugestao": r.sem_sugestao,
                "ia_falhas": r.falhas,
                "sugestoes_pendentes": pend,
                "tokens_entrada": ia.tokens_entrada if ia else 0,
                "tokens_saida": ia.tokens_saida if ia else 0,
            }
        finally:
            if prov:
                prov.fechar()
