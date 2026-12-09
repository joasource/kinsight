"""Aba Integridade e custódia."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.fontes import AtividadeFonte, BackupFonte, DriveFonte, FotosFonte


class Hashes(Resposta):
    conferem: int
    divergem: int
    sem_hash: int
    sem_arquivo: int
    total: int


class HashesCaso(Resposta):
    itens: Hashes
    anexos: Hashes
    fotos: Hashes


class FonteCustodia(Resposta):
    id: int
    tipo: str
    rotulo: str | None
    arquivo: str  # só o nome do arquivo de origem
    sha256: str | None
    tamanho: int | None
    itens: int | None
    importado_em: str
    importado_por: str | None
    atualizado_em: str | None
    aparelho: str | None
    fabricante: str | None
    modelo: str | None
    imei: str | None
    extracao_tipo: str | None
    extracao_inicio: str | None
    extracao_fim: str | None
    ferramenta: str | None
    ferramenta_versao: str | None
    relatorio_versao: str | None
    examinador: str | None
    fora_em: str | None


class SnapshotBackup(Resposta):
    id: str
    criado_em: str | None
    ios: str | None
    arquivos: int  # arquivos do backup que pertencem a este snapshot


class DispositivoBackup(Resposta):
    nome: str | None
    modelo: str | None
    serie: str | None


class BackupIcloud(Resposta):
    """O backup do aparelho no iCloud (zips BACKUP): junção com o manifesto, custódia do manifesto e inventário."""

    fichas: int  # fichas do manifesto (FileInfoList)
    membros: int  # arquivos F_… nos zips
    sem_ficha: int  # deve ser 0
    ficha_sem_membro: int  # deve ser 0 com todos os zips
    nome_repetido: int  # deve ser 0
    lido_em: str | None
    manifesto_sha256: str | None  # do FileInfoList.zip: é a prova de onde vêm caminhos e datas
    keybag_sha256: str | None
    itens: int  # itens criados a partir do backup
    acrescentados: int  # itens que já existiam (Drive) e ganharam a origem do backup
    snapshots: list[SnapshotBackup]
    dispositivos: list[DispositivoBackup]
    apps: int  # aplicativos pelo nome dos plists de preferências
    dominios: int  # domínios de aplicativos no keyBag


class GrupoNaoImportado(Resposta):
    rotulo: str
    zips: int
    tamanho: int


class ZipsApple(Resposta):
    fonte_id: int
    rotulo: str | None
    pasta: str
    alvo: str | None
    total: int
    presentes: int
    ausentes: int
    tamanho_alterado: int
    problemas: list[str]  # os 30 primeiros
    conferido_em: str | None  # última vez que o SHA-256 dos zips foi calculado
    whatsapp_cifrados: int  # arquivos .enc do backup do WhatsApp no Drive: cifrados, sem chave, só listados
    whatsapp_reconstruidas: int  # conversas do WhatsApp reconstruídas só pelas mídias do backup
    backup: BackupIcloud | None  # None se a fonte nunca leu o BACKUP
    nao_importados: list[GrupoNaoImportado]  # fotos ou backup deixados para depois (não é erro)


class MboxGoogle(Resposta):
    nome: str  # zip interno/membro
    sha256: str | None
    sha512: str | None
    emails: int  # itens novos gravados deste mbox
    repetidos: int  # já gravados de outra parte da entrega, conferidos
    alterados: int  # mesmo e-mail com conteúdo diferente
    avisos: list[str]


class PdfHashes(Resposta):
    nome: str
    sha256: str
    hashes: int


class ZipsGoogle(Resposta):
    total: int  # zips externos (os que o Google entregou)
    presentes: int
    ausentes: int
    tamanho_alterado: int
    problemas: list[str]  # os 30 primeiros
    internos: int
    iguais_pdf: int
    divergentes: int
    pendentes: int  # internos ainda sem SHA-512 (não importados)
    sem_hash_pdf: int  # calculados que o PDF não traz
    pdf: PdfHashes | None
    conferido_em: str | None  # última importação que conferiu zips
    nao_importados: list[GrupoNaoImportado]


class CustodiaGoogle(Resposta):
    fonte_id: int
    rotulo: str | None
    zips: ZipsGoogle
    divergentes: list[str]  # zips internos com SHA-512 diferente do PDF (os 30 primeiros)
    lidos_em: str | None  # dados cadastrais lidos; None = fonte ainda não lida
    recusados: list[str]  # não lidos na leitura dos dados (os 30 primeiros)
    acessos: int  # sem as ações no Gmail
    acoes_email: int
    acoes_drive: int
    drive: DriveFonte | None
    backup: BackupFonte | None
    zips_drive: int  # zips internos do Drive lidos
    zips_backup: int
    atividade: AtividadeFonte | None
    zips_atividade: int
    fotos: FotosFonte | None
    zips_fotos: int
    outros_recusados: list[str]  # do Drive, dos backups, da Minha Atividade e do Google Fotos
    mboxes: list[MboxGoogle]
    emails_recusados: list[str]
    sem_informacao: bool  # o retorno não trouxe o MessageInformation desta conta


class Divergente(Resposta):
    tipo: Literal["item", "anexo"]
    item_id: int | None
    nome: str | None
    sha256: str | None


class RelatorioCustodia(Resposta):
    nome: str
    gerado_em: str | None
    gerado_por: str | None
    manifesto_sha256: str | None
    copias: int | None


class RegistroAuditoria(Resposta):
    ts: str
    usuario: str | None
    acao: str
    alvo: str | None
    ip: str | None


class AcaoContada(Resposta):
    acao: str
    n: int


class ArquivoCartaGoogle(Resposta):
    nome: str
    sha256: str | None


class ExternoOficioGoogle(Resposta):
    nome: str
    tamanho: int | None
    sha256: str | None
    no_disco: Literal["presente", "ausente", "tamanho_diferente"]


class CustodiaOficioGoogle(Resposta):
    """Retorno de dados cadastrais: um ofício, com carta, anexo e zip externo e a conferência dos internos."""

    id: int
    ref_interna: str
    rotulo: str
    data_carta: str | None
    carta: ArquivoCartaGoogle | None
    anexo: ArquivoCartaGoogle | None
    hashes_carta: int | None
    externos: list[ExternoOficioGoogle]
    internos: int
    conferidos: int  # com SHA-512 calculado
    iguais: int  # dos conferidos, os iguais ao da carta
    sem_hash_carta: int  # internos que a carta não lista
    pendentes: int  # internos ainda sem SHA-512
    divergentes: list[str]  # os 30 primeiros


class PainelCustodia(Resposta):
    hashes: HashesCaso
    fontes: list[FonteCustodia]
    zips: list[ZipsApple]  # retorno da Apple: os zips lidos no lugar
    google: list[CustodiaGoogle]  # retorno do Google
    retornos_google: list[CustodiaOficioGoogle]  # ofícios do retorno de dados cadastrais
    divergentes: list[Divergente]  # os 50 primeiros
    relatorios: list[RelatorioCustodia]  # os 10 mais recentes
    auditoria: list[RegistroAuditoria] | None = None  # só para administradores
    acoes: list[AcaoContada] | None = None
