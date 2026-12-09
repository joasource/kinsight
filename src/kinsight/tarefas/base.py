"""Operações: unidade comum às interfaces (CLI e web).

Cada operação declara parâmetros tipados (pydantic → formulário na interface e opções na CLI),
uma pré-visualização opcional (sem gravar nada) e a execução, que informa o progresso por
etapas e pode ser cancelada.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Any, ClassVar, Literal

from pydantic import BaseModel

from kinsight.casos import Caso, ConfigCaso
from kinsight.config import Config
from kinsight.db import now_iso

Papel = Literal["admin", "escrita"]  # quem pode lançar: só admin, ou quem tem escrita no caso
ESTADOS_FINAIS = ("concluida", "parcial", "falhou", "cancelada", "interrompida")


class Cancelada(Exception):
    """A execução foi cancelada a pedido do usuário."""


class Contexto:
    """O que uma operação recebe para trabalhar: caso, banco, configuração e progresso."""

    INTERVALO = 0.5  # segundos entre gravações de progresso

    def __init__(
        self,
        cfg: Config,
        caso: Caso,
        conn: sqlite3.Connection,
        config: ConfigCaso,
        inst: sqlite3.Connection,
        tarefa_id: int,
        usuario: str | None,
        ao_progredir=None,
    ):
        self.cfg, self.caso, self.conn, self.config = cfg, caso, conn, config
        self.inst, self.tarefa_id, self.usuario = inst, tarefa_id, usuario
        self._ultimo = 0.0
        self._ao_progredir = ao_progredir  # gancho da CLI (barra do rich)
        self.etapa_atual: str | None = None
        self.total: int | None = None

    # ─── progresso ───────────────────────────────────────────────────────────
    def etapa(self, nome: str, total: int | None = None) -> None:
        self.etapa_atual, self.total = nome, total
        self.log(nome)
        self._gravar(0, forcar=True)

    def progresso(self, feito: int, total: int | None = None, mensagem: str | None = None) -> None:
        if total is not None:
            self.total = total
        self._gravar(feito, mensagem)

    def _gravar(self, feito: int, mensagem: str | None = None, forcar: bool = False) -> None:
        if self._ao_progredir:
            self._ao_progredir(self.etapa_atual, feito, self.total)
        agora = time.monotonic()
        if not forcar and agora - self._ultimo < self.INTERVALO and feito != self.total:
            return
        self._ultimo = agora
        row = self.inst.execute(
            "UPDATE tarefas SET etapa=?, feito=?, total=?, mensagem=coalesce(?, mensagem), batida_em=? "
            "WHERE id=? RETURNING cancelar",
            (self.etapa_atual, feito, self.total, mensagem, now_iso(), self.tarefa_id),
        ).fetchone()
        self.inst.commit()
        if row and row[0]:
            raise Cancelada()

    def verificar_cancelamento(self) -> None:
        row = self.inst.execute("SELECT cancelar FROM tarefas WHERE id=?", (self.tarefa_id,)).fetchone()
        if row and row[0]:
            raise Cancelada()

    def contador(self, total: int | None = None):
        """Callable ``progresso(n)`` para as funções de ingestão."""
        if total is not None:
            self.total = total
        return lambda n: self.progresso(n)

    def log(self, mensagem: str, nivel: str = "info") -> None:
        self.inst.execute(
            "INSERT INTO tarefa_eventos(tarefa_id, ts, nivel, mensagem) VALUES (?,?,?,?)",
            (self.tarefa_id, now_iso(), nivel, mensagem),
        )
        self.inst.commit()


class Operacao:
    nome: ClassVar[str]
    titulo: ClassVar[str]
    descricao: ClassVar[str] = ""
    Params: ClassVar[type[BaseModel]]
    # Contrato do que ``prever`` (com ``tem_previa``) e ``executar`` devolvem, como sai em JSON: documenta (web
    # recebe os tipos por operação) e é conferido nos testes (kinsight.api.respostas.operacoes).
    Previa: ClassVar[type[BaseModel] | None] = None
    Resultado: ClassVar[type[BaseModel] | None] = None
    papel: ClassVar[Papel] = "escrita"
    tem_previa: ClassVar[bool] = False
    # Exclusiva: não roda ao mesmo tempo que outra tarefa do caso. Operações que só gravam nas
    # próprias tabelas, em transações curtas (ex.: índice de busca), podem rodar em paralelo.
    exclusiva: ClassVar[bool] = True
    # Interna: só é criada por rotas próprias (ex.: modo administrador com motivo), nunca pelo
    # lançador genérico de tarefas; também não aparece na lista de operações.
    interna: ClassVar[bool] = False
    # Campos dos Params que são segredo (senha): ficam só na memória do processo que criou a tarefa, nunca em
    # instancia.tarefas, caso.execucoes, auditoria nem na resposta da API (ver ``tarefas.criar``).
    segredos: ClassVar[tuple[str, ...]] = ()
    # Acrescenta ou troca arquivos no caso: no fim, o formato deles é lido (formatos.py). "novos" = só o que a operação
    # deixou por ler; "todos" = também o que já estava (reapontar torna legível o que antes não abria).
    formatos_depois: ClassVar[Literal["novos", "todos"] | None] = None

    def parcial(self, resultado: dict[str, Any]) -> str | None:
        """Mensagem se o que ``executar`` devolveu mostra trabalho incompleto (a tarefa termina "parcial");
        ``None`` = completo."""
        return None

    def rotulo(self, params: BaseModel) -> str:
        """Título da tarefa (ex.: "Importar audios.csv")."""
        return self.titulo

    def validar(self, params: BaseModel, conn: sqlite3.Connection) -> None:
        """Validações que dependem do caso (levantar ValueError com mensagem clara)."""

    def prever(self, params: BaseModel, conn: sqlite3.Connection, config: ConfigCaso) -> dict[str, Any]:
        raise NotImplementedError

    def executar(self, ctx: Contexto, params: BaseModel) -> dict[str, Any]:
        raise NotImplementedError

    def descrever(self) -> dict:
        return {
            "nome": self.nome,
            "titulo": self.titulo,
            "descricao": self.descricao,
            "papel": self.papel,
            "tem_previa": self.tem_previa,
            "schema": self.Params.model_json_schema(),
        }


REGISTRO: dict[str, Operacao] = {}


def registrar(cls: type[Operacao]) -> type[Operacao]:
    REGISTRO[cls.nome] = cls()
    return cls


def operacao(nome: str) -> Operacao:
    from kinsight.tarefas import operacoes  # noqa: F401 — registra as operações

    if nome not in REGISTRO:
        raise KeyError(f"Operação desconhecida: {nome}")
    return REGISTRO[nome]


def operacoes_disponiveis() -> list[Operacao]:
    from kinsight.tarefas import operacoes  # noqa: F401

    return list(REGISTRO.values())
