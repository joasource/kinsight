"""Central de processamento: situação de cada etapa do caso (``kinsight.processamento.situacao``)."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta


class EtapaTranscricao(Resposta):
    total: int
    com_texto: int
    sem_arquivo: int
    duvidosas: int  # baixa confiança
    pendentes: int
    elegiveis: int  # áudios com arquivo (o que "refazer tudo" transcreve)
    nao_adotadas: int  # transcrição nova feita, mas o texto em uso segue o da fonte
    versao_nao_adotada: str | None  # a versão mais comum entre elas (a que o botão Adotar da Central usa)


class EtapaTextoMidia(Resposta):
    """Uma das três etapas do texto das mídias (imagens, documentos, fala dos vídeos). ``com_arquivo`` e ``feitos``
    contam anexos (a barra); ``pendentes``, ``falhas`` e ``elegiveis`` contam itens (o botão e o "ver itens")."""

    com_arquivo: int  # anexos do tipo com arquivo (solto ou em zip)
    feitos: int  # desses, os que já têm o texto
    pendentes: int  # itens com anexo do tipo ainda sem o texto
    falhas: int = 0  # dos pendentes, os já tentados que falharam (refeitos a cada rodada)
    elegiveis: int  # itens com anexo do tipo com arquivo (o que "refazer tudo" processa)


class EtapaDescricao(Resposta):
    com_arquivo: int
    feitos: int
    pendentes: int
    falhas: int = 0  # dos pendentes, os já tentados que falharam (refeitos a cada rodada)
    elegiveis: int  # itens com imagem ou vídeo que vão ao modelo de visão (sem miniaturas nem ilegíveis)


class EtapaClassificacao(Resposta):
    classificaveis: int
    classificados: int
    pendentes: int
    desatualizados: int  # o texto mudou depois da classificação
    nunca: bool  # o caso ainda não teve nenhuma classificação
    gmail_promocoes: int  # e-mails de Promoções/Social ainda sem classificação (fora do total se não incluídos)
    atividade_fora: int  # navegação, apps e vídeos da Minha Atividade ainda sem classificação (idem)


class EtapaSintese(Resposta):
    conversas: int
    feitos: int
    pendentes: int
    desatualizados: int
    conversas_ids: list[int] | None = None  # as que faltam (a aba Andamento do painel não as recebe)


class EtapaBusca(Resposta):
    modelo: str
    com_transcricao: int
    indexados: int
    pendentes: int
    parametros_mudaram: bool  # modelo/parâmetros trocaram: tudo será indexado de novo


class EtapaVozes(Resposta):
    com_arquivo: int
    feitos: int
    pendentes: int


class AvisoRostos(Resposta):
    tipo: Literal["modelos", "onnxruntime", "gpu"]
    mensagem: str
    comando: str


class PendentesRostos(Resposta):
    imagem: int
    video: int
    perfil: int


class EtapaRostos(Resposta):
    com_arquivo: int  # anexos de imagem e vídeo com arquivo (solto ou em zip) e fotos de perfil
    feitos: int
    pendentes: int
    erros: int  # examinados com erro: o que o Refazer da Central examina de novo (além dos pendentes)
    por_tipo: PendentesRostos  # pendentes de cada tipo, para as caixas da Central
    rostos: int
    avisos: list[AvisoRostos]


class EtapaIdentificadores(Resposta):
    com_texto: int
    lidos: int
    pendentes: int  # novos, com texto mudado ou lidos por regras antigas
    ocorrencias: int | None  # no caso todo; por fonte, None


class EtapaExibicao(Resposta):
    """Vídeos para o navegador, por conteúdo: ``pendentes`` precisam da cópia H.264 e ainda não têm."""

    videos: int
    nao_examinados: int
    compativeis: int
    prontos: int
    pendentes: int
    falhas: int


class EtapaMiniaturas(Resposta):
    """Miniaturas da galeria, por conteúdo."""

    midias: int
    prontas: int
    com_senha: int  # PDFs protegidos: não há como fazer a capa
    pendentes: int


class EtapaHashes(Resposta):
    """Hashes individuais (SHA-256 e MD5) dos arquivos do caso."""

    com_arquivo: int
    com_sha256: int
    com_md5: int
    sem_sha256: int
    sem_md5: int
    pendentes: int


class EtapaProtecao(Resposta):
    """Arquivos protegidos por senha no caso todo (PDF e Office; midia.protecao)."""

    protegidos: int  # catálogo de senhas vazio, ou nenhuma tentada ainda de verdade
    sem_sucesso: int  # alguma senha do catálogo foi tentada e nenhuma abriu
    abertos: int  # uma senha já abriu (PDF: o texto já saiu lido)


class MembrosDaFonte(Resposta):
    fonte_id: int
    rotulo: str | None
    rotulo_curto: str  # o nome da fonte na interface (fontes_ativas.rotulos)
    rotulo_detalhe: str | None
    lido_em: str | None  # None: o banco do WhatsApp ainda não foi lido nesta fonte
    ex_membros: int | None


class Etapas(Resposta):
    transcricao: EtapaTranscricao
    texto_imagens: EtapaTextoMidia
    texto_documentos: EtapaTextoMidia
    fala_videos: EtapaTextoMidia
    descricao: EtapaDescricao
    classificacao: EtapaClassificacao
    sintese: EtapaSintese
    # Só no caso todo ou por fonte (sem filtro de conversa):
    busca: EtapaBusca | None = None
    vozes: EtapaVozes | None = None
    rostos: EtapaRostos | None = None
    identificadores: EtapaIdentificadores | None = None
    exibicao: EtapaExibicao | None = None  # só no caso todo, sem filtro de fonte
    miniaturas: EtapaMiniaturas | None = None  # sem filtro de conversa
    hashes: EtapaHashes | None = None  # sem filtro de conversa
    membros: list[MembrosDaFonte] | None = None  # fontes UFDR ativas: ex-membros pelo banco do WhatsApp (v28)
    protecao: EtapaProtecao | None = None  # só no caso todo, sem filtro de fonte (midia.protecao)


class SituacaoDaFonte(Etapas):
    fonte_id: int
    rotulo: str | None
    rotulo_curto: str  # o nome da fonte na interface (fontes_ativas.rotulos)
    rotulo_detalhe: str | None


class SituacaoEtapas(Etapas):
    # Caso com mais de uma fonte ativa, sem filtro de fonte nem de conversa: a situação de cada fonte.
    por_fonte: list[SituacaoDaFonte] | None = None
    google_fotos: int  # mídias do Google Fotos no escopo, fora do que roda sozinho (0 numa conversa)


class Requisito(Resposta):
    """O que uma etapa precisa na máquina (``kinsight.requisitos``), com o comando que resolve o que falta."""

    chave: Literal["ollama", "busca", "whisper", "rostos", "gpu"]
    titulo: str
    ok: bool
    mensagem: str
    comando: str | None


class UltimaExecucao(Resposta):
    """A última execução que atendeu a etapa (``execucoes`` do caso), concluída ou não."""

    tarefa_id: int | None  # nula se a tarefa já saiu da lista da instalação (caso trazido de outra máquina)
    operacao: str
    estado: str  # concluida | parcial | falhou | cancelada | interrompida
    iniciado_em: str
    finalizado_em: str | None
    usuario: str | None
    fontes: list[int]  # vazia: no caso todo


class Ritmo(Resposta):
    segundos_por_item: float
    base: Literal["historico", "previa"]  # das últimas execuções no caso ou da conta fixa da prévia


class AndamentoEtapa(Resposta):
    ultima: UltimaExecucao | None
    ritmo: Ritmo | None


class EtapasDaTarefa(Resposta):
    tarefa_id: int
    etapas: list[str]


class Andamento(Resposta):
    etapas: dict[str, AndamentoEtapa]
    ativas: list[EtapasDaTarefa]


class ArquivoProtegido(Resposta):
    """Um anexo protegido por senha, em "Ver arquivos" da Central."""

    item: int
    anexo_id: int
    nome: str | None
    formato: str  # pdf | office | zip
    estado: str  # protegido | sem_sucesso | aberto
    senha: str | None  # só quando alguma abriu
    origem: str | None  # de onde veio a senha: manual, reuso, dicionario, forca_bruta, fatura
