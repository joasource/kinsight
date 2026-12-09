"""Calibração da IA: janela de contexto, comparação, experimento com a amostra e glossário."""

from __future__ import annotations

import sqlite3
from typing import Literal

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import calibracao as resp
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.analise import (
    ParamsAnalise,
    _log_janela,
    provedor_da_analise,
)
from kinsight.tarefas.operacoes.comum import _USAM_GPU

# ─── Calibração da janela de contexto (Ollama) ───────────────────────────────


class ParamsCalibracao(BaseModel):
    perfil: str | None = Field(
        default=None,
        max_length=80,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso (ou da instalação).",
    )
    teto: int = Field(
        default=131072,
        ge=8192,
        le=1_048_576,
        title="Janela máxima a testar",
        description="Não testa acima disto, mesmo que o modelo aceite mais.",
    )
    qualidade: bool = Field(
        default=True,
        title="Provar a qualidade",
        description="Fatos plantados em conversa fictícia, nos prompts reais da síntese "
        "(leva de 10 a 20 minutos). Sem a prova, a recomendação usa um teto prudente.",
    )
    repeticoes: int = Field(default=2, ge=1, le=5, title="Rodadas por janela")


def _gpu_ocupada(inst: sqlite3.Connection, tarefa_id: int | None = None) -> list[str]:
    return [
        r["titulo"]
        for r in inst.execute(
            f"SELECT titulo FROM tarefas WHERE estado = 'executando' AND id != ? AND operacao IN "
            f"({','.join('?' * len(_USAM_GPU))})",
            (tarefa_id or -1, *_USAM_GPU),
        )
    ]


