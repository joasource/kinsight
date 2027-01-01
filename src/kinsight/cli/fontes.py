"""``kinsight fontes``: listar, cruzar, deixar fora/voltar e importar UFDR."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _caso,
    _json,
    _rodar,
    _usuario_cli,
    console,
)

fontes_app = typer.Typer(help="Fontes de dados do caso (Cellebrite UFDR, Apple, Google).", no_args_is_help=True)

# ─── Fontes ──────────────────────────────────────────────────────────────────


def _mostrar_sobreposicao(s: dict | None) -> None:
    """O que a fonte nova tem em comum com as que já estão no caso."""
    if not s or not s.get("fontes"):
        return
    t = Table(title="Em comum com o caso", show_header=False)
    t.add_row("Fontes no caso", "; ".join(f"#{f['id']} {f['rotulo'] or f['modelo'] or f['tipo']}" for f in s["fontes"]))
    if s["mesmo_aparelho"]:
        t.add_row("Mesmo aparelho", ", ".join(f"fonte #{f['id']} (IMEI {f['imei']})" for f in s["mesmo_aparelho"]))
    t.add_row("Contas iguais", ", ".join(c["telefone"] for c in s["contas_em_comum"]) or "—")
    t.add_row(
        "Entre os aparelhos",
        "\n".join(
            f"{e['telefone']} — "
            + (
                "titular desta fonte aparece no caso"
                if e["sentido"] == "titular_novo_no_caso"
                else "titular do caso aparece nesta fonte"
            )
            + (f" ({', '.join(e['nomes'][:2])})" if e["nomes"] else "")
            for e in s["entre_aparelhos"]
        )
        or "—",
    )
    t.add_row(
        "Grupos em comum",
        ", ".join(g["nome"] or g["jid"] for g in s["grupos_em_comum"][:10])
        + (f" e mais {len(s['grupos_em_comum']) - 10}" if len(s["grupos_em_comum"]) > 10 else "")
        or "—",
    )
    t.add_row("Números em comum", f"{s['numeros_em_comum']} ({s['numeros_com_conversa']} com conversa direta)")
    t.add_row("Mensagens já no caso", f"{s['mensagens_em_comum']} de {s['mensagens']}")
    t.add_row("Arquivos já no caso", f"{s['arquivos_em_comum']} de {s['arquivos']} (mesmo SHA-256)")
    console.print(t)
    if s["numeros"]:
        n = Table(title="Números em comum (os mais relevantes)")
        for c in ("telefone", "nome nesta fonte", "nome no caso", "nesta fonte", "no caso"):
            n.add_column(c)
        for x in s["numeros"][:20]:
            f, c = x["fonte"], x["caso"]
            n.add_row(
                x["telefone"],
                ", ".join(x["nomes_fonte"][:2]),
                ", ".join(x["nomes_caso"][:2]),
                f"{f['individual']} conv · {f['grupos']} grupos · {f['ligacoes']} lig"
                + (" · agenda" if f["contato"] else ""),
                f"{c['individual']} conv · {c['grupos']} grupos · {c['itens']} itens"
                + (" · agenda" if c["contato"] else ""),
            )
        console.print(n)


@fontes_app.command("listar")
def fontes_listar(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Lista as fontes importadas no caso."""
    _, _, _, conn = _caso(config, caso)
    rows = [
        dict(r)
        for r in conn.execute(f"""
        -- fonte sem itens (Apple até a etapa dos itens): o LEFT JOIN traz uma linha nula, que não é "sem arquivo"
        SELECT f.id, f.tipo, f.rotulo, f.caminho, f.sha256, f.pasta_audios, f.importado_em, f.importado_por,
               count(a.id) AS itens, sum(a.hash_ok = 1) AS hash_ok, sum(a.hash_ok = 0) AS hash_divergente,
               sum(a.id IS NOT NULL AND NOT {tem_arquivo_sql("a", "audios")}) AS sem_arquivo, f.fora_em
        FROM fontes f LEFT JOIN audios a ON a.fonte_id = f.id GROUP BY f.id ORDER BY f.id""")
    ]
    if como_json:
        return _json(rows)
    t = Table()
    for c in ("#", "rótulo", "arquivo", "itens", "hash ok", "diverg.", "sem arquivo", "importado em", "no caso"):
        t.add_column(c)
    for f in rows:
        t.add_row(
            str(f["id"]),
            f["rotulo"] or "",
            f["caminho"],
            str(f["itens"]),
            str(f["hash_ok"] or 0),
            str(f["hash_divergente"] or 0),
            str(f["sem_arquivo"] or 0),
            f["importado_em"],
            "[yellow]fora[/yellow]" if f["fora_em"] else "sim",
        )
    console.print(t)
    return None


