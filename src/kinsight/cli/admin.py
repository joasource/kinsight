"""Controle total do administrador."""

from __future__ import annotations

import json
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _caso,
    _erro,
    _inst,
    _usuario_cli,
    console,
)

admin_app = typer.Typer(
    help="Controle total do administrador: operações, desfazer, lixeira e backups.", no_args_is_help=True
)

# ─── Controle total do administrador ────────────────────────────────────────

MotivoOpt = Annotated[str, typer.Option("--motivo", "-m", help="Motivo (fica no registro e na auditoria).")]
ForcarOpt = Annotated[bool, typer.Option("--forcar", help="Executa mesmo com conflitos ou tarefas em andamento.")]
SemRastroOpt = Annotated[bool, typer.Option("--sem-rastro", help="Não registra a ação (não poderá ser desfeita).")]


InstanciaOpt = Annotated[
    bool, typer.Option("--instancia", help="Registro da instância (casos, usuários, tarefas, auditoria da instância).")
]


def _registro(config, caso: str | None, instancia: bool):
    """(conexão com o registro de operações, instância, caso ou None): a do caso ou a da instância."""
    if instancia:
        _, inst = _inst(config)
        return inst, inst, None
    _, inst, c, conn = _caso(config, caso)
    return conn, inst, c


def _erro_controle(e: Exception) -> typer.Exit:
    from kinsight.controle import Conflito, TarefasEmAndamento

    if isinstance(e, Conflito):
        for c in e.conflitos[:20]:
            console.print(f"  [yellow]{c['tabela']} {c['chave']}: {c['motivo']}[/yellow]")
        return _erro(f"{e} Use --forcar para desfazer mesmo assim (sobrescreve essas mudanças).")
    if isinstance(e, TarefasEmAndamento):
        return _erro(f"{e} Use --forcar para continuar mesmo assim.")
    return _erro(str(e))


