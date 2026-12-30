"""Retorno do Google: operação ler_dados_google (reler os dados de fontes já importadas)."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import google as resp
from kinsight.tarefas.base import Contexto, Operacao
from kinsight.tarefas.base import registrar as registrar_operacao
from kinsight.tarefas.operacoes.google.leitura import _ler_dados
from kinsight.tarefas.operacoes.importacao import _cruzar_fontes


class ParamsDadosGoogle(BaseModel):
    fonte_id: int | None = Field(default=None, title="Fonte", description="Vazio: todas as fontes do Google do caso.")
    gmail: bool = Field(default=True, title="Gmail", description="Ler também os e-mails (os já lidos são pulados).")
    drive: bool = Field(default=True, title="Drive", description="Ler também o Drive (os zips já lidos são pulados).")
    backup: bool = Field(
        default=True,
        title="Backups de celular",
        description="Ler também os backups de celular (os zips já lidos são pulados).",
    )
    atividade: bool = Field(
        default=True,
        title="Minha Atividade",
        description="Ler também a Minha Atividade e as marcas de exclusão (os zips já lidos são pulados).",
    )
    fotos: bool = Field(
        default=True, title="Google Fotos", description="Ler também o Google Fotos (os zips já lidos são pulados)."
    )
    calcular_hashes: bool = Field(
        default=True,
        title="Calcular hashes que faltam",
        description="Calcula também o MD5 na mesma passada da leitura dos zips (o SHA-256 já é sempre calculado).",
    )


@registrar_operacao
class LerDadosGoogle(Operacao):
    nome = "ler_dados_google"
    titulo = "Ler os dados do retorno do Google"
    descricao = (
        "Lê conta, aparelhos, acessos (com IP), agenda, Gmail, Drive, backups, Minha Atividade e Google Fotos das "
        "fontes do Google já importadas, sem recalcular o retorno inteiro. Refazer atualiza, sem duplicar; o que já "
        "foi lido é pulado."
    )
    Params = ParamsDadosGoogle
    Resultado = resp.ResultadoDadosGoogle

    def rotulo(self, p: ParamsDadosGoogle) -> str:
        return "Ler dados do retorno do Google" + (f" (fonte #{p.fonte_id})" if p.fonte_id else "")

    def validar(self, p: ParamsDadosGoogle, conn: sqlite3.Connection) -> None:
        if p.fonte_id is not None:
            r = conn.execute("SELECT tipo FROM fontes WHERE id = ?", (p.fonte_id,)).fetchone()
            if not r or r["tipo"] != "google_telematico":
                raise ValueError("Esta operação é só para fontes do retorno do Google.")
        elif not conn.execute("SELECT 1 FROM fontes WHERE tipo = 'google_telematico'").fetchone():
            raise ValueError("O caso não tem fonte do retorno do Google. Importe o retorno primeiro.")

    def parcial(self, resultado: dict) -> str | None:
        n = sum(
            len(f["dados"]["recusados"])
            + sum(
                len((f["dados"].get(k) or {}).get("recusados") or [])
                for k in ("gmail", "drive", "backup", "atividade", "fotos")
            )
            for f in resultado["fontes"]
        )
        return f"{n} arquivos não puderam ser lidos: veja o registro da tarefa." if n else None

    def executar(self, ctx: Contexto, p: ParamsDadosGoogle) -> dict:
        sql = "SELECT id, rotulo FROM fontes WHERE tipo = 'google_telematico' AND (? IS NULL OR id = ?) ORDER BY id"
        fontes = [
            {
                "fonte_id": f["id"],
                "rotulo": f["rotulo"],
                "dados": _ler_dados(
                    ctx,
                    f["id"],
                    gmail=p.gmail,
                    drive=p.drive,
                    backup=p.backup,
                    atividade=p.atividade,
                    fotos=p.fotos,
                    calcular_hashes=p.calcular_hashes,
                ),
            }
            for f in ctx.conn.execute(sql, (p.fonte_id, p.fonte_id)).fetchall()
        ]
        if any(f["dados"]["itens"] for f in fontes):
            _cruzar_fontes(ctx)
        return {"fontes": fontes}
