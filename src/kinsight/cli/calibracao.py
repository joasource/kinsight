"""Calibração da IA."""

from __future__ import annotations

import json
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    _caso,
    _erro,
    _json,
    _rodar,
    _usuario_cli,
    console,
)

calibracao_app = typer.Typer(
    help="Calibração da IA: amostra de referência, relatório, experimentos e glossário.", no_args_is_help=True
)

# ─── Calibração da IA ────────────────────────────────────────────────────────


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.0%}"


@calibracao_app.command("amostra")
def calibracao_amostra(
    n: Annotated[int, typer.Option(help="Itens da amostra.")] = 120,
    max_por_conversa: Annotated[int, typer.Option(help="Máximo de itens por conversa.")] = 8,
    semente: Annotated[int | None, typer.Option(help="Semente do sorteio (repetível).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Sorteia uma amostra de referência (por faixa da nota da IA). A rotulagem é feita na interface."""
    from kinsight.calibracao_ia import amostra as am
    from kinsight.db import audit

    _, inst, _c, conn = _caso(config, caso)
    try:
        aid = am.sortear(conn, n, max_por_conversa=max_por_conversa, semente=semente, usuario=_usuario_cli())
        audit(conn, _usuario_cli(), "calibracao_amostra", f"amostra #{aid}", json.dumps({"n": n}))
        a = next(x for x in am.listar(conn) if x["id"] == aid)
    except ValueError as e:
        raise _erro(str(e)) from e
    finally:
        conn.close()
        inst.close()
    pf = a["parametros"]["por_faixa"]
    console.print(
        f"[green]Amostra #{aid}[/green] · {a['itens']} itens (nota 3: {pf['3']}, 2: {pf['2']}, 1: {pf['1']}, "
        f"0: {pf['0']}) · semente {a['semente']}. Rotule em Calibração da IA, na interface."
    )


@calibracao_app.command("amostras")
def calibracao_amostras(caso: CasoOpt = None, config: ConfigOpt = None) -> None:
    """Amostras de referência do caso e o andamento da rotulagem."""
    from kinsight.calibracao_ia import amostra as am

    _, inst, _c, conn = _caso(config, caso)
    try:
        lista = am.listar(conn)
    finally:
        conn.close()
        inst.close()
    t = Table(title="Amostras de referência")
    for col in ("#", "Criada em", "Por", "Itens", "Rotulados", "Não sei"):
        t.add_column(col)
    for a in lista:
        t.add_row(
            str(a["id"]),
            a["criada_em"][:16].replace("T", " "),
            a["criada_por"] or "—",
            str(a["itens"]),
            str(a["rotulados"]),
            str(a["incertos"]),
        )
    console.print(t)


@calibracao_app.command("relatorio")
def calibracao_relatorio(
    amostra: Annotated[int | None, typer.Option(help="Amostra (padrão: a mais recente).")] = None,
    como_json: Annotated[bool, typer.Option("--json", help="Saída em JSON.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Concordância IA × analista na amostra e a estimativa para o caso inteiro."""
    from kinsight.calibracao_ia import amostra as am
    from kinsight.tarefas.operacoes.calibracao import _amostra_recente

    _, inst, _c, conn = _caso(config, caso)
    try:
        r = am.relatorio(conn, _amostra_recente(conn, amostra))
    except (ValueError, LookupError) as e:
        raise _erro(str(e)) from e
    finally:
        conn.close()
        inst.close()
    if como_json:
        _json(r)
        return
    console.print(
        f"Amostra #{r['amostra']['id']} · {r['rotulados']} rotulados · {r['pendentes']} pendentes · "
        f'{r["incertos"]} "não sei"'
    )
    t = Table(title="IA × analista")
    for col in ("Parte", "Itens", "Nota exata", "Relevantes perdidos", "Falsos alarmes", "Sensibilidade", "Precisão"):
        t.add_column(col)
    for parte, m in r["partes"].items():
        t.add_row(
            parte,
            str(m["n"]),
            _pct(m["exata"]),
            f"{m['perdidos']} ({m['perdidos_graves']} graves)",
            str(m["falsos_alarmes"]),
            _pct(m["sensibilidade"]),
            _pct(m["precisao"]),
        )
    console.print(t)
    e = r["estimativa"]
    lo, hi = e["perdidos_intervalo"]
    console.print(
        f"Estimativa para o caso: ~{e['perdidos']} itens relevantes com nota 0 ou 1 (entre {lo} e {hi}) · "
        f"sensibilidade ~{_pct(e['sensibilidade'])} · precisão ~{_pct(e['precisao'])}"
        + ("" if e["completa"] else " (faltam rótulos em alguma faixa)")
    )


@calibracao_app.command("testar")
def calibracao_testar(
    variante: Annotated[str, typer.Option(help="glossario | atual")] = "glossario",
    parte: Annotated[str, typer.Option(help="todas | teste")] = "todas",
    amostra: Annotated[int | None, typer.Option(help="Amostra (padrão: a mais recente).")] = None,
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM.")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Experimento: refaz os pedidos dos itens rotulados com a variante do prompt (o caso não muda)."""
    r = _rodar(
        config,
        caso,
        "experimento_calibracao",
        {"amostra": amostra, "variante": variante, "parte": parte, "perfil": perfil},
    )
    t = Table(title=f"Experimento #{r['experimento_id']} · {variante}")
    for col in ("Parte", "Itens", "Nota exata", "Relevantes perdidos", "Falsos alarmes", "Sensibilidade"):
        t.add_column(col)
    for nome, m in r["partes"].items():
        b, v = m["base"], m["variante"]
        t.add_row(
            nome,
            str(v["n"]),
            f"{_pct(b['exata'])} → {_pct(v['exata'])}",
            f"{b['perdidos']} → {v['perdidos']}",
            f"{b['falsos_alarmes']} → {v['falsos_alarmes']}",
            f"{_pct(b['sensibilidade'])} → {_pct(v['sensibilidade'])}",
        )
    console.print(t)
    console.print(
        f"{r['melhorou']} item(ns) melhoraram e {r['piorou']} pioraram em relação à linha de base. "
        'A parte "teste" é a que vale para decidir.'
    )


@calibracao_app.command("glossario-levantar")
def calibracao_glossario_levantar(
    sem_ia: Annotated[bool, typer.Option("--sem-ia", help="Só as menções já extraídas (instantâneo).")] = False,
    itens: Annotated[int, typer.Option(help="Itens que a IA lê.")] = 400,
    conversas: Annotated[int, typer.Option(help="Conversas com mais itens relevantes.")] = 15,
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM.")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Sugere termos para o glossário (a confirmação é feita na interface)."""
    r = _rodar(
        config, caso, "levantar_glossario", {"ia": not sem_ia, "itens": itens, "conversas": conversas, "perfil": perfil}
    )
    console.print(
        f"{r['mencoes']} sugestão(ões) das menções"
        + (f" · {r['ia']['novos']} da leitura pela IA" if r.get("ia") else "")
        + f" · {r['sugeridos']} aguardando decisão em Calibração da IA → Glossário."
    )


@calibracao_app.command("glossario")
def calibracao_glossario(
    estado: Annotated[str | None, typer.Option(help="sugerido | confirmado | ignorado")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Termos do glossário do caso."""
    from kinsight.calibracao_ia import glossario as gl

    _, inst, _c, conn = _caso(config, caso)
    try:
        termos = gl.listar(conn, estado)
    finally:
        conn.close()
        inst.close()
    t = Table(title="Glossário do caso")
    for col in ("#", "Termo", "Tipo", "Significado", "Estado", "Ocorrências", "Origem"):
        t.add_column(col)
    for g in termos:
        sig = g["significado"] or ""
        if g["entidade_nome"]:
            sig = f"{g['entidade_nome']}{'; ' + sig if sig else ''}"
        t.add_row(
            str(g["id"]),
            g["termo"] + (f" ({', '.join(g['variantes'])})" if g["variantes"] else ""),
            g["tipo"],
            sig or "—",
            g["estado"],
            str(g["ocorrencias"] or "—"),
            g["origem"],
        )
    console.print(t)
