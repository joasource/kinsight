"""``kinsight fontes google``, ``google-dados`` e ``acessos``."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _caso,
    _json,
    _rodar,
    console,
)

from .fontes import fontes_app


@fontes_app.command("google-dados")
def fontes_google_dados(
    fonte: Annotated[int | None, typer.Option("--fonte", help="Fonte do retorno do Google (padrão: todas).")] = None,
    sem_gmail: Annotated[bool, typer.Option("--sem-gmail", help="Não ler os e-mails.")] = False,
    sem_drive: Annotated[bool, typer.Option("--sem-drive", help="Não ler o Drive.")] = False,
    sem_backup: Annotated[bool, typer.Option("--sem-backup", help="Não ler os backups de celular.")] = False,
    sem_atividade: Annotated[bool, typer.Option("--sem-atividade", help="Não ler a Minha Atividade.")] = False,
    sem_fotos: Annotated[bool, typer.Option("--sem-fotos", help="Não ler o Google Fotos.")] = False,
    calcular_hashes: Annotated[
        bool,
        typer.Option(
            "--calcular-hashes/--sem-calcular-hashes",
            help="Calcular também o MD5 na mesma passada da leitura dos zips.",
        ),
    ] = True,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Lê conta, aparelhos, acessos, agenda, Gmail, Drive, backups, Minha Atividade e Fotos das fontes do Google."""
    r = _rodar(
        config,
        caso,
        "ler_dados_google",
        {
            "fonte_id": fonte,
            "gmail": not sem_gmail,
            "drive": not sem_drive,
            "backup": not sem_backup,
            "atividade": not sem_atividade,
            "fotos": not sem_fotos,
            "calcular_hashes": calcular_hashes,
        },
    )
    t = Table(title="Dados do retorno do Google")
    for col in (
        "Fonte",
        "Aparelhos",
        "Acessos",
        "Novos",
        "Eventos",
        "E-mails novos",
        "Arquivos do Drive",
        "Mídias do backup",
        "Atividades novas",
        "Fotos novas",
        "Não lidos",
    ):
        t.add_column(col)
    for f in r["fontes"]:
        d = f["dados"]
        t.add_row(
            f"#{f['fonte_id']}",
            *(str(d[k]) for k in ("aparelhos", "acessos", "acessos_novos", "eventos")),
            str((d.get("gmail") or {}).get("emails", "—")),
            str((d.get("drive") or {}).get("arquivos", "—")),
            str((d.get("backup") or {}).get("midias", "—")),
            str((d.get("atividade") or {}).get("novas", "—")),
            str((d.get("fotos") or {}).get("midias", "—")),
            str(
                len(d["recusados"])
                + sum(
                    len((d.get(k) or {}).get("recusados") or [])
                    for k in ("gmail", "drive", "backup", "atividade", "fotos")
                )
            ),
        )
    console.print(t)


