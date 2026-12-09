"""Comandos gerais: versão e contato do desenvolvedor."""

from __future__ import annotations

from kinsight import DESENVOLVEDOR, EMAIL_DESENVOLVEDOR
from kinsight.cli.comum import (
    app,
    console,
)
from kinsight.versao import VERSAO_COMPLETA


@app.command()
def sobre() -> None:
    """Versão do kinsight e contato do desenvolvedor."""
    console.print(f"[bold]kinsight[/bold] {VERSAO_COMPLETA}")
    console.print("Análise forense de conversas apreendidas (IPED, Cellebrite UFDR e iPhone) com apoio de IA.")
    console.print(f"Desenvolvido por [bold]{DESENVOLVEDOR}[/bold] · {EMAIL_DESENVOLVEDOR}", highlight=False)


# ─── Gerais ──────────────────────────────────────────────────────────────────


@app.command()
def versao() -> None:
    """Mostra a versão."""
    console.print(f"kinsight {VERSAO_COMPLETA}")
