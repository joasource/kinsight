"""Pacote de markdown do caso para outra IA generativa: prévia, geração, pacotes e modelos salvos."""

from __future__ import annotations

from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import CasoOpt, ConfigOpt, JsonOpt, _caso, _erro, _json, _rodar, console

markdown_app = typer.Typer(
    help="Pacote de markdown do caso para outra IA generativa (conversas, transcrições, texto de imagens…).",
    no_args_is_help=True,
)

# As opções de seleção (nomes dos parâmetros dos comandos); o resto de ``locals()`` não é seleção.
_OPCOES = [
    *("conversa", "conta", "fonte", "tipo_conversa", "participante", "de", "ate", "tipo", "acervo", "conteudo"),
    *("recorte", "marcador", "relevancia_min", "apagados", "encaminhadas", "duplicatas", "atividade_completa"),
    *("resumo_ia", "max_tokens", "dividir_por", "destino"),
]


def _selecao(locais: dict) -> dict:
    return _dados(**{k: locais[k] for k in _OPCOES})


def _montar(conn, modelo: str | None, dados: dict) -> dict:
    """Parâmetros da operação: o modelo salvo (se pedido) e, por cima, só o que foi dado na linha de comando."""
    from kinsight.export import markdown as md

    base: dict = {}
    if modelo:
        achado = next((m for m in md.listar_modelos(conn) if m["nome"] == modelo), None)
        if achado is None:
            raise _erro(f"Modelo não encontrado: {modelo}. Veja `kinsight markdown modelos`.")
        base = dict(achado["parametros"])
    for k, v in dados.items():
        if v is None or v == []:
            continue
        base[k] = None if (k == "max_tokens_arquivo" and v == 0) else v
    return base


def _dados(**kw) -> dict:
    mapa = {"conversa": "conversas", "conta": "contas", "fonte": "fontes", "participante": "participantes"}
    mapa |= {"tipo": "tipos_item", "acervo": "acervos", "marcador": "marcadores", "max_tokens": "max_tokens_arquivo"}
    return {mapa.get(k, k): v for k, v in kw.items()}


ConversaOpt = Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível; ids).")]
ContaOpt = Annotated[list[int] | None, typer.Option(help="Só estas contas (repetível; ids).")]
FonteOpt = Annotated[list[int] | None, typer.Option(help="Só estas fontes/extrações (repetível; ids).")]
TipoConversaOpt = Annotated[str | None, typer.Option(help="todas | individual | grupo.")]
ParticipanteOpt = Annotated[list[str] | None, typer.Option(help="Só conversas com este participante ('titular').")]
DeOpt = Annotated[str | None, typer.Option(help="A partir desta data (AAAA-MM-DD, fuso do caso).")]
AteOpt = Annotated[str | None, typer.Option(help="Até esta data (AAAA-MM-DD, inclusive).")]
TipoOpt = Annotated[list[str] | None, typer.Option(help="Só este tipo de item (repetível: audio, texto, imagem…).")]
AcervoOpt = Annotated[list[str] | None, typer.Option(help="Acervo a incluir (repetível: emails, arquivos, fotos…).")]
ConteudoOpt = Annotated[
    list[str] | None,
    typer.Option(help="Conteúdo de cada item (repetível: texto, transcricao, ocr, pdf, fala, descricao)."),
]
RecorteOpt = Annotated[str | None, typer.Option(help="tudo | marcados | relevancia | fatos_confirmados.")]
MarcadorOpt = Annotated[list[str] | None, typer.Option(help="Marcador (com --recorte marcados; repetível).")]
RelevanciaOpt = Annotated[int | None, typer.Option(min=0, max=3, help="Relevância mínima (com --recorte relevancia).")]
MaxTokensOpt = Annotated[int | None, typer.Option(min=0, help="Tokens por arquivo (estimativa); 0 = sem limite.")]
DividirOpt = Annotated[str | None, typer.Option(help="conversa | mes.")]
DestinoOpt = Annotated[str | None, typer.Option(help="arquivo | ia_local | ia_externa (externa exige autorização).")]
ModeloOpt = Annotated[str | None, typer.Option(help="Parte de um modelo salvo (ver `modelos`); as opções vencem.")]


