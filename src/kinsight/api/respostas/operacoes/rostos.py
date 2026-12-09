"""Detecção e agrupamento dos rostos."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.rostos import GruposSituacao


class ArquivosPorTipo(Resposta):
    imagem: int
    video: int
    perfil: int


class PreviaRostos(Resposta):
    arquivos: int
    por_tipo: ArquivosPorTipo
    quadros_estimados: int
    dispositivo: Literal["gpu", "cpu"]
    segundos: int
    ja_examinados: int


class QualidadeRostos(Resposta):
    boa: int
    media: int
    ruim: int


class ResultadoAgrupamentoRostos(Resposta):
    """Sem nenhum rosto detectado, só ``grupos`` (zero)."""

    grupos: int
    rostos: int | None = None  # rostos que entraram no agrupamento (qualidade boa ou média)
    com_grupo: int | None = None
    herdados: int | None = None
    sugestoes: int | None = None
    motor: str | None = None


class ResultadoRostos(Resposta):
    """Nada a examinar: só ``arquivos`` (zero)."""

    arquivos: int | None = None
    examinados: int | None = None
    herdados: int | None = None
    sem_arquivo: int | None = None
    com_rosto: int | None = None
    sem_rosto: int | None = None
    ilegiveis: int | None = None
    rostos: int | None = None
    qualidade: QualidadeRostos | None = None
    quadros: int | None = None
    erros: int | None = None
    motor: str | None = None
    dispositivo: str | None = None
    agrupamento: ResultadoAgrupamentoRostos | None = None  # só com "agrupar"


class PreviaAgruparRostos(GruposSituacao):
    rostos: int  # de qualidade boa ou média (os que entram no agrupamento)
    segundos: int
