"""E-mails: completar o que o leitor de e-mails precisa nos casos importados antes dele."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes import emails as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit
from kinsight.emails import anexos_faltantes, originais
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


class ParamsAnexosEmail(BaseModel):
    fonte_id: int | None = Field(
        default=None,
        title="Fonte",
        description="Fonte do Google ou da Apple a conferir. Vazio: todas as do caso.",
    )


@registrar
class CompletarAnexosEmail(Operacao):
    nome = "completar_anexos_email"
    titulo = "Buscar anexos de e-mail que faltam"
    descricao = (
        "Confere o original de cada e-mail do Google e da Apple (SHA-256) e acrescenta os anexos que não tinham sido "
        "listados, como imagem colada no corpo. Não altera o que já existe. Os novos entram na Central de "
        "processamento como pendentes."
    )
    Params = ParamsAnexosEmail
    Previa = resp.PreviaAnexosEmail
    Resultado = resp.ResultadoAnexosEmail
    tem_previa = True
    formatos_depois = "novos"

    def prever(self, p: ParamsAnexosEmail, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        return {"emails": anexos_faltantes.contar(conn, p.fonte_id)}

    def parcial(self, resultado: dict) -> str | None:
        n = resultado["indisponiveis"] + resultado["divergentes"] + resultado["indices_divergentes"]
        if n:
            return (
                f"{n} e-mail(s) não puderam ser conferidos: original inacessível (disco desligado ou zip alterado?) "
                "ou diferente do que foi importado."
            )
        return None

    def executar(self, ctx: Contexto, p: ParamsAnexosEmail) -> dict:
        n = anexos_faltantes.contar(ctx.conn, p.fonte_id)
        ctx.etapa("Conferindo os anexos dos e-mails", n)
        r = anexos_faltantes.completar_anexos(ctx.conn, p.fonte_id, ctx.contador(n))
        ctx.log(
            f"Acrescentados {r['acrescentados']} anexo(s) em {r['emails_completados']} e-mail(s) · só listados "
            f"{r['so_listados']} · inacessíveis {r['indisponiveis']} · SHA-256 diferente {r['divergentes']} · "
            f"anexos diferentes do importado {r['indices_divergentes']}",
            "aviso" if self.parcial(r) else "info",
        )
        audit(ctx.conn, ctx.usuario, self.nome, None, f"{r['acrescentados']} anexos acrescentados")
        return r
