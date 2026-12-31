"""O que se acrescenta a uma fonte já importada, remover fonte, ``reprocessar`` e ``exportar``."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from kinsight import formatos
from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _caso,
    _json,
    _rodar,
    app,
    console,
)

from .fontes import _resumo_arquivos, fontes_app


def _resumo_transcricoes(r: dict) -> str:
    partes = [f"{r['casam']} de {r['audios']} áudios casam", f"{r['gravadas']} gravadas"]
    partes += [
        f"{r[k]} {rot}"
        for k, rot in (
            ("iguais", "já iguais"),
            ("mantidas", "mantidas (outro texto)"),
            ("guardadas", "com outra versão em uso"),
            ("sem_arquivo", "sem arquivo"),
            ("sem_transcricao", "fora da base"),
            ("md5_a_calcular", "sem MD5 (calculado ao importar)"),
            ("ilegiveis", "que não abriram"),
        )
        if r[k]
    ]
    if r.get("amostra"):
        partes.append(f"amostra: {r['amostra_casam']} de {r['amostra']} casam")
    return " · ".join(partes)


@fontes_app.command("transcricoes")
def fontes_transcricoes(
    base: Annotated[Path, typer.Argument(help="Base transcriptions.db do IPED.", exists=True, dir_okay=False)],
    fonte: Annotated[int | None, typer.Option(help="Só uma fonte (padrão: todas as fontes do caso).")] = None,
    sobrescrever: Annotated[
        bool, typer.Option("--sobrescrever", help="Troca transcrições do IPED já gravadas que forem diferentes.")
    ] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Só conta; nada é gravado.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Importa as transcrições do IPED (transcriptions.db) para os áudios do caso, pelo MD5."""
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    params = {"fonte_id": fonte, "base": str(base.resolve()), "sobrescrever": sobrescrever}
    if simular:
        _, _, c, conn = _caso(config, caso)
        op = operacao("importar_transcricoes")
        pp = op.Params.model_validate(params)
        op.validar(pp, conn)
        r = op.prever(pp, conn, ler_config(conn, c.nome))
    else:
        r = _rodar(config, caso, "importar_transcricoes", params)
    if como_json:
        return _json(r)
    alvo = f"Fonte #{fonte}" if fonte else "Caso"
    console.print(f"{alvo}: " + _resumo_transcricoes(r) + (" [yellow](simulação)[/yellow]" if simular else ""))
    return None


