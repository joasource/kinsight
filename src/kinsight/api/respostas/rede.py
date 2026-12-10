"""Rede de vínculos (``kinsight.rede``): pessoas, grupos e arquivos compartilhados, com as arestas por camada."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import TipoItem

Numero = int | float
Camada = Literal[
    "direta",
    "grupo",
    "resposta",
    "membro",
    "conteudo",
    "circulacao",
    "repasse",
    "mencao",
    "citou",
    "agenda",
    "pix",
    "google",
    "citacao",
    "fato",
]


class SugestaoEntidade(Resposta):
    entidade_id: int
    nome: str


class NoRede(Resposta):
    # e:<entidade> | t:<telefone> | u:<usuário> | c:<conta sem telefone> | g:<grupo> | h:<arquivo>
    # | n:<nome citado sem identificação> | f:<CPF/CNPJ do titular Pix> | a:<fonte> (contas do aparelho juntadas)
    # | gc:<ID da conta Google> | ad:<Android ID> (camada google)
    id: str
    tipo: Literal["titular", "pessoa", "grupo", "conteudo", "citado", "financeiro", "conta_google", "aparelho_android"]
    label: str
    titular: bool | None = None
    alvo: bool | None = None
    entidade_id: int | None = None
    sugestao: SugestaoEntidade | None = None  # entidade só sugerida com o mesmo telefone (não junta nada)
    telefones: list[str] | None = None
    fontes: list[int] | None = None  # fontes em que a pessoa aparece
    sha256: str | None = None  # nó de arquivo
    documento: str | None = None  # nó financeiro: CPF/CNPJ formatado
    aparelho: int | None = None  # titular com as contas do aparelho (fonte) juntadas
    email: str | None = None  # conta Google: o e-mail
    id_google: str | None = None  # conta Google: o Google Account ID
    android_id: str | None = None  # aparelho Android: o identificador do Google (GSF)
    imeis: list[str] | None = None  # aparelho Android: IMEIs da ficha e das consultas
    oficios: list[str] | None = None  # aparelho Android: ofícios em que foi consultado por IMEI
    grau: int
    itens: int
    ligacoes: int
    intermediacao: Numero
    comunidade: int | None = None  # comunidade (Louvain) nas camadas de conversa; None = sem comunidade
    estabilidade: Numero | None = None  # 0–1: quanto fica com os mesmos colegas em outras sementes; <0,7 = fronteira


class ViaRede(Resposta):
    no: str
    n: int


class NomeAgenda(Resposta):
    de: str  # nó do titular que salvou
    nome: str | None
    app: str


class ChavePixRede(Resposta):
    chave: str
    nome: str | None
    documento: str
    instituicao: str | None
    status: str | None
    escolhido: bool  # titular escolhido pelo analista (vale sobre a consulta)


class FatoRede(Resposta):
    id: int
    tipo: str
    descricao: str
    valor: str | None
    valor_num: Numero | None
    estado: str
    item_id: int


class MotivoGoogle(Resposta):
    texto: str  # por que a conta ou o aparelho se liga ao outro nó
    valor: str | None  # o que bateu: telefone, e-mail, IMEI ou Android ID
    oficio: str | None  # o ofício da consulta, quando vem dela
    fonte_id: int | None  # a fonte do dado (a do Google ou a do UFDR)


class SaidaGrupo(Resposta):
    como: Literal["saiu", "removido", "ex"]  # ex: o banco não diz como (iPhone)
    em: str | None  # ISO UTC


class ArestaRede(Resposta):
    source: str
    target: str
    camada: Camada
    n: int
    por_tipo: dict[TipoItem, int]
    ab: int  # itens enviados de source para target (na resposta: source respondeu target)
    ba: int
    ligacoes: int
    ligacoes_atendidas: int
    ligacoes_seg: int
    primeiro: str | None
    ultimo: str | None
    conversas: list[int]
    admin: bool  # grupo/membro: a pessoa é administradora do grupo
    saiu: SaidaGrupo | None = None  # grupo/membro: saiu ou foi removido antes da extração
    origem: Literal["observado", "ia"]  # ia = inferido pela IA (sugestão)
    via: list[ViaRede]  # repasse: quem fez a ponte
    nomes: list[NomeAgenda]  # agenda: como o titular salvou a pessoa
    pix: list[ChavePixRede]  # pix: as chaves do telefone em nome do titular
    fatos: list[FatoRede]  # fato: os fatos extraídos pela IA
    valor: Numero | None  # fato: soma dos valores interpretados (R$)
    google: list[MotivoGoogle] | None = None  # google: os motivos da ligação (só nesta camada)


class PeriodoRede(Resposta):
    primeiro: str | None
    ultimo: str | None


class MembroComunidade(Resposta):
    no: str
    label: str


class PonteComunidade(Resposta):
    no: str
    label: str
    comunidades: list[int]  # as outras comunidades com que tem ligação


class FronteiraComunidade(Resposta):
    no: str
    label: str
    estabilidade: Numero


class ComunidadeRede(Resposta):
    id: int  # 1 = a maior
    membros: int
    pessoas: int
    grupos: int
    itens: int  # itens das ligações internas
    titulares: list[str]  # titulares de aparelho que conversam com algum membro (ficam fora da detecção)
    principais: list[MembroComunidade]  # as pessoas com mais itens na comunidade
    pontes: list[PonteComunidade]  # membros ligados a outras comunidades, pela intermediação
    coesao: Numero  # média da estabilidade dos membros (1 = bloco firme)
    fronteira: list[FronteiraComunidade]  # membros que mudam de comunidade conforme a semente (os 10 mais instáveis)


class ContaAparelho(Resposta):
    conta_id: int
    conta: str  # aplicativo e número (ou identificador) da conta
    itens: int  # itens da conta neste aparelho
    no: str  # nó em que a conta fica sem juntar
    rotulo: str  # nome desse nó
    estado: Literal["junta", "separada", "oculta"]  # como a conta está nesta rede


class AparelhoRede(Resposta):
    fonte_id: int
    rotulo: str
    contas: list[ContaAparelho]
    nos: int  # em quantos nós as contas ficam sem juntar
    junto: bool  # há um titular juntado (duas contas ou mais, de números diferentes) nesta rede
    no: str | None  # o nó do titular juntado (a:<fonte>)


class Rede(Resposta):
    nos: list[NoRede]
    arestas: list[ArestaRede]
    periodo: PeriodoRede
    max_direto: int  # arquivo em até tantas pessoas vira aresta direta; acima disso, nó próprio
    comunidades: list[ComunidadeRede]
    aparelhos: list[AparelhoRede]  # aparelhos com contas de conversa (o que se pode juntar, separar ou ocultar)


class LigacaoItem(Resposta):
    segundos: int
    situacao: str | None
    video: bool


class ItemVinculo(Resposta):
    id: int
    conversa_id: int
    conversa: str | None
    grupo: bool
    tipo: TipoItem
    ts_local: str | None
    de: str | None  # nó de quem enviou
    de_nome: str | None
    texto: str | None
    ligacao: LigacaoItem | None
    nota: str | None = None  # o que o item mostra nesta ligação (recebeu/repassou, cita “X”, o fato)
    fonte_id: int | None = None
    origem_id: str | None = None  # id do item no relatório da extração (UFDR)
    iped_id: int | None = None


class ItensVinculo(Resposta):
    total: int
    itens: list[ItemVinculo]


class EntidadeRede(Resposta):
    id: int
    nome: str
    alvo: bool
    descricao: str | None


class ProvaIdentidade(Resposta):
    tipo: str  # conta | telefone | nome | entidade | apelido | documento | voz | rosto | pix…
    texto: str
    detalhe: str


class IdentidadeRede(Resposta):
    id: str
    entidade: EntidadeRede | None
    sugestao: SugestaoEntidade | None
    telefones: list[str]
    provas: list[ProvaIdentidade]


class LigacaoPasso(Resposta):
    camada: Camada
    n: int
    origem: Literal["observado", "ia"]
    primeiro: str | None
    ultimo: str | None
    itens: list[ItemVinculo]  # os primeiros itens da ligação (a prova), em ordem de tempo


class PassoCaminho(Resposta):
    a: str
    b: str
    ligacoes: list[LigacaoPasso]  # todas as camadas pedidas que ligam o par, a mais forte primeiro


class Caminho(Resposta):
    nos: list[str]
    passos: list[PassoCaminho]


class CaminhosRede(Resposta):
    a: str
    b: str
    caminhos: list[Caminho]  # o mais curto primeiro; vazio = não há caminho nas camadas pedidas
    rotulos: dict[str, str]  # nome de cada nó citado


class FocoVisaoRede(Resposta):
    no: str
    saltos: Literal[1, 2]
    titular: bool = False  # atravessar o titular do aparelho no 2º passo


class EstadoVisaoRede(Resposta):
    filtros: dict[str, str]  # a barra de filtros (período, fonte, conta, tipo…), como na URL
    camadas: list[Camada]
    minimo: int  # mín. itens nas camadas de conversa
    foco: FocoVisaoRede | None = None
    cor: Literal["tipo", "comunidade"] = "tipo"
    comunidade: int | None = None  # comunidade destacada
    juntar: list[int] | None = None  # aparelhos (fontes) com as contas juntadas num titular só
    # conta (id) → estado escolhido; vale sobre o aparelho em ``juntar``
    contas: dict[str, Literal["junta", "separada", "oculta"]] | None = None


class ResumoVisaoRede(Resposta):
    id: int
    nome: str
    descricao: str | None
    estado: EstadoVisaoRede
    autor: str | None
    criada_em: str
    alterada_em: str


class VisaoRede(ResumoVisaoRede):
    posicoes: dict[str, list[Numero]] | None  # {nó: [x, y]}


# ─── IA na rede (``kinsight.rede.ia``): sugestão para o analista ──────────────

EstadoIA = Literal["sugestao", "confirmado", "descartado"]
Natureza = Literal[
    "familiar", "afetiva", "comercial", "financeira", "trabalho", "coordenacao", "social", "indeterminada"
]
PapelProvavel = Literal[
    "lideranca",
    "operador_financeiro",
    "interposta_pessoa",
    "intermediario",
    "executor",
    "fornecedor",
    "cliente",
    "circulo_pessoal",
    "prestador",
    "contato_eventual",
    "outro",
]


class ItemRefRede(Resposta):
    id: int
    tipo: TipoItem
    ts_local: str | None
    conversa_id: int | None
    fonte_id: int | None
    origem_id: str | None  # id do item no relatório da extração (UFDR)
    iped_id: int | None
    conversa: str | None
    texto: str | None


class EntradaRelacao(Resposta):
    texto: str
    itens: list[int]  # os itens que sustentam a afirmação
    sem_fonte: bool | None = None  # nenhum item válido (a afirmação fica, marcada)
    tipo: Natureza | None = None  # só na natureza
    data: str | None = None  # só nos marcos: o dia do item mais antigo citado


class RotulosPar(Resposta):
    a: str
    b: str


class AmostraRelacao(Resposta):
    usados: int
    total: int


class ConteudoRelacao(Resposta):
    sintese: list[EntradaRelacao]
    natureza: list[EntradaRelacao]
    marcos: list[EntradaRelacao]
    assuntos: list[EntradaRelacao]
    pontos_atencao: list[EntradaRelacao]
    periodo: str
    rotulos: RotulosPar  # nomes no momento em que foi gerada
    contexto: list[str]  # registros sem item que a IA leu (ligações, agenda, Pix, grupos)
    amostra: AmostraRelacao | None  # itens demais: foi lida uma amostra
    ligacoes: int
    sem_fonte: int


class RegistroRelacao(Resposta):
    id: int
    a: str
    b: str
    conteudo: ConteudoRelacao
    modelo: str | None
    prompt_versao: str | None
    itens: int | None
    refs_invalidas: int | None
    estado: EstadoIA
    revisado_por: str | None
    revisado_em: str | None
    nota: str | None
    gerado_em: str


class MaterialRelacaoIA(Resposta):
    itens: int  # itens que a IA leria agora
    total: int  # itens com conteúdo (antes da amostra)
    ligacoes: int
    contexto: list[str]
    chamadas: int  # chamadas previstas no perfil do caso


class RelacaoRede(Resposta):
    a: str
    b: str
    rotulos: RotulosPar
    relacao: RegistroRelacao | None  # None = ainda não gerada
    desatualizado: bool  # o material mudou desde que foi gerada
    material: MaterialRelacaoIA
    itens: dict[int, ItemRefRede]  # os itens citados


class CandidatoPapel(Resposta):
    papel: PapelProvavel
    detalhe: str
    confianca: Literal["baixa", "media", "alta"]
    justificativa: str
    evidencias: list[int]  # números das evidências (chaves de ``evidencias``)
    contradiz: str
    evidencias_contradiz: list[int]
    sem_fonte: bool


class EvidenciaPapel(Resposta):
    tipo: Literal["relacao", "dossie", "fato"]
    texto: str
    itens: list[int]
    par: list[str] | None  # relação: o par
    conversa_id: int | None  # dossiê: a conversa


class MetricasNo(Resposta):
    grau: int
    itens: int
    ligacoes: int
    intermediacao: Numero
    posicao_intermediacao: int | None  # posição entre as pessoas (1 = a mais intermediária)
    pessoas: int
    comunidade: int | None
    membros_comunidade: int | None
    ponte_para: list[int]  # outras comunidades com que tem ligação


class ConteudoPapel(Resposta):
    candidatos: list[CandidatoPapel]
    evidencias: dict[str, EvidenciaPapel]  # só as citadas, pelo número
    rotulo: str
    metricas: MetricasNo
    evidencias_lidas: int
    evidencias_total: int


class RegistroPapel(Resposta):
    id: int
    no: str
    conteudo: ConteudoPapel
    modelo: str | None
    prompt_versao: str | None
    itens: int | None
    refs_invalidas: int | None
    estado: EstadoIA
    revisado_por: str | None
    revisado_em: str | None
    nota: str | None
    gerado_em: str


class MaterialPapelIA(Resposta):
    evidencias: int  # as que caberiam no pedido
    total: int
    chamadas: int
    por_tipo: dict[str, int]


class PapelRede(Resposta):
    no: str
    rotulo: str
    papel: RegistroPapel | None
    desatualizado: bool
    material: MaterialPapelIA | None  # None = não dá para gerar (motivo)
    motivo: str | None
    metricas: MetricasNo | None
    itens: dict[int, ItemRefRede]


class ResumoRelacaoIA(Resposta):
    a: str
    b: str
    rotulos: RotulosPar
    natureza: list[Natureza]
    estado: EstadoIA
    gerado_em: str
    modelo: str | None
    desatualizado: bool | None
    existe: bool | None  # os dois nós ainda estão na rede


class ResumoPapelIA(Resposta):
    no: str
    rotulo: str
    papel: PapelProvavel | None
    confianca: Literal["baixa", "media", "alta"] | None
    estado: EstadoIA
    gerado_em: str
    modelo: str | None
    desatualizado: bool | None
    existe: bool | None


class ListaRedeIA(Resposta):
    relacoes: list[ResumoRelacaoIA]
    papeis: list[ResumoPapelIA]


class SinalIntermediario(Resposta):
    codigo: Literal["liga_aparelhos", "ponte", "intermediacao", "fatos", "vizinhos_isolados", "fronteira"]
    peso: int
    texto: str


class CandidatoIntermediario(Resposta):
    no: str
    label: str
    pontos: int  # soma dos pesos dos sinais
    sinais: list[SinalIntermediario]
    grau: int
    itens: int
    intermediacao: Numero
    comunidade: int | None
    estabilidade: Numero | None
    estado: EstadoIA  # sugestao = ainda sem decisão do analista
    nota: str | None
    revisado_por: str | None
    revisado_em: str | None


class DecididoForaDoRecorte(Resposta):
    no: str
    label: str
    estado: EstadoIA
    nota: str | None
    revisado_por: str | None
    revisado_em: str | None
    sinais: list[SinalIntermediario]  # os vistos ao decidir


class IntermediariosRede(Resposta):
    itens: list[CandidatoIntermediario]
    fora_do_recorte: list[DecididoForaDoRecorte]  # já decididos, mas o recorte atual não aponta