@fontes_app.command("cruzar")
def fontes_cruzar(
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
    remarcar: Annotated[
        bool, typer.Option("--remarcar", help="Refaz antes a ligação das conversas e a marcação das duplicatas.")
    ] = False,
) -> None:
    """O que as fontes do caso têm em comum: entre os aparelhos, grupos, números e arquivos."""
    from kinsight.cruzamento import cruzamento
    from kinsight.db import transaction
    from kinsight.ingest.duplicatas import marcar_duplicatas

    _, _, _, conn = _caso(config, caso)
    if remarcar:
        with transaction(conn):
            r = marcar_duplicatas(conn)
        console.print(
            f"{r.conversas_ligadas} conversas ligadas · duplicatas: {r.por_uid} pelo identificador, "
            f"{r.por_sha} pelo arquivo e horário, {r.por_horario} pelo conteúdo no mesmo segundo, "
            f"{r.por_entrega} entre entregas da mesma conta"
        )
    c = cruzamento(conn)
    if como_json:
        return _json(c)
    nome = {f["id"]: f"#{f['id']} {f['rotulo'] or f['modelo'] or f['tipo']}" for f in c["fontes"]}
    for f in c["fontes"]:
        console.print(
            f"[bold]{nome[f['id']]}[/bold] · titulares: "
            + (", ".join(t["telefone"] or t["numero"] for t in f["titulares"]) or "—")
        )
    if not c["varias"]:
        console.print("[yellow]O caso tem uma fonte só: não há o que cruzar.[/yellow]")
        return None
    t = Table(title="Entre os aparelhos e grupos em comum")
    for col in ("conversa", "lado (conta)", "itens", "só neste lado", "período"):
        t.add_column(col)
    for d in [*c["entre_aparelhos"], *c["grupos"]]:
        for i, lado in enumerate(d["lados"]):
            t.add_row(
                (d.get("nome") or d.get("jid") or f"diálogo {d['dialogo_id']}") if i == 0 else "",
                f"{lado['conta_nome'] or lado['conta_telefone']} ({', '.join(nome[x] for x in lado['fontes'])})",
                str(lado["itens"]),
                str(lado["so_neste"]),
                f"{lado['de'] or '—'} a {lado['ate'] or '—'}",
            )
    console.print(t)
    n = Table(title=f"Números em comum ({c['numeros_total']})")
    n.add_column("telefone")
    for f in c["fontes"]:
        n.add_column(nome[f["id"]])
    for x in c["numeros"][:40]:
        cel = []
        for f in c["fontes"]:
            d = x["por_fonte"].get(f["id"]) or x["por_fonte"].get(str(f["id"]))
            cel.append(
                "—"
                if not d
                else ", ".join(d["nomes"][:2])
                + f" · {d['itens']} itens · {d['grupos']} grupos"
                + (" · agenda" if d["contato"] else "")
            )
        n.add_row(x["telefone"], *cel)
    console.print(n)
    console.print(f"Arquivos iguais em fontes diferentes (fora da mesma mensagem): {c['arquivos_total']}")
    console.print("Duplicatas marcadas: " + (", ".join(f"{k}: {v}" for k, v in c["duplicatas"].items()) or "nenhuma"))
    return None


