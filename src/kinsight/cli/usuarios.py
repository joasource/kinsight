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


# ─── Tokens de acesso (cliente MCP) ──────────────────────────────────────────

token_app = typer.Typer(
    help="Tokens de acesso pessoal, para o Claude consultar os casos pelo MCP.", no_args_is_help=True
)
usuario_app.add_typer(token_app, name="token")


def _lista(valor: str | None) -> list[str] | None:
    """ "a,b" → ["a", "b"]; None quando a opção não veio ("" é a lista vazia)."""
    return None if valor is None else [v.strip() for v in valor.split(",") if v.strip()]


_AJUDA_PERMISSOES = "Do token limitado: ler,imagens,rede,biometria,sugestoes,cruzar (padrão: todas menos cruzar)."


@token_app.command("criar")
def token_criar(
    login: Annotated[str, typer.Argument(help="Usuário dono do token (ele nunca vale mais que o usuário).")],
    nome: Annotated[str, typer.Option("--nome", help="Para que serve (ex.: claude-code).")],
    casos: Annotated[
        str | None,
        typer.Option("--casos", help="Slugs separados por vírgula; obrigatório no token limitado de admin."),
    ] = None,
    dias: Annotated[int, typer.Option("--dias", help="Validade em dias (0 = sem validade).")] = 90,
    admin: Annotated[
        bool, typer.Option("--admin", help="Tudo, em todos os casos, inclusive os novos (dono administrador).")
    ] = False,
    permissoes: Annotated[str | None, typer.Option("--permissoes", help=_AJUDA_PERMISSOES)] = None,
    config: ConfigOpt = None,
) -> None:
    """Cria um token. Ele aparece UMA vez: copie e guarde."""
    from kinsight.auth import criar_token
    from kinsight.db import audit

    _, inst = _inst(config)
    lista, perms = _lista(casos) or None, _lista(permissoes)
    if admin and (lista or perms):
        raise _erro("Token admin alcança tudo: não use --casos nem --permissoes com --admin.")
    tipo = "admin" if admin else "limitado"
    try:
        tid, token = criar_token(inst, login, nome, lista, dias or None, _usuario_cli(), tipo=tipo, permissoes=perms)
    except ValueError as e:
        raise _erro(str(e)) from e
    detalhes = {"id": tid, "nome": nome, "tipo": tipo, "casos": lista, "permissoes": perms}
    audit(inst, _usuario_cli(), "token_criar", login, json.dumps(detalhes, ensure_ascii=False))
    console.print(f"[green]Token #{tid} criado para {login}.[/green] Copie agora; não será mostrado de novo:\n")
    console.print(token, soft_wrap=True, highlight=False)


@token_app.command("editar")
def token_editar(
    token_id: int,
    nome: Annotated[str | None, typer.Option("--nome")] = None,
    casos: Annotated[str | None, typer.Option("--casos", help='Slugs separados por vírgula ("" = nenhum).')] = None,
    permissoes: Annotated[str | None, typer.Option("--permissoes", help=_AJUDA_PERMISSOES)] = None,
    admin: Annotated[bool | None, typer.Option("--admin/--limitado", help="Muda o tipo do token.")] = None,
    dias: Annotated[int | None, typer.Option("--dias", help="Nova validade a partir de hoje (0 = sem).")] = None,
    config: ConfigOpt = None,
) -> None:
    """Muda casos, permissões, tipo, nome ou validade sem trocar a chave."""
    from kinsight.auth import MANTER, editar_token
    from kinsight.db import audit

    _, inst = _inst(config)
    if admin and (casos is not None or permissoes is not None):
        raise _erro("Token admin alcança tudo: não use --casos nem --permissoes com --admin.")
    try:
        mud = editar_token(
            inst,
            token_id,
            nome=nome,
            tipo=None if admin is None else "admin" if admin else "limitado",
            casos=MANTER if casos is None else _lista(casos),
            permissoes=_lista(permissoes),
            dias=MANTER if dias is None else dias or None,
        )
    except (LookupError, ValueError) as e:
        raise _erro(str(e)) from e
    if not mud:
        console.print("Nada a alterar.")
        return
    audit(inst, _usuario_cli(), "token_editar", str(token_id), json.dumps(mud, ensure_ascii=False))
    console.print(f"[green]Token #{token_id} atualizado; a chave continua a mesma.[/green]")


def _pausar_cli(token_id: int, pausar: bool, config) -> None:
    from kinsight.auth import pausar_token
    from kinsight.db import audit

    _, inst = _inst(config)
    try:
        mudou = pausar_token(inst, token_id, pausar)
    except (LookupError, ValueError) as e:
        raise _erro(str(e)) from e
    if not mudou:
        console.print("Nada a alterar.")
        return
    audit(inst, _usuario_cli(), "token_pausar" if pausar else "token_retomar", str(token_id))
    console.print(f"[green]Token #{token_id} {'pausado' if pausar else 'retomado'}.[/green]")


@token_app.command("pausar")
def token_pausar(token_id: int, config: ConfigOpt = None) -> None:
    """Para o token sem revogar."""
    _pausar_cli(token_id, True, config)


