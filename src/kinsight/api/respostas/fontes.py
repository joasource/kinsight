"""Fontes (extrações) do caso."""

from __future__ import annotations

from typing import Any, Literal

from kinsight.api.respostas import Contagem, Resposta
from kinsight.api.respostas.google import AparelhoGoogle, AparelhoNoGoogle


class Aparelho(Resposta):
    nome: str | None
    fabricante: str | None
    modelo: str | None
    imei: str | None
    extracao_tipo: str | None
    extracao_inicio: str | None
    ferramenta: str | None
    ferramenta_versao: str | None
    examinador: str | None


class ArquivosFonte(Resposta):
    """Anexos das mensagens de uma fonte UFDR (fora os arquivos do aparelho sem conversa)."""

    anexos: int
    localizados: int
    hash_ok: int
    hash_divergente: int
    links: int


class FotosPerfilResumo(Resposta):
    fotos: int
    com_arquivo: int
    hash_divergente: int
    titular: int


class GmailFonte(Resposta):
    """Gmail da fonte, pelo que está gravado."""

    emails: int
    enviados: int
    lixeira: int
    apagados: int  # definitivamente
    anexos: int
    acoes_ip: int  # ações com IP do usuário (nos acessos)
    inicio: str | None
    fim: str | None
    sem_informacao: bool  # o retorno não trouxe o MessageInformation desta conta
    repetidos: int  # e-mails da parte repetida da entrega, conferidos e não duplicados
    alterados: int  # mesmo e-mail com conteúdo diferente


class DriveFonte(Resposta):
    """Google Drive da fonte, pelo que está gravado."""

    arquivos: int
    compartilhados: int  # link público, pessoas ou grupos
    link_publico: int
    lixeira: int
    com_ip_envio: int
    inicio: str | None
    fim: str | None
    acoes_ip: int  # ações da própria conta com IP (nos acessos)
    pastas: int
    versoes_iguais: int  # versões idênticas ao arquivo atual: só listadas
    versoes_anexo: int  # versões diferentes: anexos do arquivo
    miniaturas_ignoradas: int
    embutidas: int
    repetidos: int


class NumeroBackupGoogle(Resposta):
    telefone: str
    midias: int
    por_tipo: dict[str, int]


class AppBackupGoogle(Resposta):
    """Backup de um aplicativo (cifrado): só a ficha."""

    pacote: str
    android_id: str | None
    ultima_atualizacao: str | None
    tamanho: int | None
    formato: str | None
    cifrado: bool
    apagado_em: str | None


class AparelhoBackupGoogle(Resposta):
    android_id: str | None
    modelo: str | None  # da ficha do aparelho, se houver
    apps: int
    ultimo: str | None


class BackupFonte(Resposta):
    numeros: list[NumeroBackupGoogle]
    midias: int
    md5_conferidos: int
    md5_diferente: int  # não conferem com o MD5 do Google: não importados
    repetidos: int
    avulsos: int  # arquivos do Google One
    cifrados: dict[str, int]  # .crypt14 por tipo, só contados
    apps: list[AppBackupGoogle]
    aparelhos: list[AparelhoBackupGoogle]


class ProdutoAtividade(Resposta):
    produto: str
    itens: int


class ExclusaoAutomatica(Resposta):
    meses: int  # apaga o que tem mais que isto
    vezes: int
    ultima: str


class ExclusoesDePeriodo(Resposta):
    vezes: int
    primeira: str
    ultima: str


class ExclusaoEmMassa(Resposta):
    dia: str  # do processamento (UTC)
    quantas: int  # registros distintos
    linhas: int | None = None  # linhas no arquivo do Google; ausente em leitura antiga
    de: str | None  # data original mais antiga e mais recente do que foi apagado
    ate: str | None


class ConfiguracaoGoogle(Resposta):
    chave: str
    nome: str
    data: str | None
    estado: str | None


class ExclusaoFotos(Resposta):
    dia: str
    quantas: int


class ExclusoesFotos(Resposta):
    registros: int  # registros de exclusão de fotos (sem o arquivo)
    sem_data: int
    por_dia: dict[str, int]  # dia do expurgo
    massa: list[ExclusaoFotos]


class CadastroFotos(Resposta):
    fotos: int | None = None  # o que o cadastro do Google Fotos informa que há na conta
    videos: int | None = None


class AparelhoFotos(Resposta):
    id: str
    primeiro_uso: str | None
    ultimo_uso: str | None


class FotosFonte(Resposta):
    conversa_id: int | None  # a conversa "Google Fotos" da fonte
    midias: int
    fotos: int
    videos: int
    videos_live: int
    excluidas: int
    sem_ficha: int
    com_local: int
    com_ip_envio: int
    captura_inicio: str | None
    captura_fim: str | None
    envio_inicio: str | None
    envio_fim: str | None
    com_lugar_reconhecido: int  # palpite do Google pela imagem, não é localização
    cadastro: CadastroFotos
    aparelhos: list[AparelhoFotos]
    exclusoes: ExclusoesFotos
    incompleto: bool  # lidas sem alguma das partes: ficha ou vídeo podem faltar


