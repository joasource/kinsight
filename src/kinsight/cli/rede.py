"""Rede de vínculos: visões salvas, exportação para o Gephi e o i2 e IA (relacionamento e papel provável)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import typer
from rich.table import Table

from kinsight.cli.comum import CasoOpt, ConfigOpt, JsonOpt, _caso, _erro, _json, _usuario_cli, console

rede_app = typer.Typer(
    help="Rede de vínculos: visões salvas, exportação (GraphML, CSV) e IA (relacionamento, papel).",
    no_args_is_help=True,
)


@rede_app.command("visoes")
def rede_visoes(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """As visões salvas na página Rede (recorte e posição dos nós), a mais recente primeiro."""
    from kinsight.rede import visoes as rv

    _, _, _, conn = _caso(config, caso)
    vs = rv.listar(conn)
    if como_json:
        return _json(vs)
    t = Table()
    for c in ("id", "nome", "camadas", "autor", "alterada em"):
        t.add_column(c)
    for v in vs:
        t.add_row(str(v["id"]), v["nome"], str(len(v["estado"]["camadas"])), v["autor"] or "—", v["alterada_em"][:16])
    console.print(t)
    return None


@rede_app.command("exportar")
def rede_exportar(
    saida: Annotated[Path, typer.Argument(help="Pasta (o nome do arquivo é gerado) ou arquivo de destino.")],
    visao: Annotated[
        int | None, typer.Option(help="Visão salva (ver `kinsight rede visoes`); sem ela, a rede toda.")
    ] = None,
    formato: Annotated[
        Literal["graphml", "csv"], typer.Option(help="graphml (Gephi) ou csv (zip; Gephi e i2).")
    ] = "graphml",
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Exporta a rede de vínculos (o recorte de uma visão salva, ou a rede toda com as camadas padrão)."""
    from kinsight.casos import ler_config
    from kinsight.db import audit
    from kinsight.rede import saidas as rs
    from kinsight.rede import visoes as rv

    _, _, c, conn = _caso(config, caso)
    v = None
    if visao is not None:
        try:
            v = rv.obter(conn, visao)
        except rv.VisaoNaoEncontrada:
            raise _erro(f"Visão {visao} não encontrada (ver `kinsight rede visoes`).") from None
    estado = v["estado"] if v else rs.estado_padrao()
    dados, nome, _ = rs.exportar(conn, ler_config(conn, c.nome).timezone, formato, estado, caso=c.nome, visao=v)
    destino = saida / nome if saida.is_dir() else saida
    destino.write_bytes(dados)
    audit(conn, _usuario_cli(), "exportar", destino.name, f"rede de vínculos{f' · visão #{visao}' if visao else ''}")
    console.print(f"Rede exportada: {destino}")


def _no(r, valor: str) -> str:
    """O nó pelo id (``t:…``, ``e:…``) ou por parte do nome, se só uma pessoa tiver."""
    if valor in r.nos:
        return valor
    v = valor.casefold()
    achados = [n for n in r.nos.values() if n["tipo"] in ("pessoa", "titular", "citado") and v in n["label"].casefold()]
    if len(achados) == 1:
        return achados[0]["id"]
    if not achados:
        raise _erro(f"Nenhuma pessoa da rede com “{valor}” no nome.")
    lista = "; ".join(f"{n['label']} ({n['id']})" for n in achados[:8])
    raise _erro(f"Mais de uma pessoa com “{valor}”: {lista}. Use o id do nó.")


