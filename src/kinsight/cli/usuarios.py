"""Usuários da interface e acessos por caso."""

from __future__ import annotations

import json
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import (
    ConfigOpt,
    _erro,
    _inst,
    _usuario_cli,
    console,
)

usuario_app = typer.Typer(help="Usuários da interface.", no_args_is_help=True)

# ─── Usuários (instância) ────────────────────────────────────────────────────


@usuario_app.command("criar")
def usuario_criar(
    login: str,
    papel: Annotated[str, typer.Option(help="admin (todos os casos) | usuario (só os casos liberados)")] = "usuario",
    nome: Annotated[str | None, typer.Option(help="Nome completo.")] = None,
    config: ConfigOpt = None,
) -> None:
    """Cria um usuário (a senha é pedida de forma interativa)."""
    from kinsight.auth import criar_usuario, login_ja_apagado
    from kinsight.db import audit

    _, inst = _inst(config)
    if login_ja_apagado(inst, login):
        console.print(
            "[yellow]Atenção: este login já pertenceu a um usuário apagado; a auditoria antiga "
            "vai aparecer com o mesmo nome.[/yellow]"
        )
    senha = typer.prompt("Senha", hide_input=True, confirmation_prompt=True)
    try:
        criar_usuario(inst, login, senha, papel, nome)
    except ValueError as e:
        raise _erro(str(e)) from e
    audit(inst, _usuario_cli(), "usuario_criar", login, papel)
    console.print(f"[green]Usuário {login} ({papel}) criado.[/green]")
    if papel != "admin":
        console.print(
            f"Ainda não enxerga nenhum caso. Libere com [bold]kinsight usuario acesso {login} "
            "<caso> leitura|escrita[/bold]."
        )


@usuario_app.command("senha")
def usuario_senha(login: str, config: ConfigOpt = None) -> None:
    """Redefine a senha de um usuário (encerra as sessões dele)."""
    from kinsight.auth import alterar_senha
    from kinsight.db import audit

    _, inst = _inst(config)
    senha = typer.prompt("Nova senha", hide_input=True, confirmation_prompt=True)
    try:
        alterar_senha(inst, login, senha)
    except ValueError as e:
        raise _erro(str(e)) from e
    audit(inst, _usuario_cli(), "usuario_senha", login)
    console.print("[green]Senha alterada.[/green]")


@usuario_app.command("listar")
def usuario_listar(config: ConfigOpt = None) -> None:
    """Lista usuários."""
    _, inst = _inst(config)
    t = Table()
    for c in ("login", "nome", "papel", "ativo", "criado_em"):
        t.add_column(c)
    for u in inst.execute("SELECT * FROM usuarios ORDER BY login"):
        t.add_row(u["login"], u["nome"] or "", u["papel"], "sim" if u["ativo"] else "não", u["criado_em"])
    console.print(t)


def _uid(inst, login: str) -> int:
    r = inst.execute("SELECT id FROM usuarios WHERE login=?", (login.strip().lower(),)).fetchone()
    if r is None:
        raise _erro(f"Usuário não encontrado: {login}")
    return r[0]


def _editar_usuario_cli(inst, alvo: str, **campos) -> None:
    """Edita o usuário `alvo` (login atual); `campos` pode trazer login=… com o novo login."""
    from kinsight.auth import editar_usuario
    from kinsight.db import audit

    try:
        mud = editar_usuario(inst, _uid(inst, alvo), **campos)
    except (LookupError, FileExistsError, PermissionError, ValueError) as e:
        raise _erro(str(e)) from e
    if not mud:
        console.print("Nada a alterar.")
        return
    audit(inst, _usuario_cli(), "usuario_editar", alvo.strip().lower(), json.dumps(mud, ensure_ascii=False))
    for campo, v in mud.items():
        console.print(f"  {campo}: " + (f"{v[0]} → {v[1]}" if isinstance(v, list) else v))
    console.print("[green]Usuário atualizado.[/green]")


