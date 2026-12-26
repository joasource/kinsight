"""Conversas, coleções do aparelho e os metadados do caso usados nos filtros."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import AudioItem, OrigemNome, TipoConversa
from kinsight.api.respostas.pix import PixResumo


class Periodo(Resposta):
    de: str | None
    ate: str | None


class ContaMeta(Resposta):
    id: int
    numero: str
    email: str | None
    codigo: str | None
    rotulo: str | None
    notas: str | None
    app: str | None
    nome: str | None
    n: int
    telefone: str | None
    fontes: list[int]  # aparelhos em que a conta tem itens


class FonteResumo(Resposta):
    id: int
    tipo: str
    rotulo: str | None
    rotulo_curto: str  # o nome na interface (fontes_ativas.rotulos)
    rotulo_detalhe: str | None
    caminho: str
    itens: int | None
    fora_em: str | None


class Meta(Resposta):
    caso: str
    slug: str
    timezone: str
    contas: list[ContaMeta]
    tags: list[str]
    periodo: Periodo
    fontes: list[FonteResumo]  # só as ativas
    fontes_fora: list[FonteResumo]
    total: int
    tipos_item: dict[str, int]
    conteudos: dict[str, int]  # natureza do conteúdo (query.SQL_CONTEUDO)
    acervos: dict[str, int]  # itens de acervo por conteúdo, pela conversa (query.APPS_ACERVO): "Também no caso"
    com_midia: int
    voz_remetente: dict[str, int]  # confere / diverge
    tipos_conversa: dict[str, int]
    status: dict[str, int]  # situação da transcrição
    apagados: int  # apagados no aparelho (recuperados pela extração)
    transcricoes_manuais: int  # itens com transcrição do analista
    so_miniatura: int  # imagens de que só a miniatura veio no backup do WhatsApp
    busca_significado: bool  # há vetores do modelo configurado: a busca Híbrida e por Significado funcionam
    emails_gmail: int | None = None  # só quando há e-mails do retorno do Google
    atividades_google: int | None = None  # só quando há Minha Atividade
    fotos_google: int | None = None  # só quando há Google Fotos
    arquivos_compartilhados: int | None = None  # só quando há arquivos compartilhados no Drive do Google


class NomeAlternativo(Resposta):
    nome: str
    origem: OrigemNome
    vezes: int


class _ConversaBase(Resposta):
    id: int
    jid: str
    tipo: TipoConversa
    numero: str | None
    telefone: str | None
    uf: str | None
    rotulo: str | None
    notas: str | None
    conta_id: int | None
    app: str | None
    conta_numero: str | None
    conta_rotulo: str | None
    conta_telefone: str | None
    conta_nome: str | None
    nome_fonte: str | None
    nome_origem: OrigemNome | None
    nome_alternativas: list[NomeAlternativo]


class Conversa(_ConversaBase):
    """Uma conversa na lista, com as contagens dos itens (das fontes ativas, ou só da fonte filtrada)."""

    n: int
    seg: int | float
    inicio: str | None
    fim: str | None
    sessoes: int | None
    relevantes: int


class ConversaLigada(Resposta):
    """A mesma conversa vista de outro aparelho (ou a própria), com a conta e as fontes."""

    id: int
    jid: str
    tipo: TipoConversa
    nome: str | None
    conta_numero: str | None
    conta_nome: str | None
    conta_telefone: str | None
    itens: int
    duplicatas: int
    fontes: list[int]


class ConversaCompartilhada(Resposta):
    """Outra conversa com arquivos idênticos (SHA-256) aos desta."""

    id: int
    jid: str
    tipo: TipoConversa
    numero: str | None
    rotulo: str | None
    telefone: str | None
    conta_numero: str | None
    conta_rotulo: str | None
    conta_telefone: str | None
    relacao: Literal["exportacao", "espelho", "encaminhamento"]
    via_exportacao: bool
    audio_ids: list[int]
    n: int


class MesmoNumero(Resposta):
    id: int
    conta_numero: str


class MembroGrupo(Resposta):
    """Participante do grupo segundo a fonte (uma linha por pessoa)."""

    chave: str  # telefone (dígitos com DDI) ou o identificador bruto
    identificador: str
    numero: str | None
    telefone: str | None
    rotulo: str | None  # do analista
    nome_relatorio: str | None  # nome que o relatório dá ao participante
    nome_fonte: str | None  # melhor nome segundo as fontes (agenda, contato, perfil)
    nome_origem: OrigemNome | None
    admin: bool
    titular: bool  # dono do aparelho
    dono: bool  # criador do grupo (banco do WhatsApp)
    ex: bool  # saiu ou foi removido antes da extração (banco do WhatsApp)
    como_saiu: Literal["saiu", "removido", "ex"] | None  # ex: o banco não diz como (iPhone)
    saiu_em: str | None  # ISO UTC
    entrou_em: str | None  # ISO UTC (Android recente)
    so_no_banco: bool  # o relatório não o lista (só o banco do WhatsApp)
    remetentes: list[str]  # remetentes brutos das mensagens do grupo que são dele


class ConversaDetalhe(_ConversaBase):
    nome: str | None
    dialogo_id: int | None
    audios: list[AudioItem]
    dialogo: list[ConversaLigada]  # vazio se só há um lado no caso
    juntos: bool
    duplicatas_ocultas: int
    fora_do_caso: bool  # só existe em fontes deixadas fora do caso (aberta assim mesmo, com aviso)
    acervo: str | None  # acervo (arquivos, fotos, atividade, notas, calendario): não é diálogo, abre na Análise
    mesmo_numero_em: list[MesmoNumero] | None
    compartilhados: list[ConversaCompartilhada]
    membros: list[MembroGrupo]  # só grupos cuja fonte lista os participantes


OrigemColecao = Literal["mensagens", "status", "aparelho"]


class Colecao(Resposta):
    """Coleção virtual do aparelho: todos os vídeos, todas as fotos ou todos os documentos."""

    id: str
    colecao: bool
    tipo_item: Literal["video", "imagem", "documento"]
    nome: str
    icone: str
    curto: str
    fonte_id: int | None  # a fonte da chave (só quando mais de uma fonte tem coleções)
    fonte: int | None  # a fonte dos itens (sempre que há itens)
    aparelho: str | None
    sub: str
    n: int
    inicio: str | None
    fim: str | None
    origens: dict[OrigemColecao, int]
    copias: int  # itens que repetem um arquivo já presente na coleção


class ItemColecao(AudioItem):
    colecao_origem: OrigemColecao
    copias: int  # quantas vezes o mesmo arquivo aparece na coleção (1 = único)
    copia_de: int | None  # nas repetições: o item onde o arquivo aparece primeiro


class ColecaoDetalhe(Colecao):
    audios: list[ItemColecao]


# ─── Participantes ───────────────────────────────────────────────────────────


class ConversaParticipante(Resposta):
    conversa_id: int
    conta: str  # número da conta
    conta_id: int
    tipo: TipoConversa
    n: int


class Participante(Resposta):
    """Número visto no caso e o papel dele em relação às contas apreendidas."""

    numero: str
    telefone: str
    uf: str | None
    rotulo: str | None
    papel: Literal["dono", "comum", "contato"]
    conversas: list[ConversaParticipante]
    contas_em_contato: list[str]
    n: int
    seg: float
    inicio: str | None
    fim: str | None
    conta_id: int | None = None  # só do dono
    email: str | None = None  # só do dono
    pix: PixResumo | None = None  # só com chave PIX consultada
    nome_fonte: str | None
    nome_origem: OrigemNome | None
    nome_alternativas: list[NomeAlternativo]


class NomesUsados(Resposta):
    rotulados: int
    pessoas_sugeridas: int
    ignorados: list[str]


class AchadoConversa(Resposta):
    id: int  # item #N do melhor acerto (a conversa abre nele)
    previa: str  # trecho em volta das palavras; "🖼 " na frente quando o acerto está só no texto da mídia
    n: int  # quantos itens da conversa casam


class BuscaConversas(Resposta):
    achados: dict[str, AchadoConversa]  # conversa → acerto no conteúdo; a ordem é a da relevância
    ignorados: list[str]  # o que a busca descartou (termo de 1 letra, negação sem termo), para avisar
