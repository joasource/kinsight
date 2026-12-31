"""Entregas: relatório Word, pacote do leitor de conversas e pacote do caso (exportar / importar)."""

from __future__ import annotations

from kinsight.api.respostas import Resposta

# ─── Relatório ───────────────────────────────────────────────────────────────


class CapaRelatorio(Resposta):
    orgao: str | None
    procedimento: str | None
    responsavel: str | None


class MarcadorPrevia(Resposta):
    nome: str
    cor: str
    itens: int  # itens com o marcador no escopo (fontes ativas e conversas escolhidas)


class PreviaRelatorio(Resposta):
    dossies: int
    fatos: int
    eventos: int
    fios: int
    temas: int
    pessoas: int
    audios_citados: int
    mensagens: bool  # caso com mensagens (UFDR): itens de qualquer tipo, com referência de origem
    por_tipo: dict[str, int]  # vazio sem mensagens
    apagados: int
    arquivos: int
    sem_arquivo: int
    capa: CapaRelatorio
    marcadores: list[MarcadorPrevia]  # os escolhidos
    itens_marcados: int  # itens distintos com algum dos marcadores escolhidos


class ResultadoRelatorio(Resposta):
    pasta: str
    nome: str
    manifesto_sha256: str
    arquivos: dict[str, str]  # arquivo da raiz do relatório → SHA-256
    # números do manifesto
    dossies: int
    fatos: int
    eventos_linha_do_tempo: int
    fios: int
    temas: int
    pessoas: int
    audios_citados: int
    pessoas_pelo_rosto: int
    visoes_da_rede: int = 0
    itens_marcados: int = 0
    itens_citados_por_tipo: dict[str, int] | None = None  # só com mensagens
    itens_apagados_citados: int | None = None  # só com mensagens
    mensagens: bool
    copias_divergentes: int
    audios_nao_localizados: int


class ResultadoConclusao(Resposta):
    texto: str  # rascunho: só vai para o relatório depois de salvo pelo analista
    perfil: str
    modelo: str
    achados: int  # linhas de achado enviadas ao modelo
    omitidos: int  # não couberam na janela do modelo
    refs_invalidas: int  # citações de item que o modelo não recebeu (marcadas no texto)


# ─── Pacote do leitor ────────────────────────────────────────────────────────


class PreviaLeitor(Resposta):
    """Sem nenhuma conversa ou coleção no pacote, só os contadores (zerados)."""

    conversas: int
    colecoes: int
    itens: int
    itens_total: int
    arquivos: int
    bytes: int
    sem_arquivo: int
    videos_fora: int
    fotos: int
    alvos_vazios: int
    marcados: int  # itens no pacote com os marcadores escolhidos (sem contar o contexto)
    emails_fora: int | None = None  # e-mails do recorte que o leitor não leva (vão pelo Caso portátil)
    acervos_fora: int | None = None  # itens de acervo (Drive, Fotos, Notas…) que o leitor não leva
    padrao: bool | None = None  # pacote completo (nenhuma conversa nem item escolhido)
    recorte: list[str] | None = None  # o recorte em frases curtas; vazio: pacote completo


class ResultadoLeitor(Resposta):
    pasta: str
    nome: str
    manifesto_sha256: str
    # números do manifesto
    conversas: int
    colecoes: int
    mensagens_fora_do_recorte: int
    fatos_fora_do_recorte: int
    videos_fora_por_tamanho: int
    conversas_sem_mensagem_no_recorte: int
    itens: int
    itens_colecoes: int
    itens_analisados: int
    fatos: int
    dossies: int
    arquivos_copiados: int
    videos_com_copia_navegador: int  # vídeos que o navegador não toca: vão também com a cópia H.264
    fotos_heic_com_copia_jpeg: int  # fotos HEIC: vão com o original e uma cópia JPEG para o navegador
    fotos_perfil: int
    copias_divergentes: int
    nao_localizados: int


