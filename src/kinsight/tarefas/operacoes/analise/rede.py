"""IA na rede de vínculos: relação entre pares e papel."""

from __future__ import annotations

import sqlite3
from typing import Literal

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import analise as resp
from kinsight.casos import ConfigCaso
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.analise.base import (
    ParamsAnalise,
    _log_janela,
    provedor_da_analise,
)
from kinsight.tarefas.operacoes.analise.sintese import SEG_CHAMADA


class ParamsRedeIA(BaseModel):
    perfil: str | None = Field(
        default=None,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso.",
        json_schema_extra={"formato": "perfil_llm"},
    )
    pares: list[str] = Field(
        default_factory=list,
        max_length=200,
        title="Pares (relacionamento)",
        description="Nós da rede no formato a|b: descreve o relacionamento de cada par.",
    )
    nos: list[str] = Field(
        default_factory=list,
        max_length=200,
        title="Pessoas (papel provável)",
        description="Nós da rede: sugere o papel provável de cada pessoa.",
    )
    mais_fortes: int = Field(
        default=0,
        ge=0,
        le=50,
        title="Pares mais fortes",
        description="Também descreve os N pares de pessoas com mais itens entre si.",
    )
    comunidade: int | None = Field(
        default=None,
        ge=1,
        title="Comunidade",
        description="Também sugere o papel de cada pessoa desta comunidade.",
    )
    juntar: list[int] = Field(
        default_factory=list,
        max_length=50,
        title="Aparelhos com as contas juntadas",
        description="Fontes cujas contas viram um titular só (como na página Rede).",
    )
    contas: dict[int, Literal["junta", "separada", "oculta"]] = Field(
        default_factory=dict,
        title="Estado de cada conta",
        description="Conta → junta, separada ou oculta, como escolhido na página Rede (vale sobre o aparelho).",
    )
    refazer: bool = Field(
        default=False, title="Refazer", description="Gera de novo mesmo o que não mudou desde a última vez."
    )


def _rede_ia(conn: sqlite3.Connection, tz: str, p: ParamsRedeIA):
    """A rede do caso com as contas juntadas que a tarefa pede (e que os nós ``a:<fonte>`` escolhidos pedem)."""
    from kinsight.rede import ia as ri

    nos = (*p.nos, *(x for par in p.pares for x in par.split("|")))
    return ri.montar_rede(conn, tz, *nos, juntar=p.juntar, contas=p.contas)


def _alvos_rede(p: ParamsRedeIA, r) -> tuple[list[tuple[str, str]], list[str]]:
    from kinsight.rede import ia as ri

    pares: list[tuple[str, str]] = []
    for x in p.pares:
        a, _, b = x.partition("|")
        if not a or not b or a == b:
            raise ValueError(f"Par inválido: {x!r} (use a|b com dois nós diferentes).")
        pares.append(ri.par(a, b))
    pares += ri.pares_mais_fortes(r, p.mais_fortes) if p.mais_fortes else []
    nos = list(p.nos) + (ri.pessoas_da_comunidade(r, p.comunidade) if p.comunidade else [])
    return list(dict.fromkeys(pares)), list(dict.fromkeys(nos))


