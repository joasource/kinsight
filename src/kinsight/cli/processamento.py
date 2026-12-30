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
    _rodar,
    _usuario_cli,
    console,
)

ETAPAS_MIDIA = ("texto_imagens", "texto_documentos", "fala_videos")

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
        str | None,
        typer.Option(
            help="Só esta etapa nos IDs: transcricao, texto_imagens, texto_documentos, fala_videos, descricao, "
            "classificacao ou sintese (midia = as três do texto das mídias)."
        ),
    ] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Feito, pendente e desatualizado em cada etapa (como a Central de processamento da interface)."""
    from kinsight.processamento import situacao

    etapas = ("transcricao", *ETAPAS_MIDIA, "descricao", "classificacao", "sintese")
    if etapa and etapa not in (*etapas, "midia"):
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
    tr, ti, td, fv, de, cl, si = (s[e] for e in etapas)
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
        # Feitos/total são anexos; "Faltam" são itens (o que o botão da Central processa): por isso a coluna nem
        # sempre fecha com a diferença, e a observação diz a unidade.
        *(
            (
                nome,
                e["feitos"],
                e["com_arquivo"],
                e["pendentes"],
                f"anexos; faltam {e['pendentes']} itens"
                + (f" · {e['falhas']} com falha (tentados de novo a cada rodada)" if e.get("falhas") else ""),
            )
            for nome, e in (
                ("Texto das imagens (OCR)", ti),
                ("Texto dos documentos (PDF)", td),
                ("Fala dos vídeos", fv),
            )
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
    if h := s.get("hashes"):
        obs = f"sem SHA-256 {h['sem_sha256']} · sem MD5 {h['sem_md5']}"
        if h["pendentes"]:
            obs += " · kinsight fontes hashes"
        linhas.append(
            (
                "Hashes dos arquivos",
                h["com_arquivo"] - h["pendentes"],
                h["com_arquivo"],
                h["pendentes"],
                obs,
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
        (
            "texto_imagens",
            "Texto das imagens (OCR): itens",
            ti["ids"],
            f"kinsight midia extrair --tipos imagem {opcoes('--anexo', ti['anexos'])}",
        ),
        (
            "texto_documentos",
            "Texto dos documentos (PDF): itens",
            td["ids"],
            f"kinsight midia extrair --tipos documento {opcoes('--anexo', td['anexos'])}",
        ),
        (
            "fala_videos",
            "Fala dos vídeos: itens",
            fv["ids"],
            f"kinsight midia extrair --tipos video {opcoes('--anexo', fv['anexos'])}",
        ),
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
        if (etapa and chave != etapa and not (etapa == "midia" and chave in ETAPAS_MIDIA)) or not xs:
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
        ("texto_imagens", "OCR"),
        ("texto_documentos", "PDF"),
        ("fala_videos", "Fala vídeos"),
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


ETAPAS_LANCAR = ("transcricao", "midia", *ETAPAS_MIDIA, "descricao", "classificacao")
ETAPAS_LANCAR_CASO = ("rostos", "vozes", "identificadores", "busca", "sintese")


@processamento_app.command("lancar")
def processamento_lancar(
    etapa: Annotated[
        list[str] | None,
        typer.Option(
            "--etapa",
            help="Etapa a completar (repetível): "
            + ", ".join((*ETAPAS_LANCAR, *ETAPAS_LANCAR_CASO))
            + ". midia = as três do texto das mídias.",
        ),
    ] = None,
    fonte: Annotated[list[int] | None, typer.Option(help="Só os itens destas fontes (repetível).")] = None,
    conversa: Annotated[int | None, typer.Option(help="Só esta conversa (só as etapas de itens).")] = None,
    refazer: Annotated[
        bool, typer.Option("--refazer", help="Todos os elegíveis, sobrescrevendo o resultado anterior.")
    ] = False,
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM (classificação, descrição e síntese).")] = None,
    paralelo: Annotated[
        int | None, typer.Option(min=1, max=64, help="Conversas ao mesmo tempo na classificação.")
    ] = None,
    promocoes: Annotated[
        bool, typer.Option("--promocoes", help="Classificar também Promoções e Social do Gmail.")
    ] = False,
    atividade: Annotated[
        bool, typer.Option("--atividade", help="Classificar também navegação, apps e vídeos da Minha Atividade.")
    ] = False,
    google_fotos: Annotated[bool, typer.Option("--google-fotos", help="Incluir o Google Fotos.")] = False,
    fila: Annotated[
        bool,
        typer.Option(
            "--fila", help="Só põe na fila (o servidor executa), como o botão da Central; sem isto roda aqui."
        ),
    ] = False,
    simular: Annotated[
        bool, typer.Option("--simular", help="Mostra as tarefas que seriam criadas e não cria.")
    ] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Completa o que falta nas etapas da Central, com as mesmas contas do botão da interface.

    Sem --fila, as tarefas rodam em sequência neste processo (como os outros comandos que processam); com --fila
    elas ficam na fila do caso e quem as executa é o servidor (útil com o contêiner no ar: nunca rode o processamento
    pesado do host sobre a mesma pasta de dados). --json só vale com --fila ou --simular."""
    from kinsight import tarefas
    from kinsight.processamento import lancar_etapas

    validas = (*ETAPAS_LANCAR, *ETAPAS_LANCAR_CASO)
    if not etapa:
        raise _erro(f"Informe ao menos uma --etapa ({', '.join(validas)}).")
    invalidas = [e for e in etapa if e not in validas]
    if invalidas:
        raise _erro(f"Etapa inválida: {', '.join(invalidas)} (use {', '.join(validas)}).")
    if como_json and not (fila or simular):
        raise _erro("--json só vale com --fila ou --simular (rodando aqui a saída é a barra de progresso).")
    cfg, inst, c, conn = _caso(config, caso)
    try:
        pedidos = lancar_etapas(
            conn,
            cfg,
            list(etapa),
            conversa=conversa,
            fontes=fonte or [],
            perfil=perfil,
            paralelo=paralelo,
            refazer=refazer,
            promocoes=promocoes,
            atividade=atividade,
            google_fotos=google_fotos,
        )
        if not pedidos:
            if como_json:
                _json([])
            else:
                console.print("Nada falta nas etapas escolhidas.")
            return
        if simular:
            if como_json:
                _json([{"operacao": o, "parametros": p} for o, p in pedidos])
            else:
                for o, p in pedidos:
                    if "itens" in p:  # a lista de itens é longa: só a contagem e os passos
                        resto = f"{len(p['itens'])} itens · passos {', '.join(p['passos'])}"
                        resto += f" · tipos {', '.join(p['tipos'])}" if p.get("tipos") else ""
                    else:
                        resto = str(p)
                    console.print(f"[bold]{o}[/bold] · {resto}", highlight=False, soft_wrap=True)
            return
        criadas = []
        if fila:
            for o, p in pedidos:
                criadas.append(tarefas.criar(inst, c, conn, o, p, usuario=_usuario_cli(), origem="cli"))
    except (ValueError, OSError) as e:
        raise _erro(str(e)) from e
    finally:
        conn.close()
    if fila:
        if como_json:
            _json([{"tarefa": t["id"], "operacao": t["operacao"], "titulo": t["titulo"]} for t in criadas])
        else:
            for t in criadas:
                console.print(f"Na fila: tarefa #{t['id']} · {t['titulo']}")
        return
    for o, p in pedidos:
        _rodar(config, caso, o, p)