# ─── Pacote de markdown para IA ──────────────────────────────────────────────


class ConversaMaior(Resposta):
    id: int
    nome: str
    categoria: str
    itens: int
    tokens: int


class PreviaMarkdown(Resposta):
    conversas: int
    itens: int
    tokens_estimados: int
    arquivos: int
    itens_por_tipo: dict[str, int]
    itens_por_categoria: dict[str, int]
    inicio: str | None
    fim: str | None
    maiores: list[ConversaMaior]  # as conversas que mais pesam, para decidir o que tirar
    destino: str
    autorizacao_registrada: bool
    autorizacao: str | None
    avisos: list[str]


class ResultadoMarkdown(Resposta):
    pasta: str
    nome: str
    manifesto_sha256: str
    conversas: int
    itens: int
    arquivos: int
    tokens_estimados: int
    itens_por_tipo: dict[str, int]
    itens_maiores_que_o_limite: int  # itens que sozinhos passam do limite de tokens (vão sozinhos no arquivo)
    dossies: int
    fatos_confirmados: int
    fatos_sugeridos: int


# ─── Caso portátil ───────────────────────────────────────────────────────────


class ModuloPrevia(Resposta):
    chave: str
    titulo: str
    descricao: str
    fase: str  # fase do projeto em que o módulo chega
    pronto: bool  # falso: ainda não existe (aparece desligado)
    selecionado: bool
    fixo: bool  # sempre no pacote
    exige_camadas: list[str]  # camadas do recorte sem as quais o módulo não entra
    depende: list[str]  # módulos que precisam estar no pacote junto com este


class CamadaPrevia(Resposta):
    chave: str
    rotulo: str
    descricao: str
    ativa: bool


class PredefinicaoPrevia(Resposta):
    chave: str
    titulo: str
    descricao: str
    camadas: list[str]
    copiar_arquivos: bool
    midia: str
    tipos_midia: list[str]
    contexto: int


class PorTipoPrevia(Resposta):
    tipo: str
    arquivos: int
    bytes: int
    miniaturas: int


class PreviaPortatil(Resposta):
    modulos: list[ModuloPrevia]
    camadas: list[CamadaPrevia]
    predefinicoes: list[PredefinicaoPrevia]
    conversas: int
    itens: int
    emails: int  # e-mails que vão no módulo E-mails (fora de Conversas)
    emails_no_recorte: int  # os do recorte, com ou sem o módulo marcado (zero: o módulo não se aplica)
    emails_anexos: int  # arquivos de anexo que iriam
    emails_eml: int  # .eml que iriam
    itens_total: int
    arquivos: int
    bytes_midia: int  # originais + miniaturas (estimativa das miniaturas)
    midia: str  # o modo efetivo: nenhuma | originais | miniaturas | originais_e_miniaturas
    tipos_midia: list[str]
    miniaturas: int
    bytes_miniaturas: int
    por_tipo: list[PorTipoPrevia]  # o que há de cada tipo no recorte (antes de desmarcar), para ver o peso
    bytes_dados: int  # estimativa (~1 KB por item de texto)
    sem_arquivo: int
    videos_fora: int
    fotos: int
    maior_conversa: int  # itens da maior conversa (as muito grandes abrem mais devagar)
    marcados: int
    acessos: int  # acessos às contas (retorno do Google) que iriam em "No mesmo momento"
    avisos: list[str]
    recorte: list[str]