class AtividadeFonte(Resposta):
    itens: int
    grupos: dict[str, int]
    produtos: list[ProdutoAtividade]
    avisos: int  # gerados pelo Google: só contados
    gravacoes: int
    imagens: int
    automatica: ExclusaoAutomatica | None
    periodos: ExclusoesDePeriodo | None
    registros: int  # exclusões de registros avulsos
    apagadas: int
    massa: list[ExclusaoEmMassa]
    configuracoes: list[ConfiguracaoGoogle]


class ConsultaDaConta(Resposta):
    """Pedido de um ofício que chegou à conta (ela mesma ou um aparelho dela), com o caminho que o Google resolveu."""

    oficio: str
    tipo: str
    valor: str
    android_id: str | None
    caminho: list[list[str]]  # [[valor, tipo], ...]
    resultado: str


class GoogleFonte(Resposta):
    arquivos: int  # zips internos e arquivos soltos cadastrados
    iguais_pdf: int
    divergentes: int
    pendentes: int  # sem SHA-512 calculado (deixados para depois ou importação interrompida)
    externos: int  # zips externos da entrega em que há algo desta conta
    compartilhados: int  # quantos deles outra conta do caso também usa
    tamanho_conta: int  # soma dos zips internos só desta conta
    cadastro: int  # internos de cadastro, que não entram em nenhum grupo
    acessos: int  # logins, logouts, falhas (sem as ações no Gmail)
    acoes_email: int
    acoes_drive: int
    a_ler: bool  # há zips do Drive ou de backups conferidos e ainda não lidos
    gmail: GmailFonte | None = None  # None: nenhum e-mail lido
    drive: DriveFonte | None = None
    backup: BackupFonte | None = None
    atividade: AtividadeFonte | None = None
    fotos: FotosFonte | None = None
    aparelhos: list[AparelhoGoogle]
    consultas: list[ConsultaDaConta]  # do retorno de dados cadastrais que chegaram a esta conta


class GrupoFonte(Resposta):
    """Fotos ou backup de um retorno: estado, onde estão os zips e se abrem aqui."""

    grupo: str
    rotulo: str
    estado: str  # depois | importado | parcial | sem_zips
    pasta: str
    zips: int
    tamanho: int
    livre: int | None  # espaço livre no disco da pasta; None se ela não abre
    indisponiveis: int  # zips ausentes ou com tamanho diferente
    sem_sha256: int


class Fonte(Resposta):
    id: int
    tipo: str
    rotulo: str | None
    # O nome na interface: primeiro o que distingue (conta, Apple ID, aparelho), o resto do rótulo ou o arquivo no
    # detalhe (fontes_ativas.rotulos). Relatório, leitor e pacotes continuam com o rótulo.
    rotulo_curto: str
    rotulo_detalhe: str | None
    caminho: str
    sha256: str | None
    tamanho: int | None
    pasta_audios: str | None
    parametros: dict[str, Any]
    itens: int | None
    importado_em: str
    importado_por: str | None
    atualizado_em: str | None
    fora_em: str | None
    fora_por: str | None
    fora_motivo: str | None
    n: int
    localizados: int | None
    hash_ok: int | None
    hash_divergente: int | None
    contas: int
    conversas: int
    inicio: str | None
    fim: str | None
    duplicatas: int | None
    conversas_ligadas: int
    # só fontes UFDR
    aparelho: Aparelho | None = None
    por_tipo: Contagem | None = None
    por_app: Contagem | None = None
    arquivos: ArquivosFonte | None = None
    contatos: int | None = None
    fotos: FotosPerfilResumo | None = None
    arquivos_aparelho: int | None = None
    transcricao: Contagem | None = None
    no_google: list[AparelhoNoGoogle] | None = None  # contas Google em cujo aparelho está o IMEI deste
    # só retorno da Apple
    grupos: list[GrupoFonte] | None = None
    # só retorno do Google
    google: GoogleFonte | None = None


class ResultadoNoCaso(Resposta):
    """Fonte posta fora do caso (ou de volta) e o que foi recalculado."""

    fonte_id: int
    ativa: bool
    itens: int
    conversas_ligadas: int
    duplicatas: int
    do_analista: int
    nomes: int
    dossies_afetados: int


class ResumoEntrega(Resposta):
    """Um serviço nas duas entregas."""

    grupo: str
    antes: int
    depois: int
    iguais: int
    estado: int  # mesmo conteúdo, outro estado (Lixeira, apagado)
    conteudo: int
    so_nova: int
    so_antiga: int


class DiferencaEntrega(Resposta):
    categoria: Literal["estado", "conteudo", "so_nova", "so_antiga"]
    grupo: str
    titulo: str
    item_anterior: int | None
    item: int | None
    estado_antes: str | None
    estado_depois: str | None


class ComparacaoEntregas(Resposta):
    anterior: int  # a fonte da entrega anterior
    resumo: list[ResumoEntrega]
    total: int
    linhas: list[DiferencaEntrega]
