"""Rostos: situação do exame, rostos de um anexo, grupos ("Rosto N") com sugestões de identidade e as buscas
por rosto registradas. Pista para orientar a análise, não perícia de comparação facial."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.entidades import EntidadeRef

Qualidade = Literal["boa", "media", "ruim"]
Faixa = Literal["alta", "provavel", "fraca"]
Marca = Literal["nao_e_rosto", "irrelevante", "menor"]
EstadoGrupo = Literal["sem_identidade", "confirmada", "fundida"]
TipoArquivoRosto = Literal["imagem", "video"]
StatusExame = Literal["ok", "sem_rosto", "ilegivel", "erro"]
OrigemBusca = Literal["foto", "rosto", "grupo"]


# ─── Onde o rosto aparece ────────────────────────────────────────────────────


class OrigemAnexo(Resposta):
    tipo: Literal["anexo"]
    anexo_id: int
    audio_id: int
    conversa_id: int | None
    ts_local: str | None
    encaminhada: int | None
    remetente: str | None
    conversa: str | None = None  # só com conversa_id


class OrigemPerfil(Resposta):
    tipo: Literal["perfil"]
    foto_id: int
    titular: bool
    telefone: str  # formatado (ou a chave do contato, se não for telefone)


OrigemRosto = Annotated[OrigemAnexo | OrigemPerfil, Field(discriminator="tipo")]


# ─── Rosto ───────────────────────────────────────────────────────────────────


class Rosto(Resposta):
    """Um rosto achado num arquivo. Os campos opcionais dependem da consulta: no anexo e na busca vêm o grupo e a
    pessoa confirmada; no grupo, a semelhança com ele, a faixa e onde o arquivo aparece."""

    id: int
    arquivo_id: int
    seq: int
    tempo: float | None  # vídeo: instante do melhor quadro (s)
    inicio: float | None
    fim: float | None
    n_quadros: int | None
    caixa: list[float]  # [x1, y1, x2, y2] em fração da imagem
    pontos: list[list[float]] | None
    deteccao: float | None
    lado_px: float | None
    nitidez: float | None
    yaw: float | None
    pitch: float | None
    qualidade: Qualidade
    motivos: list[str]
    recorte_sha256: str | None
    quadro_sha256: str | None
    marca: Marca | None
    marcado_por: str | None
    marcado_em: str | None
    tem_quadro: bool
    arquivo_tipo: TipoArquivoRosto
    motor: str
    grupo_id: int | None = None
    grupo: str | None = None
    grupo_estado: EstadoGrupo | None = None
    pessoa: str | None = None  # só de grupo confirmado
    similaridade: float | None = None
    fixo: int | None = None  # 1 = posto no grupo pelo analista
    faixa: Faixa | None = None
    origens: list[OrigemRosto] | None = None


# ─── Situação e anexo ────────────────────────────────────────────────────────


class ExameOrigem(Resposta):
    com_arquivo: int
    examinados: int
    pendentes: int


class ExameErro(Resposta):
    id: int
    sha256: str
    erro: str | None


class GruposSituacao(Resposta):
    grupos: int
    confirmados: int
    com_grupo: int  # rostos em algum grupo
    sugestoes: int  # sugestões ainda abertas


class RostosSituacao(Resposta):
    por_origem: dict[Literal["imagem", "video", "perfil"], ExameOrigem]
    com_arquivo: int
    examinados: int
    pendentes: int
    conteudos: dict[StatusExame, int]  # conteúdos (SHA-256) examinados, por resultado
    rostos: dict[Qualidade, int]  # sem os marcados
    marcados: int
    motores: list[str]
    erros: list[ExameErro]  # os 20 primeiros
    agrupamento: GruposSituacao
    aviso: str


class ExameAnexo(Resposta):
    id: int
    status: StatusExame
    tipo: TipoArquivoRosto
    n_rostos: int
    motor: str
    quadros: int | None  # vídeo: quadros examinados
    criado_em: str


class RostosDoAnexo(Resposta):
    exame: ExameAnexo | None  # nulo: o arquivo ainda não foi examinado
    rostos: list[Rosto]
    aviso: str


# ─── Grupos ──────────────────────────────────────────────────────────────────


class DocumentoDaSugestao(Resposta):
    anexo_id: int
    audio_id: int
    conversa_id: int | None
    conversa: str | None
    ts_local: str | None
    lido_por: Literal["ocr", "descricao"]  # o que fez a imagem parecer documento
    nome_lido: str | None  # o que a regra lê hoje; nulo: conferir no documento
    nome_lido_de: Literal["ocr", "descricao"] | None


class SugestaoRosto(Resposta):
    id: int
    grupo_id: int
    tipo: Literal["perfil", "documento", "selfie"]
    telefone: str | None
    nome: str | None  # nome lido do documento
    entidade_id: int | None  # nulo também se a pessoa foi mesclada
    rosto_id: int | None  # o rosto que sustenta a sugestão
    apoio: int | None
    total: int | None
    justificativa: str
    estado: Literal["sugerida", "aceita"]  # as rejeitadas não aparecem
    criado_em: str
    entidade: str | None
    telefone_fmt: str | None
    nome_sugerido: str | None  # o do documento ou o que o analista já dá ao número
    candidata: EntidadeRef | None  # sem pessoa com o telefone: pessoa já cadastrada com o nome sugerido
    relacao: Literal["concorda", "conflita"] | None  # no grupo identificado: com a pessoa confirmada
    documento: DocumentoDaSugestao | None  # só a de documento


class _GrupoBase(Resposta):
    id: int
    rotulo: str
    n_rostos: int
    n_arquivos: int
    n_conversas: int
    coesao: float | None
    capa_id: int | None
    entidade_id: int | None
    estado: EstadoGrupo
    fundido_em: int | None
    decidido_por: str | None
    decidido_em: str | None
    criado_em: str
    atualizado_em: str
    entidade: str | None
    sugestoes: list[SugestaoRosto]


class GrupoRosto(_GrupoBase):
    alvo: bool
    amostras: list[int]  # até 6 rostos que melhor representam o grupo


class GruposRostos(GruposSituacao):
    itens: list[GrupoRosto]
    aviso: str


class ConversaDoGrupo(Resposta):
    conversa_id: int
    conversa: str | None
    rostos: int


class GrupoFundido(Resposta):
    id: int
    rotulo: str
    decidido_por: str | None
    decidido_em: str | None


class GrupoParecido(Resposta):
    id: int
    rotulo: str
    n_rostos: int
    n_arquivos: int
    estado: EstadoGrupo
    capa_id: int | None
    entidade: str | None
    similaridade: float
    faixa: Faixa | None
    separado: bool  # o analista já separou os dois grupos


class GrupoDetalhe(_GrupoBase):
    rostos: list[Rosto]
    conversas: list[ConversaDoGrupo]
    fundidos: list[GrupoFundido]
    parecidos: list[GrupoParecido]
    aviso: str


class GrupoDoRosto(Resposta):
    id: int
    rotulo: str
    estado: EstadoGrupo
    entidade_id: int | None
    entidade: str | None
    similaridade: float | None
    fixo: int


class RostoNoGrupo(Resposta):
    grupo: GrupoDoRosto | None


class Marcados(Resposta):
    marcados: int


# ─── Busca por rosto ─────────────────────────────────────────────────────────


class RostoDaFoto(Resposta):
    seq: int
    caixa: list[float]
    qualidade: Qualidade
    motivos: list[str]
    lado_px: float
    recorte: str  # relativo à pasta do caso


class FotoEnviada(Resposta):
    sha256: str
    nome: str | None
    rostos: list[RostoDaFoto]  # do maior para o menor
    aviso: str


class FiltrosBusca(Resposta):
    minimo: float
    limite: int
    tipos: list[Literal["imagem", "video", "perfil"]]
    conversas: list[int]
    desde: str | None
    ate: str | None
    incluir_marcados: bool


class RetratoGrupo(Resposta):
    """O grupo como estava no momento da busca."""

    id: int
    rotulo: str
    estado: EstadoGrupo
    n_rostos: int
    pessoa: str | None


class ParametrosBusca(Resposta):
    """Como a busca foi feita, gravado com ela. Registro de custódia: um campo novo de versões futuras passa."""

    model_config = ConfigDict(extra="allow")

    filtros: FiltrosBusca
    faixas: dict[Faixa, float]
    rosto_da_foto: RostoDaFoto | None = None  # origem foto
    rostos_na_foto: int | None = None
    grupo_do_rosto: RetratoGrupo | None = None  # origem rosto
    incluir_membros: bool | None = None  # origem grupo
    grupo_na_busca: RetratoGrupo | None = None


class BuscaResumo(Resposta):
    id: int
    origem: OrigemBusca
    rosto_id: int | None
    grupo_id: int | None
    nome_arquivo: str | None
    sha256: str | None
    motor: str
    parametros: ParametrosBusca
    n_resultados: int | None
    motivo: str | None
    usuario: str | None
    criado_em: str
    grupo: str | None  # o grupo hoje
    pessoa_grupo: str | None
    tem_foto: bool
    descricao: str


class BuscasRostos(Resposta):
    itens: list[BuscaResumo]
    aviso: str


class ReferenciaFiltro(Resposta):
    """Um rosto do filtro por rosto da Análise (uma busca registrada)."""

    id: int
    origem: OrigemBusca
    rosto_id: int | None
    tem_recorte: bool  # origem foto: há o recorte do rosto buscado
    minimo: float
    n_resultados: int
    cortado: bool  # chegou ao limite de rostos guardados
    descricao: str
    usuario: str | None
    criado_em: str


class FiltroRostos(Resposta):
    itens: list[ReferenciaFiltro]
    faltam: list[int]  # ids pedidos que não são buscas do caso


class ResultadoBusca(Resposta):
    rosto_id: int
    similaridade: float
    faixa: Faixa | None
    apagado: bool | None = None  # rosto apagado depois da busca
    rosto: Rosto | None = None  # como está hoje
    origens: list[OrigemRosto] | None = None


class BuscaDetalhe(BuscaResumo):
    resultados: list[ResultadoBusca]
    por_faixa: dict[Faixa, int]
    aviso: str
