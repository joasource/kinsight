"""Separar o conteúdo bruto de contas de uma entrega telemática, direto da pasta, sem caso."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Annotated

import typer
from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn
from rich.table import Table

from kinsight.cli.comum import _erro, _usuario_cli, console

contas_app = typer.Typer(
    help="Contas de uma entrega do Google ou da Apple: listar e separar o conteúdo bruto.", no_args_is_help=True
)

PastaArg = Annotated[
    Path, typer.Argument(help="Pasta com os zips da entrega (no Google, também o PDF 'Valores de Hash').")
]


def _gb(n: int) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.2f} GB"
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n / 1e3:.0f} KB"


def _detectar(pasta: Path):
    from kinsight.export import contas_brutas

    if not pasta.is_dir():
        raise _erro(f"Pasta não encontrada: {pasta}")
    contas, avisos = contas_brutas.da_pasta(pasta)
    for a in avisos:
        console.print(f"[yellow]{a}[/yellow]", highlight=False)
    if not contas:
        raise _erro(
            "Nenhuma conta nesta pasta (Google: <protocolo>-<data>-<N>.zip; Apple: <alvo>-<CATEGORIA>-<N>.zip)."
        )
    return contas


@contas_app.command("listar")
def listar(pasta: PastaArg) -> None:
    """Mostra as contas que há na entrega."""
    t = Table()
    for c in ("provedor", "e-mail / Apple ID", "ID da conta / alvo", "arquivos", "zips entregues", "tamanho"):
        t.add_column(c, overflow="fold")
    for c in _detectar(pasta):
        t.add_row(c.provedor, c.email, c.alvo or c.gaia or "—", str(len(c.pecas)), str(len(c.externos)), _gb(c.bytes))
    console.print(t)


@contas_app.command("exportar")
def exportar(
    pasta: PastaArg,
    conta: Annotated[
        list[str], typer.Option("--conta", help="E-mail/Apple ID, ID da conta ou alvo (repita para várias).")
    ],
    destino: Annotated[Path, typer.Option("--destino", "-d", help="Pasta onde gravar um zip por conta.")],
) -> None:
    """Grava um zip por conta escolhida, com os arquivos dela byte a byte e o manifesto de hashes."""
    from kinsight.export import contas_brutas

    try:
        contas = contas_brutas.escolher(_detectar(pasta), conta)
        destino.mkdir(parents=True, exist_ok=True)
        precisa, livre = sum(c.bytes for c in contas), shutil.disk_usage(destino).free
        if precisa > livre:
            console.print(f"[yellow]Espaço livre ({_gb(livre)}) menor que o necessário ({_gb(precisa)}).[/yellow]")
        total = contas_brutas.total_a_ler(contas)
        barra = Progress(
            TextColumn("{task.description}"), BarColumn(), DownloadColumn(), TimeRemainingColumn(), console=console
        )
        with barra:
            t = barra.add_task("Copiando", total=total)
            feitas = contas_brutas.exportar(
                contas, destino, usuario=_usuario_cli(), progresso=lambda n: barra.update(t, completed=n)
            )
    except (ValueError, OSError) as e:
        raise _erro(str(e)) from e
    for c in feitas:
        console.print(f"[green]{c['email']}[/green]: {c['arquivos']} arquivo(s) → {c['arquivo']}", highlight=False)
        console.print(f"  SHA-256 {c['sha256']}", highlight=False)
        if c["sem_hash"]:
            console.print(f"  [yellow]{c['sem_hash']} arquivo(s) sem hash de referência para conferir[/yellow]")
        for n in c["nao_conferem"]:
            console.print(f"  [red]hash NÃO CONFERE: {n}[/red]", highlight=False)
    if any(c["nao_conferem"] for c in feitas):
        raise typer.Exit(2)