def _no_caso(fonte: int, ativa: bool, caso: str | None, config: Path | None) -> None:
    from kinsight import fontes_ativas

    _, _, _, conn = _caso(config, caso)
    try:
        r = fontes_ativas.definir(conn, fonte, ativa, usuario=_usuario_cli())
    except (KeyError, fontes_ativas.ErroFontes) as e:
        console.print(f"[red]{e.args[0] if e.args else e}[/red]")
        raise typer.Exit(1) from e
    console.print(
        f"Fonte #{fonte} {'de volta ao caso' if ativa else 'fora do caso'} ({r['itens']} itens, nada "
        f"apagado). Recalculado: {r['duplicatas']} duplicatas, {r['conversas_ligadas']} conversas ligadas."
    )
    if r["dossies_afetados"]:
        console.print(
            f"[yellow]{r['dossies_afetados']} dossiê(s) usaram itens desta fonte e ficaram "
            "desatualizados: refaça-os.[/yellow]"
        )


@fontes_app.command("fora")
def fontes_fora(
    fonte: Annotated[int, typer.Argument(help="Número da fonte.")], caso: CasoOpt = None, config: ConfigOpt = None
) -> None:
    """Deixa a fonte fora do caso: telas, contagens e relatórios passam a não considerá-la (nada é apagado)."""
    _no_caso(fonte, False, caso, config)


@fontes_app.command("voltar")
def fontes_voltar(
    fonte: Annotated[int, typer.Argument(help="Número da fonte.")], caso: CasoOpt = None, config: ConfigOpt = None
) -> None:
    """Traz de volta ao caso uma fonte deixada fora."""
    _no_caso(fonte, True, caso, config)


