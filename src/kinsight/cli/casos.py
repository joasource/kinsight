"""Casos: criar, listar, escolher o padrão, configurar, empacotar e importar."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _caso,
    _cfg,
    _erro,
    _inst,
    _json,
    _rodar,
    _usuario_cli,
    console,
)

caso_app = typer.Typer(help="Casos: criar, listar, escolher o padrão, configurar.", no_args_is_help=True)

# ─── Casos ───────────────────────────────────────────────────────────────────


@caso_app.command("listar")
def caso_listar(config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Lista os casos cadastrados."""
    from kinsight.casos import caso_padrao, listar_casos
    from kinsight.db import connect

    _, inst = _inst(config)
    padrao = caso_padrao(inst)
    linhas = []
    for c in listar_casos(inst):
        itens = None
        if c.db_path.is_file():
            conn = connect(c.db_path)
            try:
                itens = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
            except Exception:
                itens = None
            finally:
                conn.close()
        linhas.append(c.publico() | {"itens": itens, "padrao": c.slug == padrao, "disponivel": c.db_path.is_file()})
    if como_json:
        return _json(linhas)
    if not linhas:
        console.print('Nenhum caso. Crie um: [bold]kinsight caso criar "Nome do caso"[/bold]')
        return None
    t = Table()
    for col in ("", "slug", "nome", "itens", "pasta", "situação"):
        t.add_column(col)
    for c in linhas:
        sit = "arquivado" if c["arquivado"] else ("[red]pasta ausente[/red]" if not c["disponivel"] else "ativo")
        t.add_row(
            "★" if c["padrao"] else "",
            c["slug"],
            c["nome"],
            str(c["itens"] if c["itens"] is not None else "—"),
            c["pasta"],
            sit,
        )
    console.print(t)
    return None


@caso_app.command("criar")
def caso_criar(
    nome: Annotated[str, typer.Argument(help="Nome do caso.")],
    pasta: Annotated[Path | None, typer.Option(help="Pasta do caso (padrão: data/casos/<slug>).")] = None,
    descricao: Annotated[str | None, typer.Option(help="Descrição.")] = None,
    timezone: Annotated[str | None, typer.Option(help="Fuso do caso (padrão: config.yaml).")] = None,
    config: ConfigOpt = None,
) -> None:
    """Cria um caso novo (banco próprio) e o define como padrão."""
    from kinsight.casos import CasoErro, criar_caso, definir_caso_padrao

    cfg, inst = _inst(config)
    try:
        caso = criar_caso(cfg, inst, nome, pasta=pasta, descricao=descricao, timezone=timezone, usuario=_usuario_cli())
    except (CasoErro, ValueError) as e:
        raise _erro(str(e)) from e
    definir_caso_padrao(inst, caso.slug)
    console.print(f"[green]Caso criado:[/green] {caso.nome} ([bold]{caso.slug}[/bold]) em {caso.pasta}")
    console.print("Agora importe os dados: [bold]kinsight fontes ufdr <relatório.ufdr>[/bold]")


@caso_app.command("anexar")
def caso_anexar(
    pasta: Annotated[Path, typer.Argument(help="Pasta que contém caso.db.")], config: ConfigOpt = None
) -> None:
    """Registra uma pasta de caso já existente (copiada, restaurada…)."""
    from kinsight.casos import CasoErro, anexar_caso

    _, inst = _inst(config)
    try:
        caso = anexar_caso(inst, pasta, usuario=_usuario_cli())
    except CasoErro as e:
        raise _erro(str(e)) from e
    console.print(f"[green]Caso anexado:[/green] {caso.nome} ([bold]{caso.slug}[/bold])")