@fontes_app.command("fotos")
def fontes_fotos(
    fonte: Annotated[int | None, typer.Option(help="Fonte (padrão: a única fonte UFDR do caso).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Copia as fotos de perfil do WhatsApp de uma fonte UFDR já importada (relê o relatório)."""
    if fonte is None:
        _, _, _, conn = _caso(config, caso)
        ids = [r[0] for r in conn.execute("SELECT id FROM fontes WHERE tipo = 'ufdr' ORDER BY id")]
        if len(ids) != 1:
            raise typer.BadParameter(f"Informe --fonte ({len(ids)} fontes UFDR no caso).")
        fonte = ids[0]
    r = _rodar(config, caso, "importar_fotos", {"fonte_id": fonte})
    console.print(
        f"Fonte #{fonte}: {r['gravadas']} fotos de perfil"
        + (" (com a do titular)" if r["titular"] else "")
        + (f" · [red]{r['hash_divergente']} com hash divergente[/]" if r["hash_divergente"] else "")
    )


@fontes_app.command("membros")
def fontes_membros(
    fonte: Annotated[int | None, typer.Option(help="Fonte (padrão: a única fonte UFDR do caso).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Completa os membros dos grupos (ex-membros, entrada, dono) pelo banco do WhatsApp de uma fonte UFDR."""
    if fonte is None:
        _, _, _, conn = _caso(config, caso)
        ids = [r[0] for r in conn.execute("SELECT id FROM fontes WHERE tipo = 'ufdr' ORDER BY id")]
        if len(ids) != 1:
            raise typer.BadParameter(f"Informe --fonte ({len(ids)} fontes UFDR no caso).")
        fonte = ids[0]
    r = _rodar(config, caso, "completar_membros", {"fonte_id": fonte})
    if como_json:
        return _json(r)
    if not r["bancos"]:
        console.print(f"Fonte #{fonte}: [yellow]nenhum banco do WhatsApp legível no UFDR[/]")
        return None
    console.print(
        f"Fonte #{fonte}: {r['grupos']} grupos · {r['ex_membros']} ex-membros · "
        f"{r['atuais_novos']} membros que o relatório não listava · {r['com_entrada']} com data de entrada · "
        f"{r['donos']} donos"
    )
    for b in r["bancos"]:
        console.print(f"  [dim]{b}[/dim]")
    return None


@fontes_app.command("emails-ufdr")
def fontes_emails_ufdr(
    fonte: Annotated[int | None, typer.Option(help="Fonte (padrão: a única fonte UFDR do caso).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Lê os e-mails do aparelho (Gmail, Outlook, Mail do iPhone) de uma fonte UFDR já importada, para o leitor."""
    if fonte is None:
        _, _, _, conn = _caso(config, caso)
        ids = [r[0] for r in conn.execute("SELECT id FROM fontes WHERE tipo = 'ufdr' ORDER BY id")]
        if len(ids) != 1:
            raise typer.BadParameter(f"Informe --fonte ({len(ids)} fontes UFDR no caso).")
        fonte = ids[0]
    r = _rodar(config, caso, "importar_emails_ufdr", {"fonte_id": fonte})
    if como_json:
        return _json(r)
    console.print(
        f"Fonte #{fonte}: {r['emails']} e-mails de {r['no_relatorio']} no relatório · {r['sem_corpo']} sem corpo · "
        f"{r['anexos_localizados']} de {r['anexos']} anexos localizados"
    )
    return None


@fontes_app.command("arquivos")
def fontes_arquivos(
    fonte: Annotated[int | None, typer.Option(help="Fonte (padrão: a única fonte UFDR do caso).")] = None,
    simular: Annotated[bool, typer.Option("--simular", help="Só conta; nada é gravado.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Importa os arquivos do aparelho sem conversa (pastas do usuário) de uma fonte UFDR já importada."""
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    if fonte is None:
        _, _, _, conn = _caso(config, caso)
        ids = [r[0] for r in conn.execute("SELECT id FROM fontes WHERE tipo = 'ufdr' ORDER BY id")]
        if len(ids) != 1:
            raise typer.BadParameter(f"Informe --fonte ({len(ids)} fontes UFDR no caso).")
        fonte = ids[0]
    params = {"fonte_id": fonte}
    if simular:
        _, _, c, conn = _caso(config, caso)
        op = operacao("importar_arquivos_aparelho")
        pp = op.Params.model_validate(params)
        op.validar(pp, conn)
        with console.status("Lendo o relatório…"):
            r = op.prever(pp, conn, ler_config(conn, c.nome))
    else:
        r = _rodar(config, caso, "importar_arquivos_aparelho", params)
    if como_json:
        return _json(r)
    console.print(
        f"Fonte #{fonte}: "
        + (
            f"{r['incluidos']} arquivos entrariam · {r['em_mensagens']} já em mensagens [yellow](simulação)[/yellow]"
            if simular
            else _resumo_arquivos(r)
        )
    )
    for k, v in sorted(r["por_pasta"].items(), key=lambda x: -x[1]):
        console.print(f"  {v:>5}  {k}")
    for k, v in r["fora"].items():
        console.print(f"  [dim]{v:>5}  fora: {k}[/dim]")
    return None


@fontes_app.command("formatos")
def fontes_formatos(
    contar: Annotated[bool, typer.Option("--contar", help="Só mostrar quantos arquivos faltam ler.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Lê o formato dos arquivos que faltam, para o Leitor abrir as conversas sem abri-los um a um."""
    _, _, c, conn = _caso(config, caso)
    try:
        p = formatos.contar(conn)
    finally:
        conn.close()
    console.print(f"{c.nome}: por ler {p['total']} arquivo(s) · anexos {p['anexos']} · áudios {p['audios']}")
    if contar or not p["total"]:
        return
    r = _rodar(config, caso, "ler_formatos", {})
    console.print(f"Formato lido de {r['lidos']} · não abriram {r['ilegiveis']}")


@fontes_app.command("hashes")
def fontes_hashes(
    fonte: Annotated[list[int] | None, typer.Option("--fonte", help="Fonte a examinar (repita para várias).")] = None,
    so_sha256: Annotated[bool, typer.Option("--so-sha256", help="Calcular só SHA-256.")] = False,
    so_md5: Annotated[bool, typer.Option("--so-md5", help="Calcular só MD5.")] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Só mostrar a prévia, sem gravar.")] = False,
    fila: Annotated[bool, typer.Option("--fila", help="Só pôr na fila do servidor (não espera).")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Calcula os hashes individuais (SHA-256 e/ou MD5) que faltam nos arquivos do caso (inclusive em zips)."""
    from kinsight import hashes_arquivos, tarefas
    from kinsight.cli.comum import _usuario_cli

    if so_sha256 and so_md5:
        raise typer.BadParameter("Use apenas --so-sha256 OU --so-md5 (sem nenhum, calcula os dois).")
    algs = ["sha256"] if so_sha256 else ["md5"] if so_md5 else ["sha256", "md5"]
    params = {"fontes": sorted(set(fonte or [])), "algoritmos": algs}
    if simular:
        _, _, c, conn = _caso(config, caso)
        try:
            from kinsight.tarefas.operacoes.manutencao import CalcularHashes, ParamsCalcularHashes

            try:
                CalcularHashes().validar(ParamsCalcularHashes(**params), conn)
            except ValueError as e:
                raise typer.BadParameter(str(e)) from e
            p = hashes_arquivos.prever(conn, fontes=params["fontes"] or None, algoritmos=algs)
        finally:
            conn.close()
        if como_json:
            return _json(p)
        console.print(
            f"{c.nome}: {p['total']} pendente(s) · sem SHA-256 {p['sem_sha256']} · sem MD5 {p['sem_md5']} · "
            f"propagáveis sem disco {p['propagaveis']} · ~{p['bytes_estimados'] / 1e9:.2f} GB"
        )
        return
    if fila:
        _, inst, c, conn = _caso(config, caso)
        try:
            t = tarefas.criar(inst, c, conn, "calcular_hashes", params, usuario=_usuario_cli(), origem="cli")
        finally:
            conn.close()
        if como_json:
            return _json({"tarefa": t["id"], "operacao": t["operacao"], "titulo": t["titulo"]})
        console.print(f"Tarefa #{t['id']} colocada na fila (calcular_hashes).")
        return
    r = _rodar(config, caso, "calcular_hashes", params)
    if como_json:
        return _json(r)
    console.print(
        f"SHA-256 calculados: {r['sha256_calculados']} · MD5 calculados: {r['md5_calculados']} · "
        f"propagados: {r['propagados']} · lidos: {r['lidos']} · ilegíveis: {r['ilegiveis']}"
    )


@fontes_app.command("fios-email")
def fontes_fios_email(caso: CasoOpt = None, config: ConfigOpt = None) -> None:
    """Lê o original dos e-mails importados antes do leitor de e-mails, para completar o Cco e montar os fios."""
    r = _rodar(config, caso, "montar_fios_email", {})
    console.print(f"Lidos {r['lidos']} · inacessíveis {r['indisponiveis']} · SHA-256 diferente {r['divergentes']}")


@fontes_app.command("anexos-email")
def fontes_anexos_email(
    fonte: Annotated[int | None, typer.Option("--fonte", help="Número da fonte (vazio: todas).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Acrescenta aos e-mails do Google e da Apple os anexos que não tinham sido listados."""
    r = _rodar(config, caso, "completar_anexos_email", {"fonte_id": fonte})
    console.print(
        f"Acrescentados {r['acrescentados']} anexo(s) em {r['emails_completados']} e-mail(s) · conferidos "
        f"{r['lidos']} · inacessíveis {r['indisponiveis']} · SHA-256 diferente {r['divergentes']} · "
        f"diferentes do importado {r['indices_divergentes']}"
    )


@fontes_app.command("remover")
def fontes_remover(
    fonte: Annotated[int, typer.Argument(help="Número da fonte.")],
    sim: Annotated[bool, typer.Option("--sim", help="Não pedir confirmação.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Remove a fonte e seus itens (revisões inclusas). Faz cópia de segurança antes."""
    if not sim:
        typer.confirm(f"Remover a fonte #{fonte} e todos os seus itens, revisões e marcadores?", abort=True)
    r = _rodar(config, caso, "remover_fonte", {"fonte_id": fonte})
    console.print(f"{r['itens_removidos']} itens removidos. Cópia de segurança: {r['backup']}")


@app.command()
def reprocessar(caso: CasoOpt = None, config: ConfigOpt = None) -> None:
    """Recalcula horários, sessões e situação das transcrições com a configuração atual do caso."""
    r = _rodar(config, caso, "reprocessar", {})
    console.print(
        f"{r['itens']} itens · {r['horarios_alterados']} horários e {r['status_alterados']} situações "
        "de transcrição alterados."
    )


@app.command()
def exportar(
    destino: Annotated[Path | None, typer.Option(help="Pasta-base de saída (padrão: exports/ do caso).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Gera CSV, XLSX, JSONL, TXT por conversa, participantes, estatísticas, grafo e manifesto."""
    if destino:
        destino.mkdir(parents=True, exist_ok=True)
    r = _rodar(config, caso, "exportar", {"destino": str(destino.resolve()) if destino else None})
    console.print(f"[green]{r['arquivos']} arquivos em {r['destino']}[/green] (manifesto.json com SHA-256)")


@fontes_app.command("atividade-aparelho")
def fontes_atividade_aparelho(
    fonte: Annotated[int | None, typer.Option(help="Fonte (padrão: a única fonte UFDR do caso).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Lê do UFDR a atividade do aparelho (ligar/desligar, uso de apps, notificações, Bluetooth, rede) de uma fonte."""
    if fonte is None:
        _, _, _, conn = _caso(config, caso)
        ids = [r[0] for r in conn.execute("SELECT id FROM fontes WHERE tipo = 'ufdr' ORDER BY id")]
        if len(ids) != 1:
            raise typer.BadParameter(f"Informe --fonte ({len(ids)} fontes UFDR no caso).")
        fonte = ids[0]
    r = _rodar(config, caso, "importar_atividade_aparelho", {"fonte_id": fonte})
    if como_json:
        return _json(r)
    if not r["total"]:
        console.print(f"Fonte #{fonte}: [yellow]o relatório não traz registros de atividade[/]")
        return None
    console.print(
        f"Fonte #{fonte}: {r['total']} registros · " + ", ".join(f"{k}: {v}" for k, v in r["por_tipo"].items())
    )
    return None
