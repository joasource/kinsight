"""Provedores de LLM: perfis, janela de contexto, calibração e testes."""

from __future__ import annotations

import json
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _cfg,
    _erro,
    _inst,
    _json,
    _rodar,
    _usuario_cli,
    console,
)

llm_app = typer.Typer(help="Provedores de LLM (perfis do config.yaml).", no_args_is_help=True)

# ─── LLM ─────────────────────────────────────────────────────────────────────


@llm_app.command("perfis")
def llm_perfis(config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Lista os perfis de LLM do config.yaml e os modelos detectados no Ollama sem perfil (a chave de API nunca é
    mostrada)."""
    from kinsight.llm.provedores import listar_perfis

    cfg = _cfg(config)
    linhas = [d | {"ativo": d["nome"] == cfg.llm.perfil_ativo} for d in listar_perfis(cfg)]
    if como_json:
        _json(linhas)
        return
    t = Table(title="Perfis de LLM")
    for c in ("", "Perfil", "Tipo", "Modelo", "Endpoint", "Paralelo", "Chave"):
        t.add_column(c)
    for d in linhas:
        chave = (
            "—"
            if d["chave_presente"] is None
            else ("[green]ok[/green]" if d["chave_presente"] else f"[red]falta {d['api_key_env']}[/red]")
        )
        ext = " [yellow](externo)[/yellow]" if d["remoto"] else ""
        t.add_row(
            "★" if d["ativo"] else "",
            d["nome"] + (f" [dim](detectado; ajustes de {d['herda_de']})[/dim]" if d["detectado"] else ""),
            d["tipo"],
            d["modelo"] + (f" [dim]= {', '.join(d['apelidos'])}[/dim]" if d["apelidos"] else ""),
            d["base_url"] + ext,
            str(d["max_concorrencia"]),
            chave,
        )
    console.print(t)


@llm_app.command("criar-perfil")
def llm_criar_perfil(
    modelo: Annotated[str, typer.Argument(help="Modelo detectado no Ollama (ex.: gemma4:e4b ou ollama/gemma4:e4b).")],
    nome: Annotated[str | None, typer.Option("--nome", help="Nome do perfil (padrão: local-<modelo>).")] = None,
    config: ConfigOpt = None,
) -> None:
    """Fixa no config.yaml um modelo detectado no Ollama, com os ajustes do perfil Ollama base (cópia de
    segurança em backups/; fica na auditoria). Depois, calibre a janela: kinsight llm calibrar <perfil>."""
    from kinsight.db import audit
    from kinsight.llm.calibracao import criar_perfil_no_config, nome_para_perfil
    from kinsight.llm.provedores import PREFIXO_DETECTADO, perfil_por_nome

    cfg, inst = _inst(config)
    alvo = modelo if modelo.startswith(PREFIXO_DETECTADO) else PREFIXO_DETECTADO + modelo
    try:
        if alvo in cfg.llm.perfis:
            raise _erro(f"Já existe o perfil {alvo} no config.yaml.")
        try:
            _, p = perfil_por_nome(cfg, alvo)
            r = criar_perfil_no_config(nome or nome_para_perfil(p.modelo, cfg.llm.perfis), p)
        except (ValueError, OSError) as e:
            raise _erro(str(e)) from e
        audit(
            inst,
            _usuario_cli(),
            "llm_perfil_criar",
            r["perfil"],
            f"modelo {p.modelo} (detectado no Ollama) · cópia {r['copia']}",
        )
    finally:
        inst.close()
    console.print(f"Perfil [bold]{r['perfil']}[/bold] criado ({p.modelo}). Cópia do config.yaml: {r['copia']}")


@llm_app.command("detectar")
def llm_detectar(
    perfil: Annotated[str | None, typer.Argument(help="Perfil (padrão: o ativo).")] = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Janela máxima do modelo, situação na GPU e última calibração do perfil (não carrega o modelo nem envia
    dado de caso)."""
    from kinsight.llm.provedores import criar_provedor, detectar, perfil_por_nome

    cfg, inst = _inst(config)
    try:
        nome, p = perfil_por_nome(cfg, perfil)
    except ValueError as e:
        inst.close()
        raise _erro(str(e)) from e
    prov = criar_provedor(nome, p)
    try:
        d = detectar(prov, inst)
    finally:
        prov.fechar()
        inst.close()
    if como_json:
        _json(d)
        return
    console.print(f"Perfil [bold]{nome}[/bold] · {p.tipo} · {p.modelo} · {p.base_url}")
    console.print(f"Janela do perfil: {p.context_window} tokens (resposta até {p.max_tokens_saida})")
    if d["janela_modelo"]:
        console.print(f"Janela máxima do modelo: {d['janela_modelo']} tokens")
    if c := d["calibracao"]:
        rec, mx = c.get("recomendacao") or {}, c.get("maximo") or {}
        console.print(
            f"Última calibração: tarefa #{c['tarefa']} em {c['em']} · máximo que cabe "
            f"{mx.get('context_window', '—')} · recomendado {rec.get('context_window', '—')}"
            + (" [yellow](desatualizada)[/yellow]" if c["desatualizada"] else "")
        )
    for a in d["avisos"]:
        console.print(f"• {a}")


@llm_app.command("calibrar")
def llm_calibrar(
    perfil: Annotated[str | None, typer.Argument(help="Perfil (padrão: o do caso ou o ativo).")] = None,
    teto: Annotated[int, typer.Option(help="Janela máxima a testar.")] = 131072,
    sem_qualidade: Annotated[
        bool, typer.Option("--sem-qualidade", help="Só a memória da GPU (rápido); a recomendação usa um teto prudente.")
    ] = False,
    rodadas: Annotated[int, typer.Option(help="Rodadas da prova de qualidade por janela.")] = 2,
    aplicar: Annotated[
        bool, typer.Option("--aplicar", help="Grava a recomendação no config.yaml (com cópia de segurança).")
    ] = False,
    forcar: Annotated[
        bool,
        typer.Option(
            "--forcar", help="Com --aplicar: grava janela maior mesmo sem comparação em conversas do caso aprovando."
        ),
    ] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Mede até que janela o modelo cabe inteiro na GPU e prova, com fatos plantados numa conversa fictícia,
    até onde ele mantém a qualidade; recomenda context_window/max_tokens_saida (nenhum dado do caso é enviado)."""
    from kinsight.llm.calibracao import exige_comparacao

    r = _rodar(
        config,
        caso,
        "calibrar_janela",
        {"perfil": perfil, "teto": teto, "qualidade": not sem_qualidade, "repeticoes": rodadas},
    )
    t = Table(title=f"Memória da GPU · {r['perfil']} · {r['modelo']}")
    for c in ("Janela", "Na GPU", "VRAM livre", "Carga", "Velocidade", "Pedido grande", ""):
        t.add_column(c)
    rec, mx = r["recomendacao"] or {}, r.get("maximo") or {}
    for m in r["medidas"]:
        gpu = "—" if m["fracao_gpu"] is None else f"{round(m['fracao_gpu'] * 100)}%"
        livre = "—" if m["livre_mib"] is None else f"{m['livre_mib']} MiB"
        carga = "—" if m["carga_s"] is None else f"{m['carga_s']} s"
        vel = "—" if not m["tokens_s"] else f"{m['tokens_s']} tok/s"
        prova = "—" if not m["prova_tokens"] else f"{m['prova_tokens']} tok em {m['prova_s']} s"
        sit = (
            "[green]máximo que cabe[/green]"
            if m["janela"] == mx.get("context_window")
            else "[green]cabe[/green]"
            if m["com_folga"]
            else "[yellow]cabe sem folga[/yellow]"
            if m["coube"]
            else f"[red]não cabe[/red]{' · ' + m['erro'] if m['erro'] else ''}"
        )
        t.add_row(str(m["janela"]), gpu, livre, carga, vel, prova, sit)
    console.print(t)
    if r.get("qualidade"):
        est = {e["janela"]: e for e in r.get("estimativa_caso") or []}
        q = Table(title="Prova de qualidade (fatos plantados em conversa fictícia)")
        for c in ("Janela", "Lote fatos/dossiê", "Fatos achados", "Item errado", "Perdidos", "Síntese do caso", ""):
            q.add_column(c)
        for p in r["qualidade"]:
            cor = "green" if p["taxa"] >= 0.95 else "yellow" if p["taxa"] >= 0.8 else "red"
            perd = ", ".join(f"{p['perdidos_em'].count(k)} no {k}" for k in dict.fromkeys(p["perdidos_em"])) or "—"
            e = est.get(p["janela"])
            tempo = f"~{e['segundos'] // 3600} h {e['segundos'] % 3600 // 60} min" if e else "—"
            q.add_row(
                str(p["janela"]),
                f"{p['lote_fatos']}/{p['lote_dossie']}",
                f"[{cor}]{p['achados']} de {p['total']} ({round(p['taxa'] * 100)}%)[/{cor}]",
                (f"[red]{p['item_errado']}[/red]" if p.get("item_errado") else "0" if "item_errado" in p else "—"),
                perd + (f" · {len(p['erros'])} erro(s)" if p["erros"] else ""),
                tempo,
                "[green]★ recomendada[/green]" if p["janela"] == rec.get("context_window") else "",
            )
        console.print(q)
    if r.get("motivo"):
        console.print(f"Por quê: {r['motivo']}.")
    if not rec:
        raise _erro("Nenhuma janela coube com folga na GPU.")
    a = r["atual"]
    console.print(
        f"Recomendado: context_window [bold]{rec['context_window']}[/bold] · max_tokens_saida "
        f"[bold]{rec['max_tokens_saida']}[/bold] (atual: {a['context_window']} · {a['max_tokens_saida']})"
    )
    if not aplicar:
        console.print(
            "Para gravar no config.yaml: rode de novo com --aplicar, ou use «Aplicar ao perfil» na tarefa. "
            "Para conferir antes em conversas do caso: "
            f"kinsight llm comparar --janela {rec['context_window']}"
        )
        return
    if rec == a:
        console.print("O perfil já está com esses valores; nada a gravar.")
        return
    _, inst = _inst(config)
    try:
        aviso = exige_comparacao(inst, r["perfil"], r["modelo"], a["context_window"], rec["context_window"])
        if aviso and not forcar:
            raise _erro(aviso + " Para gravar mesmo assim: --aplicar --forcar.")
        extra = f" · APLICADO SEM COMPARAÇÃO APROVANDO ({aviso})" if aviso else ""
        _gravar_janela(config, inst, r["perfil"], rec["context_window"], rec["max_tokens_saida"], extra)
    finally:
        inst.close()


def _gravar_janela(config, inst, perfil: str, cw: int, saida: int, extra: str) -> None:
    """Grava no config.yaml (modelo detectado no Ollama vira perfil antes), audita e avisa."""
    from kinsight.db import audit
    from kinsight.llm.calibracao import aplicar_no_config, criar_perfil_no_config, nome_para_perfil
    from kinsight.llm.provedores import perfil_por_nome

    destino = perfil
    try:
        if destino not in (cfg := _cfg(config)).llm.perfis:  # detectado no Ollama: vira perfil já com a janela
            p = perfil_por_nome(cfg, destino)[1]
            c = criar_perfil_no_config(nome_para_perfil(p.modelo, cfg.llm.perfis), p)
            audit(
                inst,
                _usuario_cli(),
                "llm_perfil_criar",
                c["perfil"],
                f"modelo {p.modelo} (detectado no Ollama) · cópia {c['copia']}",
            )
            destino = c["perfil"]
            console.print(f"Perfil [bold]{destino}[/bold] criado para {p.modelo}.")
        g = aplicar_no_config(destino, cw, saida)
    except (ValueError, OSError) as e:
        raise _erro(str(e)) from e
    audit(
        inst,
        _usuario_cli(),
        "llm_janela_aplicar",
        destino,
        f"context_window {g['antes']['context_window']} → {cw} · max_tokens_saida "
        f"{g['antes']['max_tokens_saida']} → {saida} · cópia {g['copia']}" + extra,
    )
    console.print(
        f"[green]Gravado no config.yaml[/green] (cópia de segurança: {g['copia']}). O terminal já usa "
        "os valores novos; para a interface, reinicie o servir (aplicando pela interface, não precisa)."
    )


@llm_app.command("comparar")
def llm_comparar(
    janela: Annotated[int, typer.Option(help="Janela candidata (ex.: 32768).")],
    perfil: Annotated[str | None, typer.Argument(help="Perfil (padrão: o do caso ou o ativo).")] = None,
    conversa: Annotated[list[int] | None, typer.Option(help="Conversa (repetível).")] = None,
    amostra: Annotated[int, typer.Option(help="Sem --conversa: as N com mais itens relevantes.")] = 3,
    aplicar: Annotated[
        bool,
        typer.Option(
            "--aplicar",
            help="Se aprovar, grava a janela no config.yaml (maior que a atual: só se a última calibração mostrou "
            "que cabe na GPU com folga).",
        ),
    ] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Fatos e dossiês de algumas conversas com a janela atual e com a candidata, num rascunho (o caso não muda)."""
    r = _rodar(
        config,
        caso,
        "comparar_janela",
        {"perfil": perfil, "janela": janela, "conversas": conversa or [], "amostra": amostra},
    )
    a, c = r["atual"]["context_window"], r["candidata"]["context_window"]
    t = Table(title=f"Comparação · {r['perfil']} · janela {a} × {c}")
    for col in (
        "Conversa",
        "Itens",
        "Fatos",
        "Refs inválidas",
        "Citações erradas",
        "Sem fonte",
        "Cronologia",
        "Chamadas novas",
        "Tempo",
    ):
        t.add_column(col)

    def cel(x: dict, k: str) -> str:
        return "erro" if "erro" in x else str(x.get(k, "—"))

    for cv in r["conversas"]:
        for lado, rot in (("atual", str(a)), ("candidata", str(c))):
            x = cv[lado]
            refs = "erro" if "erro" in x else str(x.get("fatos_refs_invalidas", 0) + x.get("dossie_refs_invalidas", 0))
            t.add_row(
                f"#{cv['id']} · {rot}",
                str(cv["itens"]),
                cel(x, "fatos"),
                refs,
                cel(x, "trechos_divergentes"),
                cel(x, "sem_fonte"),
                cel(x, "cronologia"),
                str(x["chamadas"]),
                f"{x['segundos']} s",
            )
    console.print(t)
    ta, tc = r["totais"]["atual"], r["totais"]["candidata"]
    v = r["veredito"]
    console.print(
        f"Totais · {a}: {ta['fatos']} fatos, {v['refs_invalidas']['atual']} refs inválidas, "
        f"{ta['trechos_divergentes']} citações erradas, {ta['sem_fonte']} sem fonte · {c}: {tc['fatos']} "
        f"fatos, {v['refs_invalidas']['candidata']} refs inválidas, {tc['trechos_divergentes']} citações "
        f"erradas, {tc['sem_fonte']} sem fonte. Os dossiês completos estão na tarefa (kinsight tarefas ver)."
    )
    if v["aprovada"]:
        console.print(f"[green]Veredito: janela {c} APROVADA[/green] (não piorou nas conversas comparadas).")
    else:
        console.print(f"[red]Veredito: janela {c} REPROVADA[/red]: " + "; ".join(v["motivos"]) + ".")
    if not aplicar:
        if v["aprovada"]:
            console.print(f"Para gravar a janela {c}: rode de novo com --aplicar, ou «Aplicar esta janela» na tarefa.")
        return
    from kinsight.llm.calibracao import assinatura_atual, impede_aplicar_comparada, saida_para, ultima_comparacao
    from kinsight.llm.provedores import criar_provedor, perfil_por_nome

    nome, p = perfil_por_nome(_cfg(config), r["perfil"])
    prov = criar_provedor(nome, p)
    try:
        assinatura = assinatura_atual(prov)
    finally:
        prov.fechar()
    _, inst = _inst(config)
    try:
        if motivo := impede_aplicar_comparada(
            inst, nome, p.modelo, p.context_window, c, assinatura, gpu=p.tipo == "ollama"
        ):
            raise _erro(motivo)
        t = ultima_comparacao(inst, nome, p.modelo, c)["tarefa"]
        _gravar_janela(config, inst, nome, c, saida_para(c), f" · pela comparação da tarefa #{t}")
    finally:
        inst.close()


@llm_app.command("testar")
def llm_testar(
    perfil: Annotated[str | None, typer.Argument(help="Perfil (padrão: o ativo).")] = None, config: ConfigOpt = None
) -> None:
    """Testa o perfil com um texto SINTÉTICO (nenhum dado de caso é enviado): conexão, JSON e velocidade."""
    from kinsight.casos import CATEGORIAS_PADRAO
    from kinsight.llm.provedores import ErroLLM, criar_provedor, perfil_por_nome
    from kinsight.pipeline.prompt import esquema_saida, mensagem_bloco, mensagem_sistema

    cfg = _cfg(config)
    try:
        nome, p = perfil_por_nome(cfg, perfil)
    except ValueError as e:
        raise _erro(str(e)) from e
    prov = criar_provedor(nome, p)
    console.print(
        f"Perfil [bold]{nome}[/bold] · {p.tipo} · {p.modelo} · {p.base_url}"
        + (" [yellow](externo)[/yellow]" if prov.remoto else "")
    )
    itens = [
        {
            "ref": 1,
            "data": "2024-01-10 20:15",
            "duracao": 8,
            "texto": "Oi amor, chego em casa umas nove.",
            "duvidosa": False,
        },
        {
            "ref": 2,
            "data": "2024-01-10 20:20",
            "duracao": 21,
            "duvidosa": False,
            "texto": "Ô parceiro, separa aqueles cinquenta mil em espécie que o Fulano vai buscar amanhã no "
            "galpão, e não fala nada no telefone não.",
        },
        {
            "ref": 3,
            "data": "2024-01-10 20:22",
            "duracao": 12,
            "duvidosa": False,
            "texto": "Tranquilo, depois eu passo o Pix de dez mil pra conta da empresa do cunhado.",
        },
    ]
    msgs = [
        {"role": "system", "content": mensagem_sistema("Teste sintético: lavagem de dinheiro.", CATEGORIAS_PADRAO)},
        {
            "role": "user",
            "content": mensagem_bloco(
                "Conversa de teste (dados fictícios)", {"resumo": "", "pessoas": [], "fios_abertos": []}, itens
            ),
        },
    ]
    try:
        r = prov.gerar(msgs, esquema_saida(CATEGORIAS_PADRAO), "triagem")
    except ErroLLM as e:
        raise _erro(str(e)) from e
    finally:
        prov.fechar()
    refs = sorted(x.get("ref") for x in r.dados.get("itens", []))
    console.print_json(json.dumps(r.dados, ensure_ascii=False))
    ok = refs == [1, 2, 3]
    console.print(
        f"{'[green]OK[/green]' if ok else '[red]itens faltando[/red]'} · refs {refs} · "
        f"{r.duracao_s:.1f}s · {r.tokens_entrada} tokens de entrada · {r.tokens_saida} de saída · "
        f"{r.tokens_saida / max(r.duracao_s, 0.01):.0f} tokens/s · modelo {r.modelo}"
    )


@llm_app.command("modelos")
def llm_modelos(
    perfil: Annotated[str | None, typer.Argument(help="Perfil (padrão: o ativo).")] = None, config: ConfigOpt = None
) -> None:
    """Lista os modelos disponíveis no servidor do perfil."""
    from kinsight.llm.provedores import ErroLLM, criar_provedor, perfil_por_nome

    nome, p = perfil_por_nome(_cfg(config), perfil)
    prov = criar_provedor(nome, p)
    try:
        for m in prov.modelos():
            console.print(m)
    except (ErroLLM, Exception) as e:
        raise _erro(str(e)) from e
    finally:
        prov.fechar()
