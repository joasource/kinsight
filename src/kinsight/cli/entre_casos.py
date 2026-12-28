"""Cruzamento entre casos: índice de cada caso, o que têm em comum e onde aparece uma chave."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import CasoOpt, ConfigOpt, JsonOpt, _erro, _inst, _json, _rodar, _usuario_cli, console

entre_casos_app = typer.Typer(
    help="Cruzamento entre casos: o que os casos autorizados têm em comum.", no_args_is_help=True
)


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


CasosOpt = Annotated[
    list[str] | None, typer.Option("--caso", "-C", help="Slug do caso (repita; padrão: todos os que participam).")
]
_FORA = {"sem_autorizacao": "sem autorização registrada", "sem_indice": "sem índice", "indisponivel": "indisponíveis"}


def _consultar(config, f: Callable) -> dict:
    """Quem tem o terminal acessa todos os casos, mas a autorização de cada um continua valendo."""
    from kinsight.casos import CasoErro

    _, inst = _inst(config)
    try:
        return f(inst, {"id": None, "papel": "admin", "login": _usuario_cli()})
    except (CasoErro, ValueError) as e:
        raise _erro(str(e)) from e


def _cabecalho(r: dict) -> None:
    for c in r["casos"]:
        if c["desatualizado"]:
            console.print(f"[yellow]{c['slug']}: índice desatualizado (kinsight entre-casos indexar).[/yellow]")
    for motivo, lista in r["fora"].items():
        if lista:
            console.print(f"Fora ({_FORA[motivo]}): {', '.join(c['slug'] for c in lista)}")
    for p in r["pares_mesma_extracao"]:
        console.print(f"[yellow]{' × '.join(p['casos'])}: {', '.join(p['motivos'])}.[/yellow]")


def _papeis(papeis: list[dict]) -> str:
    return ", ".join(p["papel"] + (f" ({p['itens']})" if p["itens"] else "") for p in papeis)


@entre_casos_app.command("cruzar")
def entre_casos_cruzar(
    caso: CasosOpt = None,
    tipo: Annotated[list[str] | None, typer.Option("--tipo", help="telefone, cpf, grupo, arquivo… (repita)")] = None,
    forca: Annotated[str, typer.Option("--forca", help="Força mínima: fraca, media ou forte.")] = "media",
    circulacao: Annotated[bool, typer.Option("--incluir-circulacao", help="Também serviço e circulação.")] = False,
    sugestoes: Annotated[bool, typer.Option("--incluir-sugestoes", help="Também o não confirmado.")] = False,
    limite: Annotated[int, typer.Option("--limite", help="Até 500.")] = 30,
    offset: int = 0,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """O que os casos têm em comum (telefones, CPF, grupos, arquivos…), do mais forte para o mais fraco."""
    from kinsight import entre_casos

    r = _consultar(
        config,
        lambda inst, u: entre_casos.cruzar(
            inst,
            u,
            casos=caso,
            tipos=tipo,
            forca_min=forca,
            incluir_circulacao=circulacao,
            incluir_sugestoes=sugestoes,
            limite=limite,
            offset=offset,
        ),
    )
    if como_json:
        return _json(r)
    _cabecalho(r)
    if len(r["casos"]) < 2:
        console.print("Menos de dois casos participam: não há o que cruzar.")
        return None
    t = Table(show_lines=True)
    for c in ("força", "tipo", "chave", "nos casos"):
        t.add_column(c)
    for k in r["chaves"]:
        onde = "\n".join(f"{c['slug']}: {_papeis(c['papeis'])}" for c in k["casos"])
        t.add_row(k["forca"], k["tipo"], k["exibir"], onde)
    console.print(t)
    ocultos = sum(r["ocultos"].values())
    console.print(f"{r['total']} chaves · {ocultos} ocultas (serviço ou circulação) · {r['aviso']}")
    return None


@entre_casos_app.command("onde")
def entre_casos_onde(
    chave: Annotated[str, typer.Argument(metavar="TIPO:VALOR", help="Ou só o valor (número, CPF, e-mail, placa…).")],
    caso: CasosOpt = None,
    provas: Annotated[int, typer.Option("--provas", help="Provas por papel (até 10).")] = 3,
    sugestoes: Annotated[bool, typer.Option("--incluir-sugestoes", help="Também o não confirmado.")] = False,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Em que casos aparece um número, CPF, e-mail, placa, IMEI, grupo ou arquivo, com as provas."""
    from kinsight import entre_casos

    r = _consultar(
        config,
        lambda inst, u: entre_casos.onde_aparece(
            inst, u, chave, casos=caso, provas=provas, incluir_sugestoes=sugestoes
        ),
    )
    if como_json:
        return _json(r)
    _cabecalho(r)
    if not r["chaves"]:
        console.print("Não encontrado nos índices dos casos que participam.")
        return None
    for k in r["chaves"]:
        marca = " · ignorada" if k["ignorado"] else f" · força {k['forca']}" if k["forca"] else ""
        console.print(f"\n{k['tipo']}: {k['exibir']}{marca}", markup=False)
        for c in k["casos"]:
            console.print(f"  {c['slug']} {', '.join(c['gravado'])}".rstrip(), markup=False)
            if c["aviso"]:
                console.print(f"    {c['aviso']}", markup=False)
            for p in c["papeis"]:
                console.print(f"    {_papeis([p])}", markup=False)
                for v in p["provas"]:
                    alvo = f"#{v['item']} {v['quando'] or ''}" if v["item"] else v["registro"]
                    fonte = (v["fonte"] or {}).get("rotulo")
                    partes = [alvo, v["conversa"] if v["item"] else None, fonte, v["trecho"]]
                    console.print("      " + " · ".join(x for x in partes if x), markup=False)
        for p in k["pares"]:
            if p["decisao"]:
                console.print(f"  {' × '.join(p['casos'])}: {p['decisao']}", markup=False)
    console.print(f"\n{r['aviso']}")
    return None
