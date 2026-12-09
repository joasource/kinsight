"""Administração: usuários e acessos aos casos, auditoria, execuções, log da instância e informações do sistema."""

from __future__ import annotations

from typing import Any, Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.casos import NivelAcesso, Papel


class UsuarioAdm(Resposta):
    id: int
    login: str
    nome: str | None
    papel: Papel
    ativo: int
    criado_em: str
    n_leitura: int
    n_escrita: int


class UsuarioCriado(Resposta):
    id: int


class LoginApagado(Resposta):
    apagado: bool


class UsuarioEditado(Resposta):
    ok: bool
    mudancas: dict[str, list[Any]]  # {campo: [antes, depois]}; a senha só como marcador


class AcessoUsuario(Resposta):
    slug: str
    nome: str
    arquivado: bool
    nivel: NivelAcesso | None
    concedido_por: str | None
    concedido_em: str | None


class AcessoCaso(Resposta):
    id: int
    login: str
    nome: str | None
    papel: Papel
    ativo: int
    nivel: NivelAcesso | Literal["admin"] | None
    concedido_por: str | None
    concedido_em: str | None


class AcessoDefinido(Resposta):
    ok: bool
    antes: NivelAcesso | None
    nivel: NivelAcesso | None


class FusoInstalacao(Resposta):
    """Fuso de exibição do que não pertence a um caso e padrão dos casos novos."""

    fuso: str


class Auditoria(Resposta):
    id: int
    ts: str
    usuario: str | None
    acao: str
    alvo: str | None
    detalhes: str | None
    ip: str | None


class Execucao(Resposta):
    id: int
    tipo: str
    iniciado_em: str
    finalizado_em: str | None
    parametros: str | None  # JSON
    resultado: str | None  # JSON
    estado: str | None
    usuario: str | None
    origem: str | None
    versao: str | None
    tarefa_uid: str | None


NivelLog = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class EntradaLog(Resposta):
    ts: str
    nivel: NivelLog
    origem: str
    mensagem: str


class LogInstancia(Resposta):
    arquivo: str
    tamanho: int
    entradas: list[EntradaLog]


class Saude(Resposta):
    ok: bool
    versao: str
    commit: str | None


class Sobre(Resposta):
    versao: str
    commit: str | None
    desenvolvedor: str
    email: str
