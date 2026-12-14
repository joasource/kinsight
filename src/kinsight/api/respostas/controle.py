"""Controle total do administrador: modo administrador, registro de operações (desfazer), backups, pendências,
resultado das ações sobre o acervo e os produtos da análise, e o navegador de dados."""

from __future__ import annotations

from typing import Any, Literal

from kinsight.api.respostas import Resposta

# {tabela: {"apagada" | "alterada" | "inserida": n}}
ResumoOperacao = dict[str, dict[str, int]]


class EstadoModo(Resposta):
    ativo: bool
    motivo: str | None = None  # os três só com o modo ativo
    desde: str | None = None
    expira_em: str | None = None
    inatividade_min: int


class ModoEncerrado(Resposta):
    ativo: bool


# ─── Registro de operações ───────────────────────────────────────────────────


class OperacaoAdmin(Resposta):
    id: int
    ts: str
    usuario: str | None
    ip: str | None
    motivo: str
    tipo: str
    descricao: str
    resumo: ResumoOperacao
    n_linhas: int
    backup: str | None
    forcada: int
    desfeita_em: str | None
    desfeita_por: str | None
    desfeita_op: int | None
    desfaz_op: int | None
    expurgada_em: str | None
    pode_desfazer: bool


class LinhaOperacao(Resposta):
    tabela: str
    chave: dict[str, Any]
    acao: Literal["apagada", "alterada", "inserida"]
    antes: dict[str, Any] | None
    depois: dict[str, Any] | None


class OperacaoAdminDetalhe(OperacaoAdmin):
    linhas: list[LinhaOperacao]


class Conflito(Resposta):
    tabela: str  # "(arquivo)" para pasta/arquivo movido
    chave: dict[str, Any]
    acao: Literal["apagada", "alterada", "inserida", "movido"]
    motivo: str


class Conflitos(Resposta):
    total: int
    conflitos: list[Conflito]


class Desfeita(Resposta):
    operacao: int | None  # None: sem rastro
    desfeita: int
    conflitos_sobrescritos: int


class Restaurado(Resposta):
    """Restaurar um backup (ou desfazer uma restauração, que restaura o backup feito antes dela)."""

    operacao: int | None
    backup_anterior: str


class Descartadas(Resposta):
    descartadas: int


# ─── Backups e pendências ────────────────────────────────────────────────────

TipoBackup = Literal["auto", "manual", "pre_restauracao", "migracao", "importado"]


class BackupCriado(Resposta):
    arquivo: str
    criado_em: str
    tipo: TipoBackup
    motivo: str | None
    usuario: str | None
    op_id: int | None
    tamanho: int | None


class Backup(BackupCriado):
    existe: bool


class PreviaBackup(Resposta):
    """O que há num arquivo caso.db do servidor, antes de importá-lo."""

    caminho: str
    tamanho: int
    modificado_em: str
    versao: int
    versao_atual: int
    integridade: str
    itens: int
    fontes: int
    compativel: bool
    aviso: str | None


class Pendencia(Resposta):
    id: int
    tipo: str  # busca | analise | vozes | sintese | identificacao | rostos
    escopo: str  # audio:<id> | conversa:<id> | caso
    descricao: str | None
    op_id: int | None
    criado_em: str
    resolvida_em: str | None
    resolvida_por: str | None


# ─── Resultado das ações (acervo, produtos, dados, registros) ────────────────


class ResultadoAcao(Resposta):
    operacao: int | None  # None: sem rastro
    resumo: ResumoOperacao
    backup: str | None


class Orfas(Resposta):
    conversas: int
    contas: int
    evidencias: int


class AudiosApagados(ResultadoAcao):
    audios: int
    orfas_removidas: Orfas


class AudiosMovidos(ResultadoAcao):
    movidos: int


class Removidos(Resposta):
    revisoes: int | None = None  # só o que foi pedido
    etiquetas: int | None = None
    triagem: int | None = None


class MarcacoesRemovidas(ResultadoAcao):
    removidos: Removidos


class VersaoApagada(ResultadoAcao):
    voltaram_ao_iped: int


class ItensZerados(ResultadoAcao):
    itens: int


class TranscricoesZeradas(ResultadoAcao):
    versoes: int
    voltaram: int
    mantidas_avaliacao: int


class MidiaZerada(ResultadoAcao):
    extracoes: int
    itens: int


class VideosZerados(ResultadoAcao):
    itens: int
    pastas: int


class ContagensProdutos(Resposta):
    """Quanto há de cada produto que se pode zerar."""

    analise: int
    sintese: int
    transcricoes: int
    midia: dict[str, int]  # ocr | documento | fala | descricao
    busca: int
    busca_mb: int
    rostos_mb: int
    identificadores: int
    vozes: int
    impressoes_voz: int
    rostos_agrupados: int
    rostos_detectados: int
    rostos_marcados: int
    videos: int
    identificacao: int
    rede: int
    rede_revisadas: int
    perguntas: int
    calibracao: int
    decisoes: dict[str, int]  # tabela → decisões já tomadas


class DecisoesReabertas(ResultadoAcao):
    reabertas: int


class LinhasApagadas(ResultadoAcao):
    linhas: int


class AuditoriaContada(Resposta):
    registros: int


class AuditoriaApagada(ResultadoAcao):
    registros: int


class TarefasApagadas(ResultadoAcao):
    tarefas: int


class CasoApagado(ResultadoAcao):
    caso: str
    lixeira: str | None  # None: sem rastro (apagado de vez)


# ─── Navegador de dados ──────────────────────────────────────────────────────


class TabelaDados(Resposta):
    tabela: str
    grupo: str
    pk: list[str]
    colunas: list[str]
    linhas: int


class Blob(Resposta):
    blob: int  # tamanho em bytes (o conteúdo binário não sai)


ValorDado = str | int | float | Blob | None


class PaginaDados(Resposta):
    total: int
    pk: list[str]
    linhas: list[dict[str, ValorDado]]


# Registro inteiro do acervo (fontes, evidências, contas, conversas, áudios) como está no banco; blob sai nulo.
RegistroAcervo = dict[str, str | int | float | None]
