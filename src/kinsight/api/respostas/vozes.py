"""Vozes: agrupamento dos áudios pela voz (pista, não perícia de locutor), sugestões de identidade e a
leitura por conversa."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.entidades import EntidadeRef
from kinsight.api.respostas.itens import FalanteVoz, TipoConversa

EstadoVoz = Literal["sem_identidade", "confirmada", "fundida"]
PapelVoz = Literal["titular", "contato", "titular_outra", "outra"]
Confere = Literal[0, 1]  # voz × remetente declarado: 1 é a voz do remetente, 0 outra voz


class SugestaoVoz(Resposta):
    id: int
    voz_id: int
    tipo: Literal["titular", "contato", "remetente"]
    telefone: str | None
    entidade_id: int | None  # nulo também se a pessoa foi mesclada
    conta_id: int | None
    conversa_id: int | None
    apoio: int  # conversas (titular) ou áudios (contato, remetente) que sustentam
    total: int
    justificativa: str
    estado: Literal["sugerida", "aceita", "rejeitada"]
    criado_em: str
    entidade: str | None
    telefone_fmt: str | None
    conversa: str | None
    nome_sugerido: str | None  # nome que o analista (ou a fonte) já dá ao número, para um cadastro novo
    forte: bool  # remetente forte: pode ser aceita em lote
    candidata: EntidadeRef | None  # sem pessoa com o telefone: pessoa já cadastrada com o nome sugerido


class _VozBase(Resposta):
    id: int
    rotulo: str
    n_audios: int
    n_conversas: int
    coesao: float | None
    entidade_id: int | None
    estado: EstadoVoz
    fundida_em: int | None
    decidido_por: str | None
    decidido_em: str | None
    criado_em: str
    atualizado_em: str
    entidade: str | None
    sugestoes: list[SugestaoVoz]


class Voz(_VozBase):
    alvo: bool
    contas: list[int]
    amostras: list[int]  # até 3 áudios que melhor representam a voz


# ─── Situação geral ──────────────────────────────────────────────────────────


class ValidacaoVoz(Resposta):
    """Conversa entre duas contas apreendidas: quanto o agrupamento explica os áudios pelos dois titulares."""

    conversa_id: int
    conversa: str | None
    conta_id: int
    outra_conta_id: int
    voz_titular: int | None
    voz_outro_titular: int | None
    sem_vetor: int | None = None  # contagens: só as que ocorrem
    sem_voz: int | None = None
    titular_a: int | None = None
    titular_b: int | None = None
    outra_voz: int | None = None
    com_vetor: int
    explicado: float | None


class Concordancia(Resposta):
    confere: int
    diverge: int
    fracao: float | None


class ConcordanciaConta(Concordancia):
    conta_id: int | None
    conta: str | None


class ConcordanciaConversa(Concordancia):
    conversa_id: int | None
    conversa: str | None


class ConferenciaRemetentes(Resposta):
    """Voz × remetente declarado nos áudios originais (só em fontes com base de mensagens)."""

    originais: int
    encaminhados: int
    copias: int
    com_voz: int
    geral: Concordancia
    contas: list[ConcordanciaConta]
    conversas: list[ConcordanciaConversa]  # só as com divergência, até 30
    conversas_com_divergencia: int


class VozesSituacao(Resposta):
    vetores: dict[str, int]  # áudios por situação do vetor (ok, pouca_fala, ilegivel)
    audios: int
    com_voz: int
    vozes: int
    confirmadas: int
    sugestoes: int
    validacao: list[ValidacaoVoz]
    remetentes: ConferenciaRemetentes | None
    fortes: int
    aviso: str
    itens: list[Voz]


class VozForte(Resposta):
    sugestao_id: int
    voz_id: int
    voz: str
    telefone: str | None
    telefone_fmt: str | None
    apoio: int
    total: int
    acao: Literal["associar", "cadastrar"]
    pessoa: str
    entidade_id: int | None  # nulo: "cadastrar"


class VozesFortes(Resposta):
    itens: list[VozForte]


class FortesAceitas(Resposta):
    aceitas: int
    itens: list[VozForte]


class FalanteAudio(Resposta):
    falante: FalanteVoz | None


# ─── Detalhe da voz ──────────────────────────────────────────────────────────


class AudioDaVoz(Resposta):
    id: int
    ts_local: str | None
    duracao: int | float | None
    conversa_id: int | None
    conta_id: int | None
    similaridade: float | None
    fixo: int
    fala_s: float | None
    confere_remetente: Confere | None
    remetente: str | None
    encaminhada: int | None
    relevancia: int | None
    resumo: str | None
    conversa: str | None


class ConversaDaVoz(Resposta):
    conversa_id: int | None
    conversa: str | None
    audios: int


class RemetenteDaVoz(Resposta):
    chave: str | None
    rotulo: str
    nome: str | None
    originais: int
    terceiros: int  # encaminhados ou cópias de áudio de outra pessoa


class VozParecida(Resposta):
    id: int
    rotulo: str
    n_audios: int
    n_conversas: int
    estado: EstadoVoz
    entidade: str | None
    similaridade: float
    separada: bool  # o analista já separou as duas
    amostra: int | None


class VozFundida(Resposta):
    id: int
    rotulo: str
    decidido_por: str | None
    decidido_em: str | None


class AudioRetirado(Resposta):
    """Áudio que o analista tirou desta voz ("Não é esta voz")."""

    id: int
    ts_local: str | None
    duracao: float | None
    conversa_id: int | None
    conversa: str | None
    relevancia: int | None
    resumo: str | None
    usuario: str | None
    criado_em: str
    voz_atual_id: int | None  # um agrupamento posterior pode ter posto o áudio em outra voz
    voz_atual: str | None


class VozDetalhe(_VozBase):
    audios: list[AudioDaVoz]
    conversas: list[ConversaDaVoz]
    aviso: str
    remetentes: list[RemetenteDaVoz]
    divergentes: int
    parecidas: list[VozParecida]
    fundidas: list[VozFundida]
    retirados: list[AudioRetirado]


# ─── Vozes de uma conversa ───────────────────────────────────────────────────


class VozDoAudio(Resposta):
    voz_id: int
    rotulo: str
    estado: EstadoVoz
    entidade_id: int | None
    entidade: str | None
    similaridade: float | None
    fixo: int
    confere: Confere | None
    papel: PapelVoz  # papel da voz nesta conversa (o mesmo de `VozNaConversa.papel`)
    lado: Literal["locutor", "interlocutor"]  # locutor = titular da conta (dono do backup)


class ParecidaCom(Resposta):
    voz_id: int
    rotulo: str
    entidade: str | None
    similaridade: float


class VozNaConversa(Resposta):
    voz_id: int
    rotulo: str
    estado: EstadoVoz
    entidade_id: int | None
    entidade: str | None
    n_audios: int
    segundos: float
    repetidos: int
    encaminhados: int
    divergentes: int
    terceiros: int
    amostra: int | None
    n_audios_total: int
    n_conversas_total: int
    fracao: float
    conta_titular: str | None
    papel: PapelVoz
    parecida_com: ParecidaCom | None  # voz "outra" parecida com a do titular ou do contato


class SemVoz(Resposta):
    pouca_fala: int
    ilegivel: int
    fora_de_grupo: int
    nao_processado: int


class VozAtipica(Resposta):
    voz_id: int
    rotulo: str
    entidade: str | None
    n_audios: int
    originais: int
    leitura: Literal["encaminhamento", "outra_pessoa"]


class VozesConversa(Resposta):
    conversa_id: int
    tipo: TipoConversa
    total: int
    com_voz: int
    processadas: bool
    por_audio: dict[int, VozDoAudio]
    resumo: list[VozNaConversa]
    sem_voz: SemVoz
    atipicas: list[VozAtipica]
    aviso: str
    terceiros: dict[int, Literal["encaminhado", "copia"]]
    divergentes: int
    com_remetente: bool
    titular_confirmado: bool | None  # nulo: a conta não tem titular; falso: só sugerido (o lado vale como sugestão)
    titular_em_varias_contas: bool  # a mesma voz foi sugerida como titular de mais de uma conta
    um_lado: Literal["locutor", "interlocutor"] | None  # lado com ≥ 95% dos áudios com voz (≥ 10 áudios)
