"""``kinsight fontes apple``."""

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

from .fontes import _mostrar_itens_apple, fontes_app


@fontes_app.command("apple")
def fontes_apple(
    pasta: Annotated[Path, typer.Argument(help="Pasta com os zips do retorno da Apple.", exists=True, file_okay=False)],
    alvo: Annotated[
        list[str] | None, typer.Option("--alvo", help="Alvo (prefixo numérico) a importar; repita para vários.")
    ] = None,
    rotulo: Annotated[str | None, typer.Option(help='Prefixo do rótulo das fontes (ex.: "Apreensão 1").')] = None,
    reconferir: Annotated[
        bool, typer.Option("--reconferir", help="Relê os zips já cadastrados e compara o SHA-256.")
    ] = False,
    sem_itens: Annotated[
        bool, typer.Option("--sem-itens", help="Só cadastra os zips; e-mails, notas etc. ficam para `apple-itens`.")
    ] = False,
    sem_fotos: Annotated[
        bool, typer.Option("--sem-fotos", help="Não lê a fototeca do iCloud (dezenas de GB); o resto é lido.")
    ] = False,
    sem_drive: Annotated[bool, typer.Option("--sem-drive", help="Não lê os arquivos do iCloud Drive.")] = False,
    sem_whatsapp: Annotated[
        bool, typer.Option("--sem-whatsapp", help="Não lê as mídias do backup do WhatsApp no Drive.")
    ] = False,
    sem_miniaturas: Annotated[
        bool, typer.Option("--sem-miniaturas", help="Miniatura sem a mídia no backup não vira item.")
    ] = False,
    sem_backup: Annotated[
        bool, typer.Option("--sem-backup", help="Não lê o backup do aparelho no iCloud (BACKUP).")
    ] = False,
    sem_backup_documentos: Annotated[
        bool, typer.Option("--sem-backup-documentos", help="Do backup, só as mídias do WhatsApp (sem documentos).")
    ] = False,
    backup_miniaturas: Annotated[
        bool, typer.Option("--backup-miniaturas", help="Miniatura do backup sem mídia em lugar nenhum vira item.")
    ] = False,
    telefone_whatsapp: Annotated[
        str | None,
        typer.Option("--telefone-whatsapp", help="Telefone da conta do WhatsApp do backup (padrão: o do Drive)."),
    ] = None,
    fotos: Annotated[str, typer.Option("--fotos", help="Fotos e vídeos: agora ou depois.")] = "agora",
    backup: Annotated[str, typer.Option("--backup", help="Backup do aparelho: agora ou depois.")] = "agora",
    demais: Annotated[
        str, typer.Option("--demais", help="Demais dados (e-mails, Drive, WhatsApp…): agora ou depois.")
    ] = "agora",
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
    """Cadastra os zips do retorno telemático da Apple (iCloud) como fonte, uma por alvo, sem extrair nada, e lê
    e-mails, notas, calendário, contatos e convites do FaceTime."""
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    params = {
        "pasta": str(pasta.resolve()),
        "alvos": alvo or [],
        "rotulo": rotulo,
        "reconferir": reconferir,
        "itens": not sem_itens,
        "fotos": "depois" if sem_fotos else fotos,
        "drive": not sem_drive,
        "whatsapp": not sem_whatsapp,
        "miniaturas": not sem_miniaturas,
        "backup": "depois" if sem_backup else backup,
        "demais": demais,
        "backup_documentos": not sem_backup_documentos,
        "backup_miniaturas": backup_miniaturas,
        "telefone_whatsapp": telefone_whatsapp,
        "calcular_hashes": calcular_hashes,
    }
    if prever:
        _, _, c, conn = _caso(config, caso)
        op = operacao("importar_apple")
        with console.status("Lendo o diretório dos zips…"):
            r = op.prever(op.Params.model_validate(params), conn, ler_config(conn, c.nome))
        if como_json:
            return _json(r)
        for a in r["alvos"]:
            cta = a["conta"] or {}
            t = Table(
                title=f"Alvo {a['alvo']} · {cta.get('apple_id') or 'Apple ID não identificado'}"
                + (f" · fonte #{a['fonte_existente']} já no caso" if a["fonte_existente"] else ""),
            )
            for col in ("Categoria", "Zips", "Membros", "Tamanho", "Mais comuns"):
                t.add_column(col)
            for c in a["categorias"]:
                t.add_row(
                    f"{c['rotulo']} ({c['categoria']})",
                    str(c["zips"]),
                    str(c["membros"]),
                    f"{c['tamanho'] / 1e9:.2f} GB",
                    ", ".join(f"{e['extensao']}: {e['n']}" for e in c["extensoes"][:3]),
                )
            console.print(t)
            for g in a["grupos"]:
                console.print(
                    f"{g['rotulo']}: {g['zips']} zips, {g['tamanho'] / 1e9:.2f} GB · importar {g['escolha']}"
                    if g["zips"]
                    else f"{g['rotulo']}: nenhum zip nesta pasta"
                )
            for av in a["avisos"]:
                console.print(f"[yellow]{av}[/yellow]")
        e = r["estimativa"]
        console.print(
            f"{r['zips']} zips · {r['membros']} membros · {r['tamanho'] / 1e9:.1f} GB. SHA-256 a calcular: "
            f"{e['bytes_a_ler'] / 1e9:.1f} GB"
            + (f" (~{e['segundos'] // 60} min a {e['vazao_bps'] / 1e6:.0f} MB/s)" if e["segundos"] else "")
            + ". Espaço extra em disco: nenhum."
        )
        for x in r["ignorados"]:
            console.print(f"[dim]Fora do padrão de nome, ignorado: {x}[/dim]")
        for av in r["avisos"]:
            console.print(f"[yellow]{av}[/yellow]")
        return None
    r = _rodar(config, caso, "importar_apple", params)
    t = Table(title="Retorno da Apple")
    for col in ("Fonte", "Alvo", "Apple ID", "Zips", "Novos", "Mantidos", "Reconferidos"):
        t.add_column(col)
    for f in r["fontes"]:
        t.add_row(
            f"#{f['fonte_id']}",
            f["alvo"],
            f["apple_id"] or "—",
            str(f["zips"]),
            str(f["novos"]),
            str(f["mantidos"]),
            str(f["reconferidos"]),
        )
    console.print(t)
    for x in r["divergentes"]:
        console.print(f"[red]Divergente (nada foi sobrescrito): {x}[/red]")
    for x in r["ausentes"]:
        console.print(f"[yellow]Cadastrado e ausente da pasta: {x}[/yellow]")
    for x in r["ilegiveis"]:
        console.print(f"[yellow]Zip ilegível, não cadastrado: {x}[/yellow]")
    _mostrar_itens_apple([(f"#{f['fonte_id']}", f["itens"]) for f in r["fontes"] if f["itens"]])
    return None
