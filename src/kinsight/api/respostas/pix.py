"""Consultas PIX importadas: importações, chaves de cada número do caso e o titular escolhido pelo analista."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta

PixAlerta = Literal["sem_titular", "outro_titular_no_periodo", "sem_chave_no_periodo"]


class PixImportacao(Resposta):
    id: int
    arquivo: str
    sha256: str
    tamanho: int | None
    registros: int
    novas: int
    atualizadas: int
    sem_mudanca: int
    fora_do_caso: int
    sugestoes: int
    importado_em: str
    importado_por: str | None


class PixImportado(Resposta):
    repetido: bool  # o mesmo arquivo (SHA-256) já tinha sido importado: nada mudou
    importacao: PixImportacao


class PixEscolha(Resposta):
    cpf_cnpj: str
    nome: str | None
    observacao: str | None
    entidade_id: int | None
    escolhido_por: str | None
    escolhido_em: str


class PixResumo(Resposta):
    """Titular atual da chave de telefone de um participante (última consulta) e os alertas do período."""

    chave: str
    nome: str | None
    nome_fantasia: str | None
    cpf_cnpj: str | None
    status: str | None
    instituicao: str | None
    tipo_conta: str | None
    consultado_em: str
    titulares: int  # CPF/CNPJ distintos na história da chave
    alertas: list[PixAlerta]
    escolhido: PixEscolha | None


class PixEvento(Resposta):
    tipo: str  # CRIADO, EXCLUIDO, PORTADO… como vem da consulta
    data: str | None
    motivo: str | None
    cpf_cnpj: str | None
    instituicao: str | None
    agencia: str | None
    conta: str | None
    tipo_conta: str | None
    nome_fantasia: str | None
    no_periodo: bool


class PixTitularidade(Resposta):
    cpf_cnpj: str | None
    nome: str | None
    inicio: str | None
    fim: str | None  # nulo: até a consulta
    instituicao: str | None
    conta: str | None
    tipo_conta: str | None
    no_periodo: bool


class PixConsulta(Resposta):
    importacao_id: int
    consultado_em: str
    arquivo: str
    nome: str | None
    cpf_cnpj: str | None
    status: str | None


class PixChave(Resposta):
    id: int
    importacao_id: int
    chave: str
    tipo_chave: str | None
    numero: str | None
    cpf_cnpj: str | None
    nome: str | None
    nome_fantasia: str | None
    status: str | None
    instituicao: str | None
    agencia: str | None
    conta: str | None
    tipo_conta: str | None
    abertura_conta: str | None
    criacao_chave: str | None
    dono_desde: str | None
    ultima_modificacao: str | None
    reivindicacao: str | None
    consultado_em: str
    arquivo: str
    eventos: list[PixEvento]
    titularidades: list[PixTitularidade]
    alertas: list[PixAlerta]
    consultas: list[PixConsulta]  # da mais recente à mais antiga


class PixDetalhe(Resposta):
    numero: str
    telefone: str
    inicio: str | None  # período dos itens do número no caso
    fim: str | None
    chaves: list[PixChave]
    escolhido: PixEscolha | None


class PixUsados(Resposta):
    rotulados: int
    titulares_confirmados: int
    ignorados: list[str]
