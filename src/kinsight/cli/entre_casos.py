"""Cruzamento entre casos: índice de cada caso, o que têm em comum e onde aparece uma chave."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import CasoOpt, ConfigOpt, JsonOpt, _erro, _inst, _json, _rodar, _usuario_cli, console

entre_casos_app = typer.Typer(
    help="Cruzamento entre casos: o que os casos autorizados têm em comum.", no_args_is_help=True
)


@entre_casos_app.command("situacao")
def entre_casos_situacao(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """O índice de cada caso (ou do escolhido): em dia ou não, e se o cruzamento com outros está autorizado."""
    from kinsight import entre_casos
    from kinsight.casos import CasoErro, abrir_caso_leitura, ler_config, listar_casos, obter_caso

    _, inst = _inst(config)
    try:
        casos = [obter_caso(inst, caso)] if caso else listar_casos(inst, incluir_arquivados=False)
    except CasoErro as e:
        raise _erro(str(e)) from e
    linhas = []
    for c in casos:
        try:
            conn = abrir_caso_leitura(c)  # consultar não migra o caso
            try:
                autorizado = bool((ler_config(conn, c.nome).autorizacao_entre_casos or "").strip())
                linhas.append({"caso": c.slug, "autorizado": autorizado} | entre_casos.situacao(conn))
            finally:
                conn.close()
        except (CasoErro, sqlite3.Error, ValueError, OSError) as e:  # disco desligado não derruba a lista
            linhas.append({"caso": c.slug, "situacao": "indisponivel", "erro": str(e)})
    if como_json:
        return _json(linhas)
    t = Table()
    for c in ("caso", "índice", "atualizado em", "chaves", "cruzamento autorizado"):
        t.add_column(c)
    rotulos = {"sem_indice": "sem índice", "indisponivel": "indisponível"}
    for x in linhas:
        t.add_row(
            x["caso"],
            rotulos.get(x["situacao"], x["situacao"]),
            (x.get("atualizado_em") or "—")[:16],
            str((x.get("totais") or {}).get("chaves", "—")),
            {True: "sim", False: "não", None: "—"}[x.get("autorizado")],
        )
    console.print(t)
    return None


@entre_casos_app.command("indexar")
def entre_casos_indexar(caso: CasoOpt = None, config: ConfigOpt = None) -> None:
    """Refaz o índice de chaves do caso (lê antes os identificadores citados que faltam)."""
    r = _rodar(config, caso, "indexar_cruzamento", {})
    console.print(f"{r['chaves']} chaves no índice ({r['linhas']} com o papel).")


CasosOpt = Annotated[
    list[str] | None, typer.Option("--caso", "-C", help="Slug do caso (repita; padrão: todos os que participam).")
]
_FORA = {"sem_autorizacao": "sem autorização registrada", "sem_indice": "sem índice", "indisponivel": "indisponíveis"}


def _consultar(config, f: Callable) -> dict:
    """Quem tem o terminal acessa todos os casos, mas a autorização de cada um continua valendo."""
    from kinsight.casos import CasoErro

    _, inst = _inst(config)
    try:
        return f(inst, {"id": None, "papel": "admin", "login": _usuario_cli()})
    except (CasoErro, ValueError) as e:
        raise _erro(str(e)) from e


def _cabecalho(r: dict) -> None:
    for c in r["casos"]:
        if c["desatualizado"]:
            console.print(f"[yellow]{c['slug']}: índice desatualizado (kinsight entre-casos indexar).[/yellow]")
    for motivo, lista in r["fora"].items():
        if lista:
            console.print(f"Fora ({_FORA[motivo]}): {', '.join(c['slug'] for c in lista)}")
    for p in r["pares_mesma_extracao"]:
        console.print(f"[yellow]{' × '.join(p['casos'])}: {', '.join(p['motivos'])}.[/yellow]")


def _papeis(papeis: list[dict]) -> str:
    return ", ".join(p["papel"] + (f" ({p['itens']})" if p["itens"] else "") for p in papeis)


@entre_casos_app.command("cruzar")
def entre_casos_cruzar(
    caso: CasosOpt = None,
    tipo: Annotated[list[str] | None, typer.Option("--tipo", help="telefone, cpf, grupo, arquivo… (repita)")] = None,
    forca: Annotated[str, typer.Option("--forca", help="Força mínima: fraca, media ou forte.")] = "media",
    circulacao: Annotated[
        bool, typer.Option("--incluir-circulacao", help="Também serviço, bancos e arquivos em circulação.")
    ] = False,
    sugestoes: Annotated[bool, typer.Option("--incluir-sugestoes", help="Também o não confirmado.")] = False,
    limite: Annotated[int, typer.Option("--limite", help="Até 500.")] = 30,
    offset: int = 0,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """O que os casos têm em comum (telefones, CPF, grupos, arquivos…), do mais forte para o mais fraco."""
    from kinsight import entre_casos

    r = _consultar(
        config,
        lambda inst, u: entre_casos.cruzar(
            inst,
            u,
            casos=caso,
            tipos=tipo,
            forca_min=forca,
            incluir_circulacao=circulacao,
            incluir_sugestoes=sugestoes,
            limite=limite,
            offset=offset,
        ),
    )
    if como_json:
        return _json(r)
    _cabecalho(r)
    if len(r["casos"]) < 2:
        console.print("Menos de dois casos participam: não há o que cruzar.")
        return None
    t = Table(show_lines=True)
    for c in ("força", "tipo", "chave", "nos casos"):
        t.add_column(c)
    for k in r["chaves"]:
        onde = "\n".join(f"{c['slug']}: {_papeis(c['papeis'])}" for c in k["casos"])
        t.add_row(k["forca"], k["tipo"], k["exibir"], onde)
    console.print(t)
    ocultos = sum(r["ocultos"].values())
    console.print(f"{r['total']} chaves · {ocultos} ocultas (serviço, bancos ou circulação) · {r['aviso']}")
    return None


@entre_casos_app.command("onde")
def entre_casos_onde(
    chave: Annotated[str, typer.Argument(metavar="TIPO:VALOR", help="Ou só o valor (número, CPF, e-mail, placa…).")],
    caso: CasosOpt = None,
    provas: Annotated[int, typer.Option("--provas", help="Provas por papel (até 10).")] = 3,
    sugestoes: Annotated[bool, typer.Option("--incluir-sugestoes", help="Também o não confirmado.")] = False,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Em que casos aparece um número, CPF, e-mail, placa, IMEI, grupo ou arquivo, com as provas."""
    from kinsight import entre_casos

    r = _consultar(
        config,
        lambda inst, u: entre_casos.onde_aparece(
            inst, u, chave, casos=caso, provas=provas, incluir_sugestoes=sugestoes
        ),
    )
    if como_json:
        return _json(r)
    _cabecalho(r)
    if not r["chaves"]:
        console.print("Não encontrado nos índices dos casos que participam.")
        return None
    for k in r["chaves"]:
        marca = " · ignorada" if k["ignorado"] else f" · força {k['forca']}" if k["forca"] else ""
        console.print(f"\n{k['tipo']}: {k['exibir']}{marca}", markup=False)
        for c in k["casos"]:
            console.print(f"  {c['slug']} {', '.join(c['gravado'])}".rstrip(), markup=False)
            if c["aviso"]:
                console.print(f"    {c['aviso']}", markup=False)
            for p in c["papeis"]:
                console.print(f"    {_papeis([p])}", markup=False)
                for v in p["provas"]:
                    alvo = f"#{v['item']} {v['quando'] or ''}" if v["item"] else v["registro"]
                    fonte = (v["fonte"] or {}).get("rotulo")
                    partes = [alvo, v["conversa"] if v["item"] else None, fonte, v["trecho"]]
                    console.print("      " + " · ".join(x for x in partes if x), markup=False)
        for p in k["pares"]:
            if p["decisao"]:
                console.print(f"  {' × '.join(p['casos'])}: {p['decisao']}", markup=False)
    console.print(f"\n{r['aviso']}")
    return None


