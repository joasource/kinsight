"""Administração › Tokens: os tokens de acesso do MCP, quem lê o quê e o que já foi lido."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.casos import Papel

TipoToken = Literal["admin", "limitado"]
EstadoToken = Literal["ativo", "pausado", "suspenso", "expirado", "dono_inativo", "revogado"]


class McpEstado(Resposta):
    habilitado: bool
    allow_remote: bool
    suspensos_em: str | None


class PermissaoToken(Resposta):
    chave: str
    nome: str


class DonoToken(Resposta):
    login: str
    nome: str | None
    papel: Papel


class CasoDoPainel(Resposta):
    slug: str
    nome: str
    autorizacao: Literal["registrada", "falta", "indisponivel"]


class TokenAcesso(Resposta):
    id: int
    login: str
    nome: str
    tipo: TipoToken
    admin: bool  # vale como admin agora (o dono pode ter deixado de ser administrador)
    casos: list[str] | None  # como gravado: None = todos os que o dono enxerga
    casos_efetivos: list[str]  # dos casos não arquivados, os que o token alcança agora
    casos_do_dono: list[str]  # dos casos não arquivados, os que o dono enxerga
    permissoes: list[str]
    criado_em: str
    criado_por: str | None
    expira_em: str | None
    ultimo_uso_em: str | None
    final: str | None
    estado: EstadoToken
    pausado: bool


class PainelTokens(Resposta):
    mcp: McpEstado
    permissoes: list[PermissaoToken]
    usuarios: list[DonoToken]
    casos: list[CasoDoPainel]
    tokens: list[TokenAcesso]


class ChaveToken(Resposta):
    id: int
    chave: str  # só existe nesta resposta


class UsoToken(Resposta):
    id: int
    ts: str
    token_id: int
    token_nome: str
    caso: str | None
    caso_nome: str | None
    ferramenta: str
    n_itens: int
    recusado: bool
    motivo: str | None


class TokensApagados(Resposta):
    apagados: int
    registros: int  # de uso, que saíram junto


class TotalUso(Resposta):
    registros: int


class UsoApagado(Resposta):
    apagados: int
