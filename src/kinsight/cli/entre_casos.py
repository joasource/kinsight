"""Cruzamento entre casos: o índice de chaves de cada caso."""

from __future__ import annotations

import sqlite3

import typer
from rich.table import Table

from kinsight.cli.comum import CasoOpt, ConfigOpt, JsonOpt, _erro, _inst, _json, _rodar, console

entre_casos_app = typer.Typer(help="Cruzamento entre casos: índice de chaves de cada caso.", no_args_is_help=True)


@entre_casos_app.command("situacao")
def entre_casos_situacao(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """O índice de cada caso (ou do escolhido): em dia ou não, e se o cruzamento com outros está autorizado."""
    from kinsight import entre_casos
    from kinsight.casos import CasoErro, abrir_caso_leitura, ler_config, listar_casos, obter_caso

    _, inst = _inst(config)
    try:
        casos = [obter_caso(inst, caso)] if caso else listar_casos(inst, incluir_arquivados=False)
    except CasoErro as e:
        raise _erro(str(e)) from e
    linhas = []
    for c in casos:
        try:
            conn = abrir_caso_leitura(c)  # consultar não migra o caso
            try:
                autorizado = bool((ler_config(conn, c.nome).autorizacao_entre_casos or "").strip())
                linhas.append({"caso": c.slug, "autorizado": autorizado} | entre_casos.situacao(conn))
            finally:
                conn.close()
        except (CasoErro, sqlite3.Error, ValueError, OSError) as e:  # disco desligado não derruba a lista
            linhas.append({"caso": c.slug, "situacao": "indisponivel", "erro": str(e)})
    if como_json:
        return _json(linhas)
    t = Table()
    for c in ("caso", "índice", "atualizado em", "chaves", "cruzamento autorizado"):
        t.add_column(c)
    rotulos = {"sem_indice": "sem índice", "indisponivel": "indisponível"}
    for x in linhas:
        t.add_row(
            x["caso"],
            rotulos.get(x["situacao"], x["situacao"]),
            (x.get("atualizado_em") or "—")[:16],
            str((x.get("totais") or {}).get("chaves", "—")),
            {True: "sim", False: "não", None: "—"}[x.get("autorizado")],
        )
    console.print(t)
    return None


@entre_casos_app.command("indexar")
def entre_casos_indexar(caso: CasoOpt = None, config: ConfigOpt = None) -> None:
    """Refaz o índice de chaves do caso (lê antes os identificadores citados que faltam)."""
    r = _rodar(config, caso, "indexar_cruzamento", {})
    console.print(f"{r['chaves']} chaves no índice ({r['linhas']} com o papel).")
