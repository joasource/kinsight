"""Análise do caso: análise por LLM, busca, identificação de pessoas e síntese."""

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
    _erro,
    _json,
    _rodar,
    app,
    console,
)


@app.command()
def analisar(
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM (padrão: o do caso / o ativo).")] = None,
    conversa: Annotated[list[int] | None, typer.Option(help="ID de conversa (pode repetir).")] = None,
    conta: Annotated[list[int] | None, typer.Option(help="ID de conta (pode repetir).")] = None,
    item: Annotated[
        list[int] | None,
        typer.Option(
            help="Só estes itens, pelo ID (pode repetir), cada um com as "
            "mensagens anteriores da conversa como contexto."
        ),
    ] = None,
    limite: Annotated[int | None, typer.Option(help="Só os primeiros N itens (calibração).")] = None,
    reanalisar: Annotated[bool, typer.Option("--reanalisar", help="Não reaproveitar respostas anteriores.")] = False,
    tokens_por_bloco: Annotated[int, typer.Option(help="Tamanho aproximado de cada bloco.")] = 2500,
    paralelo: Annotated[
        int | None,
        typer.Option(min=1, max=64, help="Conversas ao mesmo tempo (padrão: o do perfil; baixe se der 429)."),
    ] = None,
    simular: Annotated[bool, typer.Option("--simular", help="Só a estimativa; nada é enviado.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Análise por LLM: relevância, categorias, resumo, citações e entidades de cada áudio."""
    if item and (conversa or conta):
        raise _erro("Use --item sozinho (sem --conversa/--conta).")
    params = {
        "perfil": perfil,
        "conversas": conversa or [],
        "contas": conta or [],
        "itens": item or [],
        "limite_itens": limite,
        "reanalisar": reanalisar,
        "tokens_por_bloco": tokens_por_bloco,
        "paralelo": paralelo,
    }
    if simular:
        from kinsight.casos import ler_config
        from kinsight.tarefas.base import operacao

        _, _, c, conn = _caso(config, caso)
        op = operacao("analise_llm")
        try:
            r = op.prever(op.Params.model_validate(params), conn, ler_config(conn, c.nome))
        except ValueError as e:
            raise _erro(str(e)) from e
        t = Table(title="Estimativa da análise", show_header=False)
        h, m = divmod(r["segundos"] // 60, 60)
        for k, v in (
            ("Perfil", f"{r['perfil']} · {r['modelo']}" + (" (EXTERNO)" if r["remoto"] else "")),
            ("Conversas / blocos", f"{r['conversas']} / {r['blocos']} ({r['concorrencia']} em paralelo)"),
            (
                "Itens analisados",
                f"{r['itens']} (+{r['repetidos']} repetidos herdam · "
                + (
                    f"{r['contexto']} linhas só de contexto)"
                    if r.get("com_mensagens")
                    else f"{r['sem_texto']} sem transcrição)"
                ),
            ),
            ("Tokens (entrada / saída)", f"{r['tokens_entrada']:,} / {r['tokens_saida']:,}"),
            ("Tempo estimado", f"{h}h{m:02d}min"),
            ("Custo estimado", "—" if r["custo_usd"] is None else f"US$ {r['custo_usd']:.2f}"),
            ("Briefing", "sim" if r["briefing"] else "[yellow]não definido[/yellow]"),
        ):
            t.add_row(k, v)
        console.print(t)
        return
    r = _rodar(config, caso, "analise_llm", params)
    rel = r["relevancia"]
    console.print(
        f"Análise #{r['analise_id']} · {r['itens']} itens ({r['herdados']} herdados) · "
        f"relevância 3: {rel.get('3', rel.get(3))} · 2: {rel.get('2', rel.get(2))} · "
        f"blocos reaproveitados {r['blocos_cache']} · falhas {r['blocos_falha']}"
        + (f" · US$ {r['custo_usd']:.2f}" if r.get("custo_usd") is not None else "")
    )


# ─── Busca semântica ─────────────────────────────────────────────────────────


@app.command()
def indexar(
    reindexar: Annotated[bool, typer.Option("--reindexar", help="Recalcular todos os vetores.")] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Só mostra quantos áudios faltam.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Prepara a busca por significado: vetores (embeddings) das transcrições com o modelo local."""
    if simular:
        from kinsight.semantica import situacao

        cfg, _, _, conn = _caso(config, caso)
        s = situacao(conn, cfg.llm.embeddings, reindexar=reindexar)
        console.print(
            f"Modelo {s['modelo']} · {s['com_transcricao']} itens com texto · "
            f"{s['indexados']} indexados · {s['pendentes']} pendentes"
            + (" · parâmetros mudaram: tudo será refeito" if s["parametros_mudaram"] else "")
        )
        return
    r = _rodar(config, caso, "indexar_busca", {"reindexar": reindexar})
    console.print(f"{r['indexados']} áudios indexados ({r['trechos']} trechos) · {r['total_indexado']} no índice.")


@app.command()
def buscar(
    texto: Annotated[str, typer.Argument(help="O que procurar.")],
    modo: Annotated[str, typer.Option(help="exata | semantica | hibrida")] = "hibrida",
    limite: Annotated[int, typer.Option(help="Quantidade de resultados.")] = 15,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Busca nas transcrições por palavras, por significado ou combinando as duas."""
    from kinsight import semantica

    if modo not in ("exata", "semantica", "hibrida"):
        raise _erro("Modo inválido: use exata, semantica ou hibrida.")
    cfg, _, _, conn = _caso(config, caso)
    if modo == "exata":
        acertos = [semantica.Acerto(a, por_palavras=True) for a in semantica.por_palavras(conn, texto, None, limite)]
    else:
        cliente = semantica.ClienteEmbeddings(cfg.llm.embeddings, semantica.TEMPO_CONSULTA_S)
        try:
            acertos = semantica.buscar(conn, cliente, texto, modo)[:limite]  # type: ignore[arg-type]
        except (semantica.IndiceVazio, semantica.ErroEmbeddings) as e:
            raise _erro(str(e)) from e
        finally:
            cliente.fechar()
    textos = (
        dict(
            conn.execute(
                f"SELECT id, transcricao FROM audios WHERE id IN ({','.join('?' * len(acertos))})",
                [a.audio_id for a in acertos],
            ).fetchall()
        )
        if acertos
        else {}
    )
    saida = []
    for a in acertos:
        t = textos.get(a.audio_id) or ""
        trecho = t[a.inicio : a.fim] if a.inicio is not None else t
        saida.append({"audio_id": a.audio_id, **a.publico(), "trecho": trecho[:240]})
    if como_json:
        return _json(saida)
    tab = Table()
    for col in ("#", "sim.", "palavras", "trecho"):
        tab.add_column(col)
    for r in saida:
        tab.add_row(
            str(r["audio_id"]),
            "" if r["similaridade"] is None else f"{r['similaridade']:.2f}",
            "sim" if r["por_palavras"] else "",
            r["trecho"].replace("\n", " "),
        )
    console.print(tab)
    return None


# ─── Pessoas ─────────────────────────────────────────────────────────────────


@app.command()
def identificar(
    sem_ia: Annotated[bool, typer.Option("--sem-ia", help="Só regras (mesmo telefone, mesmo nome).")] = False,
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM (padrão: o do caso / o ativo).")] = None,
    min_mencoes: Annotated[int, typer.Option(help="Consultar a IA só sobre nomes citados N+ vezes.")] = 2,
    limite: Annotated[int | None, typer.Option(help="Só os N nomes mais citados (teste).")] = None,
    simular: Annotated[bool, typer.Option("--simular", help="Só a estimativa.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Sugere quem é cada nome citado (titulares das contas, alvos do briefing, regras e IA)."""
    params = {"usar_ia": not sem_ia, "perfil": perfil, "min_mencoes": min_mencoes, "limite": limite}
    if simular:
        from kinsight.casos import ler_config
        from kinsight.tarefas.base import operacao

        _, _, c, conn = _caso(config, caso)
        op = operacao("identificar_pessoas")
        try:
            r = op.prever(op.Params.model_validate(params), conn, ler_config(conn, c.nome))
        except ValueError as e:
            raise _erro(str(e)) from e
        console.print(
            f"{r['mencoes_sem_identificacao']} menções sem identificação · {r['consultas_ia']} consultas "
            f"à IA (~{r['segundos'] // 60} min)"
        )
        return
    r = _rodar(config, caso, "identificar_pessoas", params)
    console.print(
        f"Titulares: {r['titulares']} · briefing: {r['briefing']} · regras: {r['regras']} · IA: "
        f"{r['ia_associadas']} associadas, {r['ia_novas']} pessoas novas · "
        f"{r['sugestoes_pendentes']} sugestões aguardando revisão (página Pessoas)."
    )


@app.command()
def sintetizar(
    conversa: Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível).")] = None,
    sem_fatos: Annotated[bool, typer.Option("--sem-fatos", help="Não extrair fatos.")] = False,
    sem_dossies: Annotated[bool, typer.Option("--sem-dossies", help="Não redigir dossiês.")] = False,
    sem_temas: Annotated[bool, typer.Option("--sem-temas", help="Não agrupar em temas.")] = False,
    min_relevancia: Annotated[int, typer.Option(help="Relevância mínima dos áudios considerados.")] = 2,
    refazer: Annotated[
        bool, typer.Option("--refazer", help="Chamar a IA de novo (fatos e dossiês) mesmo sem mudança.")
    ] = False,
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM (padrão: o do caso / o ativo).")] = None,
    simular: Annotated[bool, typer.Option("--simular", help="Só a estimativa.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Síntese: fios abertos, fatos, dossiê por conversa e temas (a partir da análise por LLM)."""
    params = {
        "perfil": perfil,
        "conversas": conversa or [],
        "fatos": not sem_fatos,
        "dossies": not sem_dossies,
        "temas": not sem_temas,
        "min_relevancia": min_relevancia,
        "refazer": refazer,
    }
    if simular:
        from kinsight.casos import ler_config
        from kinsight.tarefas.base import operacao

        _, _, c, conn = _caso(config, caso)
        op = operacao("sintese")
        try:
            r = op.prever(op.Params.model_validate(params), conn, ler_config(conn, c.nome))
        except ValueError as e:
            raise _erro(str(e)) from e
        console.print(
            f"{r['conversas']} conversas · {r['audios_relevantes']} áudios relevantes · "
            f"{r['chamadas_fatos']} chamadas para fatos · {r['chamadas_dossie']} para dossiês · "
            f"{r.get('temas_previstos', 0)} temas (~{r['segundos'] // 60} min)"
        )
        return
    r = _rodar(config, caso, "sintese", params)
    partes = [f"fios: {r['fios']['fios']} ({r['fios']['abertos']} abertos)"]
    if "fatos" in r:
        partes.append(f"fatos: {r['fatos']['fatos']}")
    if "dossies" in r:
        partes.append(f"dossiês: {r['dossies']['redigidos']} redigidos, {r['dossies']['sem_mudanca']} sem mudança")
    if "temas" in r:
        partes.append(f"temas: {r['temas']['temas']}")
    console.print(" · ".join(partes) + " — revise na página Síntese.")
    if r.get("falhas"):
        console.print(f"[yellow]{len(r['falhas'])} falha(s) na IA; rode de novo para completar.[/]")


@app.command()
def perguntar(
    pergunta: Annotated[str, typer.Argument(help="A pergunta sobre a conversa ou coleção.")],
    conversa: Annotated[str, typer.Option(help="ID da conversa ou chave da coleção (todos-video, todos-imagem-f2…).")],
    varrer: Annotated[bool, typer.Option("--varrer", help="Lê a conversa toda em lotes (mais lento).")] = False,
    seguimento: Annotated[int | None, typer.Option(help="Pergunta anterior (seguimento).")] = None,
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM (padrão: o do caso / o ativo).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Pergunte à IA sobre uma conversa (como no leitor): a resposta cita os itens e fica salva no caso."""
    import json

    from kinsight import perguntas as pg
    from kinsight.casos import ler_config
    from kinsight.cli.comum import _usuario_cli
    from kinsight.db import audit
    from kinsight.entidades.resolucao import ConsultaIA
    from kinsight.llm import uso
    from kinsight.tarefas.operacoes.analise import ParamsAnalise, provedor_da_analise

    cfg, _, c, conn = _caso(config, caso)
    cc = ler_config(conn, c.nome)
    try:
        prov = provedor_da_analise(ParamsAnalise(perfil=perfil), cc)
    except ValueError as e:
        raise _erro(str(e)) from e
    prov.medidor = uso.Medidor(c.db_path, origem="pergunta", usuario=_usuario_cli())
    try:
        pid = pg.criar(
            conn,
            conversa,
            pergunta,
            prov.perfil,
            autor=_usuario_cli(),
            perfil_nome=prov.nome,
            varrer=varrer,
            anterior_id=seguimento,
            briefing=cc.briefing,
        )
        p = pg.obter(conn, pid)
        audit(
            conn,
            _usuario_cli(),
            "pergunta_ia",
            conversa,
            json.dumps(
                {"id": pid, "pergunta": p["pergunta"], "modo": p["modo"], "modelo": p["modelo"]}, ensure_ascii=False
            ),
        )
        if not como_json:
            console.print(f"Pergunta #{pid} · modo {p['modo']} · {p['itens_total']} itens · {prov.perfil.modelo}")
        pg.executar(
            conn,
            ConsultaIA(conn, prov, "sintese_ia", reusar=False),
            pid,
            briefing=cc.briefing,
            cfg_embeddings=cfg.llm.embeddings,
        )
    except KeyError as e:
        raise _erro(e.args[0]) from e
    except ValueError as e:
        raise _erro(str(e)) from e
    finally:
        prov.fechar()
    p = pg.obter(conn, pid)
    if como_json:
        return _json(p)
    if p["estado"] != "pronta":
        raise _erro(f"A IA não respondeu ({p['estado']}): {p['erro'] or ''}")
    for par in p["resposta"]["paragrafos"]:
        itens = ", ".join(f"#{i}" for i in par["itens"])
        div = "[bold yellow]Divergência entre partes da conversa:[/] " if par.get("divergencia") else ""
        console.print(f"{div}{par['texto']}" + (f" [dim]({itens})[/]" if itens else " [yellow](sem item de apoio)[/]"))
        if aviso := pg.aviso_data(par):
            console.print(f"  [yellow]{aviso}[/]")
    tokens = f"{(p['tokens_entrada'] or 0) + (p['tokens_saida'] or 0):,}".replace(",", ".")
    falhou = "busca por significado falhou (só palavras) · " if p["busca"] == "significado_falhou" else ""
    console.print(
        f"[dim]{p['itens_lidos']} de {p['itens_total']} itens lidos · {p['chamadas']} chamada(s) · "
        f"{tokens} tokens · {p['segundos'] or 0:.0f} s · {falhou}"
        f"{p['refs_invalidas']} referência(s) inválida(s) removida(s) · texto gerado por IA, confira nos itens.[/]"
    )
    return None


@app.command("medir-perguntas")
def medir_perguntas(
    arquivo: Annotated[Path, typer.Argument(help='JSON: lista de {"conversa": …, "pergunta": …}.')],
    rascunho: Annotated[
        Path | None,
        typer.Option(help="Cópia do banco onde as perguntas são respondidas (criada se não existir)."),
    ] = None,
    ia: Annotated[bool, typer.Option("--ia", help="Responde pelo modo natural (inteira ou trechos).")] = False,
    varrer: Annotated[bool, typer.Option("--varrer", help="Responde também pela varredura (referência).")] = False,
    referencia: Annotated[
        Path | None, typer.Option(help="Medição anterior (JSON) com a referência da varredura.")
    ] = None,
    saida: Annotated[Path | None, typer.Option(help="Grava o resultado em JSON.")] = None,
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM (padrão: o do caso / o ativo).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Mede o Pergunte à IA num conjunto de perguntas: itens e tokens do pedido e cobertura frente à varredura."""
    import json
    import sqlite3

    from kinsight.casos import ler_config
    from kinsight.db import caminho_do_banco, connect, init_db
    from kinsight.entidades.resolucao import ConsultaIA
    from kinsight.llm import uso
    from kinsight.perguntas import medicao
    from kinsight.tarefas.operacoes.analise import ParamsAnalise, provedor_da_analise

    try:
        perguntas = medicao.ler_perguntas(arquivo.read_text(encoding="utf-8"))
        ref = medicao.referencia_de(json.loads(referencia.read_text(encoding="utf-8"))) if referencia else None
    except (OSError, ValueError) as e:
        raise _erro(str(e)) from e
    if (ia or varrer) and rascunho is None:
        raise _erro("Com --ia ou --varrer, informe --rascunho: as respostas de teste não vão para o banco do caso.")
    cfg, _, c, conn = _caso(config, caso)
    cc = ler_config(conn, c.nome)
    if rascunho is not None:
        if not rascunho.exists():
            console.print(f"Copiando o banco do caso para {rascunho}…")
            destino = sqlite3.connect(rascunho)
            conn.backup(destino)
            destino.close()
        conn.close()
        conn = connect(rascunho)
        init_db(conn)
    try:
        prov = provedor_da_analise(ParamsAnalise(perfil=perfil), cc)
    except ValueError as e:
        raise _erro(str(e)) from e
    prov.medidor = uso.Medidor(caminho_do_banco(conn), origem="medir_perguntas")

    def mostrar(n: int, total: int, r: dict) -> None:
        partes = [f"{r['modo']}", f"{r['itens_selecionados']}/{r['itens_total']} itens", f"~{r['tokens_pedido']} tok"]
        if "resposta" in r:
            x = r["resposta"]
            partes.append(f"IA {x['tokens_entrada']}+{x['tokens_saida']} tok {x['segundos']} s {x['estado']}")
        if "cobertura_selecao" in r:
            partes.append(f"cobertura {r['cobertura_selecao']:.0%}")
        console.print(f"[{n}/{total}] {r['conversa']} · {r['pergunta'][:50]} — " + " · ".join(partes))

    try:
        resultados = medicao.medir(
            conn,
            perguntas,
            prov.perfil,
            briefing=cc.briefing,
            cfg_embeddings=cfg.llm.embeddings,
            ia=ConsultaIA(conn, prov, "sintese_ia", reusar=False) if ia else None,
            ia_varredura=ConsultaIA(conn, prov, "sintese_ia") if varrer else None,
            referencia=ref,
            progresso=mostrar,
        )
    finally:
        prov.fechar()
    if saida:
        saida.write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")
    cob = [r["cobertura_selecao"] for r in resultados if "cobertura_selecao" in r]
    console.print(
        f"Total: ~{sum(r['tokens_pedido'] for r in resultados):,} tokens de pedido em {len(resultados)} perguntas"
        + (f" · cobertura média da seleção {sum(cob) / len(cob):.0%}" if cob else "")
    )