@registrar
class RedeIA(Operacao):
    nome = "rede_ia"
    titulo = "IA na rede de vínculos"
    descricao = (
        "Descreve o relacionamento de pares de pessoas (síntese, natureza, marcos, assuntos e pontos de atenção, "
        "com os itens que sustentam cada afirmação) e sugere o papel provável de pessoas, com confiança, "
        "justificativa e o que contradiz. É sugestão: confirme ou descarte na página Rede."
    )
    Params = ParamsRedeIA
    Previa = resp.PreviaRedeIA
    Resultado = resp.ResultadoRedeIA
    tem_previa = True
    exclusiva = False  # grava só nas próprias tabelas

    def rotulo(self, p: ParamsRedeIA) -> str:
        partes = []
        if p.pares or p.mais_fortes:
            partes.append(f"{len(p.pares) + p.mais_fortes} relacionamento(s)")
        if p.nos or p.comunidade:
            partes.append(
                f"papel de {len(p.nos)} pessoa(s)" + (f" + comunidade {p.comunidade}" if p.comunidade else "")
            )
        return "IA na rede · " + (" · ".join(partes) or "nada")

    def validar(self, p: ParamsRedeIA, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config

        if not (p.pares or p.nos or p.mais_fortes or p.comunidade):
            raise ValueError("Escolha ao menos um par, uma pessoa, os pares mais fortes ou uma comunidade.")
        for x in p.pares:
            a, _, b = x.partition("|")
            if not a or not b or a == b:
                raise ValueError(f"Par inválido: {x!r} (use a|b com dois nós diferentes).")
        provedor_da_analise(ParamsAnalise(perfil=p.perfil), ler_config(conn)).fechar()

    def prever(self, p: ParamsRedeIA, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.config import get_config
        from kinsight.llm.provedores import endpoint_remoto, perfil_por_nome
        from kinsight.rede import ia as ri

        try:
            perfil = perfil_por_nome(get_config(), p.perfil or config.llm_perfil)[1]
        except ValueError:
            perfil = None
        r = _rede_ia(conn, config.timezone, p)
        pares, nos = _alvos_rede(p, r)
        n_rel = itens = sem = amostras = 0
        for a, b in pares:
            m = ri.material_relacao(conn, r, a, b)
            n_rel += ri.chamadas_relacao(m, perfil)
            itens += len(m.linhas)
            sem += not m.linhas
            amostras += m.amostra
        seg = n_rel * SEG_CHAMADA["dossie"] + len(nos) * SEG_CHAMADA["fatos"]
        return {
            "pares": len(pares),
            "pessoas": len(nos),
            "sem_material": sem,
            "itens": itens,
            "amostras": amostras,
            "chamadas_relacao": n_rel,
            "chamadas_papel": len(nos),
            "remoto": bool(perfil and endpoint_remoto(perfil.base_url)),
            "segundos": seg,
            "observacao": "Estimativa sem contar o que não mudou desde a última vez (é reaproveitado). Os papéis são "
            "sugeridos depois dos relacionamentos e usam o que eles disserem.",
        }

    def executar(self, ctx: Contexto, p: ParamsRedeIA) -> dict:
        from kinsight.entidades.resolucao import ConsultaIA
        from kinsight.llm.provedores import ErroLLM
        from kinsight.rede import ia as ri

        conn = ctx.conn
        prov = provedor_da_analise(ParamsAnalise(perfil=p.perfil), ctx.config)
        try:
            ia = ConsultaIA(conn, prov, "sintese_ia")
            ctx.log(f"Perfil {prov.nome} · {prov.perfil.modelo}")
            _log_janela(ctx, prov)
            r = _rede_ia(conn, ctx.config.timezone, p)
            pares, nos = _alvos_rede(p, r)
            falhas: list[str] = []
            out = {}
            for nome, alvos, mat, gerar in (
                ("relacoes", pares, lambda x: ri.material_relacao(conn, r, *x), ri.gerar_relacao),
                ("papeis", nos, lambda x: ri.material_papel(conn, r, x), ri.gerar_papel),
            ):
                feito = {"redigidos": 0, "sem_mudanca": 0, "sem_material": 0, "refs_invalidas": 0, "sem_fonte": 0}
                out[nome] = feito
                if not alvos:
                    continue
                ctx.etapa("Relacionamentos" if nome == "relacoes" else "Papel provável", len(alvos))
                for i, alvo in enumerate(alvos):
                    ctx.verificar_cancelamento()
                    rotulo = (
                        " – ".join(r.nos.get(x, {}).get("label", x) for x in alvo)
                        if isinstance(alvo, tuple)
                        else r.nos.get(alvo, {}).get("label", alvo)
                    )
                    ctx.progresso(i, len(alvos), f"{rotulo} · {ia.chamadas} chamadas")
                    try:
                        res = gerar(conn, ia, mat(alvo), ctx.config.briefing, refazer=p.refazer)
                    except (ri.SemMaterial, KeyError) as e:
                        feito["sem_material"] += 1
                        ctx.log(f"{rotulo}: {e.args[0] if e.args else e}", "aviso")
                        continue
                    except ErroLLM as e:
                        conn.commit()
                        falhas.append(f"{rotulo}: {e}")
                        ctx.log(f"{rotulo}: falha na IA ({e}); rode de novo para completar.", "aviso")
                        continue
                    feito["sem_mudanca" if res.reaproveitado else "redigidos"] += 1
                    feito["refs_invalidas"] += res.refs_invalidas
                    feito["sem_fonte"] += res.sem_fonte
                ctx.progresso(len(alvos), len(alvos))
                ctx.log(
                    f"{'Relacionamentos' if nome == 'relacoes' else 'Papéis'}: {feito['redigidos']} gerados · "
                    f"{feito['sem_mudanca']} sem mudança · {feito['sem_material']} sem material · "
                    f"{feito['refs_invalidas']} referências inválidas removidas · {feito['sem_fonte']} sem item de "
                    "apoio (marcadas)"
                )
            return out | {
                "chamadas": ia.chamadas,
                "reaproveitadas": ia.reaproveitadas,
                "tokens_entrada": ia.tokens_entrada,
                "tokens_saida": ia.tokens_saida,
                "falhas": falhas,
            }
        finally:
            prov.fechar()
