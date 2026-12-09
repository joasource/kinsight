"""Síntese: fatos, dossiês, temas e fios."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import analise as resp
from kinsight.casos import ConfigCaso
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.analise.base import (
    ParamsAnalise,
    _cfg_embeddings,
    _log_janela,
    provedor_da_analise,
)

SEG_CHAMADA = {"fatos": 45, "dossie": 60, "tema": 8}  # medido por alto: RTX 3060, gemma4:12b


class ParamsSintese(BaseModel):
    perfil: str | None = Field(
        default=None,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso.",
        json_schema_extra={"formato": "perfil_llm"},
    )
    conversas: list[int] = Field(
        default_factory=list,
        title="Conversas",
        description="IDs das conversas (fatos e dossiês). Vazio: todas com áudios relevantes.",
        json_schema_extra={"formato": "conversas"},
    )
    fatos: bool = Field(
        default=True, title="Fatos", description="Extrai transações, bens, vínculos e eventos dos áudios relevantes."
    )
    dossies: bool = Field(default=True, title="Dossiês", description="Redige o dossiê de cada conversa.")
    temas: bool = Field(
        default=True,
        title="Temas",
        description="Agrupa os áudios relevantes por assunto (precisa do índice da busca "
        "semântica) e dá nome a cada grupo.",
    )
    min_relevancia: int = Field(
        default=2,
        ge=1,
        le=3,
        title="Relevância mínima",
        description="Áudios considerados (a relevância dada pelo analista prevalece).",
    )
    refazer: bool = Field(
        default=False,
        title="Refazer",
        description="Chama a IA de novo (fatos e dossiês) mesmo onde o material não mudou; o resultado novo "
        "substitui o anterior. As decisões do analista sobre os fatos ficam.",
    )


@registrar
class Sintetizar(Operacao):
    nome = "sintese"
    titulo = "Síntese do caso"
    descricao = (
        "A partir da triagem por LLM: consolida os fios abertos, extrai fatos (transações, bens, "
        "vínculos, eventos) com citação conferida, redige o dossiê de cada conversa com os áudios que "
        "sustentam cada afirmação e agrupa os áudios relevantes em temas. Tudo fica como sugestão "
        "para revisão na página Síntese."
    )
    Params = ParamsSintese
    Previa = resp.PreviaSintese
    Resultado = resp.ResultadoSintese
    tem_previa = True
    exclusiva = False  # grava só nas próprias tabelas

    def rotulo(self, p: ParamsSintese) -> str:
        partes = [n for n, v in (("fatos", p.fatos), ("dossiês", p.dossies), ("temas", p.temas)) if v]
        alvo = f"{len(p.conversas)} conversa(s)" if p.conversas else "todo o caso"
        return f"Síntese · {alvo} · {', '.join(partes) or 'fios abertos'}"

    def _prov(self, p: ParamsSintese, config: ConfigCaso):
        return (
            provedor_da_analise(ParamsAnalise(perfil=p.perfil), config) if (p.fatos or p.dossies or p.temas) else None
        )

    def validar(self, p: ParamsSintese, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config
        from kinsight.sintese.base import conversas_com_material

        if not conversas_com_material(conn, p.min_relevancia, p.conversas or None):
            raise ValueError("Nenhuma conversa com áudios relevantes no escopo: rode antes a análise por LLM.")
        prov = self._prov(p, ler_config(conn))
        if prov:
            prov.fechar()

    def prever(self, p: ParamsSintese, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.config import get_config
        from kinsight.llm.provedores import perfil_por_nome
        from kinsight.sintese import dossie, fatos, temas
        from kinsight.sintese.base import conversas_com_material, material

        try:
            perfil = perfil_por_nome(get_config(), p.perfil or config.llm_perfil)[1]
        except ValueError:
            perfil = None  # perfil desconhecido: a validação acusa; aqui só a estimativa com os lotes de referência
        convs = conversas_com_material(conn, p.min_relevancia, p.conversas or None)
        n_fatos = n_dossie = itens = 0
        for cid in convs:
            mat = material(conn, cid, p.min_relevancia)
            itens += len(mat.itens)
            n_fatos += fatos.lotes_previstos(mat, perfil) if p.fatos else 0
            n_dossie += dossie.chamadas_previstas(mat, perfil) if p.dossies else 0
        t = temas.previsao(conn, _cfg_embeddings().modelo, p.min_relevancia) if p.temas else {}
        seg = (
            n_fatos * SEG_CHAMADA["fatos"]
            + n_dossie * SEG_CHAMADA["dossie"]
            + t.get("temas_previstos", 0) * SEG_CHAMADA["tema"]
        )
        return {
            "conversas": len(convs),
            "audios_relevantes": itens,
            "chamadas_fatos": n_fatos,
            "chamadas_dossie": n_dossie,
            **t,
            "segundos": seg,
            "observacao": "Estimativa sem contar pedidos já respondidos, que são reaproveitados.",
        }

    def executar(self, ctx: Contexto, p: ParamsSintese) -> dict:
        from kinsight.entidades.resolucao import ConsultaIA
        from kinsight.llm.provedores import ErroLLM
        from kinsight.sintese import dossie, fatos, fios, temas
        from kinsight.sintese.base import conversas_com_material, material

        conn = ctx.conn
        out: dict = {}
        ctx.etapa("Fios abertos")
        out["fios"] = fios.consolidar(conn, p.conversas or None)
        ctx.log(
            f"Fios: {out['fios']['fios']} em {out['fios']['conversas']} conversas · "
            f"{out['fios']['abertos']} ainda abertos no fim da conversa"
        )
        prov = self._prov(p, ctx.config)
        if prov is None:
            return out
        try:
            ia = ConsultaIA(conn, prov, "sintese_ia", reusar=not p.refazer)
            ctx.log(f"Perfil {prov.nome} · {prov.perfil.modelo}")
            _log_janela(ctx, prov)
            convs = conversas_com_material(conn, p.min_relevancia, p.conversas or None)
            briefing = ctx.config.briefing
            falhas: list[str] = []
            if p.fatos or p.dossies:
                rf, rd = fatos.ResultadoFatos(), dossie.ResultadoDossie()
                n_dossies = n_reap = 0
                ctx.etapa("Fatos e dossiês por conversa", len(convs))
                for i, cid in enumerate(convs):
                    ctx.verificar_cancelamento()
                    ctx.progresso(
                        i, len(convs), f"conversa #{cid} · {ia.chamadas} chamadas · {ia.reaproveitadas} reaproveitadas"
                    )
                    mat = material(conn, cid, p.min_relevancia)
                    try:
                        if p.fatos:
                            r = fatos.extrair(conn, ia, mat, briefing)
                            for k in ("lotes", "fatos", "refs_invalidas", "trechos_divergentes"):
                                setattr(rf, k, getattr(rf, k) + getattr(r, k))
                        if p.dossies:
                            r = dossie.gerar(conn, ia, mat, briefing, refazer=p.refazer)
                            n_reap += r.reaproveitado
                            n_dossies += not r.reaproveitado
                            rd.refs_invalidas += r.refs_invalidas
                            rd.sem_fonte += r.sem_fonte
                    except ErroLLM as e:
                        conn.commit()  # guarda as respostas já recebidas: a próxima execução as reaproveita
                        falhas.append(f"conversa #{cid}: {e}")
                        ctx.log(f"Conversa #{cid}: falha na IA ({e}); rode de novo para completar.", "aviso")
                ctx.progresso(len(convs), len(convs))
                if p.fatos:
                    ctx.log(
                        f"Fatos: {rf.fatos} em {rf.lotes} lotes · {rf.refs_invalidas} descartados por apontar "
                        f"item inexistente · {rf.trechos_divergentes} citações não conferem (marcadas)"
                    )
                    out["fatos"] = vars(rf)
                if p.dossies:
                    ctx.log(
                        f"Dossiês: {n_dossies} redigidos · {n_reap} sem mudança no material · "
                        f"{rd.refs_invalidas} referências inválidas removidas · {rd.sem_fonte} afirmações sem "
                        "item de apoio (marcadas)"
                    )
                    out["dossies"] = {
                        "redigidos": n_dossies,
                        "sem_mudanca": n_reap,
                        "refs_invalidas": rd.refs_invalidas,
                        "sem_fonte": rd.sem_fonte,
                    }
            if p.temas:
                ctx.etapa("Temas")
                try:
                    out["temas"] = temas.agrupar(
                        conn, _cfg_embeddings().modelo, ia, p.min_relevancia, progresso=lambda f, t: ctx.progresso(f, t)
                    )
                    ctx.log(
                        f"Temas: {out['temas']['temas']} grupos com {out['temas']['audios']} áudios · "
                        f'{out["temas"]["outros"]} em "Outros assuntos"'
                    )
                except ErroLLM as e:
                    conn.commit()
                    falhas.append(f"temas: {e}")
                    ctx.log(f"Temas: falha na IA ({e}).", "aviso")
                except ValueError as e:
                    ctx.log(f"Temas: {e}", "aviso")
            out |= {
                "chamadas": ia.chamadas,
                "reaproveitadas": ia.reaproveitadas,
                "tokens_entrada": ia.tokens_entrada,
                "tokens_saida": ia.tokens_saida,
                "falhas": falhas,
            }
            return out
        finally:
            prov.fechar()