@entre_casos_app.command("mensagens")
def entre_casos_mensagens(
    caso_a: str,
    caso_b: str,
    conversa_a: Annotated[int | None, typer.Option("--conversa-a", help="Id da conversa no primeiro caso.")] = None,
    conversa_b: Annotated[int | None, typer.Option("--conversa-b", help="Id da conversa no segundo caso.")] = None,
    diferenca: Annotated[
        str | None,
        typer.Option("--diferenca", help="apagada, sem_texto, texto, midia, transcricao ou qualquer."),
    ] = None,
    listar: Annotated[bool, typer.Option("--listar", help="As mensagens, não só o resumo por conversa.")] = False,
    limite: Annotated[int, typer.Option("--limite", help="Até 500.")] = 30,
    offset: int = 0,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """A mesma mensagem (WhatsApp ou e-mail) nos dois casos: #N de um lado, #M do outro, e onde diferem."""
    from kinsight.entre_casos import mensagens

    detalhar = listar or conversa_a is not None or conversa_b is not None

    def consultar(inst, u) -> dict:
        if not detalhar:
            r = mensagens.resumo(inst, u, caso_a, caso_b, diferenca=diferenca)
        else:
            r = mensagens.listar(
                inst,
                u,
                caso_a,
                caso_b,
                conversa_a=conversa_a,
                conversa_b=conversa_b,
                diferenca=diferenca,
                limite=limite,
                offset=offset,
            )
        mensagens.exigir_comparado(r)
        return r

    r = _consultar(config, consultar)
    if como_json:
        return _json(r)
    _cabecalho(r)
    if detalhar:
        for m in r["mensagens"]:
            a, b = m["a"], m["b"]
            marcas = f" · {', '.join(m['diferencas'])}" if m["diferencas"] else ""
            console.print(f"#{a['item']} = #{b['item']}  {a['quando'] or '—'}{marcas}", markup=False)
            for slug, x in ((caso_a, a), (caso_b, b)):
                corpo = x["texto"] or x["transcricao"] or ("[mídia]" if x["tem_midia"] else "[sem texto]")
                console.print(f"  {slug} · {x['remetente'] or '—'}: {corpo}", markup=False)
        console.print(f"\n{r['total']} mensagens · {r['aviso']}")
        return None
    t = Table(show_lines=True)
    for c in (f"conversa em {caso_a}", f"conversa em {caso_b}", "mensagens", "com diferença"):
        t.add_column(c)
    for c in r["conversas"]:
        nomes = [f"{c[x]['nome']} (id {c[x]['id']})" for x in ("conversa_a", "conversa_b")]
        t.add_row(*nomes, str(c["mensagens"]), str(c["diferencas"]["qualquer"]))
    console.print(t)
    difs = ", ".join(f"{k}: {v}" for k, v in r["diferencas"].items() if v) or "nenhuma"
    console.print(f"{r['casadas']} em comum · {r['descartadas']} descartadas por não conferir · diferenças: {difs}")
    console.print(r["aviso"])
    return None


@entre_casos_app.command("planilha")
def entre_casos_planilha(
    saida: Annotated[Path, typer.Option("--saida", help="Arquivo .xlsx a gravar.")],
    caso: CasosOpt = None,
    nao_decididas: Annotated[
        bool, typer.Option("--incluir-nao-decididas", help="Também o que o analista ainda não conferiu.")
    ] = False,
    com_mensagens: Annotated[bool, typer.Option("--mensagens", help="Aba com as mensagens em comum.")] = False,
    forca: Annotated[str, typer.Option("--forca", help="Força mínima das não decididas.")] = "media",
    config: ConfigOpt = None,
) -> None:
    """O cruzamento confirmado numa planilha à parte (nunca entra no relatório de um caso)."""
    from kinsight.entre_casos import planilha

    conteudo = _consultar(
        config,
        lambda inst, u: planilha.gerar(
            inst,
            u,
            casos=caso,
            incluir_nao_decididas=nao_decididas,
            com_mensagens=com_mensagens,
            forca_min=forca,
        ),
    )
    saida.write_bytes(conteudo)
    console.print(f"Planilha gravada em {saida}", markup=False)
