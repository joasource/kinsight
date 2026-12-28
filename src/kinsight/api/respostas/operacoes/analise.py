"""Análise: classificação por IA, índice da busca semântica, identificação de pessoas e síntese."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta

# ─── Análise por LLM ─────────────────────────────────────────────────────────


class EstimativaAnalise(Resposta):
    perfil: str
    modelo: str
    remoto: bool
    concorrencia: int
    conversas: int
    blocos: int
    itens: int
    itens_escopo: int
    sem_texto: int
    repetidos: int
    com_mensagens: bool
    por_tipo: dict[str, int]  # itens analisados por tipo (audio, texto, imagem…)
    contexto: int  # linhas só de contexto (ligações, avisos, mídias sem texto), sem classificação
    tokens_entrada: int
    tokens_saida: int
    segundos: int
    custo_usd: float | None
    observacao: str
    briefing: bool
    categorias: int


class ResultadoAnalise(Resposta):
    analise_id: int
    perfil: str
    modelo: str
    remoto: bool
    conversas: int
    blocos: int
    blocos_cache: int
    blocos_falha: int
    itens: int
    itens_faltando: int
    herdados: int
    relevancia: dict[int, int]  # relevância (0 a 3) → itens
    trechos_divergentes: int
    trechos_ajustados: int
    tokens_entrada: int
    tokens_saida: int
    custo_usd: float | None


# ─── Cruzamento entre casos ──────────────────────────────────────────────────


class TotaisIndiceCruzamento(Resposta):
    chaves: int  # tipo + chave distintos
    linhas: int  # uma por chave e papel
    por_papel: dict[str, int]


class PreviaIndiceCruzamento(Resposta):
    situacao: Literal["sem_indice", "atualizado", "desatualizado"]
    atualizado_em: str | None
    totais: TotaisIndiceCruzamento | None
    identificadores_pendentes: int  # itens cujos identificadores serão lidos antes


class ResultadoIndiceCruzamento(TotaisIndiceCruzamento):
    identificadores_lidos_agora: int


# ─── Busca semântica ─────────────────────────────────────────────────────────


class ResultadoIndexacao(Resposta):
    modelo: str
    indexados: int
    trechos: int
    reaproveitados: int
    removidos: int
    total_indexado: int


# ─── Identificar pessoas ─────────────────────────────────────────────────────


class SituacaoIdentificadores(Resposta):
    com_texto: int
    lidos: int
    pendentes: int
    ocorrencias: int


class ResultadoIdentificadores(SituacaoIdentificadores):
    lidos_agora: int
    ocorrencias_agora: int


class PreviaIdentificacao(Resposta):
    mencoes_sem_identificacao: int
    consultas_ia: int
    segundos: int
    briefing: bool


class ResultadoIdentificacao(Resposta):
    titulares: int
    briefing: int
    regras: int
    ia_associadas: int
    ia_novas: int
    ia_sem_sugestao: int
    ia_falhas: int
    sugestoes_pendentes: int
    tokens_entrada: int
    tokens_saida: int


# ─── Síntese ─────────────────────────────────────────────────────────────────


class PreviaSintese(Resposta):
    conversas: int
    audios_relevantes: int
    chamadas_fatos: int
    chamadas_dossie: int
    audios_indexados: int | None = None  # só com temas
    temas_previstos: int | None = None  # só com temas
    segundos: int
    observacao: str


class FiosConsolidados(Resposta):
    conversas: int
    fios: int
    abertos: int


class FatosExtraidos(Resposta):
    lotes: int
    fatos: int
    refs_invalidas: int
    trechos_divergentes: int
    falhas: int


class DossiesRedigidos(Resposta):
    redigidos: int
    sem_mudanca: int
    refs_invalidas: int
    sem_fonte: int


class TemasAgrupados(Resposta):
    audios: int
    temas: int
    outros: int
    nomes_mantidos: int


class ResultadoSintese(Resposta):
    """Sem perfil de IA (só fios), só ``fios``; o resto conforme as etapas escolhidas."""

    fios: FiosConsolidados
    fatos: FatosExtraidos | None = None
    dossies: DossiesRedigidos | None = None
    temas: TemasAgrupados | None = None
    chamadas: int | None = None
    reaproveitadas: int | None = None
    tokens_entrada: int | None = None
    tokens_saida: int | None = None
    falhas: list[str] | None = None


# ─── IA na rede de vínculos ──────────────────────────────────────────────────


class PreviaRedeIA(Resposta):
    pares: int
    pessoas: int
    sem_material: int  # pares sem item com conteúdo (a IA não é chamada)
    itens: int  # itens que a IA vai ler nas relações
    amostras: int  # relações com itens demais, que vão como amostra
    chamadas_relacao: int
    chamadas_papel: int
    remoto: bool  # o perfil manda o material para fora da máquina
    segundos: int
    observacao: str


class RedeIAFeito(Resposta):
    redigidos: int
    sem_mudanca: int
    sem_material: int
    refs_invalidas: int
    sem_fonte: int


class ResultadoRedeIA(Resposta):
    relacoes: RedeIAFeito
    papeis: RedeIAFeito
    chamadas: int
    reaproveitadas: int
    tokens_entrada: int
    tokens_saida: int
    falhas: list[str]