@rede_app.command("relacao")
def rede_relacao(
    a: Annotated[str, typer.Argument(help="Pessoa A: id do nó (t:…, e:…) ou parte do nome.")],
    b: Annotated[str, typer.Argument(help="Pessoa B.")],
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM (padrão: o do caso).")] = None,
    refazer: Annotated[bool, typer.Option("--refazer", help="Gerar de novo mesmo sem mudança.")] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Só mostra o material e as chamadas previstas.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """IA: descreve o relacionamento de duas pessoas (sugestão; confirme ou descarte na página Rede)."""
    _ia_rede(config, caso, perfil, refazer, simular, pares=[(a, b)])


@rede_app.command("papel")
def rede_papel(
    no: Annotated[str, typer.Argument(help="Pessoa: id do nó (t:…, e:…) ou parte do nome.")],
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM (padrão: o do caso).")] = None,
    refazer: Annotated[bool, typer.Option("--refazer", help="Gerar de novo mesmo sem mudança.")] = False,
    simular: Annotated[
        bool, typer.Option("--simular", help="Só mostra as evidências e as chamadas previstas.")
    ] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """IA: sugere o papel provável de uma pessoa a partir dos relacionamentos, dossiês e fatos."""
    _ia_rede(config, caso, perfil, refazer, simular, nos=[no])


def _ia_rede(config, caso, perfil, refazer: bool, simular: bool, pares=(), nos=()) -> None:
    from kinsight.casos import ler_config
    from kinsight.cli.comum import _rodar
    from kinsight.rede import ia as ri
    from kinsight.tarefas.base import operacao

    _, _, c, conn = _caso(config, caso)
    cc = ler_config(conn, c.nome)
    r = ri.montar_rede(conn, cc.timezone)
    pares = [f"{_no(r, a)}|{_no(r, b)}" for a, b in pares]
    nos = [_no(r, x) for x in nos]
    params = {"perfil": perfil, "pares": pares, "nos": nos, "refazer": refazer}
    if simular:
        op = operacao("rede_ia")
        try:
            p = op.prever(op.Params.model_validate(params), conn, cc)
        except ValueError as e:
            raise _erro(str(e)) from e
        console.print(
            f"{p['pares']} par(es) · {p['itens']} itens a ler ({p['amostras']} como amostra, {p['sem_material']} sem "
            f"material) · {p['chamadas_relacao']} chamada(s) para relacionamentos · {p['chamadas_papel']} para papéis "
            f"(~{max(1, p['segundos'] // 60)} min){' · perfil REMOTO' if p['remoto'] else ''}"
        )
        return
    conn.close()
    res = _rodar(config, caso, "rede_ia", params)
    _, _, _, conn = _caso(config, caso)
    for x in pares:
        a, b = x.split("|")
        v = ri.ver_relacao(conn, r, a, b)
        if v["relacao"]:
            _mostrar_relacao(v)
    for no in nos:
        v = ri.ver_papel(conn, r, no)
        if v["papel"]:
            _mostrar_papel(v)
    if res.get("falhas"):
        console.print(f"[yellow]{len(res['falhas'])} falha(s) na IA; rode de novo para completar.[/]")


def _mostrar_relacao(v: dict) -> None:
    from kinsight.rede import ia as ri

    c = v["relacao"]["conteudo"]
    console.print(f"\n[bold]{v['rotulos']['a']} – {v['rotulos']['b']}[/] · {c['periodo']} · sugestão da IA")
    for n in c["natureza"]:
        console.print(f"  [cyan]{ri.NATUREZAS.get(n['tipo'], n['tipo'])}[/]: {n['texto']} {_ids(n)}")
    for s, titulo in (
        ("sintese", "Síntese"),
        ("marcos", "Marcos"),
        ("assuntos", "Assuntos"),
        ("pontos_atencao", "Atenção"),
    ):
        if c[s]:
            console.print(f"  [bold]{titulo}[/]")
            for e in c[s]:
                console.print(f"   - {(e.get('data') or '') + ' ' if s == 'marcos' else ''}{e['texto']} {_ids(e)}")


def _mostrar_papel(v: dict) -> None:
    from kinsight.rede import ia as ri

    c = v["papel"]["conteudo"]
    console.print(f"\n[bold]{v['rotulo']}[/] · papel provável (sugestão da IA)")
    for k in c["candidatos"]:
        console.print(f"  [cyan]{ri.PAPEIS.get(k['papel'], k['papel'])}[/] ({k['confianca']}): {k['detalhe']}")
        console.print(f"   {k['justificativa']} [evidências {', '.join(map(str, k['evidencias'])) or 'nenhuma'}]")
        if k["contradiz"]:
            console.print(f"   [yellow]Contradiz:[/] {k['contradiz']}")


def _ids(e: dict) -> str:
    if e.get("sem_fonte"):
        return "[red](sem item de apoio)[/]"
    return "[dim](itens " + ", ".join(f"#{i}" for i in e["itens"][:6]) + ("…" if len(e["itens"]) > 6 else "") + ")[/]"


@rede_app.command("ia")
def rede_ia_lista(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Os relacionamentos e papéis já sugeridos pela IA, com o estado e se ficaram desatualizados."""
    from kinsight.casos import ler_config
    from kinsight.rede import ia as ri

    _, _, c, conn = _caso(config, caso)
    lista = ri.listar(conn, ler_config(conn, c.nome).timezone)
    if como_json:
        return _json(lista)
    t = Table(title="Relacionamentos")
    for col in ("A", "B", "natureza", "estado", "gerado em", ""):
        t.add_column(col)
    for x in lista["relacoes"]:
        nat = ", ".join(ri.NATUREZAS.get(n, n) for n in x["natureza"])
        t.add_row(
            x["rotulos"]["a"],
            x["rotulos"]["b"],
            nat,
            x["estado"],
            x["gerado_em"][:16],
            "desatualizado" if x["desatualizado"] else "",
        )
    console.print(t)
    t = Table(title="Papéis")
    for col in ("pessoa", "papel", "confiança", "estado", "gerado em", ""):
        t.add_column(col)
    for x in lista["papeis"]:
        t.add_row(
            x["rotulo"],
            ri.PAPEIS.get(x["papel"] or "", "—"),
            x["confianca"] or "—",
            x["estado"],
            x["gerado_em"][:16],
            "desatualizado" if x["desatualizado"] else "",
        )
    console.print(t)
    return None
