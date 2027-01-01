"""Senha manual para arquivo protegido (PDF, Office): um item, ou em massa em todo o caso."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes.midia import PreviaSenhas, ResultadoSenhas
from kinsight.casos import ConfigCaso
from kinsight.midia import protecao
from kinsight.midia.arquivos import chave_do_arquivo
from kinsight.midia.registro import selecionar
from kinsight.tarefas.base import Contexto, Operacao, registrar

_SQL_IDS_PROTEGIDOS = (
    "SELECT DISTINCT anexo_id FROM extracoes WHERE em_uso = 1 AND status = 'protegido' AND tipo = 'documento'"
)


class ParamsAplicarSenha(BaseModel):
    anexo_id: int | None = Field(
        default=None,
        title="Só este item",
        description="Vazio: tenta em todos os arquivos protegidos do caso que ainda não têm senha conhecida.",
    )
    senhas: list[str] = Field(
        min_length=1,
        max_length=1000,
        title="Senha(s)",
        description="Uma ou várias (em massa); a primeira que abrir cada arquivo entra no catálogo do caso.",
    )


@registrar
class AplicarSenha(Operacao):
    nome = "aplicar_senha"
    titulo = "Informar senha"
    descricao = (
        "Testa a(s) senha(s) dada(s) nos arquivos protegidos por senha (um item, ou todos os do caso que ainda "
        "não têm senha conhecida). A que abrir entra no catálogo do caso — testada de graça nos próximos — e, "
        "sendo PDF, o texto já sai lido na mesma rodada; Office fica só marcado como aberto (o kinsight ainda "
        "não lê texto de Office)."
    )
    Params = ParamsAplicarSenha
    Previa = PreviaSenhas
    Resultado = ResultadoSenhas
    tem_previa = True
    exclusiva = True  # grava extracoes/protecoes junto com o processamento normal de mídia
    segredos = ("senhas",)  # nunca em instancia.tarefas, caso.execucoes, auditoria nem na resposta da API

    def rotulo(self, p: ParamsAplicarSenha) -> str:
        return f"{self.titulo} · item #{p.anexo_id}" if p.anexo_id else self.titulo

    def validar(self, p: ParamsAplicarSenha, conn: sqlite3.Connection) -> None:
        if p.anexo_id is None:
            return
        if conn.execute("SELECT 1 FROM anexos WHERE id = ?", (p.anexo_id,)).fetchone() is None:
            raise ValueError(f"Item #{p.anexo_id} não existe.")

    def _alvos(self, p: ParamsAplicarSenha, conn: sqlite3.Connection) -> list[dict]:
        ids = [p.anexo_id] if p.anexo_id is not None else [r[0] for r in conn.execute(_SQL_IDS_PROTEGIDOS)]
        return selecionar(conn, tipos=["documento"], anexos=ids) if ids else []

    def prever(self, p: ParamsAplicarSenha, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        alvos = self._alvos(p, conn)
        chaves = {chave_do_arquivo(a["sha256"], a["id"]) for a in alvos}
        return {"protegidos": len(chaves)}

    def executar(self, ctx: Contexto, p: ParamsAplicarSenha) -> dict:
        conn = ctx.conn
        for senha in p.senhas:
            protecao.registrar_senha(conn, senha, "manual", ctx.usuario)
        conn.commit()

        alvos = self._alvos(p, conn)
        if not alvos:
            return {"testados": 0, "abertos": 0, "sem_sucesso": 0}

        chaves = {chave_do_arquivo(a["sha256"], a["id"]) for a in alvos}
        abertas_antes = {c for c in chaves if (r := protecao.consultar(conn, c)) and r["estado"] == "aberto"}

        from kinsight.midia.textos import extrair_textos

        ctx.etapa("Testando senha(s) e lendo o texto", len(alvos))
        extrair_textos(
            conn,
            alvos,
            refazer=True,
            usuario=ctx.usuario,
            cancelado=ctx.verificar_cancelamento,
            progresso=lambda f, t: ctx.progresso(f, t, f"{f} de {t}"),
        )

        abertas_depois = {c for c in chaves if (r := protecao.consultar(conn, c)) and r["estado"] == "aberto"}
        novas = abertas_depois - abertas_antes
        ctx.log(f"{len(novas)} de {len(chaves)} arquivo(s) protegido(s) aberto(s) agora.")
        return {"testados": len(chaves), "abertos": len(novas), "sem_sucesso": len(chaves) - len(abertas_depois)}
