"""Importação e manutenção das fontes: UFDR, transcrições, fotos de perfil, arquivos do aparelho, reprocessamento,
exportação e remoção de fonte."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.casos import ConfigCaso
from kinsight.api.respostas.fontes import FotosPerfilResumo

# ─── O que a fonte nova tem em comum com o caso (prévia do UFDR) ─────────────


class FonteDoCaso(Resposta):
    id: int
    tipo: str
    rotulo: str | None
    caminho: str
    itens: int | None
    modelo: str | None
    aparelho: str | None
    imei: str | None


class ContaEmComum(Resposta):
    numero: str
    telefone: str


class EntreAparelhos(Resposta):
    """Titular de um aparelho que aparece como contato no outro."""

    telefone: str
    sentido: Literal["titular_novo_no_caso", "titular_do_caso_na_fonte"]
    nomes: list[str]
    individual: int
    grupos: int
    itens: int | None = None  # titular_novo_no_caso
    ligacoes: int | None = None  # titular_do_caso_na_fonte
    contato: bool | None = None  # titular_do_caso_na_fonte


class NumeroNaFonteNova(Resposta):
    individual: int
    grupos: int
    ligacoes: int
    contato: bool


class NumeroNoCaso(Resposta):
    individual: int
    grupos: int
    itens: int
    contato: bool


class NumeroEmComum(Resposta):
    telefone: str
    nomes_fonte: list[str]
    nomes_caso: list[str]
    fonte: NumeroNaFonteNova
    caso: NumeroNoCaso


class GrupoEmComum(Resposta):
    jid: str
    nome: str | None
    itens_no_caso: int


class Sobreposicao(Resposta):
    """Só ``fontes`` quando o caso não tem outra fonte; o resto, quando tem."""

    fontes: list[FonteDoCaso]
    mesmo_aparelho: list[FonteDoCaso] | None = None
    contas_em_comum: list[ContaEmComum] | None = None
    entre_aparelhos: list[EntreAparelhos] | None = None
    numeros_em_comum: int | None = None
    numeros: list[NumeroEmComum] | None = None
    numeros_com_conversa: int | None = None
    grupos_em_comum: list[GrupoEmComum] | None = None
    conversas_em_comum: int | None = None
    mensagens: int | None = None
    mensagens_em_comum: int | None = None
    arquivos: int | None = None
    arquivos_em_comum: int | None = None


class ResultadoCruzamento(Resposta):
    """Conversas ligadas e itens marcados como duplicata entre as fontes."""

    dialogos: int
    conversas_ligadas: int
    por_uid: int
    por_sha: int
    por_horario: int
    por_entrega: int
    do_analista: int
    por_fonte: dict[int, int]


# ─── Importar relatório UFDR ─────────────────────────────────────────────────


class AparelhoUfdr(Resposta):
    nome: str | None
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


class CapaSugerida(Resposta):
    orgao: str | None = None
    procedimento: str | None = None


class AppUfdr(Resposta):
    chats: int
    mensagens: int
    nativo: int
    genie: int


class ResultadoArquivosAparelho(Resposta):
    """Arquivos do aparelho sem conversa: o que entra (ou entraria) e o que fica de fora."""

    no_relatorio: int
    em_mensagens: int
    incluidos: int
    copiados: int
    hash_divergente: int
    apagados: int
    por_pasta: dict[str, int]
    por_tipo: dict[str, int]
    fora: dict[str, int]


class PreviaArquivosAparelho(ResultadoArquivosAparelho):
    """``incluidos`` é um teto na prévia do UFDR inteiro (``teto``): conta também os anexos de mensagem."""

    regras: str
    teto: bool
    ja_importados: int | None = None  # só na prévia de uma fonte já importada


class EstimativaUfdr(Resposta):
    copia_bytes: int
    segundos: int
    livre_bytes: int | None = None  # com o caso aberto


class FonteExistenteUfdr(Resposta):
    id: int
    rotulo: str | None
    importado_em: str


class PreviaUfdr(Resposta):
    arquivo: str
    tamanho: int
    aparelho: AparelhoUfdr
    caso: dict[str, str]
    capa: CapaSugerida
    modelos: dict[str, int]
    apps: dict[str, AppUfdr]
    arquivos: int
    arquivos_aparelho: PreviaArquivosAparelho
    msgstore: bool
    banco_whatsapp: Literal["msgstore", "chatstorage"] | None
    estimativa: EstimativaUfdr
    avisos: list[str]
    sobreposicao: Sobreposicao | None
    rotulo_obrigatorio: bool
    fonte_existente: FonteExistenteUfdr | None
    valido: bool


class TranscricoesDaFonte(Resposta):
    fonte_id: int
    rotulo: str | None
    audios: int
    casam: int
    gravadas: int
    md5_a_calcular: int
    amostra: int
    amostra_casam: int


class ResultadoTranscricoes(Resposta):
    na_base: int
    audios: int
    casam: int
    gravadas: int
    iguais: int
    mantidas: int
    guardadas: int
    sem_arquivo: int
    sem_transcricao: int
    md5_calculados: int
    md5_a_calcular: int
    ilegiveis: int
    amostra: int
    amostra_casam: int
    nao_usadas: int
    por_status: dict[str, int]
    por_fonte: list[TranscricoesDaFonte]


class ResultadoTranscricoesIped(ResultadoTranscricoes):
    sha256: str  # da base transcriptions.db


class ResultadoMembrosBanco(Resposta):
    """Membros dos grupos completados pelo banco do WhatsApp no UFDR (ingest.membros_whatsapp)."""

    bancos: list[str]  # caminhos no aparelho dos bancos lidos
    grupos_banco: int
    grupos: int  # conversas de grupo do caso completadas
    atuais_novos: int  # membros atuais que o relatório não listava
    ex_membros: int
    ex_no_relatorio: int  # dos ex-membros, os que o relatório listava como participantes
    com_entrada: int
    donos: int
    sem_telefone: int
    avisos: list[str]


class ResultadoIngestaoUfdr(Resposta):
    mensagens: int
    ligacoes: int
    conversas: int
    contas: int
    contatos: int
    anexos: int
    anexos_localizados: int
    anexos_hash_divergente: int
    por_tipo: dict[str, int]
    por_app: dict[str, int]
    por_vinculo: dict[str, int]
    genie_ignoradas: dict[str, int]
    genie_repetidas: int
    vazias: int
    titular_atribuido: int
    sem_horario: int
    apagadas: int
    fotos_perfil: int
    fotos_hash_divergente: int
    arquivos_aparelho: ResultadoArquivosAparelho | None  # só com a opção
    membros_banco: ResultadoMembrosBanco | None = None  # desde a v28
    atividade_aparelho: dict[str, int] = Field(default_factory=dict)  # tipo → linhas de atividade do aparelho (v47)
    emails: int = 0  # e-mails do relatório (v45)
    emails_sem_corpo: int = 0  # dos e-mails, os que vieram só com cabeçalho ou trecho


class ResultadoUfdr(Resposta):
    fonte_id: int
    ufdr_sha256: str
    pasta_midia: str
    ingestao: ResultadoIngestaoUfdr
    cruzamento: ResultadoCruzamento | None = None  # desde a versão com várias fontes
    capa: CapaSugerida | None = None  # só se a capa foi preenchida pelo UFDR


# ─── Transcrições do IPED, fotos de perfil e arquivos do aparelho ────────────


class PreviaTranscricoes(ResultadoTranscricoes):
    arquivo: str
    valido: bool


class PreviaFotos(Resposta):
    no_relatorio: int
    titular: bool
    atuais: FotosPerfilResumo


class ResultadoFotos(Resposta):
    no_relatorio: int
    gravadas: int
    titular: bool
    sem_arquivo: int
    hash_divergente: int
    titular_por_nome: str | None = None
    avisos: list[str]
    ufdr_sha256: str


class PreviaMembrosBanco(Resposta):
    bancos: list[str]
    grupos_banco: int
    grupos: int  # conversas de grupo do caso que o banco completa
    ex_membros: int  # nessas conversas
    lido_em: str | None  # última leitura gravada nesta fonte (None: nunca)


class ResultadoMembrosDaFonte(ResultadoMembrosBanco):
    ufdr_sha256: str


class PreviaRespostasUfdr(Resposta):
    no_relatorio: int
    do_banco: int
    banco: str | None
    atuais_resolvidas: int
    atuais_sem_alvo: int
    lido_em: str | None


class ResultadoRespostasUfdr(Resposta):
    no_relatorio: int
    do_banco: int
    atualizadas: int
    resolvidas: int
    sem_alvo: int
    banco: str | None
    lido_em: str | None
    ufdr_sha256: str


class ResultadoArquivosDaFonte(ResultadoArquivosAparelho):
    ufdr_sha256: str


class PreviaEmailsUfdr(Resposta):
    no_relatorio: (
        int  # modelos "Email" do relatório (os "Recents" do iPhone não são e-mail e ficam de fora na gravação)
    )
    ja_importados: int  # e-mails desta fonte que já estão no caso


class ResultadoEmailsUfdr(Resposta):
    no_relatorio: int
    emails: int
    sem_corpo: int  # só cabeçalho ou trecho: o aplicativo não guardou o corpo
    sem_conteudo: int  # registros sem remetente, assunto, corpo nem trecho (não entram)
    anexos: int
    anexos_localizados: int
    anexos_hash_divergente: int
    ufdr_sha256: str


# ─── Reprocessar, exportar, remover fonte ────────────────────────────────────


class ResultadoReprocessamento(Resposta):
    itens: int
    horarios_alterados: int
    status_alterados: int
    config: ConfigCaso


class PreviaFormatos(Resposta):
    anexos: int
    audios: int
    total: int


class ResultadoFormatos(Resposta):
    lidos: int
    ilegiveis: int


class ResultadoExportacao(Resposta):
    destino: str
    arquivos: int


class ResultadoRemocao(Resposta):
    fonte_id: int
    caminho: str
    sha256: str | None
    itens_removidos: int
    backup: str
    operacao: int


# ─── Reapontar caminhos (caso levado de outro computador) ────────────────────


class RaizDeMidia(Resposta):
    tabela: str
    coluna: str
    raiz: str
    arquivos: int
    raiz_existe: bool
    amostra: int
    amostra_abre: int


class TrocaDePrefixo(Resposta):
    antigo: str
    novo: str
    motivo: str


class TrocaDeArquivo(Resposta):
    antigo: str
    novo: str


class PreviaReapontar(Resposta):
    prefixos: list[TrocaDePrefixo]
    exatos: list[TrocaDeArquivo]
    amostrados: int
    abririam: int
    raizes: list[RaizDeMidia]
    fontes_sem_arquivo: int
    zips_sem_arquivo: int


class ResultadoReapontar(Resposta):
    valores_alterados: int
    prefixos: list[TrocaDePrefixo]
    exatos: int
    backup: str


class ResultadoAtividadeAparelho(Resposta):
    por_tipo: dict[str, int]
    total: int
    ufdr_sha256: str


class PreviaCalcularHashes(Resposta):
    total: int
    sem_sha256: int
    sem_md5: int
    anexos: int
    audios: int
    fotos_perfil: int
    propagaveis: int
    bytes_estimados: int


class ResultadoCalcularHashes(Resposta):
    total: int
    propagados: int
    lidos: int
    sha256_calculados: int
    md5_calculados: int
    bytes_lidos: int
    ilegiveis: int
    divergentes: int | None = None
    duplicatas_novas: int
