"""Leitor de conversas (página ao vivo e pacote exportado): cabeçalho, lista, uma conversa e o assistente do recorte.

Os itens de uma conversa saem enxutos: campo vazio (nulo, lista vazia, texto vazio, falso ou zero) não vai no JSON,
por isso quase tudo em ``ItemLeitor`` é opcional. O ``leitor.js`` consome o mesmo formato no pacote exportado.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict

from kinsight.api.respostas import Resposta, _sem_additional
from kinsight.api.respostas.casos import NivelAcesso
from kinsight.api.respostas.itens import StatusTranscricao, TipoAnexo, TipoConversa, TipoExtracao, TipoItem
from kinsight.api.respostas.perguntas import RespostaIA

# Conteúdo livre (JSON da IA, manifestos de versões antigas): aceita chaves além das declaradas.
_EXTRA_LIVRE = ConfigDict(extra="allow", json_schema_extra=_sem_additional)


class AparelhoLeitor(Resposta):
    fonte_id: int
    nome: str | None
    fabricante: str | None
    modelo: str | None
    imei: str | None
    extracao_inicio: str | None


class FonteLeitor(Resposta):
    id: int
    tipo: str
    rotulo: str | None
    sha256: str | None


class AnaliseLeitor(Resposta):
    id: int
    modelo: str
    prompt_versao: str
    estado: str
    finalizado_em: str | None


class MarcadorLeitor(Resposta):
    nome: str
    cor: str
    comentario: str | None
    n: int  # itens das fontes ativas com o marcador
    tecla: str | None = None  # 0..9 (só no leitor ao vivo; o pacote não leva)


class ItemDoMarcador(Resposta):
    id: int
    conversa_id: int
    conversa: str
    ts: str | None
    previa: str


class MarcadorComItens(Resposta):
    nome: str
    cor: str
    comentario: str | None
    n: int  # todos os itens do marcador; ``itens`` traz só os primeiros (do mais antigo ao mais novo)
    itens: list[ItemDoMarcador]


class MarcadoresDoLeitor(Resposta):
    marcadores: list[MarcadorComItens]


class InfoLeitor(Resposta):
    caso: str
    descricao: str | None
    categorias: dict[str, str]
    aparelhos: list[AparelhoLeitor]
    fontes: list[FonteLeitor]
    analises: list[AnaliseLeitor]
    mensagens: bool
    marcadores: list[MarcadorLeitor]
    slug: str
    acesso: NivelAcesso


# ─── Lista de conversas ──────────────────────────────────────────────────────


class UltimoLeitor(Resposta):
    ts: str | None
    previa: str
    de_titular: int | None = None  # os dois só em conversa (coleção não tem remetente)
    de: str | None = None


class ContagemFonte(Resposta):
    """Contagens da conversa só com os itens de uma fonte (para o filtro por fonte da lista)."""

    n: int
    analisados: int
    altas: int
    medias: int
    a_triar: int


class ConversaLeitor(Resposta):
    """Conversa (ou coleção do aparelho, ``tipo`` "colecao") na lista do leitor e no cabeçalho da conversa."""

    id: int | str  # coleção: a chave (todos-video…)
    nome: str
    sub: str
    tipo: TipoConversa | Literal["colecao"]
    app: str | None
    jid: str | None
    conta: str | None
    foto: int | None
    n: int
    analisados: int
    altas: int
    medias: int
    a_triar: int
    fatos: int
    dossie: bool
    ultimo: UltimoLeitor | None
    por_fonte: dict[str, ContagemFonte] | None = None  # fonte → contagens (só em conversas)
    marcas: dict[str, int] | None = None  # marcador → itens marcados (só em conversas do leitor ao vivo)
    # Só nas coleções:
    fonte: int | None = None  # a fonte dos itens
    colecao: TipoItem | None = None
    icone: str | None = None
    origens: dict[str, int] | None = None
    copias: int | None = None


class AchadoLeitor(Resposta):
    id: int
    previa: str
    n: int


class ListaLeitor(Resposta):
    itens: list[ConversaLeitor]
    achados: dict[str, AchadoLeitor] | None  # conversa → 1º item que casa com a busca (sem busca: nulo)


# ─── Uma conversa ────────────────────────────────────────────────────────────


class MencaoLeitor(Resposta):
    tipo: str
    valor: str
    confere: int | None
    entidade: str | None


class VozLeitor(Resposta):
    voz: str
    pessoa: str | None
    sim: float | None
    confere: int | None


class RostoLeitor(Resposta):
    pessoa: str
    rostos: int


class ExtracaoLeitor(Resposta):
    tipo: TipoExtracao
    rotulo: str
    motor: str
    texto: str
    conf: float | None
    manual: int | None = None
    total: int | None = None  # presente quando ``texto`` é só o começo (leitor ao vivo)


class GoogleAnexoLeitor(Resposta):
    """Zip do vídeo da Live Photo, quando difere do da foto (pacote e portátil)."""

    interno: int
    externo: int | None = None
    membro: str | None = None


class AnexoLeitor(Resposta):
    id: int
    seq: int
    tipo: TipoAnexo | None
    nome: str | None
    mime: str | None
    tamanho: int | None
    sha256: str | None
    md5: str | None
    caminho: str | None
    url: str | None
    tem_arquivo: bool
    fmt: str | None
    extr: list[ExtracaoLeitor]
    vinculo: str | None = None  # só no pacote e no portátil ("live" = vídeo da Live Photo)
    google: GoogleAnexoLeitor | None = None


class IaLeitor(Resposta):
    rel: int
    cats: list[str]
    resumo: str | None
    trechos: list[Any]
    modelo: str | None
    prompt: str | None
    herdado: int | None
    triagem: str | None
    triagem_por: str | None
    triagem_em: str | None


class ComentarioLeitor(Resposta):
    texto: str
    por: str | None
    em: str | None


class RevisaoLeitor(Resposta):
    rel: int | None
    verificado: bool


class OrigemLeitor(Resposta):
    arquivo: str | None = None
    tabela: str | None = None
    offset: str | None = None


class ConversaDoItem(Resposta):
    id: int
    nome: str
    tipo: TipoConversa


class GoogleItemLeitor(Resposta):
    """Origem de um item do Google (pacote e portátil); ``externo``, ``interno`` e ``mbox`` são de ``zips_google``."""

    conta: str
    produto: str
    membro: str | None = None
    pos: str | None = None
    externo: int | None = None
    interno: int | None = None
    mbox: int | None = None


class ZipGoogleLeitor(Resposta):
    nome: str
    sha256: str | None = None
    sha512: str | None = None
    sha512_google: str | None = None
    confere: str | None = None


class ItemLeitor(Resposta):
    id: int
    tipo: TipoItem
    fonte: int | None = None  # aparelho (fonte) do item
    ts: str | None = None
    de_titular: int | None = None
    rem: str | None = None
    de: str | None = None
    texto: str | None = None
    transcricao: str | None = None
    transcricao_manual: int | None = None  # o texto em ``transcricao`` é do analista
    transcricao_auto: str | None = None  # a automática que ele substituiu
    conf_auto: float | None = None
    conf: float | None = None
    st_transc: StatusTranscricao | None = None
    duracao: float | None = None
    status: str | None = None
    estado: str | None = None
    apagado: int | None = None
    encaminhada: int | None = None
    resposta: int | None = None  # item citado
    resposta_sem_alvo: int | None = None  # responde a uma mensagem que o relatório não identifica
    msg_uid: str | None = None
    origem_id: str | None = None
    origem: list[OrigemLeitor] | str | None = None
    decodificador: str | None = None
    iped_id: int | None = None
    caminho: str | None = None
    sha256: str | None = None
    md5: str | None = None
    repetido: int | None = None
    tem_arquivo: bool | None = None
    fmt: str | None = None
    mencoes: list[MencaoLeitor] | None = None
    voz: VozLeitor | None = None
    lado: Literal["locutor", "interlocutor", "neutro"] | None = None  # balão pela voz, só em fonte sem remetente
    rostos: list[RostoLeitor] | None = None
    marcadores: list[str] | None = None  # nomes dos marcadores do analista (página Análise)
    anexos: list[AnexoLeitor] | None = None
    ia: IaLeitor | None = None
    na_imagem: list[str] | None = None  # categorias que a IA de visão viu na imagem (só com a IA do caso)
    coment: ComentarioLeitor | None = None
    rev: RevisaoLeitor | None = None
    # Só no pacote e no portátil:
    google: GoogleItemLeitor | None = None
    det: dict[str, Any] | None = None  # blocos Gmail, Drive, Minha Atividade, Fotos e backup
    # Só nas coleções:
    conv: ConversaDoItem | None = None
    orig: str | None = None
    copias: int | None = None
    copia_de: int | None = None


class FatoLeitor(Resposta):
    id: int
    tipo: str
    descricao: str
    quando: str | None
    valor: str | None
    partes: list[Any]
    item: int | None
    trecho: str | None
    confere: int | None
    estado: str
    nota: str | None
    decidido_por: str | None
    decidido_em: str | None


class _Livre(Resposta):
    # Conteúdo gerado pela IA (dossiê, memória): as chaves do JSON gravado mais as de controle abaixo.
    model_config = _EXTRA_LIVRE


class DossieLeitor(_Livre):
    modelo: str | None
    gerado: str | None
    revisado_por: str | None
    revisado_em: str | None


class MemoriaLeitor(_Livre):
    atualizado: str | None


class PerguntaLeitor(Resposta):
    id: int
    pergunta: str
    anterior_id: int | None
    modo: str
    resposta: RespostaIA | None
    itens_lidos: int | None
    itens_total: int | None
    chamadas: int | None = None
    segundos: float | None = None
    busca: str | None = None
    modelo: str | None
    autor: str | None
    criada_em: str
    respondida_em: str | None


class MembroLeitor(Resposta):
    """Participante do grupo segundo a fonte (ou ex-membro, pelo banco do WhatsApp); a página conta as mensagens
    dele pelos remetentes ``rem``."""

    nome: str
    telefone: str | None
    nome_relatorio: str | None
    admin: bool
    titular: bool
    dono: bool
    ex: bool
    como_saiu: Literal["saiu", "removido", "ex"] | None
    saiu_em: str | None  # ISO UTC
    entrou_em: str | None  # ISO UTC
    rem: list[str]


class ConversaLeitorDetalhe(ConversaLeitor):
    notas: str | None
    itens: list[ItemLeitor]
    zips_google: dict[str, ZipGoogleLeitor] | None = None  # id → zip citado em ``google`` (pacote e portátil)
    fatos: list[FatoLeitor]
    fotos: dict[str, int]  # remetente (ou jid da conversa) → foto de perfil
    fotos_data: dict[int, str | None]  # foto → data de modificação
    privadas: dict[str, int]  # remetente do grupo → conversa privada com ele
    membros: list[MembroLeitor]  # só grupos cuja fonte lista os participantes
    dossie: DossieLeitor | None
    memoria: MemoriaLeitor | None
    perguntas: list[PerguntaLeitor]  # respostas salvas do Pergunte à IA


# ─── Recorte do pacote (assistente) ──────────────────────────────────────────


class ValoresModelo(Resposta):
    relevancia_min: int
    contexto: int
    camadas: list[str]
    copiar_arquivos: bool


class ModeloRecorte(Resposta):
    id: str
    titulo: str
    descricao: str
    valores: ValoresModelo
    exige_itens: bool | None = None
    exige_marcadores: bool | None = None


class CamadaRecorte(Resposta):
    id: str
    rotulo: str
    descricao: str


class TipoRecorte(Resposta):
    id: str
    rotulo: str


class OpcoesLeitor(Resposta):
    modelos: list[ModeloRecorte]
    camadas: list[CamadaRecorte]
    tipos: list[TipoRecorte]


class Remetente(Resposta):
    id: str  # "titular" ou o identificador do remetente
    nome: str
    n: int


# ─── Pacotes gerados ─────────────────────────────────────────────────────────


class RecorteParametros(Resposta):
    model_config = _EXTRA_LIVRE
    modelo: str | None = None


class ParametrosPacoteLeitor(Resposta):
    """Parâmetros gravados no manifesto (mudaram com as versões: só o que a interface lê é garantido)."""

    model_config = _EXTRA_LIVRE
    conversas: list[int]
    colecoes: list[str] | None = None
    copiar_arquivos: bool
    recorte: RecorteParametros | None = None


class ConteudoPacoteLeitor(Resposta):
    model_config = _EXTRA_LIVRE
    conversas: int
    itens: int
    arquivos_copiados: int
    fotos_perfil: int
    mensagens_fora_do_recorte: int | None = None


class PacoteLeitor(Resposta):
    nome: str
    gerado_em: str | None
    gerado_por: str | None
    parametros: ParametrosPacoteLeitor | None
    conteudo: ConteudoPacoteLeitor | None
    manifesto_sha256: str
    bytes: int


class PacotesLeitor(Resposta):
    itens: list[PacoteLeitor]
