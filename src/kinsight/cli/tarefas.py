"""Tarefas do caso: listar, ver e cancelar."""

from __future__ import annotations

from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _caso,
    _erro,
    _json,
    _usuario_cli,
    console,
)

tarefas_app = typer.Typer(help="Tarefas executadas ou em execução no caso.", no_args_is_help=True)

# ─── Tarefas ─────────────────────────────────────────────────────────────────

_COR = {
    "concluida": "green",
    "parcial": "yellow",
    "falhou": "red",
    "cancelada": "yellow",
    "interrompida": "red",
    "executando": "cyan",
    "fila": "white",
}


@tarefas_app.command("listar")
def tarefas_listar(
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
    limite: Annotated[int, typer.Option(help="Quantidade.")] = 30,
) -> None:
    """Últimas tarefas do caso (da CLI e da interface)."""
    from kinsight import tarefas

    _, inst, c, _ = _caso(config, caso)
    tarefas.recuperar_interrompidas(inst)
    rows = [
        tarefas.publica(r)
        for r in inst.execute("SELECT * FROM tarefas WHERE caso_id = ? ORDER BY id DESC LIMIT ?", (c.id, limite))
    ]
    if como_json:
        return _json(rows)
    t = Table()
    for col in ("#", "tarefa", "estado", "progresso", "usuário", "origem", "criada em"):
        t.add_column(col)
    for r in rows:
        prog = f"{r['etapa'] or ''} {r['feito'] or 0}/{r['total']}" if r["estado"] == "executando" else ""
        t.add_row(
            str(r["id"]),
            r["titulo"],
            f"[{_COR[r['estado']]}]{r['estado']}[/]",
            prog,
            r["usuario"] or "",
            r["origem"],
            r["criado_em"],
        )
    console.print(t)
    return None


@tarefas_app.command("ver")
def tarefas_ver(tarefa: int, caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Detalhes, parâmetros, resultado e log de uma tarefa."""
    from kinsight import tarefas

    _, inst, c, _ = _caso(config, caso)
    row = inst.execute("SELECT * FROM tarefas WHERE id = ? AND caso_id = ?", (tarefa, c.id)).fetchone()
    if row is None:
        raise _erro("Tarefa não encontrada neste caso.")
    t = tarefas.publica(row)
    t["eventos"] = [
        dict(e)
        for e in inst.execute(
            "SELECT ts, nivel, mensagem FROM tarefa_eventos WHERE tarefa_id = ? ORDER BY id", (tarefa,)
        )
    ]
    if como_json:
        return _json(t)
    console.print(f"[bold]#{t['id']} {t['titulo']}[/bold] — [{_COR[t['estado']]}]{t['estado']}[/]")
    console.print(
        f"Usuário: {t['usuario']} ({t['origem']}) · criada {t['criado_em']} · "
        f"início {t['iniciado_em'] or '—'} · fim {t['finalizado_em'] or '—'}"
    )
    console.print("Parâmetros:")
    _json(t["parametros"])
    if t["resultado"]:
        console.print("Resultado:")
        _json(t["resultado"])
    if t["erro"]:
        console.print(f"[red]{t['erro']}[/red]")
    for e in t["eventos"]:
        cor = {"erro": "red", "aviso": "yellow"}.get(e["nivel"], "dim")
        console.print(f"[{cor}]{e['ts']}  {e['mensagem']}[/]")
    return None


@tarefas_app.command("cancelar")
def tarefas_cancelar(tarefa: int, caso: CasoOpt = None, config: ConfigOpt = None) -> None:
    """Cancela uma tarefa na fila ou em execução (inclusive iniciada pela interface)."""
    from kinsight import tarefas
    from kinsight.db import audit

    _, inst, c, conn = _caso(config, caso)
    if not inst.execute("SELECT 1 FROM tarefas WHERE id = ? AND caso_id = ?", (tarefa, c.id)).fetchone():
        raise _erro("Tarefa não encontrada neste caso.")
    t = tarefas.cancelar(inst, tarefa)
    audit(conn, _usuario_cli(), "tarefa_cancelar", f"{t['operacao']} #{tarefa}")
    console.print(f"Tarefa #{tarefa}: {'cancelamento solicitado' if t['estado'] == 'executando' else t['estado']}.")
