"""Transcrição com Whisper, adoção de transcrições e agrupamento de vozes."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import transcricao as resp
from kinsight.casos import ConfigCaso
from kinsight.db import copia_seguranca
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.comum import _avisar_gpu, ler_identificadores

# ─── Transcrição com Whisper (Etapa 4b) ──────────────────────────────────────

VELOCIDADE_WHISPER = {"large-v3": 13.0, "large-v3-turbo": 30.0}  # × tempo real, RTX 3060 (float16 ≈ int8_float16)


def _vocabulario(ctx: Contexto) -> list[str] | None:
    """Vocabulário do caso para o Whisper, se ligado em Configurar caso (None: transcrição sem ele)."""
    from kinsight.transcricao import vocabulario

    return vocabulario(ctx.conn) if ctx.config.glossario_na_transcricao else None


def _log_vocabulario(ctx: Contexto, tr) -> None:
    if not ctx.config.glossario_na_transcricao:
        return
    if tr.hotwords:
        ctx.log(f"Vocabulário do caso enviado ao Whisper ({len(tr.hotwords.split(', '))} termos): {tr.hotwords}")
    else:
        ctx.log(
            "Glossário na transcrição ligado, mas não há nomes nem termos confirmados: o Whisper roda sem vocabulário.",
            "aviso",
        )


class ParamsTranscricao(BaseModel):
    escopo: Literal["relevantes", "duvidosas", "todos"] = Field(
        default="relevantes",
        title="Quais áudios",
        description="relevantes = relevância 2 ou 3; duvidosas = transcrição do IPED com baixa confiança ou vazia.",
    )
    avaliacao: str | None = Field(
        default=None,
        max_length=60,
        title="Amostra de avaliação",
        description="Transcreve só os áudios desta avaliação às cegas.",
    )
    audios: list[int] = Field(default_factory=list, max_length=100_000, title="Áudios (IDs)")
    conversas: list[int] = Field(default_factory=list, title="Conversas", json_schema_extra={"formato": "conversas"})
    limite: int | None = Field(default=None, ge=1, title="Limite de áudios")
    modelo: str | None = Field(
        default=None, max_length=60, title="Modelo", description="Vazio: o do config.yaml (transcricao.modelo)."
    )
    refazer: bool = Field(default=False, title="Refazer", description="Transcreve de novo mesmo os já feitos.")
    adotar: bool = Field(
        default=False,
        title="Adotar o que for ficando pronto",
        description="Passa a usar cada transcrição assim que é gravada (as suspeitas de texto inventado ficam "
        "de fora), em vez de esperar a tarefa terminar. Se a tarefa for cancelada ou cair, o que já foi feito "
        "já está em uso.",
    )


def _cfg_transcricao(p: ParamsTranscricao | None = None):
    from kinsight.config import get_config

    cfg = get_config()
    t = cfg.transcricao
    if p is not None and p.modelo:
        t = t.model_copy(update={"modelo": p.modelo})
    return cfg, t


def _ids_transcricao(conn: sqlite3.Connection, p: ParamsTranscricao) -> list[int]:
    from kinsight.transcricao import selecionar

    audios = list(p.audios)
    if p.avaliacao:
        audios += [
            r[0] for r in conn.execute("SELECT audio_id FROM avaliacoes_transcricao WHERE nome = ?", (p.avaliacao,))
        ]
        if not audios:
            raise ValueError(f"Avaliação {p.avaliacao} não encontrada.")
    return selecionar(
        conn, "todos" if audios else p.escopo, audios=audios or None, conversas=p.conversas or None, limite=p.limite
    )


@registrar
class TranscreverWhisper(Operacao):
    nome = "transcrever"
    titulo = "Transcrever com Whisper"
    descricao = (
        "Transcreve de novo os áudios com o faster-whisper (local, na GPU) e grava como uma nova versão, "
        "sem apagar a do IPED. Nada muda no que está em uso até a versão ser adotada."
    )
    Params = ParamsTranscricao
    Previa = resp.PreviaTranscricao
    Resultado = resp.ResultadoTranscricao
    tem_previa = True
    exclusiva = False  # grava só na tabela de versões

    def rotulo(self, p: ParamsTranscricao) -> str:
        alvo = (
            f"amostra {p.avaliacao}"
            if p.avaliacao
            else f"{len(p.audios)} áudio(s)"
            if p.audios
            else {"relevantes": "relevantes", "duvidosas": "duvidosas", "todos": "todos os áudios"}[p.escopo]
        )
        return f"Transcrever com Whisper · {alvo}"

    def prever(self, p: ParamsTranscricao, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.transcricao import pendentes, versao_whisper

        _, t = _cfg_transcricao(p)
        ids = _ids_transcricao(conn, p)
        versao = versao_whisper(t, config.glossario_na_transcricao)
        falta = ids if p.refazer else pendentes(conn, ids, versao)
        dur = 0.0
        for i in range(0, len(falta), 900):
            parte = falta[i : i + 900]
            dur += conn.execute(
                f"SELECT coalesce(sum(duracao), 0) FROM (SELECT DISTINCT coalesce(sha256, id), duracao "
                f"FROM audios WHERE id IN ({','.join('?' * len(parte))}))",
                parte,
            ).fetchone()[0]
        vel = VELOCIDADE_WHISPER.get(t.modelo, 10.0)
        return {
            "modelo": t.modelo,
            "versao": versao,
            "audios": len(ids),
            "pendentes": len(falta),
            "horas_audio": round(dur / 3600, 1),
            "segundos": int(dur / vel) + 60,
            "velocidade": vel,
        }

    def executar(self, ctx: Contexto, p: ParamsTranscricao) -> dict:
        from kinsight.db import audit
        from kinsight.transcricao import Transcritor, adotar, transcrever

        cfg, t = _cfg_transcricao(p)
        ids = _ids_transcricao(ctx.conn, p)
        _avisar_gpu(ctx)
        ctx.etapa(f"Carregando o modelo {t.modelo}")
        tr = Transcritor(t, cfg.resolve(t.dir_modelos), _vocabulario(ctx))
        try:
            ctx.log(
                f"Modelo {t.modelo} ({t.compute_type}, {t.device}) · versão {tr.versao} · {len(ids)} áudios no escopo"
            )
            _log_vocabulario(ctx, tr)
            ctx.etapa("Transcrevendo", len(ids))
            adotados: list[int] = []

            def adotar_lote(lote: list[int]) -> None:
                r = adotar(ctx.conn, tr.versao, limiar_confianca=ctx.config.confianca_baixa, audios=lote)
                ctx.conn.commit()
                if r["trocados"]:
                    adotados.extend(lote)

            try:
                st = transcrever(
                    ctx.conn,
                    tr,
                    ids,
                    refazer=p.refazer,
                    cancelado=ctx.verificar_cancelamento,
                    progresso=lambda f, tot: ctx.progresso(f, tot, f"{f} de {tot}"),
                    ao_gravar=adotar_lote if p.adotar else None,
                )
            finally:
                # Uma linha de auditoria com o que foi adotado, inclusive quando a tarefa é cancelada no meio.
                if adotados:
                    audit(
                        ctx.conn,
                        ctx.usuario,
                        "adotar_transcricao",
                        tr.versao,
                        json.dumps({"trocados": len(adotados), "origem": "transcrever", "audios": adotados}),
                    )
                    ctx.conn.commit()
                    ctx.log(f"{len(adotados)} áudio(s) passaram a usar {tr.versao}.")
        finally:
            tr.fechar()
        vel = st.segundos_audio / st.segundos_proc if st.segundos_proc else None
        ctx.log(
            f"{st.transcritos} transcritos · {st.herdados} com o mesmo conteúdo de outro · {st.sem_arquivo} sem "
            f"arquivo · {st.suspeitas} suspeitos de texto inventado · {st.vazias} sem fala"
            + (f" · {vel:.1f}× o tempo real" if vel else "")
        )
        if st.sem_vocabulario:
            ctx.log(
                f"{st.sem_vocabulario} áudio(s) em que o Whisper copiou o vocabulário do caso no lugar da fala: "
                f"transcritos de novo sem ele (anotado nos parâmetros de cada um).",
                "aviso",
            )
        for e in st.erros:
            ctx.log(e, "aviso")
        return {
            "versao": tr.versao,
            "transcritos": st.transcritos,
            "herdados": st.herdados,
            "sem_arquivo": st.sem_arquivo,
            "falhas": st.falhas,
            "suspeitas": st.suspeitas,
            "vazias": st.vazias,
            "horas_audio": round(st.segundos_audio / 3600, 2),
            "velocidade": round(vel, 1) if vel else None,
            "adotados": len(adotados),
        }


class ParamsAdocao(BaseModel):
    versao: str = Field(
        min_length=1,
        max_length=60,
        title="Versão",
        description='Ex.: "whisper:large-v3:fp16". "iped" volta à transcrição original.',
    )
    audios: list[int] = Field(
        default_factory=list,
        max_length=100_000,
        title="Áudios (IDs)",
        description="Vazio: todos os que têm essa versão.",
    )
    incluir_suspeitas: bool = Field(
        default=False,
        title="Incluir suspeitas",
        description="Adota também transcrições marcadas como possível texto inventado.",
    )


@registrar
class AdotarTranscricao(Operacao):
    nome = "adotar_transcricao"
    titulo = "Adotar transcrição"
    descricao = (
        "Passa a usar outra versão da transcrição (ou volta à do IPED). A versão original é guardada; "
        "a busca se atualiza na hora; o índice semântico e a análise por LLM precisam ser rodados de novo "
        "(só o que mudou é refeito)."
    )
    Params = ParamsAdocao
    Previa = resp.PreviaAdocao
    Resultado = resp.ResultadoAdocao
    tem_previa = True

    def rotulo(self, p: ParamsAdocao) -> str:
        return f"Adotar transcrição · {p.versao}" + (f" · {len(p.audios)} áudio(s)" if p.audios else "")

    def validar(self, p: ParamsAdocao, conn: sqlite3.Connection) -> None:
        from kinsight.transcricao import VERSAO_IPED

        if (
            p.versao != VERSAO_IPED
            and not conn.execute("SELECT 1 FROM transcricoes WHERE versao = ? LIMIT 1", (p.versao,)).fetchone()
        ):
            raise ValueError(f"Não há transcrições na versão {p.versao}.")

    def prever(self, p: ParamsAdocao, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        w, prm = ["versao = ?"], [p.versao]
        if p.audios:
            w.append(f"audio_id IN ({','.join('?' * len(p.audios))})")
            prm += p.audios
        r = conn.execute(
            f"SELECT count(*), sum(suspeita IS NOT NULL) FROM transcricoes WHERE {' AND '.join(w)}", prm
        ).fetchone()
        ja = conn.execute(
            "SELECT count(*) FROM audios WHERE coalesce(transcricao_versao, 'iped') = ?", (p.versao,)
        ).fetchone()[0]
        conversas = conn.execute(
            f"SELECT count(DISTINCT a.conversa_id) FROM transcricoes t JOIN audios a ON "
            f"a.id = t.audio_id WHERE {' AND '.join('t.' + x for x in w)}",
            prm,
        ).fetchone()[0]
        return {"com_versao": r[0], "suspeitas": r[1] or 0, "ja_em_uso": ja, "conversas_afetadas": conversas}

    def executar(self, ctx: Contexto, p: ParamsAdocao) -> dict:
        from kinsight.db import audit, caminho_do_banco
        from kinsight.transcricao import adotar

        ctx.etapa("Cópia de segurança do banco")
        banco = caminho_do_banco(ctx.conn)
        destino = ctx.caso.dir_backups / f"caso.antes-adotar-{datetime.now():%Y%m%d-%H%M%S}.db"
        if banco:
            copia_seguranca(ctx.conn, destino)
            ctx.log(f"Cópia de segurança: {destino}")
        ctx.etapa("Trocando o texto em uso")
        r = adotar(
            ctx.conn,
            p.versao,
            limiar_confianca=ctx.config.confianca_baixa,
            audios=p.audios or None,
            incluir_suspeitas=p.incluir_suspeitas,
        )
        audit(ctx.conn, ctx.usuario, "adotar_transcricao", p.versao, json.dumps(r | {"backup": str(destino)}))
        ctx.log(
            f"{r['trocados']} áudios passaram a usar {p.versao}. Próximos passos: indexar a busca semântica e "
            "rodar de novo a análise por LLM (só os blocos com texto novo são refeitos)."
        )
        ler_identificadores(ctx)
        return r | {"backup": str(destino)}


# ─── Vozes (Etapa 4a) ────────────────────────────────────────────────────────

VELOCIDADE_VOZ = 120.0  # × tempo real, medido: RTX 3060


class ParamsVozes(BaseModel):
    limiar: float | None = Field(
        default=None,
        ge=0.1,
        le=0.95,
        title="Limiar de semelhança",
        description="Vazio: o do config.yaml (vozes.limiar, 0,5). Maior = vozes mais "
        "estritas (mais áudios sem voz definida).",
    )
    so_agrupar: bool = Field(
        default=False,
        title="Só reagrupar",
        description="Não calcula vetores novos; só refaz o agrupamento e as sugestões.",
    )
    refazer_vetores: bool = Field(
        default=False,
        title="Recalcular os vetores",
        description="Calcula de novo a impressão de voz de todos os áudios.",
    )
    fontes: list[int] = Field(
        default_factory=list,
        max_length=500,
        title="Só estas fontes",
        description="Calcula as impressões só dos áudios delas; o agrupamento é sempre do caso todo (o mesmo falante "
        "aparece em várias fontes).",
    )


def _cfg_vozes(p: ParamsVozes | None = None):
    from kinsight.config import get_config

    cfg = get_config()
    v = cfg.vozes
    if p is not None and p.limiar is not None:
        v = v.model_copy(update={"limiar": p.limiar})
    return cfg, v


@registrar
class AgruparVozes(Operacao):
    nome = "agrupar_vozes"
    titulo = "Agrupar vozes"
    descricao = (
        "Calcula a impressão de voz de cada áudio (local, na GPU), agrupa os áudios pela voz e sugere "
        "quais vozes são dos titulares das contas e dos contatos. É pista para orientar a análise, não "
        "perícia de locutor: as identidades só valem depois de confirmadas na página Vozes."
    )
    Params = ParamsVozes
    Previa = resp.PreviaVozes
    Resultado = resp.ResultadoVozes
    tem_previa = True
    exclusiva = False  # grava só nas próprias tabelas

    def rotulo(self, p: ParamsVozes) -> str:
        from kinsight.tarefas.operacoes.analise.busca import nas_fontes

        return nas_fontes(self.titulo, p.fontes)

    def prever(self, p: ParamsVozes, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.vozes.extracao import pendentes

        _, v = _cfg_vozes(p)
        ids = [] if p.so_agrupar else pendentes(conn, v.modelo, p.refazer_vetores, p.fontes or None)
        dur = 0.0
        for i in range(0, len(ids), 900):
            parte = ids[i : i + 900]
            dur += conn.execute(
                f"SELECT coalesce(sum(duracao), 0) FROM audios WHERE id IN ({','.join('?' * len(parte))})", parte
            ).fetchone()[0]
        return {
            "pendentes": len(ids),
            "horas_audio": round(dur / 3600, 1),
            "segundos": int(dur / VELOCIDADE_VOZ) + 30,
            "com_vetor": conn.execute("SELECT count(*) FROM voz_vetores WHERE situacao = 'ok'").fetchone()[0],
            "limiar": v.limiar,
        }

    def executar(self, ctx: Contexto, p: ParamsVozes) -> dict:
        from kinsight.vozes.agrupamento import agrupar, validacao
        from kinsight.vozes.extracao import Extrator, extrair, pendentes

        cfg, v = _cfg_vozes(p)
        out: dict = {"limiar": v.limiar}
        if not p.so_agrupar:
            ids = pendentes(ctx.conn, v.modelo, p.refazer_vetores, p.fontes or None)
            if ids:
                ctx.etapa("Carregando o modelo de voz")
                ext = Extrator(v, cfg.resolve(cfg.transcricao.dir_modelos))
                try:
                    ctx.etapa("Calculando as impressões de voz", len(ids))
                    st = extrair(
                        ctx.conn,
                        ext,
                        ids,
                        cancelado=ctx.verificar_cancelamento,
                        progresso=lambda f, t: ctx.progresso(f, t, f"{f} de {t}"),
                    )
                finally:
                    ext.fechar()
                ctx.log(
                    f"{st.ok} com fala suficiente · {st.pouca_fala} com pouca fala · {st.ilegiveis} ilegíveis · "
                    f"{st.herdados} com o mesmo conteúdo de outro · {st.sem_arquivo} sem arquivo"
                )
                for e in st.erros:
                    ctx.log(e, "aviso")
                out["vetores"] = vars(st) | {"erros": len(st.erros)}
        ctx.etapa("Agrupando")
        r = agrupar(ctx.conn, v, v.modelo)
        ctx.log(
            f"{r.vozes} vozes ({r.herdadas} mantidas da execução anterior) · {r.audios_com_voz} áudios com voz · "
            f"{r.sem_voz} sem voz definida · {r.sugestoes} sugestões de identidade"
        )
        for val in validacao(ctx.conn):
            if val["explicado"] is not None:
                ctx.log(
                    f"Conferência na conversa #{val['conversa_id']} (entre contas apreendidas): "
                    f"{val['explicado']:.0%} dos áudios com voz atribuídos a um dos dois titulares."
                )
        return out | vars(r)