@caso_app.command("caminhos")
def caso_caminhos(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Mostra os caminhos gravados no banco e quantos abrem neste computador (só leitura)."""
    from kinsight import caminhos

    _, _, c, conn = _caso(config, caso)
    try:
        d = caminhos.diagnostico(conn, c.pasta)
    finally:
        conn.close()
    if como_json:
        _json(d)
        return
    pc = d["pasta_caso"]
    console.print(f"Pasta do caso: gravada [bold]{pc['registrada']}[/bold] · agora [bold]{pc['atual']}[/bold]")
    if pc["mudou"]:
        console.print("[yellow]A pasta do caso mudou: kinsight caso reapontar ajusta os caminhos.[/yellow]")
    t = Table("tabela.coluna", "raiz", "arquivos", "amostra que abre")
    for r in d["raizes"]:
        cor = "green" if r["amostra_abre"] == r["amostra"] else "red" if r["amostra_abre"] == 0 else "yellow"
        t.add_row(
            f"{r['tabela']}.{r['coluna']}",
            r["raiz"],
            str(r["arquivos"]),
            f"[{cor}]{r['amostra_abre']}/{r['amostra']}[/{cor}]",
        )
    console.print(t)
    for f in d["fontes"]:
        marca = "[green]ok[/green]" if f["existe"] else "[red]não encontrado[/red]"
        console.print(f"Fonte #{f['id']}: {f['caminho']} — {marca}")
    faltam = [z for z in d["zips"] if not z["existe"]]
    if d["zips"]:
        console.print(f"Zips da Apple ou do Google: {len(d['zips']) - len(faltam)} de {len(d['zips'])} acessíveis")


@caso_app.command("reapontar")
def caso_reapontar(
    origens: Annotated[
        Path | None,
        typer.Option(
            help="Pasta onde estão os UFDR e zips neste computador (achados por nome e tamanho).", exists=True
        ),
    ] = None,
    de: Annotated[str | None, typer.Option("--de", help="Prefixo antigo a trocar (com --para).")] = None,
    para: Annotated[str | None, typer.Option("--para", help="Prefixo novo.")] = None,
    motivo: Annotated[str, typer.Option("--motivo", "-m", help="Motivo (fica na auditoria).")] = "Caminhos reapontados",
    previa: Annotated[bool, typer.Option("--previa", help="Só mostra o que seria trocado, sem gravar.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Conserta os caminhos do banco (caso vindo de outro computador): pasta do caso, UFDR, zips e trocas de prefixo."""
    from kinsight import caminhos

    if previa:
        _, _, c, conn = _caso(config, caso)
        try:
            pl = caminhos.plano(conn, c.pasta, pasta_origens=str(origens) if origens else None, antigo=de, novo=para)
        finally:
            conn.close()
        for x in pl["prefixos"]:
            console.print(f"{x['antigo']} → {x['novo']} ({x['motivo']})")
        for x in pl["exatos"]:
            console.print(f"{x['antigo']} → {x['novo']}")
        console.print(f"Da amostra de {pl['amostrados']} caminhos, {pl['abririam']} passariam a abrir.")
        if not pl["prefixos"] and not pl["exatos"]:
            console.print("Nada a trocar.")
        return
    r = _rodar(
        config,
        caso,
        "reapontar_caminhos",
        {"pasta_origens": str(origens.resolve()) if origens else None, "antigo": de, "novo": para, "motivo": motivo},
    )
    console.print(f"{r['valores_alterados']} valores alterados · cópia de segurança: {r['backup']}")


@caso_app.command("exportar-resultados")
def caso_exportar_resultados(
    destino: Annotated[Path | None, typer.Option(help="Pasta de saída (padrão: exports/resultados/).")] = None,
    sem_transcricoes: Annotated[bool, typer.Option("--sem-transcricoes", help="Não leva as transcrições.")] = False,
    sem_extracoes: Annotated[bool, typer.Option("--sem-extracoes", help="Não leva o texto das mídias.")] = False,
    sem_classificacoes: Annotated[
        bool, typer.Option("--sem-classificacoes", help="Não leva as classificações da IA.")
    ] = False,
    sem_fatos: Annotated[bool, typer.Option("--sem-fatos", help="Não leva os fatos da síntese.")] = False,
    sem_temas: Annotated[bool, typer.Option("--sem-temas", help="Não leva os temas da síntese.")] = False,
    sem_dossies: Annotated[bool, typer.Option("--sem-dossies", help="Não leva os dossiês.")] = False,
    sem_fios: Annotated[bool, typer.Option("--sem-fios", help="Não leva os fios abertos.")] = False,
    com_decisoes: Annotated[
        bool, typer.Option("--com-decisoes", help="Leva as decisões do analista (ajustes, triagem, revisão).")
    ] = False,
    sem_vozes: Annotated[bool, typer.Option("--sem-vozes", help="Não leva as vozes.")] = False,
    sem_rostos: Annotated[bool, typer.Option("--sem-rostos", help="Não leva os rostos.")] = False,
    com_embeddings: Annotated[bool, typer.Option("--com-embeddings", help="Leva os embeddings (pesados).")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Só os resultados da análise (transcrições, mídias, classificações da IA) num .zip pequeno, para levar."""
    if destino:
        destino.mkdir(parents=True, exist_ok=True)
    r = _rodar(
        config,
        caso,
        "exportar_resultados",
        {
            "destino": str(destino.resolve()) if destino else None,
            "transcricoes": not sem_transcricoes,
            "extracoes": not sem_extracoes,
            "classificacoes": not sem_classificacoes,
            "fatos": not sem_fatos,
            "temas": not sem_temas,
            "dossies": not sem_dossies,
            "fios": not sem_fios,
            "decisoes": com_decisoes,
            "vozes": not sem_vozes,
            "rostos": not sem_rostos,
            "embeddings": com_embeddings,
        },
    )
    console.print(f"[green]{r['arquivo']}[/green] · {r['tamanho'] / 1e6:.1f} MB")
    console.print(f"SHA-256: [bold]{r['sha256']}[/bold] · registros: {r['linhas']}")


def _alvo_do_exemplo(ex: dict) -> str:
    """Onde está o conflito, pelo que cada domínio aponta (item, anexo, conversa, nome, arquivo de rosto)."""
    partes = [
        f"{rot} {ex[k]}" for k, rot in (("item", "item"), ("anexo", "anexo"), ("conversa", "conversa")) if k in ex
    ]
    if ex.get("nome"):
        partes.append(f"“{ex['nome']}”")
    if ex.get("sha256"):
        partes.append(f"arquivo {ex['sha256'][:12]}" + (f" ({ex['motor']})" if ex.get("motor") else ""))
    detalhe = [f"{rot} {ex[k]}" for k, rot in (("tipo", "tipo"), ("versao", "versão")) if ex.get(k)]
    return f"{ex['dominio']}: {' · '.join(partes) or '?'}" + (f" ({', '.join(detalhe)})" if detalhe else "")


@caso_app.command("importar-resultados")
def caso_importar_resultados(
    arquivo: Annotated[Path, typer.Argument(help="Pacote de resultados (.zip).", exists=True, dir_okay=False)],
    sem_transcricoes: Annotated[bool, typer.Option("--sem-transcricoes", help="Não importa as transcrições.")] = False,
    sem_extracoes: Annotated[bool, typer.Option("--sem-extracoes", help="Não importa o texto das mídias.")] = False,
    sem_classificacoes: Annotated[
        bool, typer.Option("--sem-classificacoes", help="Não importa as classificações da IA.")
    ] = False,
    sem_fatos: Annotated[bool, typer.Option("--sem-fatos", help="Não importa os fatos da síntese.")] = False,
    sem_temas: Annotated[bool, typer.Option("--sem-temas", help="Não importa os temas da síntese.")] = False,
    sem_dossies: Annotated[bool, typer.Option("--sem-dossies", help="Não importa os dossiês.")] = False,
    sem_fios: Annotated[bool, typer.Option("--sem-fios", help="Não importa os fios abertos.")] = False,
    com_decisoes: Annotated[
        bool, typer.Option("--com-decisoes", help="Importa as decisões do analista (só onde ainda não há decisão).")
    ] = False,
    sem_vozes: Annotated[bool, typer.Option("--sem-vozes", help="Não importa as vozes.")] = False,
    sem_rostos: Annotated[bool, typer.Option("--sem-rostos", help="Não importa os rostos.")] = False,
    com_embeddings: Annotated[bool, typer.Option("--com-embeddings", help="Importa os embeddings.")] = False,
    motivo: Annotated[str, typer.Option("--motivo", "-m", help="Motivo (fica na auditoria).")] = (
        "Resultados trazidos de outro computador"
    ),
    previa: Annotated[bool, typer.Option("--previa", help="Só mostra o que seria mesclado, sem gravar.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Mescla no caso os resultados de outro computador: só acrescenta; conflito fica com o que já está aqui."""
    params = {
        "arquivo": str(arquivo.resolve()),
        "transcricoes": not sem_transcricoes,
        "extracoes": not sem_extracoes,
        "classificacoes": not sem_classificacoes,
        "fatos": not sem_fatos,
        "temas": not sem_temas,
        "dossies": not sem_dossies,
        "fios": not sem_fios,
        "decisoes": com_decisoes,
        "vozes": not sem_vozes,
        "rostos": not sem_rostos,
        "embeddings": com_embeddings,
        "motivo": motivo,
    }
    if previa:
        from pydantic import ValidationError

        from kinsight import resultados
        from kinsight.casos import ler_config
        from kinsight.tarefas.base import operacao

        _, _, c, conn = _caso(config, caso)
        op = operacao("importar_resultados")
        try:
            # a mesma prévia da tela: valida os parâmetros e o pacote, e devolve o que a mescla faria
            p_op = op.Params.model_validate(params)
            op.validar(p_op, conn)
            r = op.prever(p_op, conn, ler_config(conn, c.nome))
        except ValidationError as e:
            raise _erro("; ".join(err["msg"] for err in e.errors())) from e
        except (ValueError, OSError) as e:
            raise _erro(str(e)) from e
        finally:
            conn.close()
        p = r["pacote"]
        console.print(f"Pacote de {p['caso']} · {p['gerado_em']} · {p['computador']} · kinsight {p['kinsight']}")
        for f in r["fontes"]:
            console.print(
                f"  fonte {f['rotulo'] or f['arquivo']}: {'no caso' if f['no_caso'] else '[red]não está no caso[/red]'}"
            )
        t = Table("tipo", "lidos", "novos", "já existiam", "conflitos", "sem item", "arquivo diferente")
        for d, st in r["por_dominio"].items():
            t.add_row(
                d,
                *(
                    str(st[k])
                    for k in ("lidos", "novos", "iguais", "conflitos", "sem_correspondencia", "arquivo_diferente")
                ),
            )
        console.print(t)
        for ex in r["conflitos_exemplos"]:
            console.print(f"  [yellow]conflito[/yellow] {_alvo_do_exemplo(ex)}")
        for texto in resultados.pendencias(r["por_dominio"]):
            console.print(f"  Depois de importar: {texto}")
        return
    r = _rodar(config, caso, "importar_resultados", params)
    console.print(f"Cópia de segurança: {r['backup']}")


@caso_app.command("empacotar")
def caso_empacotar(
    motivo: Annotated[str, typer.Option("--motivo", "-m", help="Motivo (fica na auditoria do caso).")],
    destino: Annotated[Path | None, typer.Option(help="Pasta de saída (padrão: exports/pacotes-caso/).")] = None,
    sem_externos: Annotated[
        bool, typer.Option("--sem-externos", help="Não leva os áudios de fora da pasta do caso.")
    ] = False,
    sem_exports: Annotated[bool, typer.Option("--sem-exports", help="Não leva exportações e relatórios.")] = False,
    com_backups: Annotated[bool, typer.Option("--com-backups", help="Leva também os backups do caso.")] = False,
    sem_indices: Annotated[
        bool, typer.Option("--sem-indices", help="Não leva os índices de acesso aos zips do Google.")
    ] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """O caso inteiro num .zip (banco, mídias, áudios, SHA256SUMS) para levar a outra instalação."""
    if destino:
        destino.mkdir(parents=True, exist_ok=True)
    r = _rodar(
        config,
        caso,
        "empacotar_caso",
        {
            "motivo": motivo,
            "destino": str(destino.resolve()) if destino else None,
            "externos": not sem_externos,
            "exports": not sem_exports,
            "backups": com_backups,
            "indices": not sem_indices,
        },
    )
    console.print(f"[green]{r['arquivo']}[/green] · {r['tamanho'] / 1e6:.1f} MB · {r['arquivos']} arquivos")
    console.print(f"SHA-256: [bold]{r['sha256']}[/bold]")
    if r["ausentes"]:
        console.print(
            f"[yellow]{r['ausentes']} arquivo(s) registrado(s) no banco não estavam no disco "
            "(lista no pacote.json).[/yellow]"
        )


@caso_app.command("importar")
def caso_importar(
    arquivo: Annotated[Path, typer.Argument(help="Pacote do caso (.kinsight.zip).", exists=True, dir_okay=False)],
    motivo: Annotated[str, typer.Option("--motivo", "-m", help="Motivo (fica na auditoria do caso).")],
    pasta_mae: Annotated[Path | None, typer.Option(help="Onde criar a pasta do caso (padrão: data/casos).")] = None,
    pasta_zips: Annotated[
        Path | None,
        typer.Option(help="Onde estão os zips da Apple ou do Google (não vão no pacote).", exists=True),
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """Cria um caso novo a partir de um pacote, conferindo o SHA-256 de cada arquivo."""
    from kinsight.casos import CasoErro, criar_caso_para_pacote, descartar_caso_novo

    cfg, inst = _inst(config)
    arq = str(arquivo.resolve())
    try:
        novo = criar_caso_para_pacote(
            cfg, inst, arq, pasta_mae=pasta_mae.resolve() if pasta_mae else None, usuario=_usuario_cli()
        )
    except CasoErro as e:
        raise _erro(str(e)) from e
    try:
        r = _rodar(
            config,
            novo.slug,
            "importar_pacote_caso",
            {"arquivo": arq, "motivo": motivo, "pasta_zips": str(pasta_zips.resolve()) if pasta_zips else None},
        )
    except typer.Exit:
        if not inst.execute("SELECT 1 FROM tarefas WHERE caso_id = ?", (novo.id,)).fetchone():
            descartar_caso_novo(inst, novo)  # recusado antes de começar: não deixa caso vazio
        else:
            console.print(
                f"[yellow]O caso vazio {novo.slug} criado para a importação pode ser apagado "
                f"(kinsight admin apagar-caso {novo.slug} …).[/yellow]"
            )
        raise
    console.print(f"[green]Caso importado:[/green] {r['caso']['nome']} ([bold]{novo.slug}[/bold]) em {r['pasta']}")
    console.print(
        f"{r['arquivos']} arquivos conferidos · {r['localizados']} localizados · "
        f"{r['nao_localizados']} não localizados · SHA-256 do pacote {r['sha256']}"
    )
    if r["zips"]:
        cor = "yellow" if r["zips_nao_localizados"] else "green"
        console.print(
            f"[{cor}]Retorno da Apple ou do Google: {r['zips_localizados']} de {r['zips']} zips acessíveis.[/{cor}]"
        )


@caso_app.command("usar")
def caso_usar(slug: str, config: ConfigOpt = None) -> None:
    """Define o caso padrão dos comandos (sobreponível com --caso ou KINSIGHT_CASO)."""
    from kinsight.casos import CasoErro, definir_caso_padrao

    _, inst = _inst(config)
    try:
        definir_caso_padrao(inst, slug)
    except CasoErro as e:
        raise _erro(str(e)) from e
    console.print(f"Caso padrão: [bold]{slug}[/bold]")


@caso_app.command("mostrar")
def caso_mostrar(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Mostra a configuração do caso."""
    from kinsight.casos import ler_config

    _, _, c, conn = _caso(config, caso)
    cc = ler_config(conn, c.nome)
    dados = c.publico() | {"config": cc.model_dump()}
    if como_json:
        return _json(dados)
    t = Table(title=f"Caso {c.slug}", show_header=False)
    t.add_row("pasta", str(c.pasta))
    for k, v in cc.model_dump().items():
        t.add_row(k, str(v if v is not None else "—"))
    console.print(t)
    return None


@caso_app.command("definir")
def caso_definir(
    valores: Annotated[
        list[str],
        typer.Argument(
            help="chave=valor (nome, descricao, timezone, "
            "sessao_gap_minutos, confianca_baixa, briefing, "
            "categorias, llm_perfil, autorizacao_llm_externo, "
            "autorizacao_entre_casos). "
            "Use chave=@arquivo para ler o valor de um arquivo; "
            "categorias em JSON."
        ),
    ],
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Altera a configuração do caso. Ex.: kinsight caso definir sessao_gap_minutos=30"""
    from kinsight.casos import atualizar_config

    _, inst, c, conn = _caso(config, caso)
    mudancas = {}
    for v in valores:
        if "=" not in v:
            raise _erro(f"Use chave=valor (recebido: {v})")
        k, val = v.split("=", 1)
        k, val = k.strip(), val.strip()
        if val.startswith("@"):
            arq = Path(val[1:]).expanduser()
            if not arq.is_file():
                raise _erro(f"Arquivo não encontrado: {arq}")
            val = arq.read_text(encoding="utf-8").strip()
        if k == "categorias":
            try:
                val = json.loads(val)
            except json.JSONDecodeError as e:
                raise _erro(f"categorias: JSON inválido ({e})") from e
        if k == "llm_perfil" and val:
            from kinsight.llm.provedores import perfil_por_nome

            try:
                perfil_por_nome(_cfg(config), val)
            except ValueError as e:
                raise _erro(str(e)) from e
        mudancas[k] = val or None
    try:
        _, reprocessar = atualizar_config(inst, c, conn, mudancas, _usuario_cli())
    except ValueError as e:
        raise _erro(str(e)) from e
    console.print("[green]Configuração salva.[/green]")
    if reprocessar:
        console.print(
            f"[yellow]{', '.join(reprocessar)} mudou:[/yellow] rode [bold]kinsight reprocessar[/bold] "
            "para aplicar ao acervo."
        )


@caso_app.command("arquivar")
def caso_arquivar(
    slug: str, reativar: Annotated[bool, typer.Option(help="Desfaz o arquivamento.")] = False, config: ConfigOpt = None
) -> None:
    """Arquiva (oculta da lista) ou reativa um caso. Nada é apagado."""
    from kinsight.casos import CasoErro, arquivar_caso
    from kinsight.db import audit

    _, inst = _inst(config)
    try:
        arquivar_caso(inst, slug, not reativar)
    except CasoErro as e:
        raise _erro(str(e)) from e
    audit(inst, _usuario_cli(), "caso_reativar" if reativar else "caso_arquivar", slug)
    console.print(f"Caso {slug} {'reativado' if reativar else 'arquivado'}.")