@usuario_app.command("editar")
def usuario_editar(
    login: str,
    novo_login: Annotated[str | None, typer.Option("--login", help="Novo login (encerra as sessões).")] = None,
    nome: Annotated[str | None, typer.Option(help='Nome completo ("" apaga).')] = None,
    papel: Annotated[str | None, typer.Option(help="admin | usuario")] = None,
    ativo: Annotated[bool | None, typer.Option("--ativo/--inativo", help="Reativa ou desativa.")] = None,
    senha: Annotated[bool, typer.Option("--senha", help="Pede uma nova senha.")] = False,
    config: ConfigOpt = None,
) -> None:
    """Edita login, nome, papel, situação e/ou senha de um usuário."""
    _, inst = _inst(config)
    nova = typer.prompt("Nova senha", hide_input=True, confirmation_prompt=True) if senha else None
    _editar_usuario_cli(inst, login, login=novo_login, nome=nome, papel=papel, ativo=ativo, senha=nova)


@usuario_app.command("desativar")
def usuario_desativar(login: str, config: ConfigOpt = None) -> None:
    """Desativa um usuário e encerra suas sessões."""
    _, inst = _inst(config)
    _editar_usuario_cli(inst, login, ativo=False)


@usuario_app.command("apagar")
def usuario_apagar(
    login: str,
    sim: Annotated[bool, typer.Option("--sim", help="Não pede confirmação.")] = False,
    config: ConfigOpt = None,
) -> None:
    """Apaga um usuário de vez (a auditoria antiga mantém o login como texto)."""

    from kinsight.auth import apagar_usuario
    from kinsight.db import audit

    _, inst = _inst(config)
    uid = _uid(inst, login)
    confirmacao = sim or typer.prompt(f"Digite o login para confirmar a exclusão de {login}")
    if confirmacao is not True and confirmacao.strip().lower() != login.lower():
        raise _erro("Confirmação não confere; nada foi apagado.")
    try:
        r = apagar_usuario(inst, uid)
    except (LookupError, PermissionError) as e:
        raise _erro(str(e)) from e
    audit(
        inst,
        _usuario_cli(),
        "usuario_apagar",
        r["login"],
        json.dumps({"nome": r["nome"], "papel": r["papel"], "criado_em": r["criado_em"]}, ensure_ascii=False),
    )
    console.print(f"[green]Usuário {r['login']} apagado.[/green]")


@usuario_app.command("acesso")
def usuario_acesso(
    login: str,
    caso: Annotated[str, typer.Argument(help="Slug do caso.")],
    nivel: Annotated[str, typer.Argument(help="leitura | escrita | nenhum")],
    config: ConfigOpt = None,
) -> None:
    """Libera, altera ou retira o acesso de um usuário a um caso."""

    from kinsight.auth import acao_acesso, definir_acesso
    from kinsight.casos import CasoErro, obter_caso
    from kinsight.db import audit

    _, inst = _inst(config)
    novo = None if nivel.strip().lower() in ("nenhum", "none", "-") else nivel.strip().lower()
    try:
        c = obter_caso(inst, caso)
        antes = definir_acesso(inst, _uid(inst, login), c.id, novo, _usuario_cli())
    except (CasoErro, LookupError, ValueError) as e:
        raise _erro(str(e)) from e
    if antes == novo:
        console.print("Nada a alterar.")
        return
    audit(
        inst,
        _usuario_cli(),
        acao_acesso(antes, novo),
        f"{login.strip().lower()} @ {c.slug}",
        json.dumps({"antes": antes, "depois": novo}, ensure_ascii=False),
    )
    console.print(f"[green]{login} em {c.slug}: {antes or 'sem acesso'} → {novo or 'sem acesso'}.[/green]")


@usuario_app.command("acessos")
def usuario_acessos(login: str, config: ConfigOpt = None) -> None:
    """Mostra a quais casos o usuário tem acesso, e como."""
    from kinsight.casos import listar_casos

    _, inst = _inst(config)
    u = inst.execute("SELECT * FROM usuarios WHERE id=?", (_uid(inst, login),)).fetchone()
    if u["papel"] == "admin":
        console.print(f"{u['login']} é administrador: lê e escreve em todos os casos.")
        return
    niveis = {r["caso_id"]: r for r in inst.execute("SELECT * FROM acessos_caso WHERE usuario_id=?", (u["id"],))}
    t = Table()
    for col in ("caso", "nome", "acesso", "concedido por", "em"):
        t.add_column(col)
    for c in listar_casos(inst):
        a = niveis.get(c.id)
        t.add_row(
            c.slug,
            c.nome + (" (arquivado)" if c.arquivado else ""),
            a["nivel"] if a else "—",
            a["concedido_por"] or "" if a else "",
            a["concedido_em"] if a else "",
        )
    console.print(t)
