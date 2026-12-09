"""Retorno telemático da Apple: prévia (inventário dos zips) e resultado da importação."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class ExtensaoApple(Resposta):
    extensao: str
    n: int


class ContaAppleResp(Resposta):
    apple_id: str | None
    ds_id: str | None
    nome: str | None
    tipo: str | None
    situacao: str | None
    fuso: str | None
    pais: str | None
    telefones: list[str]


class CategoriaApple(Resposta):
    categoria: str
    rotulo: str
    zips: int
    membros: int
    tamanho: int
    extensoes: list[ExtensaoApple]


class BackupPreviaApple(Resposta):
    """O que o backup do aparelho tem, só pelo manifesto (FileInfoList): sem ler o conteúdo de nenhum arquivo."""

    zip_manifesto: str
    fichas: int
    midias: int  # mídias do WhatsApp (sem miniaturas)
    audios: int
    imagens: int
    figurinhas: int
    videos: int
    documentos_whatsapp: int
    conversas: int  # JIDs distintos
    bytes_midia: int
    miniaturas_sem_midia: int  # miniaturas sem a mídia em lugar nenhum (só viram item com o interruptor)
    ja_no_drive_por_caminho: int | None  # ao menos: a conta final é por SHA-256; None sem o Drive já lido
    documentos_usuario: int  # PDF, Office, vídeo… em Documents/
    perfil: int
    status_miniaturas: int
    apps: int


class GrupoPreviaApple(Resposta):
    """Fotos, backup ou demais dados: o que há na pasta e se entra agora ou depois."""

    grupo: str
    rotulo: str
    escolha: str  # "agora" | "depois"
    zips: int
    tamanho: int
    segundos: int | None  # estimativa de leitura; None sem vazão medida ou sem zips
    pendente: bool  # só em "demais": ainda não importados, então o backup os exige junto


class AlvoApple(Resposta):
    alvo: str
    grupos: list[GrupoPreviaApple]
    conta: ContaAppleResp | None
    zips: int
    membros: int
    tamanho: int
    categorias: list[CategoriaApple]
    avisos: list[str]
    fonte_existente: int | None  # id da fonte deste alvo já no caso (a importação a atualiza)
    backup: BackupPreviaApple | None  # o que o backup do iCloud traz; None sem BACKUP ou sem manifesto


class EstimativaApple(Resposta):
    bytes_a_ler: int  # soma dos zips que ainda não têm SHA-256 conferido
    vazao_bps: int | None  # medida lendo o começo do primeiro zip; None se não deu para medir
    segundos: int | None
    espaco_extra_bytes: int  # sempre 0: nada é copiado, os zips ficam onde estão


class PreviaApple(Resposta):
    pasta: str
    valido: bool
    alvos: list[AlvoApple]
    ignorados: list[str]
    avisos: list[str]
    zips: int
    membros: int
    tamanho: int
    estimativa: EstimativaApple


class ItensApple(Resposta):
    emails: int
    emails_lixeira: int  # dos e-mails, os que estavam em "Deleted Messages" (contam como apagados)
    emails_anexos: int  # anexos de e-mail que abrem (lidos do .eml dentro do zip)
    notas: int
    notas_anexos: int
    eventos: int
    contatos: int
    ligacoes: int  # convites do FaceTime (a Apple não garante que a ligação aconteceu)
    consultas_ids: int  # consultas de capacidade do FaceTime lidas, mas que não viram item (não são comunicação)
    fotos: int  # fotos da fototeca do iCloud (itens `imagem`)
    videos: int
    fotos_apagadas: int  # em Deleted/ (Apagados recentemente)
    fotos_expurgadas: int  # em Expunged/ (apagadas de vez; a Apple ainda entregou o arquivo)
    heic: int  # das fotos, as HEIC (abrem no navegador e na IA por uma cópia JPEG sob demanda)
    albuns: int
    registros_sem_arquivo: int  # fichas do Metadata.txt sem a foto nos zips
    arquivos_sem_registro: int  # fotos que o Metadata.txt não descreve
    sem_horario: int
    drive_arquivos: int  # arquivos do iCloud Drive (cada um, um item numa conversa "arquivos" por pasta)
    drive_ignorados: int  # .DS_Store e afins: lixo do sistema de arquivos
    whatsapp_conversas: int  # conversas reconstruídas pelo caminho no backup do WhatsApp (banco cifrado)
    whatsapp_itens: int  # mídias do backup do WhatsApp que viraram item
    whatsapp_audios: int  # dessas, os áudios (entram na transcrição)
    miniaturas_sem_midia: int  # miniaturas cuja mídia não está no backup (item "só miniatura")
    miniaturas_apoio: int  # miniaturas cuja mídia veio: não viram item
    enc_cifrados: int  # arquivos .enc do backup do WhatsApp: banco cifrado, sem chave (só listados)
    enc_nomes: list[str]
    backup_outros: int  # arquivos da pasta backup/ que não são mídia nem .enc
    backup_fichas: int  # fichas lidas do manifesto (FileInfoList) do backup do aparelho
    backup_fichas_sem_caminho: int  # registros do manifesto sem caminho (deve ser 0)
    backup_fichas_cdata: int  # caminhos embrulhados em CDATA, lidos normalmente
    backup_nome_repetido: int  # nomes que apareceriam em duas fichas ou zips: a junção ficaria ambígua (deve ser 0)
    backup_membros: int  # arquivos F_… dos zips BACKUP
    backup_sem_ficha: int  # arquivos sem ficha no manifesto (deve ser 0)
    backup_ficha_sem_membro: int  # fichas sem arquivo (deve ser 0 com todos os zips)
    backup_itens: int  # mídias do WhatsApp do backup que viraram item novo
    backup_audios: int  # dessas, os áudios (entram na transcrição)
    backup_ja_no_drive: int  # mídia com o mesmo conteúdo de um item do Drive: só acrescentou a origem do backup
    backup_repetidos: int  # conteúdo repetido dentro do backup: só acrescentou a origem
    backup_dup_outra_conversa: int  # das duas contagens acima, as de conversa diferente da do item que ficou
    backup_documentos: int  # documentos do usuário (PDF, Office, vídeo…) em conversas "arquivos" por pasta
    backup_miniaturas_apoio: int  # miniaturas cuja mídia veio (Drive ou backup): não viram item
    backup_miniaturas_ja_item: int  # miniaturas que o Drive já registrou como "só miniatura"
    backup_miniaturas_sem_midia: int  # miniaturas novas sem mídia em lugar nenhum
    backup_miniaturas_itens: int  # dessas, as que viraram item (só com o interruptor ligado)
    backup_miniaturas_agora_com_midia: int  # "só miniatura" do Drive cuja mídia veio no backup
    backup_perfil: int  # fotos de perfil: só inventário, não viram item
    backup_status_miniaturas: int  # miniaturas de status: só inventário, não viram item
    backup_apps: int  # aplicativos distintos pelo nome dos plists de preferências (inventário)
    itens: int  # total de itens da fonte depois da leitura
    recusados: list[str]  # zips que não bateram com o cadastro (tamanho ou SHA-256): nada deles foi gravado
    avisos: list[str]


class FonteApple(Resposta):
    fonte_id: int
    alvo: str
    rotulo: str
    apple_id: str | None
    zips: int
    tamanho: int
    sha256: str | None  # manifesto; None enquanto faltar zip por calcular (tarefa cancelada) ou houver divergência
    novos: int  # zips cadastrados agora
    mantidos: int  # já cadastrados, com o SHA-256 anterior mantido
    reconferidos: int  # relidos e iguais ao cadastro
    criada: bool
    itens: ItensApple | None  # None quando a leitura dos itens foi desligada


class ResultadoApple(Resposta):
    fontes: list[FonteApple]
    divergentes: list[str]  # zips cujo conteúdo não confere com o cadastro (não foram sobrescritos)
    ausentes: list[str]  # zips cadastrados que não estão mais na pasta
    ilegiveis: list[str]
    bytes_lidos: int
    avisos: list[str]


class FonteItensApple(Resposta):
    fonte_id: int
    rotulo: str
    itens: ItensApple


class ResultadoItensApple(Resposta):
    fontes: list[FonteItensApple]
