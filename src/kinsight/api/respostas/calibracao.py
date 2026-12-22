"""Calibração da IA: amostra de referência, rotulagem às cegas, relatório, experimentos e glossário do caso."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import DadosLigacao, TipoAnexo, TipoConversa, TipoItem

ParteAmostra = Literal["ajuste", "teste"]  # ajuste: pode orientar mudanças; teste: só mede

# ─── Amostra e rotulagem ─────────────────────────────────────────────────────


class ParametrosAmostra(Resposta):
    n: int
    max_por_conversa: int
    fracao_teste: float
    populacao: dict[str, int]  # itens do caso por nota da IA ("0".."3")
    por_faixa: dict[str, int]  # sorteados por nota


class AmostraBase(Resposta):
    id: int
    criada_em: str
    criada_por: str | None
    semente: int
    parametros: ParametrosAmostra
    estado: Literal["aberta", "arquivada"]


class AmostraRef(AmostraBase):
    itens: int
    rotulados: int
    incertos: int


class ParteRef(Resposta):
    rotulo: str | None
    texto: str


class AnexoRef(Resposta):
    id: int
    tipo: TipoAnexo
    mime: str | None
    nome: str | None
    tamanho: int | None = None
    url: str | None = None
    tem_arquivo: bool = True


class CitacaoRef(Resposta):
    id: int | None = None
    tipo: TipoItem | None = None
    de: str | None = None
    texto: str | None = None


class ItemRef(Resposta):
    id: int
    tipo: TipoItem
    ts: str | None
    duracao: int | float | None
    de: str | None
    de_titular: bool | None = None
    encaminhada: bool
    apagada: bool = False
    status_msg: str | None = None
    ligacao: DadosLigacao | None = None
    resposta_id: int | None = None
    citado: CitacaoRef | None = None
    texto: str
    partes: list[ParteRef]
    descricao: str
    duvidosa: bool
    tem_arquivo: bool
    anexos: list[AnexoRef] = Field(default_factory=list)


class RotuloRef(Resposta):
    relevancia: int | None
    incerto: bool
    nota: str | None


class ConversaRotular(Resposta):
    id: int
    app: str | None = None
    conversa_rotulo: str | None
    conversa_nome: str | None
    conversa_telefone: str | None
    conversa_tipo: TipoConversa
    jid: str


class VizinhosRef(Resposta):
    antes: list[ItemRef]
    depois: list[ItemRef]
    tem_mais_antes: bool = False
    tem_mais_depois: bool = False


class ParaRotular(VizinhosRef):
    """Item a rotular, sem a nota da IA."""

    amostra_id: int
    ordem: int
    total: int
    rotulados: int
    rotulo: RotuloRef
    item: ItemRef
    conversa: ConversaRotular


class RotuloSalvo(Resposta):
    revisao: bool  # o rótulo também gravou a revisão do item


# ─── Relatório ───────────────────────────────────────────────────────────────


class MetricasRef(Resposta):
    n: int
    matriz: list[list[int]]  # [nota da IA][rótulo do analista]
    exata: float | None
    perto: float | None
    relevantes_analista: int
    relevantes_ia: int
    perdidos: int
    perdidos_graves: int
    falsos_alarmes: int
    sensibilidade: float | None
    precisao: float | None
    exagero_3: int
    ia_3: int


class PartesRef(Resposta):
    todas: MetricasRef
    ajuste: MetricasRef
    teste: MetricasRef


class FaixaEstimativa(Resposta):
    populacao: int
    rotulados: int
    relevantes: int
    fracao: float | None
    estimados: int | None
    intervalo: tuple[int, int] | None


class EstimativaCaso(Resposta):
    faixas: dict[str, FaixaEstimativa]
    completa: bool
    perdidos: int
    perdidos_intervalo: tuple[int, int]
    relevantes: int
    sensibilidade: float | None
    precisao: float | None


class ErroRef(Resposta):
    audio_id: int
    ordem: int
    parte: ParteAmostra
    rel_ia: int
    relevancia: int
    nota: str | None
    resumo_ia: str | None
    categorias_ia: list[str]
    tipo: TipoItem | None
    texto: str
    de: str | None
    ts: str | None
    conversa_id: int | None
    rel_atual: int | None  # nota atual da IA (reanalisado: difere da do sorteio)


class RelatorioRef(Resposta):
    amostra: AmostraBase
    itens: int
    rotulados: int
    incertos: int
    pendentes: int
    reanalisados: int
    partes: PartesRef
    estimativa: EstimativaCaso
    divergentes: int
    erros: list[ErroRef]


# ─── Experimentos ────────────────────────────────────────────────────────────


class BaseVariante(Resposta):
    base: MetricasRef
    variante: MetricasRef


class PartesExperimento(Resposta):
    todas: BaseVariante
    ajuste: BaseVariante
    teste: BaseVariante


class MudancaExperimento(Resposta):
    audio_id: int
    parte: ParteAmostra
    rel_ia: int
    nova: int
    analista: int
    resumo: str | None
    efeito: Literal["melhorou", "piorou", "neutro"]
    # Só no detalhe do experimento:
    conversa_id: int | None = None
    texto: str | None = None
    tipo: TipoItem | None = None
    de: str | None = None
    ts: str | None = None


class ResultadoExperimento(Resposta):
    sem_resposta: int
    partes: PartesExperimento
    mudaram: list[MudancaExperimento]
    melhorou: int
    piorou: int
    # Só no resultado gravado ao fim da tarefa:
    blocos: int | None = None
    blocos_com_glossario: int | None = None
    falhas: int | None = None
    sem_pedido: int | None = None
    tokens_entrada: int | None = None
    tokens_saida: int | None = None


class ExperimentoRef(Resposta):
    id: int
    amostra_id: int
    criado_em: str
    finalizado_em: str | None
    usuario: str | None
    tarefa_uid: str | None
    variante: Literal["atual", "glossario"]
    parte: Literal["todas", "teste"]
    perfil: str | None
    modelo: str | None
    glossario_hash: str | None
    estado: Literal["executando", "concluido", "falhou", "cancelado"]
    resultado: ResultadoExperimento | None
    atual: ResultadoExperimento | None = None  # detalhe: recalculado com os rótulos de agora


# ─── Glossário ───────────────────────────────────────────────────────────────

TipoTermo = Literal["pessoa", "empresa", "lugar", "codigo", "giria", "outro"]
EstadoTermo = Literal["sugerido", "confirmado", "ignorado"]


class TermoGlossario(Resposta):
    id: int
    termo: str
    termo_norm: str
    variantes: list[str]
    tipo: TipoTermo
    significado: str | None
    entidade_id: int | None
    entidade_nome: str | None
    entidade_alvo: int | None
    estado: EstadoTermo
    origem: Literal["mencoes", "ia", "analista"]
    ocorrencias: int | None
    exemplos: list[int]
    justificativa: str | None
    criado_em: str
    atualizado_em: str
    usuario: str | None


class PessoaGlossario(Resposta):
    """Pessoa de Pessoas que entra no glossário automaticamente (nome e apelidos)."""

    termo: str
    tipo: TipoTermo
    significado: str


class Glossario(Resposta):
    termos: list[TermoGlossario]
    pessoas: list[PessoaGlossario]
    contagem: dict[EstadoTermo, int]
    na_analise: bool
    na_transcricao: bool
    assinatura: str | None  # muda quando o glossário em uso muda


class ExemploTermo(Resposta):
    audio_id: int
    conversa_id: int | None
    ts: str | None
    tipo: TipoItem
    trecho: str
