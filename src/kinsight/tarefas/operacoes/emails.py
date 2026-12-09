"""E-mails: completar o que o leitor de e-mails precisa nos casos importados antes dele."""

from __future__ import annotations

import sqlite3

from kinsight.api.respostas.operacoes import emails as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit
from kinsight.emails import originais
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.manutencao import ParamsVazio


@registrar
class MontarFiosEmail(Operacao):
    nome = "montar_fios_email"
    titulo = "Montar fios dos e-mails"
    descricao = (
        "Lê o original de cada e-mail (conferindo o SHA-256) para completar o Cco e ligar as respostas ao fio. Para "
        "casos importados antes do leitor de e-mails; as importações novas já fazem isso. O Gmail é mais demorado."
    )
    Params = ParamsVazio
    Previa = resp.PreviaFios
    Resultado = resp.ResultadoFios
    tem_previa = True

    def prever(self, p: ParamsVazio, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        return originais.contar(conn)

    def parcial(self, resultado: dict) -> str | None:
        if n := resultado["indisponiveis"] + resultado["divergentes"]:
            return (
                f"{n} e-mail(s) ficaram sem Cco: original inacessível (disco desligado ou zip alterado?) "
                "ou SHA-256 diferente."
            )
        return None

    def executar(self, ctx: Contexto, p: ParamsVazio) -> dict:
        n = originais.contar(ctx.conn)["a_ler"]
        ctx.etapa("Lendo os cabeçalhos dos e-mails", n)
        r = originais.completar(ctx.conn, ctx.contador(n))
        ctx.log(
            f"Lidos {r['lidos']} · inacessíveis {r['indisponiveis']} · SHA-256 diferente {r['divergentes']}",
            "aviso" if r["indisponiveis"] or r["divergentes"] else "info",
        )
        audit(ctx.conn, ctx.usuario, "montar_fios_email", None, f"{r['lidos']} lidos de {n}")
        return r
