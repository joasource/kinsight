"""Pessoas e entidades: lista, perfil, pendências de revisão e menções ainda sem identidade."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import TipoConversa

TipoEntidade = Literal["pessoa", "empresa", "veiculo", "conta_financeira", "local"]
EstadoEntidade = Literal["ativa", "sugerida", "mesclada", "descartada"]
TipoIdentificador = Literal["nome", "apelido", "telefone", "email", "documento", "placa", "conta"]
EstadoSugestao = Literal["sugerido", "confirmado", "rejeitado"]


class Entidade(Resposta):
    """Linha da tabela ``entidades``."""

    id: int
    tipo: TipoEntidade
    nome: str
    descricao: str | None
    alvo: bool
    origem: str  # analista | conta | briefing | regra | llm | pix | fonte
    estado: EstadoEntidade
    mesclada_em: int | None
    justificativa: str | None
    criado_em: str
    criado_por: str | None
    atualizado_em: str


class EntidadeResumo(Entidade):
    n_citacoes: int
    n_conversas: int
    n_contas: int
    n_sugestoes: int
    apelidos: str | None  # confirmados, separados por " · "
    telefones: list[str]  # confirmados, formatados


class EntidadesLista(Resposta):
    itens: list[EntidadeResumo]
    pendentes: int  # sugestões a revisar (entidades, identificadores e resoluções)


# ─── Perfil ──────────────────────────────────────────────────────────────────


class Identificador(Resposta):
    id: int
    entidade_id: int
    tipo: TipoIdentificador
    valor: str
    valor_norm: str
    origem: str
    estado: EstadoSugestao
    decidido_por: str | None
    decidido_em: str | None


class IdentificadorPerfil(Identificador):
    exibicao: str  # telefone formatado; os demais, o valor


class ResolucaoBase(Resposta):
    """Resolução: a menção (nesta conversa, ou em todas com ``conversa_id`` 0) designa a entidade."""

    id: int
    entidade_id: int
    mencao_tipo: str
    mencao_norm: str
    conversa_id: int
    origem: str
    confianca: Literal["alta", "media", "baixa"] | None
    justificativa: str | None
    estado: EstadoSugestao
    decidido_por: str | None
    decidido_em: str | None
    criado_em: str
    valor: str  # a grafia mais comum da menção
    conversa: str | None  # nulo: vale para todas as conversas
    n: int  # menções


class ResolucaoEntidade(ResolucaoBase):
    evidencias: list[int]  # áudios


class ConversaEntidade(Resposta):
    id: int
    rotulo: str | None
    numero: str | None
    jid: str | None
    tipo: TipoConversa
    conta_id: int
    n: int
    inicio: str | None
    fim: str | None
    nome: str | None
    telefone: str | None


class ContaEntidade(Resposta):
    id: int
    numero: str
    rotulo: str | None
    email: str | None
    telefone: str


class Citacao(Resposta):
    id: int  # áudio
    ts_local: str | None
    conversa_id: int | None
    conversa: str | None
    relevancia: int | None
    resumo: str | None
    como: str | None  # grafias da menção no item


class Coocorrencia(Resposta):
    id: int
    nome: str
    tipo: TipoEntidade
    alvo: bool
    n: int  # itens em que as duas são citadas


class EntidadeRef(Resposta):
    id: int
    nome: str


class EntidadePerfil(Entidade):
    ids: list[IdentificadorPerfil]
    resolucoes: list[ResolucaoEntidade]
    conversas: list[ConversaEntidade]
    contas: list[ContaEntidade]
    citacoes: list[Citacao]
    coocorrencias: list[Coocorrencia]
    mesclou: list[EntidadeRef]  # entidades mescladas nesta


# ─── Pendências de revisão ───────────────────────────────────────────────────


class IdentificadorCurto(Resposta):
    id: int
    tipo: TipoIdentificador
    valor: str
    estado: EstadoSugestao


class EntidadeSugerida(Entidade):
    ids: list[IdentificadorCurto]


class IdentificadorSugerido(Identificador):
    entidade_nome: str
    alvo: int


class Evidencia(Resposta):
    id: int
    ts_local: str | None
    resumo: str | None


class SugestaoResolucao(ResolucaoBase):
    evidencias: list[Evidencia]  # até 8 áudios
    entidade_nome: str
    alvo: bool
    entidade_estado: EstadoEntidade
    entidade_tipo: TipoEntidade


class Sugestoes(Resposta):
    entidades: list[EntidadeSugerida]
    ids: list[IdentificadorSugerido]
    resolucoes: list[SugestaoResolucao]
    total: int


class NaoIdentificado(Resposta):
    tipo: str
    norm: str
    valor: str
    conversa_id: int | None
    conversa: str | None
    n: int  # menções
    n_audios: int
    audios: list[int]  # até 20


class NaoIdentificados(Resposta):
    itens: list[NaoIdentificado]


class Decididas(Resposta):
    ok: bool
    n: int
