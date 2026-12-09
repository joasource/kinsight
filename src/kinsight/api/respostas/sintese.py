"""Síntese do caso: panorama, dossiês, fatos, linha do tempo, temas, fios abertos e relatórios gerados."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import TipoConversa

TipoFato = Literal["transacao", "bem", "vinculo", "evento"]
EstadoFato = Literal["sugerido", "confirmado", "descartado"]
SituacaoFio = Literal["aberto", "encerrado"]
EstadoFio = Literal["pendente", "acompanhar", "resolvido", "descartado"]


# ─── Panorama ────────────────────────────────────────────────────────────────


class ContagemEstadoFato(Resposta):
    sugerido: int | None = None
    confirmado: int | None = None
    descartado: int | None = None


class ContagemTipoFato(Resposta):
    transacao: int | None = None
    bem: int | None = None
    vinculo: int | None = None
    evento: int | None = None


class ContagemSituacaoFio(Resposta):
    aberto: int | None = None
    encerrado: int | None = None


class ContagemEstadoFio(Resposta):
    pendente: int | None = None
    acompanhar: int | None = None
    resolvido: int | None = None
    descartado: int | None = None


class SintesePanorama(Resposta):
    dossies: int
    fatos: ContagemEstadoFato
    fatos_tipo: ContagemTipoFato  # sem os descartados
    temas: int
    fios: ContagemSituacaoFio  # sem os descartados
    fios_estado: ContagemEstadoFio


# ─── Dossiês ─────────────────────────────────────────────────────────────────


class ConversaRef(Resposta):
    id: int
    nome: str | None
    tipo: TipoConversa


class DossieResumo(Resposta):
    conversa_id: int
    nome: str | None
    tipo: TipoConversa
    relevantes: int  # itens de relevância 2 ou 3
    rel3: int
    inicio: str | None
    fim: str | None
    gerado_em: str | None  # nulo: ainda sem dossiê
    revisado_por: str | None
    revisado_em: str | None
    desatualizado: bool | None  # nulo: sem dossiê
    fatos: int
    fios_abertos: int


class DossiesLista(Resposta):
    itens: list[DossieResumo]


class NomeCitado(Resposta):
    """Nome citado e, se houver, a pessoa ou empresa do cadastro a que ele foi associado."""

    texto: str
    entidade_id: int | None = None
    entidade: str | None = None
    estado: Literal["confirmado", "sugerido"] | None = None


class EntradaDossie(Resposta):
    texto: str
    audios: list[int]
    sem_fonte: bool | None = None  # nenhum item citado existe: a afirmação fica, marcada


class EntradaCronologia(EntradaDossie):
    data: str | None  # dia do primeiro item citado


class PessoaDossie(Resposta):
    nome: str
    papel: str
    audios: list[int]
    sem_fonte: bool | None = None
    identificacao: NomeCitado


class ConteudoDossie(Resposta):
    sintese: list[EntradaDossie]
    pessoas: list[PessoaDossie]
    cronologia: list[EntradaCronologia]
    pontos_atencao: list[EntradaDossie]
    periodo: str


class RefAudio(Resposta):
    """Dados mínimos de um item citado (data, relevância, resumo)."""

    id: int
    ts_local: str | None
    duracao: int | float | None
    conversa_id: int | None
    relevancia: int | None
    resumo: str | None


class FioDossie(Resposta):
    id: int
    texto: str
    situacao: SituacaoFio
    estado: EstadoFio
    audio_inicio: int | None
    audio_fim: int | None
    nota: str | None


class Fato(Resposta):
    id: int
    chave: str
    tipo: TipoFato
    descricao: str
    quando: str | None  # como dito ("sexta", "mês que vem")
    valor: str | None  # como dito ("15 mil")
    valor_num: float | None  # em reais, quando dá para interpretar
    partes: list[NomeCitado]
    conversa_id: int | None
    conversa: ConversaRef | None
    audio_id: int
    data_audio: str | None
    trecho: str | None
    trecho_confere: int | None
    trecho_llm: str | None
    sintese_ia_id: int | None
    estado: EstadoFato
    nota: str | None
    decidido_por: str | None
    decidido_em: str | None
    criado_em: str


class DossieDetalhe(Resposta):
    """O dossiê da conversa; sem dossiê gerado, só ``conversa`` e ``dossie: null``."""

    conversa: ConversaRef
    dossie: ConteudoDossie | None
    gerado_em: str | None = None
    modelo: str | None = None
    itens: int | None = None
    refs_invalidas: int | None = None
    revisado_por: str | None = None
    revisado_em: str | None = None
    nota: str | None = None
    desatualizado: bool | None = None
    audios: dict[int, RefAudio] | None = None
    fios: list[FioDossie] | None = None
    refs_fora: list[int] | None = None  # itens citados que são de fonte deixada fora do caso
    fatos: list[Fato] | None = None


# ─── Fatos e linha do tempo ──────────────────────────────────────────────────


class FatosLista(Resposta):
    itens: list[Fato]
    total: int
    soma_valores: float | None


class EventoLinha(Resposta):
    """Um fato (datado pelo item-fonte) ou um item de relevância 3 sem fato extraído."""

    tipo: Literal["fato", "audio"]
    id: int
    ts_local: str | None
    ts_epoch: int | None
    texto: str
    audio_id: int
    conversa_id: int | None
    conversa: str | None
    # Só nos fatos:
    subtipo: TipoFato | None = None
    quando: str | None = None
    valor: str | None = None
    valor_num: float | None = None
    estado: EstadoFato | None = None
    partes: list[str] | None = None


class LinhaDoTempo(Resposta):
    itens: list[EventoLinha]
    total: int


# ─── Temas ───────────────────────────────────────────────────────────────────


class Tema(Resposta):
    id: int
    nome: str
    descricao: str | None
    nome_origem: Literal["llm", "analista", "sistema"]
    n_audios: int  # só das fontes ativas
    coesao: float | None
    criado_em: str
    conversas: int
    inicio: str | None
    fim: str | None


class TemasLista(Resposta):
    itens: list[Tema]


class AudioTema(Resposta):
    id: int
    ts_local: str | None
    duracao: int | float | None
    conversa_id: int | None
    conversa: str | None
    similaridade: float  # proximidade ao centro do tema
    resumo: str | None
    relevancia: int | None


class TemaDetalhe(Tema):
    audios: list[AudioTema]


# ─── Fios abertos ────────────────────────────────────────────────────────────


class Fio(Resposta):
    id: int
    conversa_id: int
    conversa: str | None
    texto: str  # última redação na memória da análise
    texto_norm: str
    situacao: SituacaoFio
    estado: EstadoFio
    audio_inicio: int | None
    audio_fim: int | None
    inicio: str | None
    fim: str | None
    audios: list[int]
    nota: str | None
    decidido_por: str | None
    decidido_em: str | None
    atualizado_em: str


class FiosLista(Resposta):
    itens: list[Fio]


# ─── Relatórios gerados ──────────────────────────────────────────────────────


class ParametrosRelatorio(Resposta):
    conversas: list[int]
    so_revisado: bool
    copiar_audios: bool
    marcar_ajustes: bool | None = None  # relatórios anteriores à marcação de ajustes não têm
    anexo_ajustes: bool | None = None
    rede_visoes: list[int] | None = None  # relatórios anteriores ao anexo da rede não têm
    marcadores: list[str] | None = None  # relatórios anteriores aos marcadores não têm
    so_marcadores: bool | None = None


class ArquivoRelatorio(Resposta):
    arquivo: str
    sha256: str
    bytes: int


class RelatorioGerado(Resposta):
    nome: str
    gerado_em: str | None
    gerado_por: str | None
    parametros: ParametrosRelatorio | None
    conteudo: dict[str, int | dict[str, int]] | None  # números do manifesto (dossiês, fatos, itens por tipo…)
    manifesto_sha256: str
    arquivos: list[ArquivoRelatorio]
    mensagens: bool  # relatório com mensagens (UFDR): itens citados com referência de origem
    audios_copiados: int  # arquivos copiados (áudios no IPED; qualquer anexo no UFDR)


class RelatoriosLista(Resposta):
    itens: list[RelatorioGerado]
