"""Rostos: detecção e agrupamento."""

from __future__ import annotations

import json
import sqlite3

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import rostos as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.comum import _avisar_gpu

# ─── Rostos ──────────────────────────────────────────────────────────────────

SEGUNDOS_ROSTO = {"gpu": 0.08, "cpu": 0.5}  # por imagem (medido na CPU com 2 threads: 0,5 s)
SEGUNDOS_ROSTO_QUADRO = {"gpu": 0.06, "cpu": 0.6}  # por quadro de vídeo examinado


class ParamsRostos(BaseModel):
    imagens: bool = Field(
        default=True, title="Imagens", description="Imagens anexadas às mensagens e arquivos do aparelho."
    )
    videos: bool = Field(
        default=True, title="Vídeos", description="Um quadro por segundo; fica o melhor quadro de cada rosto."
    )
    perfis: bool = Field(
        default=True,
        title="Fotos de perfil",
        description="Miniaturas do WhatsApp (96 px): os rostos saem pequenos, servem para busca.",
    )
    conversas: list[int] = Field(default_factory=list, title="Só estas conversas")
    fontes: list[int] = Field(
        default_factory=list,
        max_length=500,
        title="Só estas fontes",
        description="IDs das fontes; vazio: o caso todo. O agrupamento no fim junta sempre o caso todo.",
    )
    anexos: list[int] = Field(default_factory=list, title="Só estes anexos")
    itens: list[int] = Field(default_factory=list, title="Só os anexos destes itens")
    limite: int | None = Field(default=None, ge=1, title="No máximo N arquivos")
    incluir_google_fotos: bool = Field(
        default=False,
        title="Incluir o Google Fotos",
        description="As mídias do Google Fotos ficam fora, a menos que se peça ou se escolham itens ou conversas.",
    )
    refazer: bool = Field(
        default=False,
        title="Refazer os que deram erro",
        description="Os exames que deram certo ficam (os rostos podem ter decisões do analista).",
    )
    so_erros: bool = Field(
        default=False,
        title="Só os com erro",
        description="Com Refazer: percorre só os que deram erro (e os que faltam), não os já examinados com sucesso.",
    )
    agrupar: bool = Field(
        default=True,
        title="Agrupar no fim",
        description='Agrupa os rostos parecidos ("Rosto N") e sugere identidades; rápido, na '
        "CPU. Mantém as decisões do analista.",
    )


def _gpu_rostos() -> bool:
    try:
        import onnxruntime as ort
    except ImportError:
        return False
    return "CUDAExecutionProvider" in ort.get_available_providers()


