"""Consulta rápida e servidor da interface web."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    _caso,
    _erro,
    _inst,
    app,
    console,
)
from kinsight.versao import CREDITO

# ─── Consulta e servidor ─────────────────────────────────────────────────────


@app.command()
def estatisticas(caso: CasoOpt = None, config: ConfigOpt = None) -> None:
    """Resumo rápido do caso no terminal."""
    from kinsight import stats
    from kinsight.casos import ler_config

    _, _, c, conn = _caso(config, caso)
    r = stats.resumo(conn, ler_config(conn, c.nome).timezone)
    t = Table(title=f"Resumo — {c.nome}", show_header=False)
    for k in (
        "itens",
        "conteudos",
        "contas",
        "conversas",
        "inicio",
        "fim",
        "espelhados",
        "localizados",
        "hash_ok",
        "hash_divergente",
        "sem_data",
    ):
        t.add_row(k, str(r[k]))
    t.add_row("horas", f"{r['segundos'] / 3600:.1f}")
    console.print(t)
    t = Table(title="Participantes (pelo PATH)")
    for col in ("papel", "telefone", "uf", "n", "contas_em_contato"):
        t.add_column(col)
    for p in stats.participantes(conn)[:25]:
        t.add_row(p["papel"], p["telefone"], p["uf"] or "", str(p["n"]), ", ".join(p["contas_em_contato"]))
    console.print(t)


@app.command()
def servir(
    config: ConfigOpt = None,
    host: Annotated[str | None, typer.Option(help="Endereço (padrão: config).")] = None,
    port: Annotated[int | None, typer.Option(help="Porta (padrão: config).")] = None,
    ssl_certfile: Annotated[Path | None, typer.Option(help="Certificado TLS (HTTPS).")] = None,
    ssl_keyfile: Annotated[Path | None, typer.Option(help="Chave TLS.")] = None,
    dev: Annotated[bool, typer.Option(help="Recarregamento automático (desenvolvimento).")] = False,
    segundo_plano: Annotated[
        bool,
        typer.Option(
            "--segundo-plano", "-d", help="Roda em segundo plano (solta o terminal); saída em logs/servir.out."
        ),
    ] = False,
    parar: Annotated[bool, typer.Option("--parar", help="Para o servidor iniciado com -d.")] = False,
    situacao: Annotated[bool, typer.Option("--situacao", help="Diz se o servidor iniciado com -d está no ar.")] = False,
) -> None:
    """Inicia a interface web (e o executor de tarefas em segundo plano)."""
    import uvicorn

    cfg, inst = _inst(config)
    arq_pid = cfg.dir_dados / "servir.pid"
    pid = _pid_vivo(arq_pid)
    if parar:
        _parar(arq_pid, pid)
        return
    if situacao:
        if pid:
            console.print(f"[green]No ar[/green] (PID {pid}). Saída: {cfg.dir_dados / 'logs' / 'servir.out'}")
        else:
            console.print("Parado (nenhum servidor iniciado com -d).")
        return
    if pid:
        raise _erro(f"Já há um servidor em segundo plano (PID {pid}). Pare com: kinsight servir --parar")
    if not inst.execute("SELECT count(*) FROM usuarios").fetchone()[0]:
        console.print(
            "[red]Nenhum usuário cadastrado.[/red] Crie o primeiro: "
            "[bold]kinsight usuario criar admin --papel admin[/bold]"
        )
        raise typer.Exit(1)
    host = host or cfg.servidor.host
    port = port or cfg.servidor.port
    console.print(f"[dim]{CREDITO}[/dim]", highlight=False)
    if host not in ("127.0.0.1", "localhost") and not ssl_certfile:
        console.print(
            "[yellow]Atenção:[/yellow] servindo na rede sem HTTPS. Use --ssl-certfile/--ssl-keyfile "
            "ou um proxy reverso com TLS para acesso fora desta máquina."
        )
    if segundo_plano:
        args = ["--host", host, "--port", str(port)]
        if config:
            args += ["--config", str(config.resolve())]
        if ssl_certfile:
            args += ["--ssl-certfile", str(ssl_certfile.resolve())]
        if ssl_keyfile:
            args += ["--ssl-keyfile", str(ssl_keyfile.resolve())]
        if dev:
            args.append("--dev")
        _iniciar_segundo_plano(cfg.dir_dados, arq_pid, args, host, port, bool(ssl_certfile))
        return
    from kinsight.rostos.instalacao import avisos as avisos_rostos

    for a in avisos_rostos(cfg):
        console.print(f"[yellow]Rostos:[/yellow] {a['mensagem']} Resolva com: [bold]{a['comando']}[/bold]")
    uvicorn.run(
        "kinsight.api.app:create_app",
        factory=True,
        host=host,
        port=port,
        reload=dev,
        ssl_certfile=str(ssl_certfile) if ssl_certfile else None,
        ssl_keyfile=str(ssl_keyfile) if ssl_keyfile else None,
        proxy_headers=True,
    )


def _pid_vivo(arq_pid: Path) -> int | None:
    """PID gravado por `servir -d`, se o processo ainda existe e é o kinsight (o PID pode ter sido reusado)."""
    try:
        pid = int(arq_pid.read_text().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    cmd = Path(f"/proc/{pid}/cmdline")
    if cmd.exists() and b"kinsight" not in cmd.read_bytes():
        return None
    return pid


def _iniciar_segundo_plano(dados: Path, arq_pid: Path, args: list[str], host: str, port: int, https: bool) -> None:
    saida = dados / "logs" / "servir.out"
    saida.parent.mkdir(parents=True, exist_ok=True)
    with open(saida, "ab") as f:
        f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} kinsight servir -d ===\n".encode())
        f.flush()
        proc = subprocess.Popen(
            [sys.executable, "-m", "kinsight.cli", "servir", *args],
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # não morre ao fechar o terminal
        )
    # Espera um pouco: erro de início (porta ocupada, sem usuário) aparece logo.
    for _ in range(30):
        time.sleep(0.1)
        if proc.poll() is not None:
            raise _erro(f"O servidor não subiu (código {proc.returncode}). Veja: {saida}")
    arq_pid.write_text(str(proc.pid))
    url = f"{'https' if https else 'http'}://{host}:{port}"
    console.print(f"[green]Servidor em segundo plano[/green] (PID {proc.pid}) em {url}")
    console.print(f"[dim]Saída: {saida} · parar: kinsight servir --parar[/dim]", highlight=False)


def _parar(arq_pid: Path, pid: int | None) -> None:
    if not pid:
        arq_pid.unlink(missing_ok=True)
        console.print("Nenhum servidor em segundo plano no ar.")
        return
    os.kill(pid, signal.SIGTERM)
    for _ in range(150):  # até 15 s para fechar com calma
        time.sleep(0.1)
        try:
            os.kill(pid, 0)
        except OSError:
            break
    else:
        raise _erro(f"O servidor (PID {pid}) não parou em 15 s. Force com: kill -9 {pid}")
    arq_pid.unlink(missing_ok=True)
    console.print(f"[green]Servidor parado[/green] (PID {pid}).")


# src/kinsight/cli/servidor.py → raiz do repositório
PROJETO_WEB = Path(__file__).resolve().parents[3] / "web"


@app.command("build-web")
def build_web() -> None:
    """Compila a interface (requer Node.js; já incluso no ambiente conda)."""
    raiz = PROJETO_WEB
    if not (raiz / "package.json").exists():
        raise _erro(f"Projeto web não encontrado em {raiz}")
    subprocess.run(["npm", "ci" if (raiz / "package-lock.json").exists() else "install"], cwd=raiz, check=True)
    subprocess.run(["npm", "run", "build"], cwd=raiz, check=True)
    console.print("[green]Interface compilada.[/green]")


@app.command("mcp")
def mcp_ponte(
    url: Annotated[str, typer.Option("--url", help="Endereço do /mcp do servidor.")] = "http://127.0.0.1:8765/mcp/",
    token_env: Annotated[
        str, typer.Option("--token-env", help="Variável de ambiente com o token.")
    ] = "KINSIGHT_MCP_TOKEN",
) -> None:
    """Ponte stdio para o Claude Desktop: repassa ao servidor (HTTP) com o token; não abre banco nenhum."""
    from kinsight.mcp.ponte import ponte

    token = os.environ.get(token_env)
    if not token:
        raise _erro(f"Defina a variável {token_env} com o token (kinsight usuario token criar).")
    ponte(url, token)