@markdown_app.command("previa")
def previa(
    modelo: ModeloOpt = None,
    conversa: ConversaOpt = None,
    conta: ContaOpt = None,
    fonte: FonteOpt = None,
    tipo_conversa: TipoConversaOpt = None,
    participante: ParticipanteOpt = None,
    de: DeOpt = None,
    ate: AteOpt = None,
    tipo: TipoOpt = None,
    acervo: AcervoOpt = None,
    conteudo: ConteudoOpt = None,
    recorte: RecorteOpt = None,
    marcador: MarcadorOpt = None,
    relevancia_min: RelevanciaOpt = None,
    apagados: Annotated[bool | None, typer.Option("--apagados/--sem-apagados")] = None,
    encaminhadas: Annotated[bool | None, typer.Option("--encaminhadas/--sem-encaminhadas")] = None,
    duplicatas: Annotated[bool | None, typer.Option("--duplicatas/--sem-duplicatas")] = None,
    atividade_completa: Annotated[bool | None, typer.Option("--atividade-completa/--sem-atividade-completa")] = None,
    resumo_ia: Annotated[bool | None, typer.Option("--resumo-ia/--sem-resumo-ia")] = None,
    max_tokens: MaxTokensOpt = None,
    dividir_por: DividirOpt = None,
    destino: DestinoOpt = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """O que o pacote levaria (conversas, itens, tokens e arquivos estimados), sem gravar nada."""
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    _, _, c, conn = _caso(config, caso)
    p = _montar(conn, modelo, _selecao(locals()))
    op = operacao("exportar_markdown")
    try:
        pp = op.Params.model_validate(p)
        r = op.prever(pp, conn, ler_config(conn, c.nome))
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    if como_json:
        return _json(r)
    console.print(
        f"{r['conversas']} conversas · {r['itens']} itens · ~{r['tokens_estimados']} tokens · {r['arquivos']} arquivos"
        + (f" · {r['inicio']} a {r['fim']}" if r["inicio"] else "")
    )
    if r["itens_por_tipo"]:
        console.print("  " + ", ".join(f"{n} {t}" for t, n in r["itens_por_tipo"].items()))
    for m in r["maiores"]:
        console.print(f"  maior: #{m['id']} {m['nome']} ({m['itens']} itens, ~{m['tokens']} tokens)")
    for a in r["avisos"]:
        console.print(f"[yellow]  aviso: {a}[/]")
    return None


@markdown_app.command("gerar")
def gerar(
    modelo: ModeloOpt = None,
    conversa: ConversaOpt = None,
    conta: ContaOpt = None,
    fonte: FonteOpt = None,
    tipo_conversa: TipoConversaOpt = None,
    participante: ParticipanteOpt = None,
    de: DeOpt = None,
    ate: AteOpt = None,
    tipo: TipoOpt = None,
    acervo: AcervoOpt = None,
    conteudo: ConteudoOpt = None,
    recorte: RecorteOpt = None,
    marcador: MarcadorOpt = None,
    relevancia_min: RelevanciaOpt = None,
    apagados: Annotated[bool | None, typer.Option("--apagados/--sem-apagados")] = None,
    encaminhadas: Annotated[bool | None, typer.Option("--encaminhadas/--sem-encaminhadas")] = None,
    duplicatas: Annotated[bool | None, typer.Option("--duplicatas/--sem-duplicatas")] = None,
    atividade_completa: Annotated[bool | None, typer.Option("--atividade-completa/--sem-atividade-completa")] = None,
    resumo_ia: Annotated[bool | None, typer.Option("--resumo-ia/--sem-resumo-ia")] = None,
    max_tokens: MaxTokensOpt = None,
    dividir_por: DividirOpt = None,
    destino: DestinoOpt = None,
    pasta_destino: Annotated[str | None, typer.Option(help="Pasta onde gravar só este pacote.")] = None,
    salvar_modelo: Annotated[str | None, typer.Option(help="Guarda esta seleção como modelo do caso.")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Gera o pacote de markdown na pasta de saída do caso (ver LEIAME.md dentro dele)."""
    _, _, _, conn = _caso(config, caso)
    p = _montar(conn, modelo, _selecao(locals()))
    if pasta_destino:
        p["pasta_destino"] = pasta_destino
    if salvar_modelo:
        from kinsight.export import markdown as md

        try:
            md.salvar_modelo(conn, salvar_modelo, md.ParamsMarkdown.model_validate(p))
        except ValueError as e:
            raise _erro(str(e)) from e
        console.print(f"Modelo salvo: [bold]{salvar_modelo}[/]")
    r = _rodar(config, caso, "exportar_markdown", p)
    console.print(
        f"{r['conversas']} conversas · {r['itens']} itens · {r['arquivos']} arquivos · ~{r['tokens_estimados']} tokens"
    )
    console.print(f"Pasta: {r['pasta']}")
    console.print(f"SHA-256 do manifesto: [bold]{r['manifesto_sha256']}[/]")


@markdown_app.command("listar")
def listar(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Pacotes de markdown já gerados."""
    from kinsight.casos import ler_config, pastas_saida
    from kinsight.export import listar_em
    from kinsight.export import markdown as md

    _, _, c, conn = _caso(config, caso)
    itens = listar_em(pastas_saida(c, ler_config(conn, c.nome)), md.listar)
    if como_json:
        return _json(itens)
    t = Table()
    for col in ("pacote", "gerado em", "por", "conversas", "itens", "tokens", "SHA-256 do manifesto"):
        t.add_column(col)
    for p in itens:
        k = p.get("conteudo") or {}
        t.add_row(
            p["nome"],
            str(p["gerado_em"] or ""),
            str(p["gerado_por"] or ""),
            str(k.get("conversas", "")),
            str(k.get("itens", "")),
            str(k.get("tokens_estimados", "")),
            p["manifesto_sha256"],
        )
    console.print(t)
    return None


@markdown_app.command("modelos")
def modelos(
    apagar: Annotated[str | None, typer.Option(help="Apaga o modelo com este nome.")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Modelos de seleção salvos no caso (criar: `gerar --salvar-modelo NOME`)."""
    from kinsight.export import markdown as md

    _, _, _, conn = _caso(config, caso)
    if apagar:
        try:
            md.apagar_modelo(conn, apagar)
        except KeyError as e:
            raise _erro(str(e.args[0])) from e
        console.print(f"Modelo apagado: {apagar}")
    itens = md.listar_modelos(conn)
    if como_json:
        return _json(itens)
    for m in itens:
        console.print(f"[bold]{m['nome']}[/]")
        console.print(f"  {m['parametros']}")
    if not itens:
        console.print("Nenhum modelo salvo.")
    return None
