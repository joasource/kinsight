"""Retorno do Google (telemático ou de dados cadastrais): prévia (inventário das duas camadas) e resultado da
importação."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.operacoes.apple import EstimativaApple


class ProdutoGoogle(Resposta):
    produto: str
    rotulo: str
    arquivos: int  # zips internos (e arquivos soltos)
    vazios: int  # só "NoRecords.txt"
    duplicados: int  # mesmo SHA-512 de outro: a entrega repetiu o conteúdo
    tamanho: int


class EntregaPreviaGoogle(Resposta):
    protocolo: str
    data: str | None
    fonte: int | None  # None = vira fonte nova
    situacao: Literal["nova", "continua", "identica"]
    outra: bool  # nova, de uma conta que o caso já tem


class ContaPreviaGoogle(Resposta):
    chave: str  # Google Account ID (ou e-mail): uma fonte
    email: str
    gaia: str | None
    android_ids: list[str]
    produtos: list[ProdutoGoogle]
    arquivos: int
    tamanho: int
    fonte_existente: int | None
    entregas: list[EntregaPreviaGoogle]


class PdfHashesGoogle(Resposta):
    nome: str
    total: int  # hashes lidos do PDF
    sem_hash: int  # arquivos da entrega que o PDF não lista
    nao_entregues: list[str]


class GrupoPreviaGoogle(Resposta):
    """Fotos, backup ou demais dados: o que há e se entra agora ou depois."""

    grupo: str
    rotulo: str
    escolha: str  # "agora" | "depois"
    arquivos: int
    tamanho: int  # bytes comprimidos na entrega


class GmailPreviaGoogle(Resposta):
    contas: int  # contas com e-mail na entrega
    tamanho: int  # bytes dos zips de e-mail
    segundos: int  # estimativa grosseira da leitura


class ProdutoPreviaGoogle(Resposta):
    contas: int  # contas com o produto na entrega
    tamanho: int  # bytes dos zips internos


class ConsultasRetornoGoogle(Resposta):
    """Identificadores pedidos num ofício do retorno de dados cadastrais."""

    imeis: int  # zips de aparelho pedidos por IMEI (o normal e o preservado contam dois)
    contas: int  # zips de cadastro ou de aparelho pedidos por e-mail
    com_registros: int
    sem_registros: int  # só "NoRecords.txt"
    nao_localizados: int  # a carta diz não ter localizado
    ligadas: int  # ligadas a uma conta (a da própria consulta ou a dona do Android ID)


class RetornoPreviaGoogle(Resposta):
    """Um ofício (subpasta) do retorno de dados cadastrais."""

    rotulo: str  # nome da pasta do ofício
    ref_interna: str
    data_carta: str | None  # AAAA-MM-DD
    autos: str | None
    carta: str | None  # nome do PDF lido (carta ou "Valores de Hash")
    anexo: str | None
    hashes: int  # hashes lidos da carta
    arquivos: int  # zips internos na entrega
    sem_hash: int
    nao_entregues: list[str]
    consultas: ConsultasRetornoGoogle


class PreviaGoogle(Resposta):
    pasta: str
    valido: bool
    retornos: list[RetornoPreviaGoogle]  # ofícios do retorno de dados cadastrais (vazio no telemático)
    indicios: list[str]  # avisos sobre os IMEIs pedidos (dois chips, pedido repetido, chega a conta)
    contas: list[ContaPreviaGoogle]
    externos: int
    tamanho: int
    grupos: list[GrupoPreviaGoogle]
    gmail: GmailPreviaGoogle | None  # dentro de "Demais dados"
    drive: ProdutoPreviaGoogle | None  # dentro de "Demais dados"
    backup: ProdutoPreviaGoogle | None  # dentro de "Backup"
    atividade: ProdutoPreviaGoogle | None  # Minha Atividade, dentro de "Demais dados"
    estimativa_zips: int  # zips externos que a escolha obriga a ler
    pdf: PdfHashesGoogle | None
    ignorados: list[str]
    avisos: list[str]
    estimativa: EstimativaApple  # aqui o espaço extra é o dos índices de acesso


class GmailLidoGoogle(Resposta):
    """O que esta leitura fez no Gmail."""

    mboxes: int  # lidos agora
    pulados: int  # já lidos antes
    emails: int  # itens novos
    repetidos: int  # parte repetida da exportação: só a segunda origem
    alterados: int  # mesmo e-mail com conteúdo diferente: item próprio
    anexos: int
    acoes: int  # ações com IP do usuário, novas nos acessos
    itens: int
    recusados: list[str]
    avisos: list[str]


class DriveLidoGoogle(Resposta):
    """O que esta leitura fez no Drive."""

    internos: int  # zips lidos agora
    pulados: int
    arquivos: int
    repetidos: int
    alterados: int
    versoes: int  # versões anteriores diferentes da atual, guardadas como anexo
    acoes: int  # acessos com IP da própria conta
    itens: int
    recusados: list[str]
    avisos: list[str]


class BackupLidoGoogle(Resposta):
    """O que esta leitura fez nos backups de celular."""

    internos: int
    pulados: int
    midias: int  # itens novos do WhatsApp
    repetidos: int
    avulsos: int  # arquivos do Google One
    md5_diferente: int  # não conferem com o MD5 do Google: não importados
    apps: int  # inventário de backups de aplicativos (cifrados)
    acertados: int  # itens já lidos que ganharam direção e data pela pasta do WhatsApp
    itens: int
    recusados: list[str]
    avisos: list[str]


class AtividadeLidaGoogle(Resposta):
    """O que esta leitura fez na Minha Atividade."""

    internos: int
    pulados: int
    atividades: int  # itens de atividade da fonte (0 se nada novo a ler)
    novas: int
    avisos_google: int  # gerados pelo Google: só contados
    gravacoes: int  # Voice Match
    imagens: int
    exclusoes: int  # ações de apagar
    apagadas: int  # atividades apagadas
    itens: int
    recusados: list[str]
    avisos: list[str]


class FotosLidasGoogle(Resposta):
    """O que esta leitura fez no Google Fotos."""

    internos: int
    pulados: int
    midias: int  # itens novos
    videos_live: int  # vídeos de Live Photo ligados como segundo anexo
    repetidos: int
    sem_ficha: int
    excluidas: int
    itens: int
    recusados: list[str]
    avisos: list[str]


class DadosLidosGoogle(Resposta):
    """Conta, aparelhos, acessos e agenda lidos de uma fonte."""

    conta: bool  # os dados cadastrais foram lidos
    aparelhos: int
    acessos: int  # na fonte, depois da leitura
    acessos_novos: int
    eventos: int
    itens: int  # itens da fonte
    recusados: list[str]  # não conferem ou ilegíveis (nada é lido deles)
    avisos: list[str]
    gmail: GmailLidoGoogle | None = None  # None: Gmail não pedido
    drive: DriveLidoGoogle | None = None
    backup: BackupLidoGoogle | None = None
    atividade: AtividadeLidaGoogle | None = None
    fotos: FotosLidasGoogle | None = None


class FonteGoogle(Resposta):
    fonte_id: int
    chave: str
    email: str
    gaia: str | None
    rotulo: str
    arquivos: int  # zips internos e soltos cadastrados
    conferidos: int  # com SHA-512 calculado
    com_hash_google: int  # desses, os que bateram com o PDF
    adiados: int  # de grupos deixados para depois, ainda não conferidos
    sha256: str | None  # manifesto dos zips externos conferidos
    criada: bool
    dados: DadosLidosGoogle


class RetornoGoogle(Resposta):
    retorno_id: int
    ref_interna: str
    rotulo: str
    arquivos: int  # zips internos do ofício
    conferidos: int  # com SHA-512 calculado
    com_hash_google: int  # desses, os que bateram com a carta
    consultas: ConsultasRetornoGoogle


class ResultadoGoogle(Resposta):
    fontes: list[FonteGoogle]
    retornos: list[RetornoGoogle]  # ofícios do retorno de dados cadastrais
    divergentes: list[str]  # não conferem com o PDF ou com o cadastro (nada é lido deles)
    ausentes: list[str]  # listados no PDF ou cadastrados, e ausentes da pasta
    sem_hash: list[str]
    ilegiveis: list[str]
    externos_lidos: int
    bytes_lidos: int
    avisos: list[str]


class FonteDadosGoogle(Resposta):
    fonte_id: int
    rotulo: str | None
    dados: DadosLidosGoogle


class ResultadoDadosGoogle(Resposta):
    fontes: list[FonteDadosGoogle]
