"""O item do caso (mensagem, áudio, mídia, ligação) como aparece nas listas, com anexos e texto extraído.

Os campos espelham ``CAMPOS_LISTA`` e ``formatar`` (``kinsight.api.routes.audios``) e a nulidade conferida nos
bancos gerados pela ingestão: coluna que a ingestão sempre preenche é ``T``, mesmo que o banco aceite nulo.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from kinsight.api.respostas import Resposta

TriagemEstado = Literal["confirmado", "ajustado", "descartado"]
TipoConversa = Literal["individual", "grupo", "lid", "proprio", "export", "avulso", "arquivos", "status", "outro"]
TipoItem = Literal["audio", "texto", "imagem", "video", "documento", "figurinha", "ligacao", "sistema", "outro"]
StatusTranscricao = Literal["ok", "baixa_confianca", "vazia", "sem_confianca", "pendente", "sem_arquivo"]
OrigemNome = Literal["conversa", "agenda", "contato_app", "perfil"]
TipoAnexo = Literal["audio", "imagem", "video", "documento", "figurinha", "link", "outro"]
TipoExtracao = Literal["ocr", "documento", "fala", "descricao"]
StatusExtracao = Literal["ok", "vazia", "miniatura", "nao_suportado", "ilegivel", "protegido", "erro"]
CriterioDuplicata = Literal[
    "msg_uid",
    "sha256_backup",
    "sha256_horario",
    "conteudo_horario",
    "conteudo_ordem",
    "entrega_google",
    "analista",
    "analista_distinto",
]


class QuadroVideo(Resposta):
    tempo: int | float
    arquivo: str
    sha256: str
    nitidez: int | float | None = None
    descricao: str
    ocr: str | None = None


class ItemDescricao(Resposta):
    categoria: str
    detalhe: str
    instantes: list[int | float] | None = None


class DadosExtracao(BaseModel):
    """Metadados do motor (variam por tipo); aqui os que a interface lê, os demais passam como vieram."""

    model_config = ConfigDict(extra="allow")

    largura: int | None = None
    altura: int | None = None
    paginas: int | None = None
    paginas_ocr: list[int] | None = None
    paginas_sem_ocr: list[int] | None = None
    itens: list[ItemDescricao] | None = None
    possivel_menor: bool | None = None  # prioridade de revisão (só com nudez e modelo local)
    video: bool | None = None  # análise de vídeo pela IA: quadros escolhidos, conclusão…
    quadros: list[QuadroVideo] | None = None
    conclusao: str | None = None
    coerencia: str | None = None
    tipo_imagem: str | None = None
    captura_de_tela: bool | None = None  # à parte do tipo: o print de um comprovante é os dois
    suspeita: str | None = None
    sem_trilha_de_audio: bool | None = None
    texto_bruto: str | None = None
    erro: str | None = None


class Parte(Resposta):
    id: str
    nome: str | None


class OrigemRegistro(Resposta):
    arquivo: str
    offset: str
    tabela: str | None


class DadosLigacao(Resposta):
    direcao: str | None = None
    situacao: str | None = None
    duracao: str | None = None
    fonte: str | None = None
    video: bool | None = None
    partes: list[Parte] | None = None
    origem: list[OrigemRegistro] | None = None
    # FaceTime do retorno da Apple (convite, não ligação confirmada)
    aviso: str | None = None
    req: str | None = None
    origem_handle: str | None = None
    destino_handle: str | None = None
    ip: str | None = None
    aparelho: str | None = None
    sistema: str | None = None
    pais_ip: str | None = None
    usuario_vinculado: str | None = None
    fuso_da_apple: str | None = None


class Extracao(Resposta):
    """Texto extraído de um anexo (OCR, PDF, fala do vídeo, descrição pela IA), com a proveniência."""

    id: int
    anexo_id: int
    tipo: TipoExtracao
    versao: str
    status: StatusExtracao
    texto: str | None
    confianca: float | None
    dados: DadosExtracao | None
    parametros: dict[str, Any] | None
    arquivo_sha256: str | None
    duracao_proc: float | None
    herdado_de: int | None
    em_uso: bool
    criado_em: str
    criado_por: str | None
    texto_total: int | None = None  # presente quando ``texto`` é só o começo: o tamanho do texto inteiro


class AcertosCortados(Resposta):
    itens: list[int]


class Anexo(Resposta):
    id: int
    tipo: TipoAnexo
    nome: str | None
    mime: str | None
    tamanho: int | None
    url: str | None
    hash_ok: int | None
    tem_arquivo: bool
    extracoes: list[Extracao] | None = None  # só imagem, vídeo e documento
    # Só no detalhe do item (GET /audios/{id}): hashes, caminho no aparelho e como o arquivo foi ligado à mensagem.
    sha256: str | None = None
    md5: str | None = None
    caminho: str | None = None
    vinculo: str | None = None


class BuscaAcerto(Resposta):
    similaridade: float | None
    inicio: int | float | None
    fim: int | float | None
    por_palavras: bool
    por_significado: bool


class AudioItem(Resposta):
    id: int
    iped_id: int | None
    app: str | None = None  # aplicativo/produto de origem; acervo (Drive, Fotos…) não abre "na conversa"
    ts_local: str | None
    ts_fonte: str
    duracao: float | None
    transcricao: str | None
    confianca: float | None
    status_transcricao: StatusTranscricao | None
    transcricao_manual: bool  # a transcrição em uso é a do analista (versão 'manual')
    n_ocorrencias: int
    sessao: int
    origem: str
    fonte_id: int
    conversa_id: int
    conta_id: int | None
    tem_arquivo: bool
    hash_ok: int | None
    jid: str
    conversa_tipo: TipoConversa
    conversa_numero: str | None
    conversa_rotulo: str | None
    conversa_telefone: str | None
    conta_numero: str | None
    conta_rotulo: str | None
    conta_nome: str | None
    conta_telefone: str | None
    conversa_nome: str | None
    conversa_nome_origem: OrigemNome | None
    item_tipo: TipoItem
    remetente: str | None
    de_titular: int | None
    remetente_nome: str | None
    texto: str | None
    encaminhada: bool
    resposta_id: int | None
    resposta_sem_alvo: bool = False  # responde a uma mensagem que o relatório não identifica
    status_msg: str | None
    estado_origem: str | None
    deleted: bool
    tem_midia: bool
    ligacao: DadosLigacao | None  # só ligações
    relevancia: int | None
    verificado: bool
    nota: str | None
    tags: list[str]
    llm_relevancia: int | None
    llm_resumo: str | None
    llm_categorias: list[str]
    llm_triagem: TriagemEstado | None
    llm_trechos_ok: int | None
    duplicata_de: int | None
    duplicata_criterio: CriterioDuplicata | None
    fonte_fora: int  # 0/1: o item é de uma fonte deixada fora do caso
    tambem_fontes: list[int]
    anexos: list[Anexo] | None = None  # ausente no contexto e nas ocorrências do detalhe
    busca: BuscaAcerto | None = None  # só na busca por significado/híbrida
    semelhanca_rosto: float | None = None  # só com o filtro por rosto
    # o ponto de vista do titular, quando a conversa junta os dois aparelhos (ver conversas._do_ponto_de_vista)


class Mencao(Resposta):
    tipo: str
    valor: str
    confere: int | None
    entidade_id: int | None
    entidade_nome: str | None
    entidade_alvo: int | None


class AjusteIA(Resposta):
    """O que o analista tirou, pôs ou trocou no resultado da IA (``kinsight.llm_ajustes``)."""

    campo: str
    acao: str
    tipo: str
    valor: str
    original: str | None
    origem: str
    por: str | None
    em: str


class Trecho(Resposta):
    """Frase que a IA citou do item, conferida com a transcrição (``kinsight.pipeline.analise``)."""

    texto: str
    confere: int
    texto_llm: str | None = None  # quase literal: a redação do modelo (``texto`` é a da transcrição)
    outro_audio: int | None = None  # não confere: a frase é de outro item do mesmo bloco
    descricao_ia: int | None = None  # veio da descrição da mídia pela IA, não da fala


class LlmResultado(Resposta):
    """O que a análise por IA disse do item, com a análise de origem e a triagem do analista."""

    audio_id: int
    bloco_id: int | None
    analise_id: int | None
    relevancia: int
    categorias: list[str]
    resumo: str | None
    trechos: list[Trecho]
    trechos_ok: int | None
    herdado_de: int | None
    texto_hash: str | None
    triagem: TriagemEstado | None
    triagem_por: str | None
    triagem_em: str | None
    atualizado_em: str
    modelo: str | None
    perfil: str | None
    remoto: bool
    analise_em: str | None
    prompt_versao: str | None
    mencoes: list[Mencao]
    ajustes: list[AjusteIA]


class FalanteVoz(Resposta):
    id: int
    rotulo: str
    estado: str
    entidade_id: int | None
    entidade: str | None
    similaridade: float | None
    fixo: int


class AudioDetalhe(AudioItem):
    nome: str
    ext: str | None
    sha256: str | None
    md5: str | None
    tamanho: int | None
    path: str | None
    ts_utc: str | None
    regex: dict[str, str]  # padrões do IPED (telefone, e-mail…) sobre o texto
    container: str | None
    ts_epoch: int | None
    msg_uid: str | None
    app: str | None
    decodificador: str | None
    detalhes: dict[str, Any] | None
    revisado_por: str | None
    revisado_em: str | None
    ocorrencias: list[AudioItem]
    contexto_antes: list[AudioItem]
    contexto_depois: list[AudioItem]
    resposta_a: AudioItem | None  # a mensagem que esta responde (citada)
    respondido_por: list[AudioItem]  # mensagens que respondem a esta
    outras_fontes: list[AudioItem]  # a mesma mensagem registrada por outra fonte (principal e cópias), só ativas
    llm: LlmResultado | None
    falante: FalanteVoz | None
    transcricao_versao: str | None


class PaginaItens(Resposta):
    total: int
    offset: int
    modo: str | None = None  # só na busca por significado/híbrida
    itens: list[AudioItem]


class Parecidos(Resposta):
    indice: bool
    mensagem: str | None = None  # índice ainda não montado
    itens: list[AudioItem]


class TagsSalvas(Resposta):
    tags: list[str]


class NaImagemCategoria(Resposta):
    categoria: str
    n: int  # itens com a categoria vista na mídia
    fora_da_triagem: int  # desses, sem análise de texto ou com relevância < 2


class NaImagem(Resposta):
    categorias: list[NaImagemCategoria]


class Contagem(Resposta):
    valor: str  # como vai no filtro da URL (tipo, id da fonte, etiqueta, nível de relevância, true/false…)
    n: int  # itens do resultado atual com esse valor
    rotulo: str | None = None  # nome para mostrar, quando o valor é uma chave (conversa, remetente)


class Facetas(Resposta):
    """Contagens da coluna da esquerda da página Análise, sobre o resultado atual: cada campo é contado sem o
    próprio filtro (dá para ver e somar as outras opções), mas com todos os demais."""

    campos: dict[str, list[Contagem]]
    sem_busca: bool  # a busca por significado não entra nas contagens (só a busca por palavras)
    limitados: list[str] = Field(default_factory=list)  # vieram só os valores mais frequentes (busca acha os demais)


class Intervalo(Resposta):
    inicio: str  # "AAAA-MM-DDTHH:MM" no fuso do caso (começo do intervalo)
    t: int  # o mesmo começo em segundos desde 1970 (para achar o intervalo de um item)
    de: str  # primeiro e último dia (AAAA-MM-DD) que o intervalo cobre: o filtro de/até ao clicar nele
    ate: str
    n: int
    series: dict[str, int]  # itens por tipo de item (ou por fonte), só os que têm algum


class LinhaTempo(Resposta):
    """Itens do resultado atual por intervalo de tempo no fuso do caso, sem o filtro de período (para ver e mudar o
    recorte). Os intervalos vão do primeiro ao último item, inclusive os vazios."""

    granularidade: Literal["hora", "dia", "semana", "mes"]
    serie: Literal["tipo", "fonte"]
    intervalos: list[Intervalo]
    total: int  # itens com data (soma dos intervalos)
    sem_data: int  # itens do resultado sem data, fora do gráfico
    sem_busca: bool


class RotinaFonte(Resposta):
    fonte: int
    grade: list[list[int]]  # 7 × 24, como em Rotina.grade


class Rotina(Resposta):
    """Itens do resultado atual por dia da semana e hora no fuso do caso (a mesma hora dos filtros dia_semana e
    hora_de/hora_ate), sem esses filtros: o mapa mostra a rotina toda e deixa escolher o recorte."""

    grade: list[list[int]]  # [dia][hora]: dia 0 = domingo … 6 = sábado, hora 0–23
    fontes: list[RotinaFonte]  # a mesma grade de cada fonte (só as que têm itens)
    total: int  # itens com data (soma da grade)
    sem_data: int
    sem_busca: bool


class Contados(Resposta):
    ok: bool
    n: int


class IdsItens(Resposta):
    """Todos os itens do filtro (para "Selecionar todos" no Explorador)."""

    ids: list[int]


class PosicaoItem(Resposta):
    """Onde um item está na listagem (para a tabela da Análise rolar até ele)."""

    posicao: int | None = Field(description="A partir de 0; null fora do resultado (ou na busca por significado)")
    total: int | None


class Triado(Resposta):
    ok: bool
    llm: LlmResultado | None


class SituacaoMidia(Resposta):
    anexos: dict[str, int]
    extracoes: dict[str, dict[str, int]]
    corrigidas: int
    atualizado_em: str | None


class Extracoes(Resposta):
    extracoes: list[Extracao]


class ItemDoAnexo(Resposta):
    item: int


class EstadoVideo(Resposta):
    """O que a tela toca: o original (o navegador toca), a cópia H.264 pronta, ou ainda não (pendente, preparando,
    falhou)."""

    situacao: Literal["original", "pronto", "pendente", "preparando", "falhou", "sem_arquivo"]
    codec: str | None = None
    detalhe: str | None = None  # o que pede a cópia (codec, 10 bits, HDR…) ou o erro


class NoPasta(Resposta):
    """Pasta da árvore. O caminho completo é a junção dos nomes desde a raiz da fonte, com "/" no fim de cada um."""

    nome: str
    n: int  # itens nela e abaixo dela
    diretos: int  # só nela
    filhos: list[NoPasta]


class PastasFonte(Resposta):
    fonte_id: int
    n: int
    diretos: int
    filhos: list[NoPasta]


class Pastas(Resposta):
    fontes: list[PastasFonte]
    sem_busca: bool
