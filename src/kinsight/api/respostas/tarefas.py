"""Tarefas (operações em segundo plano) e o catálogo de operações."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from kinsight.api.respostas import Resposta

EstadoTarefa = Literal["fila", "executando", "concluida", "parcial", "falhou", "cancelada", "interrompida"]


class EventoTarefa(Resposta):
    id: int
    ts: str
    nivel: Literal["info", "aviso", "erro"]
    mensagem: str


class Tarefa(Resposta):
    id: int
    uid: str
    caso_id: int
    operacao: str
    titulo: str
    parametros: dict[str, Any]
    estado: EstadoTarefa
    etapa: str | None
    feito: int | None
    total: int | None
    mensagem: str | None
    resultado: dict[str, Any] | None  # formato varia por operação
    erro: str | None
    usuario: str | None
    origem: Literal["cli", "web"]
    pid: int | None
    cancelar: bool
    criado_em: str
    iniciado_em: str | None
    finalizado_em: str | None
    batida_em: str | None
    eventos: list[EventoTarefa] | None = None  # só no detalhe


class Operacao(Resposta):
    nome: str
    titulo: str
    descricao: str
    papel: Literal["admin", "escrita"]
    tem_previa: bool
    schema_: dict[str, Any] = Field(alias="schema")  # JSON Schema dos parâmetros (monta o formulário)
