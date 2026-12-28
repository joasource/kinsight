"""Cruzamento entre casos."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.tarefas import Tarefa

Forca = Literal["fraca", "media", "forte"]
Decisao = Literal["confirmado", "descartado"]
SituacaoIndice = Literal["sem_indice", "atualizado", "desatualizado", "indisponivel"]


class CasoDoCruzamento(Resposta):
    slug: str
    nome: str
    nivel: Literal["leitura", "escrita"]
    autorizado: bool | None  # nulo: caso indisponível
    situacao: SituacaoIndice
    atualizado_em: str | None
    chaves: int | None
    participa: bool


class CasoParticipante(Resposta):
    slug: str
    nome: str
    fuso: str | None
    desatualizado: bool
    atualizado_em: str | None
    chaves: int | None


class CasoFora(Resposta):
    slug: str
    nome: str


class CasosFora(Resposta):
    sem_autorizacao: list[CasoFora]
    sem_indice: list[CasoFora]
    indisponivel: list[CasoFora]


class MesmaExtracao(Resposta):
    casos: list[str]
    motivos: list[str]


class ParDeCasos(Resposta):
    casos: list[str]
    forca: Forca
    decisao: Decisao | None
    nota: str | None


class PapelNoCaso(Resposta):
    papel: str
    peso: int
    itens: int
    conversas: int
    primeira: int | None
    ultima: int | None
    sinal: Literal["servico", "circulacao", "grupo_grande", "lista"] | None


class CasoNaChave(Resposta):
    slug: str
    gravado: list[str]  # como o caso escreve a chave (número, nome do grupo ou do arquivo)
    papeis: list[PapelNoCaso]
    miniatura: int | None  # só em chave de arquivo: um anexo deste caso que tem miniatura


class ChaveCruzada(Resposta):
    tipo: str
    chave: str
    exibir: str
    uso: str  # "tipo:chave"
    forca: Forca
    casos: list[CasoNaChave]
    pares: list[ParDeCasos]


class TotaisPorForca(Resposta):
    fraca: int
    media: int
    forte: int


class Ocultos(Resposta):
    servico: int
    circulacao: int


class ContagemDoFiltro(Resposta):
    valor: str
    n: int


class FacetasDoCruzamento(Resposta):
    tipos: list[ContagemDoFiltro]
    forcas: list[ContagemDoFiltro]
    papeis: list[ContagemDoFiltro]
    decisoes: list[ContagemDoFiltro]


class ParNaMatriz(Resposta):
    casos: list[str]  # os dois slugs
    n: int  # o total do cruzamento só destes dois, com os mesmos filtros
    tipos: list[ContagemDoFiltro]


class PeriodoDoCruzamento(Resposta):
    inicio: int | None  # sem os 2% de datas mais antigas
    fim: int | None  # sem os 2% mais recentes
    primeira: int | None
    ultima: int | None


class CruzamentoEntreCasos(Resposta):
    aviso: str
    casos: list[CasoParticipante]
    fora: CasosFora
    pares_mesma_extracao: list[MesmaExtracao]
    total: int
    totais: TotaisPorForca
    ocultos: Ocultos
    limite: int
    offset: int
    chaves: list[ChaveCruzada]
    facetas: FacetasDoCruzamento | None = None
    matriz: list[ParNaMatriz] | None = None
    periodo: PeriodoDoCruzamento | None = None


class AnexoDaProva(Resposta):
    id: int
    tipo: str
    nome: str | None
    sha256: str | None


class OrigemDaProva(Resposta):
    caminho: str | None
    contentor: str | None
    msg_uid: str | None


class FonteDaProva(Resposta):
    id: int | None  # nulo: arquivo de consulta PIX
    rotulo: str | None
    sha256: str | None


class Prova(Resposta):
    item: int | None  # #N; nulo quando a prova é um registro (agenda, membro, PIX, aparelho, pessoa)
    sha256: str | None
    tipo_item: str | None
    quando: str | None  # hora local do caso
    conversa_id: int | None
    conversa: str | None
    remetente: str | None
    trecho: str | None
    origem: OrigemDaProva | None
    anexos: list[AnexoDaProva]
    visuais: list[int]  # ids dos anexos que têm miniatura
    link: str | None
    fonte: FonteDaProva | None
    registro: str | None


class PapelComProvas(PapelNoCaso):
    vivo: bool | None  # nulo: provas não pedidas
    provas: list[Prova]


class CasoComProvas(Resposta):
    slug: str
    gravado: list[str]
    papeis: list[PapelComProvas]
    aviso: str | None


class ChaveComProvas(Resposta):
    tipo: str
    chave: str
    exibir: str
    uso: str
    forca: Forca | None  # nulo: um caso só, ignorada ou par descartado
    ignorado: bool
    casos: list[CasoComProvas]
    pares: list[ParDeCasos]


class OndeAparece(Resposta):
    aviso: str
    consultadas: list[str]
    casos: list[CasoParticipante]
    fora: CasosFora
    pares_mesma_extracao: list[MesmaExtracao]
    chaves: list[ChaveComProvas]


Diferenca = Literal["apagada", "sem_texto", "texto", "midia", "transcricao"]
FiltroDeDiferenca = Literal["apagada", "sem_texto", "texto", "midia", "transcricao", "qualquer"]


class TotaisPorDiferenca(Resposta):
    apagada: int
    sem_texto: int
    texto: int
    midia: int
    transcricao: int
    qualquer: int


class ConversaCasada(Resposta):
    id: int | None
    nome: str | None


class ParDeConversas(Resposta):
    conversa_a: ConversaCasada
    conversa_b: ConversaCasada
    tipo: Literal["grupo", "individual", "email"]
    mensagens: int
    primeira: int | None
    ultima: int | None
    diferencas: TotaisPorDiferenca


class MensagensEmComum(Resposta):
    aviso: str
    comparado: bool  # falso: um dos dois está fora (ver ``fora``)
    casos: list[CasoParticipante]
    fora: CasosFora
    pares_mesma_extracao: list[MesmaExtracao]
    diferenca: FiltroDeDiferenca | None
    casadas: int
    total: int
    descartadas: int
    diferencas: TotaisPorDiferenca
    total_conversas: int
    conversas: list[ParDeConversas]


class LadoDaMensagem(Resposta):
    item: int
    sha256: str | None
    tipo_item: str
    quando: str | None  # hora local do caso
    conversa_id: int | None
    conversa: str | None
    remetente: str | None
    texto: str | None
    transcricao: str | None
    apagada: bool
    tem_midia: bool
    visuais: list[AnexoDaProva]  # os anexos que têm miniatura
    link: str
    fonte: FonteDaProva | None


class MensagemCasada(Resposta):
    a: LadoDaMensagem
    b: LadoDaMensagem
    diferencas: list[Diferenca]


class ListaDeMensagensEmComum(Resposta):
    aviso: str
    comparado: bool
    casos: list[CasoParticipante]
    fora: CasosFora
    pares_mesma_extracao: list[MesmaExtracao]
    conversa_a: int | None
    conversa_b: int | None
    diferenca: FiltroDeDiferenca | None
    total: int
    limite: int
    offset: int
    mensagens: list[MensagemCasada]


class ErroDeIndexacao(Resposta):
    caso: str
    erro: str


class IndexacaoPedida(Resposta):
    tarefas: list[Tarefa]
    erros: list[ErroDeIndexacao]


class ChaveIgnorada(Resposta):
    tipo: str
    chave: str
    exibir: str
    motivo: str
    criado_por: str | None
    criado_em: str


class CasoDoPar(Resposta):
    slug: str
    nome: str


class ChaveDescartada(Resposta):
    tipo: str
    chave: str
    exibir: str
    casos: list[CasoDoPar]
    nota: str | None
    decidido_por: str | None
    decidido_em: str
    pode_desfazer: bool
