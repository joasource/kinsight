"""Calibração: janela de contexto do modelo (medida e comparação), experimentos da calibração da IA e glossário."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.calibracao import PartesExperimento
from kinsight.api.respostas.llm import AssinaturaCalibracao, RefsInvalidas, ValoresJanela

# ─── Calibrar a janela ───────────────────────────────────────────────────────


class GpuInicial(Resposta):
    nome: str | None = None
    total: int
    usado: int
    livre: int


class MedidaJanela(Resposta):
    janela: int
    coube: bool
    com_folga: bool
    fracao_gpu: float | None
    livre_mib: int | None
    carga_s: float | None
    tokens_s: float | None
    erro: str | None
    prova_tokens: int | None = None  # prova com pedido grande (calibrações antigas não têm)
    prova_s: float | None = None  # idem


class ChamadaProva(Resposta):
    parte: Literal["fatos", "dossie"]
    itens: int
    tokens_entrada: int
    tokens_saida: int
    segundos: float


class ProvaQualidade(Resposta):
    janela: int
    max_tokens_saida: int
    lote_fatos: int
    lote_dossie: int
    achados: int
    item_errado: int | None = None  # achados citando outro item (provas antigas não têm)
    total: int
    taxa: float
    perdidos_em: list[str]
    erros: list[str]
    chamadas: list[ChamadaProva]


class EstimativaJanela(Resposta):
    """Tempo da síntese deste caso com a janela."""

    janela: int
    chamadas_fatos: int
    chamadas_dossie: int
    segundos: int


class Calibracao(Resposta):
    perfil: str
    modelo: str
    janela_modelo: int | None
    atual: ValoresJanela
    gpu_inicial: GpuInicial | None
    folga_mib: int
    assinatura: AssinaturaCalibracao | None = None  # calibrações antigas não têm
    medidas: list[MedidaJanela]
    maximo: ValoresJanela | None = None  # calibrações antigas não têm
    qualidade: list[ProvaQualidade] | None = None  # idem
    recomendacao: ValoresJanela | None
    motivo: str | None = None  # idem
    sintese_versao: str | None = None  # idem
    estimativa_caso: list[EstimativaJanela] | None = None  # só com a prova de qualidade


# ─── Comparar janelas em conversas reais ─────────────────────────────────────


class EntradaDossieRascunho(Resposta):
    texto: str
    audios: list[int]
    sem_fonte: bool | None = None


class PessoaDossieRascunho(Resposta):
    nome: str
    papel: str
    audios: list[int]


class CronologiaRascunho(EntradaDossieRascunho):
    data: str | None = None


class DossieRascunho(Resposta):
    """O dossiê como a IA o redigiu na comparação (rascunho, fora do caso)."""

    sintese: list[EntradaDossieRascunho] | None = None
    pessoas: list[PessoaDossieRascunho] | None = None
    cronologia: list[CronologiaRascunho] | None = None
    pontos_atencao: list[EntradaDossieRascunho] | None = None
    periodo: str | None = None


class FatoRascunho(Resposta):
    tipo: str
    descricao: str
    valor: str | None
    audio_id: int
    trecho_confere: int | None


class LadoComparacao(Resposta):
    """Uma conversa com um dos perfis. Falha na IA: ``erro`` e só os contadores de chamadas."""

    itens: int
    erro: str | None = None
    fatos: int | None = None
    fatos_refs_invalidas: int | None = None
    trechos_divergentes: int | None = None
    dossie_refs_invalidas: int | None = None
    sem_fonte: int | None = None
    pessoas: int | None = None
    cronologia: int | None = None
    dossie: DossieRascunho | None = None
    fatos_lista: list[FatoRascunho] | None = None
    chamadas: int
    reaproveitadas: int
    segundos: int


class ConversaComparada(Resposta):
    id: int
    itens: int
    atual: LadoComparacao
    candidata: LadoComparacao


class TotaisComparacao(Resposta):
    fatos: int
    fatos_refs_invalidas: int
    trechos_divergentes: int
    dossie_refs_invalidas: int
    sem_fonte: int
    pessoas: int
    cronologia: int
    chamadas: int
    segundos: int
    erros: int


class TotaisLados(Resposta):
    atual: TotaisComparacao
    candidata: TotaisComparacao


class VereditoComparacao(Resposta):
    aprovada: bool
    motivos: list[str]
    refs_invalidas: RefsInvalidas


class Comparacao(Resposta):
    perfil: str
    modelo: str
    veredito: VereditoComparacao | None = None  # comparações antigas não têm
    sintese_versao: str | None = None  # idem
    atual: ValoresJanela
    candidata: ValoresJanela
    conversas: list[ConversaComparada]
    totais: TotaisLados


# ─── Experimento da calibração da IA ─────────────────────────────────────────


class ResultadoExperimentoTarefa(Resposta):
    """O experimento concluído traz as métricas (sem a lista de itens que mudaram, que fica no experimento)."""

    experimento_id: int
    amostra_id: int
    sem_resposta: int | None = None
    partes: PartesExperimento | None = None
    melhorou: int | None = None
    piorou: int | None = None
    blocos: int | None = None
    blocos_com_glossario: int | None = None
    falhas: int | None = None
    sem_pedido: int | None = None
    tokens_entrada: int | None = None
    tokens_saida: int | None = None


# ─── Glossário ───────────────────────────────────────────────────────────────


class LeituraGlossario(Resposta):
    itens: int
    lotes: int
    falhas: int
    achados: int
    novos: int
    chamadas: int
    reaproveitadas: int
    tokens_entrada: int
    tokens_saida: int


class ResultadoGlossario(Resposta):
    mencoes: int  # sugestões novas a partir das menções já extraídas
    ia: LeituraGlossario | None = None  # só com a leitura pela IA
    sugeridos: int  # termos sugeridos à espera do analista
