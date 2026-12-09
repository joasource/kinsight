"""Central de processamento."""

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
    console,
)

processamento_app = typer.Typer(
    help="Central de processamento: o que falta em cada etapa do caso.", no_args_is_help=True
)


@processamento_app.command("situacao")
def processamento_situacao(
    conversa: Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível).")] = None,
    fonte: Annotated[
        int | None, typer.Option(help="Só os itens desta fonte (número em kinsight fontes listar).")
    ] = None,
    ids: Annotated[bool, typer.Option("--ids", help="Lista os IDs que faltam e o comando que os processa.")] = False,
    etapa: Annotated[
        str | None, typer.Option(help="Só esta etapa nos IDs: transcricao, midia, descricao, classificacao ou sintese.")
    ] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Feito, pendente e desatualizado em cada etapa (como a Central de processamento da interface)."""
    from kinsight.processamento import situacao

    etapas = ("transcricao", "midia", "descricao", "classificacao", "sintese")
    if etapa and etapa not in etapas:
        raise _erro(f"Etapa inválida: {etapa} (use {', '.join(etapas)}).")
    cfg, _, c, conn = _caso(config, caso)
    if fonte is not None and not conn.execute("SELECT 1 FROM fontes WHERE id = ?", (fonte,)).fetchone():
        raise _erro(f"Fonte #{fonte} não existe neste caso (veja kinsight fontes listar).")
    s = situacao(conn, cfg, conversas=conversa or None, fontes=None if fonte is None else [fonte], ids=ids or como_json)
    if como_json:
        for e in etapas:  # a lista de todos os elegíveis só serve para refazer (Central na interface)
            s[e].pop("todos", None)
            s[e].pop("todas_ids", None)
        _json(s)
        return
    tr, mi, de, cl, si = (s[e] for e in etapas)
    t = Table(
        title=f"Central de processamento · {c.nome}"
        + (f" · conversa(s) {', '.join(map(str, conversa))}" if conversa else "")
        + (f" · fonte #{fonte}" if fonte is not None else "")
    )
    for col in ("Etapa", "Feitos", "Faltam", "Observação"):
        t.add_column(col, justify="right" if col in ("Feitos", "Faltam") else "left")
    linhas = [
        (
            "Transcrição dos áudios",
            tr["com_texto"],
            tr["com_texto"] + tr["pendentes"],
            tr["pendentes"],
            f"{tr['sem_arquivo']} sem arquivo · {tr['duvidosas']} de baixa confiança"
            + (f" · {tr['nao_adotadas']} não adotadas" if tr["nao_adotadas"] else ""),
        ),
        (
            "Texto das mídias",
            mi["com_arquivo"] - mi["pendentes"],
            mi["com_arquivo"],
            mi["pendentes"],
            f"{mi['falhas']} com falha (tentados de novo a cada rodada)" if mi.get("falhas") else "",
        ),
        (
            "Descrição por IA",
            de["feitos"],
            de["feitos"] + de["pendentes"],
            de["pendentes"],
            "imagens e vídeos"
            + (f" · {de['falhas']} com falha (tentados de novo a cada rodada)" if de.get("falhas") else ""),
        ),
        (
            "Classificação (IA)",
            cl["classificados"] - cl["desatualizados"],
            cl["classificaveis"],
            cl["pendentes"] + cl["desatualizados"],
            f"{cl['pendentes']} não classificados · {cl['desatualizados']} desatualizados",
        ),
    ]
    if "busca" in s:
        b, v = s["busca"], s["vozes"]
        linhas += [
            (
                "Busca por significado",
                b["indexados"],
                b["com_transcricao"],
                b["pendentes"],
                "parâmetros mudaram: reindexar" if b.get("parametros_mudaram") else "",
            ),
            ("Vozes", v["feitos"], v["com_arquivo"], v["pendentes"], ""),
        ]
        if i := s.get("identificadores"):
            linhas.append(
                (
                    "Identificadores citados",
                    i["lidos"],
                    i["com_texto"],
                    i["pendentes"],
                    f"{i['ocorrencias']} ocorrências" if i.get("ocorrencias") is not None else "",
                )
            )
    linhas.append(
        (
            "Síntese (dossiês)",
            si["feitos"] - si["desatualizados"],
            si["conversas"],
            si["pendentes"] + si["desatualizados"],
            f"{si['pendentes']} sem dossiê · {si['desatualizados']} desatualizados",
        )
    )
    for nome, feitos, total, faltam, obs in linhas:
        t.add_row(
            nome,
            f"{feitos:,}/{total:,}".replace(",", "."),
            f"[bold]{faltam:,}[/bold]".replace(",", ".") if faltam else "0",
            obs,
        )
    console.print(t)
    if s.get("por_fonte"):
        _tabela_por_fonte(s["por_fonte"])
    if not ids:
        console.print(
            "[dim]--ids lista os itens que faltam e o comando que os processa; na interface: "
            'Processamento → Central ("ver itens").[/dim]'
        )
        return

    def opcoes(flag: str, xs: list[int]) -> str:
        return " ".join(f"{flag} {x}" for x in xs)

    blocos = [
        ("transcricao", "Transcrição: itens (áudios) sem texto", tr["ids"], None),
        ("midia", "Texto das mídias: itens", mi["ids"], f"kinsight midia extrair {opcoes('--anexo', mi['anexos'])}"),
        (
            "descricao",
            "Descrição por IA: itens",
            de["ids"],
            f"kinsight midia extrair --visao {opcoes('--anexo', de['anexos'])}",
        ),
        (
            "classificacao",
            "Classificação: itens não classificados ou desatualizados",
            cl["ids"],
            f"kinsight analisar {opcoes('--item', cl['ids'])}",
        ),
        (
            "sintese",
            "Síntese: conversas sem dossiê ou desatualizado",
            si["conversas_ids"],
            f"kinsight sintetizar {opcoes('--conversa', si['conversas_ids'])}",
        ),
    ]
    for chave, titulo, xs, cmd in blocos:
        if (etapa and chave != etapa) or not xs:
            continue
        console.print(f"\n[bold]{titulo}[/bold] ({len(xs)}):")
        console.print(", ".join(map(str, xs)), soft_wrap=True, highlight=False)
        if cmd and len(xs) <= 200:
            console.print(f"[dim]Para processar:[/dim] {cmd}", soft_wrap=True, highlight=False)
        elif cmd:
            console.print(
                "[dim]Muitos itens para uma linha de comando: use o botão da etapa na Central "
                "(Processamento) ou kinsight processamento situacao --json.[/dim]"
            )


def _faltam(e: dict) -> int:
    return e.get("pendentes", 0) + e.get("desatualizados", 0)


def _tabela_por_fonte(fontes: list[dict]) -> None:
    """O que falta em cada etapa, fonte a fonte (caso com mais de uma fonte ativa)."""
    t = Table(title="Faltam, por fonte")
    t.add_column("Fonte")
    cols = [
        ("transcricao", "Transcrição"),
        ("midia", "Mídias"),
        ("descricao", "Descrição"),
        ("classificacao", "Classificação"),
        ("busca", "Busca"),
        ("vozes", "Vozes"),
        ("sintese", "Síntese"),
    ]
    for _, nome in cols:
        t.add_column(nome, justify="right")
    for f in fontes:
        valores = [_faltam(f[k]) if k in f else None for k, _ in cols]
        t.add_row(
            f"#{f['fonte_id']} {f['rotulo'] or ''}".strip(),
            *("—" if v is None else f"[bold]{v:,}[/bold]".replace(",", ".") if v else "0" for v in valores),
        )
    console.print(t)
    console.print("[dim]--fonte N mostra (e --ids lista) só os itens de uma fonte.[/dim]")