@registrar
class DetectarRostos(Operacao):
    nome = "detectar_rostos"
    titulo = "Detectar rostos"
    descricao = (
        "Acha os rostos nas imagens, nos vídeos e nas fotos de perfil (local, GPU se houver), avalia a "
        "qualidade de cada um e guarda o recorte e o vetor para a busca e o agrupamento. Cada conteúdo é "
        "examinado uma vez. É pista para orientar a análise, não perícia de comparação facial."
    )
    Params = ParamsRostos
    Previa = resp.PreviaRostos
    Resultado = resp.ResultadoRostos
    tem_previa = True
    exclusiva = False  # grava só nas próprias tabelas

    def _fila(self, p: ParamsRostos, conn: sqlite3.Connection):
        from kinsight.rostos.deteccao import fila

        return fila(
            conn,
            imagens=p.imagens,
            videos=p.videos,
            perfis=p.perfis,
            conversas=p.conversas or None,
            anexos=p.anexos or None,
            itens=p.itens or None,
            limite=p.limite,
            pendentes=not p.refazer or p.so_erros,
            com_erro=p.refazer and p.so_erros,
            google_fotos=p.incluir_google_fotos,
            fontes=p.fontes or None,
        )

    def rotulo(self, p: ParamsRostos) -> str:
        alvo = (
            (f" · fonte #{p.fontes[0]}" if len(p.fontes) == 1 else f" · {len(p.fontes)} fontes" if p.fontes else "")
            + (f" · {len(p.conversas)} conversa(s)" if p.conversas else "")
            + (f" · {len(p.anexos)} anexo(s)" if p.anexos else "")
            + (f" · {len(p.itens)} item(ns)" if p.itens else "")
            + (" · com o Google Fotos" if p.incluir_google_fotos else "")
        )
        return self.titulo + alvo

    def prever(self, p: ParamsRostos, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.config import get_config
        from kinsight.rostos import situacao

        itens = self._fila(p, conn)
        cfg = get_config().rostos
        dev = "gpu" if cfg.device.startswith("cuda") and _gpu_rostos() else "cpu"
        n = {t: sum(1 for i in itens if i.tipo == t) for t in ("imagem", "video", "perfil")}
        dur = 0.0
        ids = [i.anexo_id for i in itens if i.tipo == "video"]
        for k in range(0, len(ids), 900):
            parte = ids[k : k + 900]
            dur += (
                conn.execute(
                    f"SELECT coalesce(sum(min(a.duracao, ?)), 0) FROM anexos x JOIN audios a ON "
                    f"a.id = x.audio_id WHERE x.id IN ({','.join('?' * len(parte))})",
                    (cfg.video_max_quadros / cfg.video_fps, *parte),
                ).fetchone()[0]
                or 0
            )
        quadros = dur * cfg.video_fps if dur else n["video"] * 30 * cfg.video_fps
        seg = (n["imagem"] + n["perfil"]) * SEGUNDOS_ROSTO[dev] + quadros * SEGUNDOS_ROSTO_QUADRO[dev] + 10
        return {
            "arquivos": len(itens),
            "por_tipo": n,
            "quadros_estimados": int(quadros),
            "dispositivo": dev,
            "segundos": int(seg),
            "ja_examinados": situacao(conn)["examinados"],
        }

    def executar(self, ctx: Contexto, p: ParamsRostos) -> dict:
        from kinsight.config import get_config
        from kinsight.rostos import AVISO
        from kinsight.rostos.deteccao import detectar
        from kinsight.rostos.motor import FaltaModelo, Motor

        cfg = get_config()
        itens = self._fila(p, ctx.conn)
        if not itens:
            ctx.log("Nada a examinar: todas as imagens, vídeos e fotos de perfil escolhidos já foram examinados.")
            return {"arquivos": 0}
        ctx.etapa("Carregando os modelos de rosto")
        if cfg.rostos.device.startswith("cuda"):
            _avisar_gpu(ctx, "os modelos de rosto")
        try:
            motor = Motor(cfg.rostos, cfg.base_dir)
        except FaltaModelo as e:
            raise ValueError(str(e)) from e
        if cfg.rostos.device.startswith("cuda") and motor.dispositivo == "cpu":
            ctx.log(
                "onnxruntime sem GPU: os rostos são examinados na CPU (mais lento). Para usar a GPU, instale o "
                "onnxruntime-gpu (README).",
                "aviso",
            )
        ctx.log(f"Motor {motor.versao} ({motor.dispositivo}). {AVISO}")
        ctx.etapa("Examinando os rostos", len(itens))
        st = detectar(
            ctx.conn,
            motor,
            itens,
            refazer=p.refazer,
            usuario=ctx.usuario,
            cancelado=ctx.verificar_cancelamento,
            progresso=lambda f, t, det=None: ctx.progresso(f, t, f"{f} de {t} · {det}" if det else f"{f} de {t}"),
        )
        q = st.qualidade
        ctx.log(
            f"{st.examinados} arquivos examinados ({st.quadros} quadros de vídeo) · {st.herdados} com o mesmo "
            f"conteúdo de outro já examinado · {st.sem_arquivo} sem arquivo · {st.com_rosto} com rosto · "
            f"{st.sem_rosto} sem rosto · {st.ilegiveis} ilegíveis"
        )
        ctx.log(
            f"{st.rostos} rostos: {q['boa']} de qualidade boa, {q['media']} média, {q['ruim']} ruim (pequeno, "
            "borrado ou de lado: fica fora do agrupamento, mas aparece na busca)."
        )
        for e in st.erros[:20]:
            ctx.log(e, "aviso")
        audit(
            ctx.conn,
            ctx.usuario or "cli",
            "detectar_rostos",
            motor.versao,
            json.dumps({k: v for k, v in vars(st).items() if k != "erros"} | {"erros": len(st.erros)}),
        )
        ctx.conn.commit()
        out = {k: v for k, v in vars(st).items() if k != "erros"} | {
            "erros": len(st.erros),
            "motor": motor.versao,
            "dispositivo": motor.dispositivo,
        }
        if p.agrupar:
            out["agrupamento"] = _agrupar_rostos(ctx)
        return out


def _agrupar_rostos(ctx: Contexto) -> dict:
    from kinsight.config import get_config
    from kinsight.rostos.agrupamento import agrupar

    ctx.etapa("Agrupando os rostos")
    r = agrupar(ctx.conn, get_config().rostos)
    ctx.log(
        f"{r.grupos} grupos de rostos ({r.herdados} mantidos da execução anterior) · {r.com_grupo} de "
        f"{r.rostos} rostos de qualidade boa ou média num grupo · {r.sugestoes} sugestões de identidade"
    )
    audit(ctx.conn, ctx.usuario or "cli", "agrupar_rostos", r.motor, json.dumps(vars(r)))
    ctx.conn.commit()
    return vars(r)


class ParamsAgruparRostos(BaseModel):
    pass


@registrar
class AgruparRostos(Operacao):
    nome = "agrupar_rostos"
    titulo = "Agrupar rostos"
    descricao = (
        'Junta os rostos parecidos em grupos ("Rosto N") e sugere de quem são: foto de perfil, documento '
        "de identidade, selfies enviadas pelo mesmo número. Rápido, na CPU; mantém as decisões do analista "
        "(fusões, separações, rostos postos ou tirados, identidades). É pista para orientar a análise, não "
        "perícia de comparação facial."
    )
    Params = ParamsAgruparRostos
    Previa = resp.PreviaAgruparRostos
    Resultado = resp.ResultadoAgrupamentoRostos
    tem_previa = True
    exclusiva = False  # grava só nas próprias tabelas

    def prever(self, p: ParamsAgruparRostos, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.rostos.grupos import situacao

        n = conn.execute("SELECT count(*) FROM rostos WHERE qualidade IN ('boa', 'media')").fetchone()[0]
        return {"rostos": n, "segundos": 5 + n // 2000} | situacao(conn)

    def executar(self, ctx: Contexto, p: ParamsAgruparRostos) -> dict:
        if not ctx.conn.execute("SELECT 1 FROM rostos LIMIT 1").fetchone():
            ctx.log('Nenhum rosto detectado ainda: rode antes "Detectar rostos".')
            return {"grupos": 0}
        return _agrupar_rostos(ctx)
