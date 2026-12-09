"""Transcrição (Whisper), adoção de uma versão da transcrição e agrupamento das vozes."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class PreviaTranscricao(Resposta):
    modelo: str
    versao: str
    audios: int
    pendentes: int
    horas_audio: float
    segundos: int
    velocidade: float  # vezes o tempo real (medido por modelo)


class ResultadoTranscricao(Resposta):
    versao: str
    transcritos: int
    herdados: int
    sem_arquivo: int
    falhas: int
    suspeitas: int
    vazias: int
    horas_audio: float
    velocidade: float | None  # vezes o tempo real; sem áudio processado, nulo
    adotados: int = 0  # passaram a ser usados durante a tarefa (só com "adotar")


class PreviaAdocao(Resposta):
    com_versao: int
    suspeitas: int
    ja_em_uso: int
    conversas_afetadas: int


class ResultadoAdocao(Resposta):
    versao: str
    candidatos: int
    trocados: int
    backup: str


class PreviaVozes(Resposta):
    pendentes: int
    horas_audio: float
    segundos: int
    com_vetor: int
    limiar: float


class VetoresVoz(Resposta):
    processados: int
    herdados: int
    ok: int
    pouca_fala: int
    ilegiveis: int
    sem_arquivo: int
    erros: int


class ResultadoVozes(Resposta):
    limiar: float
    vetores: VetoresVoz | None = None  # só se calculou impressões de voz novas
    audios_com_voz: int
    vozes: int
    sem_voz: int
    sugestoes: int
    herdadas: int