@admin_app.command("operacoes")
def admin_operacoes(
    lixeira: Annotated[
        bool, typer.Option("--lixeira", help="Só as que apagaram algo e ainda podem ser desfeitas.")
    ] = False,
    limite: int = 50,
    instancia: InstanciaOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Lista as operações do administrador (mais recentes primeiro)."""
    from kinsight import controle

    conn, _, _ = _registro(config, caso, instancia)
    ops = controle.listar(conn, limite, so_lixeira=lixeira)
    if como_json:
        print(json.dumps(ops, ensure_ascii=False, indent=2))
        return
    t = Table()
    for col in ("#", "quando", "usuário", "descrição", "motivo", "linhas", "situação"):
        t.add_column(col)
    for o in ops:
        sit = (
            "desfeita"
            if o["desfeita_em"]
            else "descartada"
            if o["expurgada_em"]
            else "pode desfazer"
            if o["pode_desfazer"]
            else ""
        )
        t.add_row(str(o["id"]), o["ts"], o["usuario"] or "", o["descricao"], o["motivo"], str(o["n_linhas"]), sit)
    console.print(t)


@admin_app.command("mostrar")
def admin_mostrar(
    operacao: int, limite: int = 50, instancia: InstanciaOpt = False, caso: CasoOpt = None, config: ConfigOpt = None
) -> None:
    """Detalha uma operação: resumo por tabela, conflitos e as primeiras linhas do instantâneo."""
    from kinsight import controle

    conn, _, _ = _registro(config, caso, instancia)
    try:
        d = controle.detalhe(conn, operacao, limite)
    except LookupError as e:
        raise _erro(str(e)) from e
    console.print(f"[bold]#{d['id']}[/bold] {d['descricao']}  ·  {d['ts']}  ·  {d['usuario']}")
    console.print(f"Motivo: {d['motivo']}")
    for tab, acoes in d["resumo"].items():
        console.print(f"  {tab}: " + ", ".join(f"{n} {a}" for a, n in acoes.items()))
    _, total = controle.conflitos(conn, operacao)
    if total:
        console.print(f"[yellow]{total} linha(s) mudaram depois da operação.[/yellow]")
    for x in d["linhas"]:
        console.print(f"  [dim]{x['acao']:9} {x['tabela']} {x['chave']}[/dim]")


@admin_app.command("desfazer")
def admin_desfazer(
    operacao: int,
    motivo: MotivoOpt,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    instancia: InstanciaOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Desfaz uma operação (o desfazer vira uma nova operação, que também pode ser desfeita)."""
    from kinsight import controle

    conn, inst, c = _registro(config, caso, instancia)
    try:
        if c is not None:
            controle.exigir_sem_tarefas(inst, c.id, forcar)
        r = controle.desfazer(
            conn, operacao, usuario=_usuario_cli(), motivo=motivo, forcar=forcar, sem_rastro=sem_rastro
        )
    except (controle.Conflito, controle.TarefasEmAndamento, LookupError, ValueError) as e:
        raise _erro_controle(e) from e
    console.print(
        f"[green]Operação #{operacao} desfeita[/green]"
        + (f" (registrada como #{r['operacao']})." if r.get("operacao") else ".")
    )


@admin_app.command("apagar-registro")
def admin_apagar_registro(
    operacao: int,
    motivo: MotivoOpt,
    sem_rastro: SemRastroOpt = False,
    instancia: InstanciaOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Remove uma operação do registro, com o instantâneo dela (não poderá mais ser desfeita)."""
    from kinsight import controle

    conn, _, _ = _registro(config, caso, instancia)
    try:
        controle.apagar_registro(conn, operacao, usuario=_usuario_cli(), motivo=motivo, sem_rastro=sem_rastro)
    except LookupError as e:
        raise _erro(str(e)) from e
    console.print(f"Registro da operação #{operacao} apagado.")


@admin_app.command("esvaziar-lixeira")
def admin_esvaziar(
    motivo: MotivoOpt,
    operacoes: Annotated[
        list[int] | None, typer.Argument(help="Operações a descartar (vazio = toda a lixeira).")
    ] = None,
    sem_rastro: SemRastroOpt = False,
    instancia: InstanciaOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Descarta instantâneos (as operações continuam listadas, mas não podem mais ser desfeitas)."""
    from kinsight import controle
    from kinsight.db import audit

    conn, _, _ = _registro(config, caso, instancia)
    controle.anexar(conn)
    if operacoes:
        n = controle.expurgar(conn, f"id IN ({','.join('?' * len(operacoes))})", tuple(operacoes))
    else:
        n = controle.expurgar(conn, "1=1")
    conn.execute("VACUUM adm")
    if not sem_rastro:
        audit(conn, _usuario_cli(), "admin_esvaziar_lixeira", f"{n} operação(ões)", motivo)
    console.print(f"{n} instantâneo(s) descartado(s).")


@admin_app.command("backups")
def admin_backups(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Lista os backups do caso (automáticos, manuais, pré-restauração e de migração)."""
    from kinsight.controle.backups import listar_backups

    _, _, _, conn = _caso(config, caso)
    bs = listar_backups(conn)
    if como_json:
        print(json.dumps(bs, ensure_ascii=False, indent=2))
        return
    t = Table()
    for col in ("arquivo", "tipo", "criado em", "MB", "motivo"):
        t.add_column(col)
    for b in bs:
        t.add_row(b["arquivo"], b["tipo"], b["criado_em"], f"{(b['tamanho'] or 0) / 1e6:.0f}", b["motivo"] or "")
    console.print(t)


@admin_app.command("backup")
def admin_backup(motivo: MotivoOpt, caso: CasoOpt = None, config: ConfigOpt = None) -> None:
    """Cria um backup manual do caso.db (nunca é apagado automaticamente)."""
    from kinsight.controle.backups import criar_backup
    from kinsight.db import audit

    _, _, _, conn = _caso(config, caso)
    b = criar_backup(conn, "manual", usuario=_usuario_cli(), motivo=motivo)
    audit(conn, _usuario_cli(), "admin_backup", b["arquivo"], motivo)
    console.print(f"[green]Backup criado: {b['arquivo']} ({b['tamanho'] / 1e6:.0f} MB).[/green]")


@admin_app.command("restaurar")
def admin_restaurar(
    arquivo: str,
    motivo: MotivoOpt,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Restaura um backup (o estado atual é guardado antes; dá para desfazer a restauração)."""
    from kinsight import controle
    from kinsight.controle.backups import restaurar_backup

    _, inst, c, conn = _caso(config, caso)
    try:
        forcada = controle.exigir_sem_tarefas(inst, c.id, forcar)
        r = restaurar_backup(
            conn, arquivo, usuario=_usuario_cli(), motivo=motivo, forcada=forcada, sem_rastro=sem_rastro
        )
    except (controle.TarefasEmAndamento, LookupError, ValueError) as e:
        raise _erro_controle(e) from e
    console.print(f"[green]Backup restaurado.[/green] Estado anterior guardado em {r['backup_anterior']}.")


@admin_app.command("apagar-backup")
def admin_apagar_backup(
    arquivo: str, motivo: MotivoOpt, sem_rastro: SemRastroOpt = False, caso: CasoOpt = None, config: ConfigOpt = None
) -> None:
    """Apaga um arquivo de backup."""
    from kinsight.controle.backups import apagar_backup

    _, _, _, conn = _caso(config, caso)
    try:
        apagar_backup(conn, arquivo, usuario=_usuario_cli(), motivo=motivo, sem_rastro=sem_rastro)
    except LookupError as e:
        raise _erro(str(e)) from e
    console.print(f"Backup {arquivo} apagado.")


# ─── Produtos da análise (IA, síntese, vozes, decisões, PIX) ────────────────

ConversaOpt = Annotated[int | None, typer.Option("--conversa", help="Só esta conversa (padrão: o caso inteiro).")]


def _acao_admin(
    fn, *args, motivo: str, forcar: bool, sem_rastro: bool, caso: str | None, config, msg: str, **kw
) -> None:
    """Executa uma ação do controle total pela CLI (mesmas garantias da interface) e mostra o resultado."""
    from kinsight import controle

    _, inst, c, conn = _caso(config, caso)
    try:
        forcada = controle.exigir_sem_tarefas(inst, c.id, forcar)
        r = fn(conn, *args, usuario=_usuario_cli(), motivo=motivo, sem_rastro=sem_rastro, forcada=forcada, **kw)
    except (controle.Conflito, controle.TarefasEmAndamento, LookupError, ValueError) as e:
        raise _erro_controle(e) from e
    console.print(
        f"[green]{msg}[/green]"
        + (
            f" Operação #{r['operacao']} (pode ser desfeita: kinsight admin desfazer {r['operacao']})."
            if r.get("operacao")
            else ""
        )
    )
    for tab, acoes in r["resumo"].items():
        console.print(f"  {tab}: " + ", ".join(f"{n} {a}" for a, n in acoes.items()))
    if r.get("backup"):
        console.print(f"  Backup do caso feito antes: {r['backup']}")


@admin_app.command("zerar-analise")
def admin_zerar_analise(
    motivo: MotivoOpt,
    conversa: ConversaOpt = None,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Apaga o resultado da análise por IA (itens, menções, memória e blocos) do caso ou de uma conversa."""
    from kinsight.controle.produtos import zerar_analise

    _acao_admin(
        zerar_analise,
        conversa,
        motivo=motivo,
        forcar=forcar,
        sem_rastro=sem_rastro,
        caso=caso,
        config=config,
        msg="Análise por IA zerada.",
    )


@admin_app.command("apagar-analise")
def admin_apagar_analise(
    analise: int,
    motivo: MotivoOpt,
    com_resultados: Annotated[bool, typer.Option("--com-resultados", help="Também os itens que ela gravou.")] = False,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Apaga uma execução da análise por IA (e, com --com-resultados, o que ela gravou)."""
    from kinsight.controle.produtos import apagar_analise

    _acao_admin(
        apagar_analise,
        analise,
        com_resultados=com_resultados,
        motivo=motivo,
        forcar=forcar,
        sem_rastro=sem_rastro,
        caso=caso,
        config=config,
        msg=f"Execução #{analise} apagada.",
    )


@admin_app.command("zerar-sintese")
def admin_zerar_sintese(
    motivo: MotivoOpt,
    conversa: ConversaOpt = None,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Apaga fatos, dossiês e fios (no caso inteiro, também temas e o cache da síntese)."""
    from kinsight.controle.produtos import zerar_sintese

    _acao_admin(
        zerar_sintese,
        conversa,
        motivo=motivo,
        forcar=forcar,
        sem_rastro=sem_rastro,
        caso=caso,
        config=config,
        msg="Síntese zerada.",
    )


@admin_app.command("zerar-vozes")
def admin_zerar_vozes(
    motivo: MotivoOpt,
    com_vetores: Annotated[bool, typer.Option("--com-vetores", help="Também as impressões de voz.")] = False,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Apaga o agrupamento de vozes e as decisões sobre ele."""
    from kinsight.controle.produtos import zerar_vozes

    _acao_admin(
        zerar_vozes,
        com_vetores=com_vetores,
        motivo=motivo,
        forcar=forcar,
        sem_rastro=sem_rastro,
        caso=caso,
        config=config,
        msg="Vozes zeradas.",
    )


@admin_app.command("zerar-rostos")
def admin_zerar_rostos(
    motivo: MotivoOpt,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Apaga o agrupamento de rostos e as decisões sobre ele (os rostos detectados ficam)."""
    from kinsight.controle.produtos import zerar_rostos

    _acao_admin(
        zerar_rostos,
        motivo=motivo,
        forcar=forcar,
        sem_rastro=sem_rastro,
        caso=caso,
        config=config,
        msg="Agrupamento de rostos zerado.",
    )


@admin_app.command("reabrir")
def admin_reabrir(
    tabela: Annotated[
        str,
        typer.Argument(help="entidade_ids, resolucoes, voz_sugestoes, rosto_sugestoes, fatos, fios…"),
    ],
    motivo: MotivoOpt,
    ids: Annotated[list[int] | None, typer.Argument(help="Só estas linhas (vazio = todas).")] = None,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Volta decisões do analista a pendentes."""
    from kinsight.controle.produtos import reabrir_decisoes

    _acao_admin(
        reabrir_decisoes,
        tabela,
        ids,
        motivo=motivo,
        forcar=forcar,
        sem_rastro=sem_rastro,
        caso=caso,
        config=config,
        msg="Decisões reabertas.",
    )


@admin_app.command("apagar-importacao-pix")
def admin_apagar_importacao_pix(
    importacao: int,
    motivo: MotivoOpt,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Desfaz uma importação de consulta PIX (a titularidade passa a vir das outras importações)."""
    from kinsight.controle.produtos import apagar_importacao_pix

    _acao_admin(
        apagar_importacao_pix,
        importacao,
        motivo=motivo,
        forcar=forcar,
        sem_rastro=sem_rastro,
        caso=caso,
        config=config,
        msg=f"Importação PIX #{importacao} desfeita.",
    )


# ─── Registros e instância (auditoria, tarefas, casos) ──────────────────────


@admin_app.command("apagar-auditoria")
def admin_apagar_auditoria(
    motivo: MotivoOpt,
    usuario: Annotated[str | None, typer.Option("--usuario", help="Só deste usuário.")] = None,
    acao: Annotated[str | None, typer.Option("--acao", help="Só desta ação (ex.: ouvir, login).")] = None,
    de: Annotated[str | None, typer.Option("--de", help="A partir de AAAA-MM-DD (UTC).")] = None,
    ate: Annotated[str | None, typer.Option("--ate", help="Até AAAA-MM-DD, inclusive (UTC).")] = None,
    simular: Annotated[bool, typer.Option("--simular", help="Só conta.")] = False,
    sem_rastro: SemRastroOpt = False,
    instancia: InstanciaOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Apaga registros da auditoria do caso (ou da instância, com --instancia).

    Por padrão fica uma linha registrando a remoção e dá para desfazer; --sem-rastro não deixa nada.
    """
    from kinsight.controle import registros

    conn, _, _ = _registro(config, caso, instancia)
    filtro = {"filtro_usuario": usuario, "acao": acao, "de": de, "ate": ate}
    if simular:
        n = registros.apagar_auditoria(conn, simular=True, **filtro)["registros"]
        console.print(f"{n} registro(s) atendem ao filtro.")
        return
    _mostrar_acao(
        lambda: registros.apagar_auditoria(
            conn, usuario=_usuario_cli(), motivo=motivo, sem_rastro=sem_rastro, **filtro
        ),
        "Registros de auditoria apagados.",
        instancia,
    )


@admin_app.command("apagar-tarefas")
def admin_apagar_tarefas(
    motivo: MotivoOpt,
    ids: Annotated[list[int] | None, typer.Argument(help="Tarefas (vazio = todas as finalizadas do caso).")] = None,
    sem_rastro: SemRastroOpt = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Apaga tarefas finalizadas do histórico (as em andamento: destrave antes)."""
    from kinsight.controle import registros

    _, inst, c, _ = _caso(config, caso)
    _mostrar_acao(
        lambda: registros.apagar_tarefas(
            inst, caso_id=c.id, ids=ids, usuario=_usuario_cli(), motivo=motivo, sem_rastro=sem_rastro
        ),
        "Tarefas apagadas do histórico.",
        True,
    )


@admin_app.command("destravar")
def admin_destravar(tarefa: int, motivo: MotivoOpt, sem_rastro: SemRastroOpt = False, config: ConfigOpt = None) -> None:
    """Marca como interrompida uma tarefa presa em "fila" ou "executando" (e pede ao processo que pare)."""
    from kinsight.controle import registros

    _, inst = _inst(config)
    _mostrar_acao(
        lambda: registros.destravar_tarefa(inst, tarefa, usuario=_usuario_cli(), motivo=motivo, sem_rastro=sem_rastro),
        f"Tarefa #{tarefa} destravada.",
        True,
    )


@admin_app.command("apagar-caso")
def admin_apagar_caso(
    slug: str,
    motivo: MotivoOpt,
    sim: Annotated[bool, typer.Option("--sim", help="Não pede para digitar o identificador.")] = False,
    forcar: ForcarOpt = False,
    sem_rastro: SemRastroOpt = False,
    config: ConfigOpt = None,
) -> None:
    """Apaga um caso: sai do registro e a pasta vai para a lixeira (data/lixeira; volta com "desfazer").

    Com --sem-rastro a pasta é apagada de vez, na hora.
    """
    from kinsight import controle
    from kinsight.casos import CasoErro, obter_caso
    from kinsight.controle import registros

    cfg, inst = _inst(config)
    try:
        c = obter_caso(inst, slug)
        forcada = controle.exigir_sem_tarefas(inst, c.id, forcar)
    except (CasoErro, controle.TarefasEmAndamento) as e:
        raise _erro_controle(e) from e
    if not sim and typer.prompt(f"Digite {slug} para apagar o caso {c.nome}").strip() != slug:
        raise _erro("Confirmação não confere; nada foi apagado.")
    _mostrar_acao(
        lambda: registros.apagar_caso(
            inst,
            slug,
            dir_dados=cfg.dir_dados,
            usuario=_usuario_cli(),
            motivo=motivo,
            sem_rastro=sem_rastro,
            forcada=forcada,
        ),
        f"Caso {slug} apagado.",
        True,
    )


def _mostrar_acao(fn, msg: str, instancia: bool) -> None:
    from kinsight import controle

    try:
        r = fn()
    except (controle.Conflito, controle.TarefasEmAndamento, LookupError, ValueError, FileExistsError) as e:
        raise _erro_controle(e) from e
    extra = " --instancia" if instancia else ""
    console.print(
        f"[green]{msg}[/green]"
        + (
            f" Operação #{r['operacao']} (pode ser desfeita: kinsight admin desfazer {r['operacao']}{extra})."
            if r.get("operacao")
            else ""
        )
    )
    for tab, acoes in r["resumo"].items():
        console.print(f"  {tab}: " + ", ".join(f"{n} {a}" for a, n in acoes.items()))
    if r.get("lixeira"):
        console.print(f"  Pasta na lixeira: {r['lixeira']}")