@registrar
class CalibrarJanela(Operacao):
    nome = "calibrar_janela"
    titulo = "Calibrar janela do modelo"
    descricao = (
        "Carrega o modelo do perfil com janelas cada vez maiores (texto fictício, nenhum dado do caso) e "
        "mede até onde ele cabe inteiro na GPU. Recomenda context_window e max_tokens_saida; aplicar no "
        "config.yaml é um passo à parte."
    )
    Params = ParamsCalibracao
    Resultado = resp.Calibracao
    papel = "admin"
    exclusiva = False  # não grava no caso

    def rotulo(self, p: ParamsCalibracao) -> str:
        return f"Calibrar janela · {p.perfil or 'perfil padrão'}"

    def validar(self, p: ParamsCalibracao, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config
        from kinsight.config import get_config
        from kinsight.llm.provedores import perfil_por_nome

        _, perfil = perfil_por_nome(get_config(), p.perfil or ler_config(conn).llm_perfil)
        if perfil.tipo != "ollama":
            raise ValueError(
                "A calibração automática só vale para perfis Ollama: num provedor de API, a janela é "
                "definida pelo provedor, não pela sua placa."
            )

    def executar(self, ctx: Contexto, p: ParamsCalibracao) -> dict:
        from kinsight.config import get_config
        from kinsight.llm.calibracao import calibrar
        from kinsight.llm.provedores import criar_provedor, perfil_por_nome

        if ocupadas := _gpu_ocupada(ctx.inst, ctx.tarefa_id):
            raise ValueError(
                "Há tarefa usando a GPU (" + "; ".join(ocupadas) + "): a medição sairia errada e "
                "atrapalharia a tarefa. Rode a calibração quando ela terminar."
            )
        nome, perfil = perfil_por_nome(get_config(), p.perfil or ctx.config.llm_perfil)
        prov = criar_provedor(nome, perfil)
        try:
            ctx.etapa(f"Medindo o perfil {nome} ({perfil.modelo})")
            r = calibrar(
                prov,
                p.teto,
                log=ctx.log,
                verificar=ctx.verificar_cancelamento,
                qualidade=p.qualidade,
                repeticoes=p.repeticoes,
            )
        finally:
            prov.fechar()
        if r["qualidade"]:
            from kinsight.sintese.qualidade import estimar_caso

            ctx.etapa("Estimando o tempo da síntese deste caso")
            r["estimativa_caso"] = estimar_caso(ctx.conn, perfil, r["qualidade"], r["medidas"])
            for e in r["estimativa_caso"]:
                ctx.log(
                    f"Janela {e['janela']}: {e['chamadas_fatos']} chamadas de fatos e {e['chamadas_dossie']} de "
                    f"dossiê · cerca de {e['segundos'] // 3600} h {e['segundos'] % 3600 // 60} min"
                )
        return r


class ParamsComparacao(BaseModel):
    perfil: str | None = Field(
        default=None,
        max_length=80,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso (ou da instalação).",
    )
    janela: int = Field(
        ge=4096,
        le=2_097_152,
        title="Janela candidata",
        description="Comparada com a janela atual do perfil (o teto de resposta acompanha).",
    )
    conversas: list[int] = Field(
        default_factory=list, max_length=20, title="Conversas", json_schema_extra={"formato": "conversas"}
    )
    amostra: int = Field(
        default=3,
        ge=1,
        le=10,
        title="Quantas conversas",
        description="Sem conversas escolhidas: as que têm mais itens relevantes.",
    )


@registrar
class CompararJanela(Operacao):
    nome = "comparar_janela"
    titulo = "Comparar janelas em conversas do caso"
    descricao = (
        "Gera fatos e dossiês de algumas conversas com a janela atual e com a candidata, num rascunho em "
        "memória (os resultados do caso não mudam), e compara lado a lado."
    )
    Params = ParamsComparacao
    Resultado = resp.Comparacao
    papel = "admin"
    exclusiva = False  # grava só no rascunho

    def rotulo(self, p: ParamsComparacao) -> str:
        return f"Comparar janelas · {p.perfil or 'perfil padrão'} · {p.janela}"

    def validar(self, p: ParamsComparacao, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config
        from kinsight.config import get_config
        from kinsight.llm.provedores import perfil_por_nome
        from kinsight.sintese.comparacao import amostra

        perfil_por_nome(get_config(), p.perfil or ler_config(conn).llm_perfil)
        if not amostra(conn, p.amostra, p.conversas):
            raise ValueError("Nenhuma conversa com itens relevantes no escopo: rode antes a análise por LLM.")

    def executar(self, ctx: Contexto, p: ParamsComparacao) -> dict:
        from kinsight.config import get_config
        from kinsight.llm.calibracao import saida_para
        from kinsight.llm.provedores import criar_provedor, perfil_por_nome, verificar_envio
        from kinsight.sintese.comparacao import amostra, comparar

        nome, perfil = perfil_por_nome(get_config(), p.perfil or ctx.config.llm_perfil)
        # na Azure o modelo roda fora: transcrição ou rostos na placa não atrapalham a medida
        if perfil.tipo != "azure" and (ocupadas := _gpu_ocupada(ctx.inst, ctx.tarefa_id)):
            raise ValueError(
                "Há tarefa usando a GPU (" + "; ".join(ocupadas) + "): rode a comparação quando ela terminar."
            )
        cand = perfil.model_copy(update={"context_window": p.janela, "max_tokens_saida": saida_para(p.janela)})
        pa, pc = criar_provedor(nome, perfil), criar_provedor(nome, cand)
        try:
            verificar_envio(pa, ctx.config.autorizacao_llm_externo)
            cids = amostra(ctx.conn, p.amostra, p.conversas)
            ctx.etapa(f"Comparando {perfil.context_window} × {p.janela} em {len(cids)} conversa(s)")
            ctx.log("Rascunho em memória: fatos e dossiês do caso não são alterados.")
            _log_janela(ctx, pa)
            return comparar(
                ctx.conn, pa, pc, cids, ctx.config.briefing, log=ctx.log, verificar=ctx.verificar_cancelamento
            )
        finally:
            pa.fechar()
            pc.fechar()


# ─── Calibração da IA: experimento com a amostra de referência e levantamento do glossário ───────────


class ParamsExperimento(BaseModel):
    amostra: int | None = Field(
        default=None, ge=1, title="Amostra", description="Vazio: a amostra de referência mais recente."
    )
    variante: Literal["glossario", "atual"] = Field(
        default="glossario",
        title="Variante do prompt",
        description="glossario: o prompt de hoje com o glossário confirmado; atual: o prompt de hoje sem glossário "
        "(mostra quanto a nota varia só por rodar de novo).",
    )
    parte: Literal["todas", "teste"] = Field(
        default="todas", title="Itens", description="teste: só a parte reservada para medir (mais rápido)."
    )
    perfil: str | None = Field(
        default=None,
        max_length=80,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso (ou da instalação).",
        json_schema_extra={"formato": "perfil_llm"},
    )


def _amostra_recente(conn: sqlite3.Connection, amostra: int | None) -> int:
    if amostra:
        from kinsight.calibracao_ia.amostra import amostra as obter

        return obter(conn, amostra)["id"]
    r = conn.execute("SELECT max(id) FROM ref_amostras").fetchone()[0]
    if r is None:
        raise ValueError("O caso ainda não tem amostra de referência: sorteie e rotule uma em Calibração da IA.")
    return r


@registrar
class ExperimentoCalibracao(Operacao):
    nome = "experimento_calibracao"
    titulo = "Experimento da calibração da IA"
    descricao = (
        "Refaz os pedidos que deram a nota dos itens rotulados da amostra de referência, com a variante "
        "escolhida do prompt, e compara com o rótulo do analista. Os resultados do caso não mudam."
    )
    Params = ParamsExperimento
    Resultado = resp.ResultadoExperimentoTarefa
    exclusiva = False  # grava só nas tabelas do experimento

    def rotulo(self, p: ParamsExperimento) -> str:
        return f"Experimento da calibração · {'com glossário' if p.variante == 'glossario' else 'prompt atual'}" + (
            " · só teste" if p.parte == "teste" else ""
        )

    def validar(self, p: ParamsExperimento, conn: sqlite3.Connection) -> None:
        from kinsight.calibracao_ia import glossario
        from kinsight.casos import ler_config

        aid = _amostra_recente(conn, p.amostra)
        if not conn.execute(
            "SELECT 1 FROM ref_itens WHERE amostra_id = ? AND relevancia IS NOT NULL", (aid,)
        ).fetchone():
            raise ValueError("Nenhum item da amostra foi rotulado ainda.")
        if p.variante == "glossario" and not glossario.carregar(conn):
            raise ValueError("O glossário não tem termos confirmados: confirme termos antes de testar com glossário.")
        provedor_da_analise(ParamsAnalise(perfil=p.perfil), ler_config(conn)).fechar()

    def executar(self, ctx: Contexto, p: ParamsExperimento) -> dict:
        from kinsight.calibracao_ia import experimento

        aid = _amostra_recente(ctx.conn, p.amostra)
        prov = provedor_da_analise(ParamsAnalise(perfil=p.perfil), ctx.config)
        try:
            ctx.log(f"Amostra #{aid} · perfil {prov.nome} ({prov.perfil.modelo}) · resultados do caso não mudam")
            _log_janela(ctx, prov)
            ctx.etapa("Refazendo os pedidos da amostra")
            uid = ctx.inst.execute("SELECT uid FROM tarefas WHERE id=?", (ctx.tarefa_id,)).fetchone()[0]
            r = experimento.executar(
                ctx.conn,
                prov,
                ctx.config,
                aid,
                variante=p.variante,
                parte=p.parte,
                usuario=ctx.usuario,
                tarefa_uid=uid,
                log=ctx.log,
                progresso=lambda f, t: ctx.progresso(f, t),
            )
        finally:
            prov.fechar()
        t = r["partes"]["teste"]
        b, v = t["base"], t["variante"]
        ctx.log(
            f"Parte de teste ({b['n']} itens): relevantes perdidos {b['perdidos']} → {v['perdidos']} · "
            f"falsos alarmes {b['falsos_alarmes']} → {v['falsos_alarmes']} · nota exata "
            f"{b['exata'] or 0:.0%} → {v['exata'] or 0:.0%}"
        )
        ctx.log(
            f"Itens com nota diferente da linha de base: {len(r['mudaram'])} ({r['melhorou']} melhoraram, "
            f"{r['piorou']} pioraram)"
        )
        return {k: v for k, v in r.items() if k != "mudaram"} | {"amostra_id": aid}


class ParamsGlossario(BaseModel):
    ia: bool = Field(
        default=True,
        title="Leitura pela IA",
        description="Além das menções já extraídas, a IA lê os itens e sugere apelidos, termos em "
        "código e gírias (leva algum tempo na GPU). Sem ela: só as menções (instantâneo).",
    )
    itens: int = Field(
        default=400,
        ge=20,
        le=5000,
        title="Itens a ler",
        description="Itens com nota 1 a 3, das conversas com mais itens relevantes.",
    )
    conversas: int = Field(default=15, ge=1, le=200, title="Conversas")
    perfil: str | None = Field(
        default=None,
        max_length=80,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso (ou da instalação).",
        json_schema_extra={"formato": "perfil_llm"},
    )


@registrar
class LevantarGlossario(Operacao):
    nome = "levantar_glossario"
    titulo = "Levantar termos do glossário"
    descricao = (
        "Sugere termos para o glossário do caso: nomes e apelidos que a análise já extraiu e se repetem "
        "(com as grafias parecidas agrupadas) e, opcionalmente, o que a IA encontra lendo os itens "
        "relevantes. Tudo nasce como sugestão: só entra no prompt o que o analista confirmar."
    )
    Params = ParamsGlossario
    Resultado = resp.ResultadoGlossario
    exclusiva = False  # grava só no glossário (e no registro de pedidos à IA)

    def rotulo(self, p: ParamsGlossario) -> str:
        return "Levantar termos do glossário" + (f" · IA lê até {p.itens} itens" if p.ia else " · só menções")

    def validar(self, p: ParamsGlossario, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config

        if not conn.execute("SELECT 1 FROM llm_itens LIMIT 1").fetchone():
            raise ValueError("Rode antes a análise por LLM: o levantamento parte do que ela classificou.")
        if p.ia:
            provedor_da_analise(ParamsAnalise(perfil=p.perfil), ler_config(conn)).fechar()

    def executar(self, ctx: Contexto, p: ParamsGlossario) -> dict:
        from kinsight.calibracao_ia import glossario

        ctx.etapa("Menções já extraídas pela análise")
        out: dict = {"mencoes": glossario.levantar_mencoes(ctx.conn)}
        ctx.log(f"{out['mencoes']} sugestão(ões) a partir das menções")
        if p.ia:
            prov = provedor_da_analise(ParamsAnalise(perfil=p.perfil), ctx.config)
            try:
                ctx.log(
                    f"Perfil {prov.nome} ({prov.perfil.modelo})" + (" · PROVEDOR EXTERNO" if prov.remoto else ""),
                    "aviso" if prov.remoto else "info",
                )
                _log_janela(ctx, prov)
                ctx.etapa("Leitura pela IA")
                out["ia"] = glossario.levantar_ia(
                    ctx.conn,
                    prov,
                    ctx.config,
                    n_itens=p.itens,
                    n_conversas=p.conversas,
                    log=ctx.log,
                    progresso=lambda f, t: ctx.progresso(f, t),
                )
            finally:
                prov.fechar()
            ctx.log(
                f"IA: {out['ia']['achados']} termo(s) encontrados no texto · {out['ia']['novos']} sugestão(ões) "
                f"nova(s) · {out['ia']['chamadas']} chamada(s), {out['ia']['reaproveitadas']} reaproveitada(s)"
            )
        out["sugeridos"] = ctx.conn.execute("SELECT count(*) FROM glossario WHERE estado = 'sugerido'").fetchone()[0]
        return out
