"""Índice de chaves do caso para o cruzamento entre casos."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel

from kinsight.api.respostas.operacoes import analise as resp
from kinsight.casos import ConfigCaso
from kinsight.tarefas.base import Contexto, Operacao, registrar


class ParamsIndiceCruzamento(BaseModel):
    pass


@registrar
class IndexarCruzamento(Operacao):
    nome = "indexar_cruzamento"
    titulo = "Indexar para o cruzamento entre casos"
    descricao = (
        "Guarda no próprio caso as chaves dele (telefones, CPF/CNPJ, e-mails, IMEI, grupos, arquivos…) e por que cada "
        "uma está ali, para o cruzamento entre casos. Sem IA; nada sai do caso. Lê antes os identificadores citados "
        "que faltam."
    )
    Params = ParamsIndiceCruzamento
    Previa = resp.PreviaIndiceCruzamento
    Resultado = resp.ResultadoIndiceCruzamento
    tem_previa = True
    # Só grava nas próprias tabelas, a partir de um retrato do banco. Não corre junto de importação: a fila não deixa
    # nenhuma tarefa rodar ao lado de uma exclusiva.
    exclusiva = False

    def prever(self, p: ParamsIndiceCruzamento, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight import entre_casos, identificadores

        return entre_casos.situacao(conn) | {
            "identificadores_pendentes": identificadores.situacao(conn)["pendentes"],
        }

    def executar(self, ctx: Contexto, p: ParamsIndiceCruzamento) -> dict:
        from kinsight import entre_casos, identificadores

        ctx.etapa("Lendo os identificadores citados")
        lidos = identificadores.atualizar(
            ctx.conn, lambda feito, total: ctx.progresso(feito, total, f"{feito} de {total} itens")
        )["lidos_agora"]
        ctx.etapa("Montando o índice de chaves")
        r = entre_casos.montar(ctx.conn, ctx.progresso)
        ctx.log(f"{r['chaves']} chaves no índice ({r['linhas']} com o papel)")
        return r | {"identificadores_lidos_agora": lidos}
