"""Texto das mídias anexadas."""

from __future__ import annotations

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
    console,
)

midia_app = typer.Typer(
    help="Texto das mídias anexadas (OCR, PDF, fala dos vídeos, descrição por IA).", no_args_is_help=True
)


@midia_app.command("extrair")
def midia_extrair(
    tipos: Annotated[
        str, typer.Option(help="imagem,documento,video (separados por vírgula).")
    ] = "imagem,documento,video",
    visao: Annotated[
        bool, typer.Option("--visao", help="Descrever as imagens e analisar os vídeos com o modelo de visão do perfil.")
    ] = False,
    perfil: Annotated[str | None, typer.Option(help="Perfil de LLM para a visão (padrão: o do caso).")] = None,
    conversa: Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível).")] = None,
    anexo: Annotated[
        list[int] | None, typer.Option(help="Só estes anexos, pelo ID (repetível; o ID aparece nos avisos de falha).")
    ] = None,
    limite: Annotated[int | None, typer.Option(help="No máximo N anexos.")] = None,
    refazer: Annotated[bool, typer.Option("--refazer", help="Processar de novo o que já foi extraído.")] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Só a prévia.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Extrai o texto das imagens (OCR), dos PDFs e a fala dos vídeos; opcionalmente descreve as imagens e analisa os
    vídeos (quadros + texto na tela + fala) com IA."""
    escolhidos = {t.strip() for t in tipos.split(",") if t.strip()}
    invalidos = escolhidos - {"imagem", "documento", "video"}
    if invalidos:
        raise _erro(f"Tipo inválido: {', '.join(sorted(invalidos))} (use imagem, documento, video).")
    params = {
        "imagens": "imagem" in escolhidos,
        "documentos": "documento" in escolhidos,
        "videos": "video" in escolhidos,
        "visao": visao,
        "perfil": perfil,
        "conversas": conversa or [],
        "anexos": anexo or [],
        "limite": limite,
        "refazer": refazer,
    }
    if simular:
        from kinsight.casos import ler_config
        from kinsight.tarefas.base import operacao

        _, _, c, conn = _caso(config, caso)
        op = operacao("extrair_midia")
        try:
            pr = op.Params.model_validate(params)
            op.validar(pr, conn)
            r = op.prever(pr, conn, ler_config(conn, c.nome))
        except (ValueError, RuntimeError) as e:
            raise _erro(str(e)) from e
        if como_json:
            _json(r)
            return
        for tipo, d in r["por_tipo"].items():
            console.print(
                f"{tipo}: {d['pendentes']} a processar de {d['anexos']} ({d['com_arquivo']} com arquivo) · "
                f"~{d['provaveis_miniaturas']} prováveis miniaturas"
                + (f" · {d['descricao_pendentes']} a descrever" if "descricao_pendentes" in d else "")
            )
        console.print(f"Tempo estimado: ~{max(r['segundos'] // 60, 1)} min")
        return
    r = _rodar(config, caso, "extrair_midia", params)
    if como_json:
        _json(r)
        return
    for nome, st in r.items():
        console.print(
            f"{nome}: {st['com_texto']} com texto · {st['vazias']} sem texto · {st['miniaturas']} miniaturas "
            f"· {st['herdados']} herdados · {st['sem_arquivo']} sem arquivo · {st['ilegiveis']} ilegíveis "
            f"· {st['falhas']} falhas"
        )


@midia_app.command("miniaturas")
def midia_miniaturas(
    fonte: Annotated[int | None, typer.Option(help="Só esta fonte (padrão: todas).")] = None,
    paralelo: Annotated[int, typer.Option(help="Miniaturas ao mesmo tempo (1 a 16).")] = 8,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Faz antes as miniaturas da galeria (fotos, vídeos e capas de PDF) que ainda faltam."""
    r = _rodar(config, caso, "preparar_miniaturas", {"fonte_id": fonte, "paralelo": paralelo})
    if como_json:
        _json(r)
        return
    console.print(
        f"{r['feitas']} feitas · {r['ja_existiam']} já existiam · {r['com_senha']} PDFs com senha · "
        f"{r['falhas']} falhas"
    )


@midia_app.command("situacao")
def midia_situacao(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Totais das extrações em uso, por tipo e situação."""
    from kinsight.midia import ROTULOS, situacao

    _, _, _, conn = _caso(config, caso)
    r = situacao(conn)
    if como_json:
        _json(r)
        return
    console.print("Anexos: " + " · ".join(f"{k} {v}" for k, v in r["anexos"].items()))
    for tipo, st in r["extracoes"].items():
        console.print(f"{ROTULOS.get(tipo, tipo)}: " + " · ".join(f"{k} {v}" for k, v in sorted(st.items())))
    console.print(f"Corrigidas pelo analista: {r['corrigidas']}")