class ResultadoPortatil(Resposta):
    pasta: str
    nome: str
    manifesto_sha256: str
    arquivos: int  # arquivos do pacote (os do SHA256SUMS)
    bytes: int
    conversas: int
    conversas_sem_mensagem_no_recorte: int
    itens: int
    emails: int
    emails_html: int  # e-mails com o HTML original higienizado no pacote
    emails_anexos: int  # arquivos de anexo de e-mail copiados
    emails_eml: int  # .eml gravados
    itens_analisados: int
    copias_de_outra_fonte: int
    mensagens_fora_do_recorte: int
    fatos: int
    fatos_fora_do_recorte: int
    dossies: int
    blocos_de_dados: int
    palavras_indexadas: int
    videos_fora_por_tamanho: int
    arquivos_copiados: int
    videos_com_copia_navegador: int
    fotos_heic_com_copia_jpeg: int
    fotos_perfil: int
    midia: str
    tipos_midia: list[str]
    miniaturas: int
    anexos_so_miniatura: int
    anexos_fora_por_tipo: int
    copias_divergentes: int
    nao_localizados: int


# ─── Pacote do caso ──────────────────────────────────────────────────────────


class ResultadoPacoteCaso(Resposta):
    arquivo: str
    nome: str
    tamanho: int
    sha256: str
    arquivos: int
    externos: int
    ausentes: int
    zips: int
    indices: int
    bytes_conteudo: int


class CasoDoPacote(Resposta):
    slug: str
    nome: str
    descricao: str | None


class ResultadoImportarPacote(Resposta):
    caso: CasoDoPacote
    pasta: str
    gerado_em: str | None
    gerado_por: str | None
    kinsight_origem: str | None
    schema_origem: int | None
    arquivos: int
    caminhos_ajustados: int
    caminhos_recusados: int
    arquivos_registrados: int
    localizados: int
    nao_localizados: int
    ausentes_na_origem: int
    zips: int
    zips_localizados: int
    zips_nao_localizados: int
    zips_faltando: list[str]
    zips_internos: int
    zips_internos_localizados: int
    indices: int
    sha256: str


# ─── Mover o caso para outra pasta ───────────────────────────────────────────


class ResultadoMoverCaso(Resposta):
    origem: str
    destino: str
    arquivos: int
    bytes: int
    caminhos: int
    antiga_apagada: bool


# ─── Pacote de resultados (levar só a análise de um computador para o outro) ─


class ResultadoExportarResultados(Resposta):
    arquivo: str
    nome: str
    tamanho: int
    sha256: str
    linhas: dict[str, int]
    fora_do_pacote: dict[str, int]  # registros que não viajaram; a causa depende do domínio (ver aviso_fora_do_pacote)


class DadosDoPacote(Resposta):
    gerado_em: str | None
    gerado_por: str | None
    kinsight: str | None
    esquema: int | None
    caso: str | None
    computador: str | None


class FonteDoPacote(Resposta):
    sha256: str
    tipo: str | None
    rotulo: str | None
    arquivo: str | None
    itens: int | None
    no_caso: bool


class ContagemMescla(Resposta):
    lidos: int
    novos: int
    iguais: int
    conflitos: int  # já existe com texto diferente: fica o do caso
    sem_correspondencia: int  # o item não existe neste caso (fonte não importada aqui)
    arquivo_diferente: int  # o anexo existe, mas com outro SHA-256


class ExemploConflito(Resposta):
    """Onde está o conflito. Cada domínio aponta o alvo pelo que tem: item, anexo, conversa (dossiê e fio), nome
    (marcador) ou arquivo examinado (rostos: SHA-256 + motor)."""

    dominio: str
    item: int | None = None
    anexo: int | None = None
    conversa: int | None = None
    nome: str | None = None
    sha256: str | None = None
    motor: str | None = None
    tipo: str | None = None
    versao: str | None = None


class PreviaImportarResultados(Resposta):
    pacote: DadosDoPacote
    fontes: list[FonteDoPacote]
    por_dominio: dict[str, ContagemMescla]
    conflitos_exemplos: list[ExemploConflito]
    itens_tocados: int


class ResultadoImportarResultados(PreviaImportarResultados):
    backup: str
    pendencias: list[str]  # o que falta fazer depois de importar (ex.: agrupar vozes e rostos)
