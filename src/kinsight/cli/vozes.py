"""Transcrição (faster-whisper), versão adotada e agrupamento por voz."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _caso,
    _erro,
    _json,
    _rodar,
    _usuario_cli,
    app,
    console,
)


@app.command()
def transcrever(
    escopo: Annotated[str, typer.Option(help="relevantes | duvidosas | todos")] = "relevantes",
    avaliacao: Annotated[str | None, typer.Option(help="Só os áudios desta avaliação às cegas.")] = None,
    conversa: Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível).")] = None,
    limite: Annotated[int | None, typer.Option(help="No máximo N áudios.")] = None,
    modelo: Annotated[str | None, typer.Option(help="Modelo Whisper (padrão: transcricao.modelo).")] = None,
    refazer: Annotated[bool, typer.Option("--refazer", help="Transcrever de novo os já feitos.")] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Só a estimativa.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Nova transcrição com faster-whisper, gravada como versão (a do IPED não é alterada)."""
    params = {
        "escopo": escopo,
        "avaliacao": avaliacao,
        "conversas": conversa or [],
        "limite": limite,
        "modelo": modelo,
        "refazer": refazer,
    }
    if simular:
        from kinsight.casos import ler_config
        from kinsight.tarefas.base import operacao

        _, _, c, conn = _caso(config, caso)
        op = operacao("transcrever")
        try:
            r = op.prever(op.Params.model_validate(params), conn, ler_config(conn, c.nome))
        except ValueError as e:
            raise _erro(str(e)) from e
        console.print(
            f"{r['modelo']}: {r['pendentes']} de {r['audios']} áudios a transcrever · {r['horas_audio']} h "
            f"de áudio · ~{r['segundos'] // 60} min"
        )
        return
    r = _rodar(config, caso, "transcrever", params)
    console.print(
        f"{r['versao']}: {r['transcritos']} transcritos · {r['herdados']} herdados · {r['suspeitas']} "
        f"suspeitos · {r['sem_arquivo']} sem arquivo" + (f" · {r['velocidade']}× tempo real" if r["velocidade"] else "")
    )


@app.command()
def adotar(
    versao: Annotated[str, typer.Argument(help='Ex.: whisper:large-v3:fp16; "iped" volta ao original.')],
    incluir_suspeitas: Annotated[bool, typer.Option("--incluir-suspeitas")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Passa a usar outra versão da transcrição (com cópia de segurança e auditoria)."""
    r = _rodar(config, caso, "adotar_transcricao", {"versao": versao, "incluir_suspeitas": incluir_suspeitas})
    console.print(
        f"{r['trocados']} áudios passaram a usar {versao}. Rode depois: kinsight indexar e kinsight analisar."
    )


@app.command("transcricoes-importar")
def transcricoes_importar(
    arquivo: Annotated[Path, typer.Argument(help='Arquivo "Levar todas" do editor (kinsight-transcricoes-do-pacote).')],
    aplicar: Annotated[bool, typer.Option("--aplicar", help="Grava no caso (sem isto só mostra a prévia).")] = False,
    conflitos: Annotated[
        str, typer.Option(help="Onde o caso já tem outra transcrição manual: manter (padrão) ou substituir.")
    ] = "manter",
    exigir_sha: Annotated[
        bool, typer.Option("--exigir-sha", help="Recusa transcrição sem o SHA-256 da mídia no arquivo.")
    ] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Traz para o caso as transcrições escritas à mão no leitor/portátil (prévia; --aplicar confirma)."""
    import json as _json_mod

    from kinsight import transcricoes_importar as ti

    try:
        dados = _json_mod.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise _erro(f"Não consegui ler {arquivo}: {e}") from e
    _, _, _, conn = _caso(config, caso)
    try:
        try:
            p = ti.previa(conn, dados)
            decisoes = ti.decisoes_padrao(p, conflitos)
            r = ti.aplicar(conn, dados, decisoes, _usuario_cli(), exigir_sha=exigir_sha) if aplicar else None
        except ti.ArquivoInvalido as e:
            raise _erro(str(e)) from e
    finally:
        conn.close()
    if como_json:
        _json({"previa": p, "aplicado": r})
        return
    nomes = {
        "novo": "novas",
        "igual": "já iguais no caso",
        "conflito": "em conflito (o caso já tem outra manual)",
        "outra_midia": "de OUTRA mídia (SHA-256 não confere; ignoradas)",
        "fora_do_caso": "de itens que o caso não tem",
        "nao_e_audio": "de itens que não são áudio",
    }
    for k, rotulo in nomes.items():
        if p["contagem"].get(k):
            console.print(f"{p['contagem'][k]} {rotulo}")
    if p["sem_sha"]:
        console.print(f"[yellow]{p['sem_sha']} sem SHA-256 no arquivo (não dá para conferir a mídia).[/yellow]")
    if r is None:
        console.print("Prévia apenas. Rode de novo com --aplicar para gravar.")
        return
    console.print(f"[green]{r['aplicadas']} transcrição(ões) manual(is) gravada(s).[/green]")


@app.command()
def vozes(
    limiar: Annotated[float | None, typer.Option(help="Semelhança mínima (padrão: vozes.limiar = 0,5).")] = None,
    so_agrupar: Annotated[bool, typer.Option("--so-agrupar", help="Só refaz o agrupamento e as sugestões.")] = False,
    refazer_vetores: Annotated[bool, typer.Option("--refazer-vetores")] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Só a estimativa.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Agrupa os áudios pela voz e sugere titulares e contatos (pista, não perícia de locutor)."""
    params = {"limiar": limiar, "so_agrupar": so_agrupar, "refazer_vetores": refazer_vetores}
    if simular:
        from kinsight.casos import ler_config
        from kinsight.tarefas.base import operacao

        _, _, c, conn = _caso(config, caso)
        op = operacao("agrupar_vozes")
        r = op.prever(op.Params.model_validate(params), conn, ler_config(conn, c.nome))
        console.print(
            f"{r['pendentes']} áudios sem impressão de voz · {r['horas_audio']} h · "
            f"~{r['segundos'] // 60} min · limiar {r['limiar']}"
        )
        return
    r = _rodar(config, caso, "agrupar_vozes", params)
    console.print(
        f"{r['vozes']} vozes · {r['audios_com_voz']} áudios com voz · {r['sem_voz']} sem voz definida · "
        f"{r['sugestoes']} sugestões de identidade — revise na página Vozes."
    )