@fontes_app.command("acessos")
def fontes_acessos(
    fonte: Annotated[int, typer.Argument(help="Fonte do retorno do Google.")],
    ip: Annotated[str | None, typer.Option("--ip", help="Só este IP (termine em * para o começo).")] = None,
    xlsx: Annotated[Path | None, typer.Option("--xlsx", help="Grava a planilha neste arquivo.")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Acessos à conta Google (data, tipo, IP e aparelho). O Google não informa a porta lógica."""
    from zoneinfo import ZoneInfo

    from kinsight.casos import ler_config
    from kinsight.ingest.google import acessos

    _, _, c, conn = _caso(config, caso)
    tz = ZoneInfo(ler_config(conn, c.nome).timezone)
    if xlsx:
        n = acessos.gravar_xlsx(conn, tz, xlsx, fonte=fonte, ip=ip)
        console.print(f"{n} acessos gravados em {xlsx}")
        return None
    total, linhas = acessos.listar(conn, tz, fonte=fonte, ip=ip)
    if como_json:
        return _json(linhas)
    t = Table(title=f"Acessos da fonte #{fonte}: {total}")
    for col in ("Data e hora", "Tipo", "IP", "Aparelho", "Programa"):
        t.add_column(col)
    for x in linhas:
        t.add_row(x["ts_local"], acessos.TIPOS[x["tipo"]], x["ip"], x["aparelho"] or "—", x["agente"] or "—")
    console.print(t)
    console.print(f"[yellow]{acessos.AVISO}[/yellow]")


@fontes_app.command("google")
def fontes_google(
    pasta: Annotated[Path, typer.Argument(help="Pasta com os zips do Google e o PDF 'Valores de Hash'.")],
    conta: Annotated[
        list[str] | None, typer.Option("--conta", help="E-mail a importar (repita). Padrão: todos.")
    ] = None,
    rotulo: Annotated[str | None, typer.Option("--rotulo", help="Prefixo do rótulo de cada fonte.")] = None,
    fotos: Annotated[str, typer.Option("--fotos", help="Google Fotos: agora ou depois.")] = "agora",
    backup: Annotated[str, typer.Option("--backup", help="Backups de celular: agora ou depois.")] = "agora",
    demais: Annotated[
        str, typer.Option("--demais", help="E-mail, Drive, atividade, conta…: agora ou depois.")
    ] = "agora",
    reconferir: Annotated[bool, typer.Option("--reconferir", help="Relê o que já foi conferido e compara.")] = False,
    calcular_hashes: Annotated[
        bool,
        typer.Option(
            "--calcular-hashes/--sem-calcular-hashes",
            help="Calcular também o MD5 na mesma passada da leitura dos zips.",
        ),
    ] = True,
    prever: Annotated[bool, typer.Option("--prever", help="Só o inventário; nada é gravado.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Cadastra o retorno telemático do Google como fonte, uma por conta, sem extrair nada: confere os hashes e
    prepara o índice de acesso."""
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    params = {
        "pasta": str(pasta.resolve()),
        "contas": conta or [],
        "rotulo": rotulo,
        "fotos": fotos,
        "backup": backup,
        "demais": demais,
        "reconferir": reconferir,
        "calcular_hashes": calcular_hashes,
    }
    if prever:
        _, _, c, conn = _caso(config, caso)
        op = operacao("importar_google")
        with console.status("Lendo o diretório dos zips…"):
            r = op.prever(op.Params.model_validate(params), conn, ler_config(conn, c.nome))
        if como_json:
            return _json(r)
        t = Table(title=f"Retorno do Google · {r['externos']} zips · {r['tamanho'] / 1e9:.1f} GB")
        for col in ("Conta", "Arquivos", "Tamanho", "Produtos com registros"):
            t.add_column(col)
        for a in r["contas"]:
            t.add_row(
                a["email"],
                str(a["arquivos"]),
                f"{a['tamanho'] / 1e9:.2f} GB",
                ", ".join(p["rotulo"] for p in a["produtos"] if p["vazios"] < p["arquivos"]),
            )
        console.print(t)
        for g in r["grupos"]:
            console.print(f"{g['rotulo']}: {g['arquivos']} arquivos, {g['tamanho'] / 1e9:.1f} GB · {g['escolha']}")
        e = r["estimativa"]
        console.print(
            f"A ler: {r['estimativa_zips']} zips, {e['bytes_a_ler'] / 1e9:.1f} GB"
            + (f" (~{e['segundos'] // 60} min)" if e["segundos"] else "")
            + f". Índice de acesso: ~{e['espaco_extra_bytes'] / 1e9:.2f} GB na pasta do caso."
        )
        for av in r["avisos"]:
            console.print(f"[yellow]{av}[/yellow]")
        return None
    r = _rodar(config, caso, "importar_google", params)
    if como_json:
        return _json(r)
    t = Table(title="Retorno do Google")
    for col in ("Fonte", "Conta", "Arquivos", "Conferidos", "Iguais ao PDF", "Para depois"):
        t.add_column(col)
    for f in r["fontes"]:
        t.add_row(
            f"#{f['fonte_id']}",
            f["email"],
            str(f["arquivos"]),
            str(f["conferidos"]),
            str(f["com_hash_google"]),
            str(f["adiados"]),
        )
    console.print(t)
    for x in r["divergentes"]:
        console.print(f"[red]Divergente (nada é lido dele): {x}[/red]")
    for x in r["ausentes"] + r["ilegiveis"]:
        console.print(f"[yellow]{x}[/yellow]")