@fontes_app.command("ufdr")
def fontes_ufdr(
    ufdr: Annotated[Path, typer.Argument(help="Relatório do Cellebrite (.ufdr).", exists=True, dir_okay=False)],
    rotulo: Annotated[str | None, typer.Option(help='Rótulo da fonte (ex.: "Celular 1").')] = None,
    sem_capa: Annotated[bool, typer.Option("--sem-capa", help="Não preencher a capa com os dados do UFDR.")] = False,
    arquivos_aparelho: Annotated[
        bool,
        typer.Option(
            "--arquivos-aparelho",
            help="Importar também os arquivos das pastas do usuário que não são anexo de mensagem.",
        ),
    ] = False,
    calcular_hashes: Annotated[
        bool,
        typer.Option(
            "--calcular-hashes/--sem-calcular-hashes",
            help="Calcular SHA-256 e MD5 na mesma passada para arquivos sem hash no relatório.",
        ),
    ] = True,
    simular: Annotated[bool, typer.Option("--simular", help="Só a pré-visualização; nada é gravado.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Importa um relatório UFDR: mensagens, áudios, mídias, ligações e contatos do aparelho."""
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    params = {
        "ufdr": str(ufdr.resolve()),
        "rotulo": rotulo,
        "preencher_capa": not sem_capa,
        "arquivos_aparelho": arquivos_aparelho,
        "calcular_hashes": calcular_hashes,
    }
    if simular:
        _, _, c, conn = _caso(config, caso)
        op = operacao("importar_ufdr")
        with console.status("Lendo o relatório…"):
            r = op.prever(op.Params.model_validate(params), conn, ler_config(conn, c.nome))
        if como_json:
            return _json(r)
        ap = r["aparelho"]
        t = Table(title=Path(r["arquivo"]).name, show_header=False)
        t.add_row("Aparelho", f"{ap.get('modelo') or ap.get('nome')} · IMEI {ap.get('imei') or '—'}")
        t.add_row("Extração", f"{ap.get('extracao_tipo') or '—'} · {ap.get('extracao_inicio') or '—'}")
        for app, a in r["apps"].items():
            t.add_row(
                app, f"{a['mensagens']} mensagens em {a['chats']} chats (nativo {a['nativo']}, Genie {a['genie']})"
            )
        t.add_row("Modelos", ", ".join(f"{k}: {v}" for k, v in r["modelos"].items()))
        t.add_row("Capa sugerida", ", ".join(f"{k}: {v}" for k, v in r["capa"].items()) or "—")
        aa = r["arquivos_aparelho"]
        t.add_row(
            "Arquivos nas pastas do usuário",
            f"até {aa['incluidos']} (inclui os que são anexo de mensagem; entram com --arquivos-aparelho)",
        )
        console.print(t)
        _mostrar_sobreposicao(r.get("sobreposicao"))
        for a in r["avisos"]:
            console.print(f"[yellow]{a}[/yellow]")
        return None
    r = _rodar(config, caso, "importar_ufdr", params)
    ing = r["ingestao"]
    t = Table(title=f"Fonte #{r['fonte_id']}", show_header=False)
    t.add_row("Mensagens / ligações", f"{ing['mensagens']} / {ing['ligacoes']}")
    t.add_row("Contas / conversas / contatos", f"{ing['contas']} / {ing['conversas']} / {ing['contatos']}")
    t.add_row("Por tipo", ", ".join(f"{k}: {v}" for k, v in ing["por_tipo"].items()))
    cor = "green" if not ing["anexos_hash_divergente"] else "red"
    t.add_row(
        "Arquivos",
        f"{ing['anexos_localizados']} de {ing['anexos']} anexos · "
        f"[{cor}]{ing['anexos_hash_divergente']} com hash divergente[/{cor}]",
    )
    t.add_row("Pasta das mídias", r["pasta_midia"])
    if aa := ing.get("arquivos_aparelho"):
        t.add_row("Arquivos do aparelho", _resumo_arquivos(aa))
    console.print(t)
    return None


def _mostrar_itens_apple(linhas: list[tuple[str, dict]]) -> None:
    if not linhas:
        return
    t = Table(title="Itens lidos do retorno da Apple")
    for col in ("Fonte", "E-mails", "Notas", "Eventos", "Contatos", "Convites FaceTime", "Fotos", "Itens da fonte"):
        t.add_column(col)
    for rotulo, i in linhas:
        t.add_row(
            rotulo,
            f"{i['emails']} ({i['emails_lixeira']} na lixeira)",
            str(i["notas"]),
            str(i["eventos"]),
            str(i["contatos"]),
            str(i["ligacoes"]),
            (
                f"{i['fotos']} fotos, {i['videos']} vídeos "
                f"({i['fotos_apagadas']} apagadas, {i['fotos_expurgadas']} expurgadas)"
            )
            if i["fotos"] or i["videos"]
            else "0",
            str(i["itens"]),
        )
    console.print(t)
    for _, i in linhas:
        if i["drive_arquivos"]:
            console.print(f"iCloud Drive: {i['drive_arquivos']} arquivos")
        if i["whatsapp_itens"] or i["miniaturas_sem_midia"] or i["enc_cifrados"]:
            console.print(
                f"WhatsApp (backup): {i['whatsapp_itens']} mídias ({i['whatsapp_audios']} áudios) em "
                f"{i['whatsapp_conversas']} conversas reconstruídas pelo caminho; {i['miniaturas_sem_midia']} "
                f"miniaturas sem a mídia; [yellow]{i['enc_cifrados']} arquivos cifrados (.enc), sem chave[/yellow]"
            )
        if i["backup_fichas"]:
            console.print(
                f"Backup do iCloud: {i['backup_membros']} arquivos, {i['backup_fichas']} fichas no manifesto "
                f"({i['backup_sem_ficha']} sem ficha, {i['backup_ficha_sem_membro']} fichas sem arquivo); "
                f"{i['backup_itens']} mídias novas do WhatsApp ({i['backup_audios']} áudios), "
                f"{i['backup_ja_no_drive']} já estavam no Drive, {i['backup_repetidos']} repetidas, "
                f"{i['backup_documentos']} documentos; {i['backup_miniaturas_sem_midia']} miniaturas sem mídia "
                f"({i['backup_miniaturas_itens']} viraram item); {i['backup_apps']} aplicativos no inventário"
            )
        for x in i["recusados"]:
            console.print(f"[red]Zip recusado (não confere com o cadastro): {x}[/red]")
        for x in i["avisos"]:
            console.print(f"[yellow]{x}[/yellow]")
        if i["consultas_ids"]:
            console.print(
                f"[dim]{i['consultas_ids']} consultas de capacidade do FaceTime lidas; não são comunicação e não "
                f"viram item.[/dim]"
            )


def _resumo_arquivos(r: dict) -> str:
    fora = sum(r["fora"].values())
    return (
        f"{r['incluidos']} incluídos ({r['copiados']} copiados"
        + (f", [red]{r['hash_divergente']} com hash divergente[/]" if r["hash_divergente"] else "")
        + ") · "
        f"{r['em_mensagens']} já em mensagens · {fora} fora das regras"
    )
