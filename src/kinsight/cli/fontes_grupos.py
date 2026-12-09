"""``kinsight fontes apple-itens`` e ``grupo`` (zips grandes importados depois ou movidos)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    _caso,
    _rodar,
    console,
)

from .fontes import _mostrar_itens_apple, fontes_app


@fontes_app.command("apple-itens")
def fontes_apple_itens(
    fonte: Annotated[int | None, typer.Option("--fonte", help="Fonte do retorno da Apple (padrão: todas).")] = None,
    sem_fotos: Annotated[bool, typer.Option("--sem-fotos", help="Não relê a fototeca do iCloud.")] = False,
    sem_drive: Annotated[bool, typer.Option("--sem-drive", help="Não relê os arquivos do iCloud Drive.")] = False,
    sem_whatsapp: Annotated[
        bool, typer.Option("--sem-whatsapp", help="Não relê as mídias do backup do WhatsApp.")
    ] = False,
    sem_miniaturas: Annotated[
        bool, typer.Option("--sem-miniaturas", help="Miniatura sem a mídia no backup não vira item.")
    ] = False,
    sem_backup: Annotated[
        bool, typer.Option("--sem-backup", help="Não relê o backup do aparelho no iCloud (BACKUP).")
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
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Relê e-mails, notas, calendário, contatos e FaceTime dos zips já cadastrados (sem refazer o SHA-256 de tudo)."""
    r = _rodar(
        config,
        caso,
        "ler_itens_apple",
        {
            "fonte_id": fonte,
            "fotos": not sem_fotos,
            "drive": not sem_drive,
            "whatsapp": not sem_whatsapp,
            "miniaturas": not sem_miniaturas,
            "backup": not sem_backup,
            "backup_documentos": not sem_backup_documentos,
            "backup_miniaturas": backup_miniaturas,
            "telefone_whatsapp": telefone_whatsapp,
        },
    )
    _mostrar_itens_apple([(f"#{f['fonte_id']}", f["itens"]) for f in r["fontes"]])
    return None


grupo_app = typer.Typer(
    help="Grupos do retorno da Apple e do Google: importar depois e trocar de lugar.", no_args_is_help=True
)


fontes_app.add_typer(grupo_app, name="grupo")


def _previa_grupo(config, caso, nome: str, params: dict) -> dict:
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    _, _, c, conn = _caso(config, caso)
    op = operacao(nome)
    p = op.Params.model_validate(params)
    return op.prever(p, conn, ler_config(conn, c.nome))


@grupo_app.command("importar")
def grupo_importar(
    fonte: Annotated[int, typer.Argument(help="Número da fonte do retorno da Apple ou do Google.")],
    grupo: Annotated[str, typer.Argument(help="fotos, backup ou demais.")],
    pasta: Annotated[Path | None, typer.Option("--pasta", help="Onde estão os zips (padrão: a última usada).")] = None,
    telefone_whatsapp: Annotated[str | None, typer.Option("--telefone-whatsapp")] = None,
    prever: Annotated[bool, typer.Option("--prever", help="Só mostra o que seria lido.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Importa as fotos, o backup ou os demais dados que ficaram para depois, da mesma pasta ou de outra."""
    params = {
        "fonte_id": fonte,
        "grupo": grupo,
        "pasta": str(pasta.resolve()) if pasta else None,
        "telefone_whatsapp": telefone_whatsapp,
    }
    _, _, _, conn = _caso(config, caso)
    linha = conn.execute("SELECT tipo FROM fontes WHERE id = ?", (fonte,)).fetchone()
    operacao_ = "importar_grupo_apple"
    if linha and linha[0] == "google_telematico":
        operacao_ = "importar_grupo_google"
        params.pop("telefone_whatsapp")
    if prever:
        r = _previa_grupo(config, caso, operacao_, params)
        for z in r["zips"]:
            console.print(f"{z['situacao']:11} {z['tamanho'] / 1e9:8.2f} GB  {z['nome']}")
        console.print(f"{r['pasta']}: {r['tamanho'] / 1e9:.2f} GB a ler. Espaço extra em disco: nenhum.")
        for av in r["avisos"]:
            console.print(f"[yellow]{av}[/yellow]")
        return None
    r = _rodar(config, caso, operacao_, params)
    console.print(f"{r['zips']} zips lidos de {r['pasta']} · estado: {r['estado']}")
    if r["itens"]:
        _mostrar_itens_apple([(f"#{r['fonte_id']}", r["itens"])])
    return None


@grupo_app.command("mover")
def grupo_mover(
    fonte: Annotated[int, typer.Argument(help="Número da fonte.")],
    grupo: Annotated[str, typer.Argument(help="fotos ou backup.")],
    destino: Annotated[Path, typer.Argument(help="Pasta de destino (precisa existir).")],
    apagar_origem: Annotated[
        bool, typer.Option("--apagar-origem", help="Apaga os zips da origem depois de todos conferidos.")
    ] = False,
    prever: Annotated[bool, typer.Option("--prever", help="Só mostra o que seria copiado.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Copia os zips para outra pasta, com SHA-256 conferido, e passa o caso a lê-los de lá."""
    params = {"fonte_id": fonte, "grupo": grupo, "destino": str(destino.resolve()), "apagar_origem": apagar_origem}
    if prever:
        r = _previa_grupo(config, caso, "mover_grupo", params)
        console.print(
            f"{len(r['zips'])} zips, {r['tamanho'] / 1e9:.2f} GB; livre no destino: {r['livre'] / 1e9:.1f} GB."
        )
        for x in r["problemas"]:
            console.print(f"[red]{x}[/red]")
        return None
    r = _rodar(config, caso, "mover_grupo", params)
    console.print(f"{r['zips']} zips movidos para {r['destino']}; {r['apagados']} apagados da origem.")
    for av in r["avisos"]:
        console.print(f"[yellow]{av}[/yellow]")
    return None