@token_app.command("retomar")
def token_retomar(token_id: int, config: ConfigOpt = None) -> None:
    """Retoma um token pausado."""
    _pausar_cli(token_id, False, config)


@token_app.command("trocar-chave")
def token_trocar_chave(token_id: int, config: ConfigOpt = None) -> None:
    """Gera uma chave nova para o mesmo token; a antiga para na hora."""
    from kinsight.auth import trocar_chave
    from kinsight.db import audit

    _, inst = _inst(config)
    try:
        token = trocar_chave(inst, token_id)
    except (LookupError, ValueError) as e:
        raise _erro(str(e)) from e
    audit(inst, _usuario_cli(), "token_trocar_chave", str(token_id))
    console.print(f"[green]Chave nova do token #{token_id}.[/green] Copie agora; não será mostrada de novo:\n")
    console.print(token, soft_wrap=True, highlight=False)


@token_app.command("listar")
def token_listar(config: ConfigOpt = None) -> None:
    """Lista os tokens (nunca o valor)."""
    from kinsight.auth import listar_tokens, permissoes_do_token, tokens_suspensos_em

    _, inst = _inst(config)
    t = Table()
    for c in ("id", "usuário", "nome", "tipo", "casos", "permissões", "expira", "último uso", "estado"):
        t.add_column(c)
    for r in listar_tokens(inst):
        admin = r["tipo"] == "admin" and r["papel"] == "admin"
        casos = None if r["casos"] is None else json.loads(r["casos"])
        t.add_row(
            str(r["id"]), r["login"], r["nome"], r["tipo"],
            "todos" if admin or casos is None else ", ".join(casos) or "nenhum",
            "tudo" if admin else ", ".join(permissoes_do_token(r)),
            r["expira_em"] or "nunca", r["ultimo_uso_em"] or "",
            "revogado" if r["revogado_em"] else "pausado" if r["pausado_em"] else "ativo",
        )  # fmt: skip
    console.print(t)
    if tokens_suspensos_em(inst):
        console.print("[yellow]Todos os tokens estão suspensos.[/yellow]")


@token_app.command("revogar")
def token_revogar(token_id: int, config: ConfigOpt = None) -> None:
    """Revoga um token na hora."""
    from kinsight.auth import revogar_token
    from kinsight.db import audit

    _, inst = _inst(config)
    if not revogar_token(inst, token_id):
        raise _erro("Token não encontrado ou já revogado.")
    audit(inst, _usuario_cli(), "token_revogar", str(token_id))
    console.print(f"[green]Token #{token_id} revogado.[/green]")


@token_app.command("apagar")
def token_apagar(
    motivo: Annotated[str, typer.Option("--motivo", "-m", help="Motivo (fica na auditoria da instância).")],
    token_id: Annotated[int | None, typer.Argument(help="Token a apagar.")] = None,
    inativos: Annotated[bool, typer.Option("--inativos", help="Todos os revogados e expirados.")] = False,
    sem_rastro: Annotated[bool, typer.Option("--sem-rastro", help="Não registra nem na auditoria.")] = False,
    config: ConfigOpt = None,
) -> None:
    """Apaga de vez um token e o registro de uso dele. Não tem volta."""
    from kinsight.auth import apagar_tokens

    if (token_id is None) != inativos:
        raise _erro("Informe o número do token ou use --inativos.")
    _, inst = _inst(config)
    try:
        r = apagar_tokens(inst, token_id, usuario=_usuario_cli(), motivo=motivo, sem_rastro=sem_rastro)
    except (LookupError, ValueError) as e:
        raise _erro(str(e)) from e
    console.print(f"[green]{r['apagados']} token(s) e {r['registros']} registro(s) de uso apagados.[/green]")


@token_app.command("apagar-uso")
def token_apagar_uso(
    motivo: Annotated[str, typer.Option("--motivo", "-m", help="Motivo (fica na auditoria da instância).")],
    token_id: Annotated[int | None, typer.Option("--token", help="Só os registros deste token.")] = None,
    recusados: Annotated[bool, typer.Option("--recusados", help="Só as recusas.")] = False,
    tudo: Annotated[bool, typer.Option("--tudo", help="Todos os registros.")] = False,
    sem_rastro: Annotated[bool, typer.Option("--sem-rastro", help="Não registra nem na auditoria.")] = False,
    config: ConfigOpt = None,
) -> None:
    """Apaga de vez o registro do que os tokens leram (a auditoria dos casos fica). Não tem volta."""
    from kinsight.auth import apagar_uso

    if tudo == (token_id is not None or recusados):
        raise _erro("Diga o que apagar: --token N, --recusados ou --tudo.")
    _, inst = _inst(config)
    try:
        n = apagar_uso(
            inst,
            token_id=token_id,
            recusados=recusados,
            usuario=_usuario_cli(),
            motivo=motivo,
            sem_rastro=sem_rastro,
        )
    except (LookupError, ValueError) as e:
        raise _erro(str(e)) from e
    console.print(f"[green]{n} registro(s) apagado(s).[/green]")
