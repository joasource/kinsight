"""Base da linha de comando: o app raiz, o console, as opções comuns e os ajudantes de execução."""

from __future__ import annotations

import getpass
import json
import os
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

from kinsight import DESENVOLVEDOR, EMAIL_DESENVOLVEDOR
from kinsight.config import load_config
from kinsight.versao import CREDITO

app = typer.Typer(
    help="kinsight — análise forense de conversas apreendidas (IPED, Cellebrite UFDR e iPhone) com apoio de IA.",
    no_args_is_help=True,
    rich_markup_mode="rich",
    epilog=f"Desenvolvido por {DESENVOLVEDOR} · {EMAIL_DESENVOLVEDOR}",
)

console = Console()

ConfigOpt = Annotated[Path | None, typer.Option("--config", "-c", help="Arquivo config.yaml.")]
CasoOpt = Annotated[str | None, typer.Option("--caso", "-C", help="Slug do caso (padrão: kinsight caso usar).")]
JsonOpt = Annotated[bool, typer.Option("--json", help="Saída em JSON (para scripts).")]


def _mostrar_versao(valor: bool) -> None:
    if valor:
        console.print(CREDITO, highlight=False)
        raise typer.Exit()


@app.callback()
def _principal(
    versao: Annotated[
        bool,
        typer.Option(
            "--version", "-V", help="Mostra a versão e o desenvolvedor.", callback=_mostrar_versao, is_eager=True
        ),
    ] = False,
) -> None:
    pass


def _erro(msg: str) -> typer.Exit:
    console.print(f"[red]{msg}[/red]")
    return typer.Exit(1)


def _cfg(config: Path | None):
    from kinsight.log import configurar as configurar_log

    cfg = load_config(config)
    if config:
        os.environ["KINSIGHT_CONFIG"] = str(config.resolve())
    configurar_log(cfg)
    return cfg


def _inst(config: Path | None):
    from kinsight.casos import abrir_instancia

    cfg = _cfg(config)
    inst = abrir_instancia(cfg)
    return cfg, inst


def _caso(config: Path | None, slug: str | None):
    """(cfg, inst, caso, conn) do caso escolhido."""
    from kinsight.casos import CasoErro, abrir_caso, resolver_caso

    cfg, inst = _inst(config)
    try:
        caso = resolver_caso(inst, slug)
        conn = abrir_caso(caso)
    except CasoErro as e:
        raise _erro(str(e)) from e
    return cfg, inst, caso, conn


def _usuario_cli() -> str:
    try:
        return f"cli:{getpass.getuser()}"
    except Exception:
        return "cli"


def _json(dados: Any) -> None:
    console.print_json(json.dumps(dados, ensure_ascii=False, default=str))


def _rodar(config: Path | None, slug: str | None, nome_op: str, parametros: dict) -> dict:
    """Cria a tarefa e a executa neste processo, com barra de progresso."""
    from kinsight import tarefas

    cfg, inst, caso, conn = _caso(config, slug)
    try:
        t = tarefas.criar(inst, caso, conn, nome_op, parametros, usuario=_usuario_cli(), origem="cli")
    except (ValueError, OSError) as e:
        raise _erro(str(e)) from e
    finally:
        conn.close()
    console.print(f"[bold]{t['titulo']}[/bold] · caso [cyan]{caso.nome}[/cyan] · tarefa #{t['id']}")
    prog = Progress(
        SpinnerColumn(),
        TextColumn("{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    )
    barras: dict[str, int] = {}

    def ao_progredir(etapa: str | None, feito: int, total: int | None) -> None:
        etapa = etapa or "…"
        if etapa not in barras:
            for tid in barras.values():
                prog.update(tid, completed=prog.tasks[tid].total or 1, total=prog.tasks[tid].total or 1)
            barras[etapa] = prog.add_task(etapa, total=total)
        prog.update(barras[etapa], completed=feito, total=total)

    try:
        with prog:
            final = tarefas.executar(cfg, t["id"], ao_progredir=ao_progredir)
    except tarefas.Ocupado as e:
        tarefas.cancelar(inst, t["id"])
        raise _erro(f"{e} Aguarde terminar ou cancele: kinsight tarefas cancelar <id>") from e
    if final["estado"] == "parcial":
        console.print(f"[yellow]Concluída parcialmente:[/yellow] {final.get('erro') or ''}")
    elif final["estado"] != "concluida":
        raise _erro(f"Tarefa {final['estado']}: {final.get('erro') or ''}")
    else:
        console.print(f"[green]Concluída.[/green] Registrada no caso como execução da tarefa #{t['id']}.")
    return final["resultado"] or {}
