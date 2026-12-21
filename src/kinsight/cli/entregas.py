"""Entregas: relatório, coleções do aparelho e pacote do leitor."""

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
    _json,
    _rodar,
    app,
    console,
)


@app.command()
def relatorio(
    conversa: Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível).")] = None,
    so_revisado: Annotated[
        bool,
        typer.Option("--so-revisado/--com-sugestoes", help="Só o revisado (padrão) ou também as sugestões da IA."),
    ] = True,
    sem_audios: Annotated[
        bool, typer.Option("--sem-audios", "--sem-arquivos", help="Não copiar os arquivos dos itens citados.")
    ] = False,
    sem_marcar_ajustes: Annotated[
        bool, typer.Option("--sem-marcar-ajustes", help="Não marcar os itens alterados pelo administrador.")
    ] = False,
    sem_anexo_ajustes: Annotated[
        bool, typer.Option("--sem-anexo-ajustes", help="Sem o anexo das alterações do administrador.")
    ] = False,
    rede_visao: Annotated[
        list[int] | None,
        typer.Option(help="Visão salva da rede no anexo “Rede de vínculos” (repetível; ver `kinsight rede visoes`)."),
    ] = None,
    marcador: Annotated[
        list[str] | None,
        typer.Option(help="Itens com este marcador entram no relatório (repetível; o nome, como na página Análise)."),
    ] = None,
    so_marcadores: Annotated[
        bool, typer.Option("--so-marcadores", help="Só os itens marcados, sem a síntese da IA (exige --marcador).")
    ] = False,
    pasta_destino: Annotated[
        str | None,
        typer.Option(help="Pasta (no servidor) onde gravar só este relatório. Vazio: pasta de saída do caso."),
    ] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Relatório DOCX + XLSX com os itens citados, custódia e SHA-256 (pasta exports/ do caso)."""
    r = _rodar(
        config,
        caso,
        "relatorio",
        {
            "conversas": conversa or [],
            "so_revisado": so_revisado,
            "copiar_audios": not sem_audios,
            "marcar_ajustes": not sem_marcar_ajustes,
            "anexo_ajustes": not sem_anexo_ajustes,
            "rede_visoes": rede_visao or [],
            "marcadores": marcador or [],
            "so_marcadores": so_marcadores,
            **({"pasta_destino": pasta_destino} if pasta_destino else {}),
        },
    )
    console.print(
        f"{r['dossies']} dossiês · {r['fatos']} fatos · {r['audios_citados']} "
        f"{'itens' if r.get('mensagens') else 'áudios'} no Anexo I"
        + (f" · {r['itens_marcados']} marcados" if marcador else "")
    )
    console.print(f"Pasta: {r['pasta']}")
    for nome, h in r["arquivos"].items():
        console.print(f"  {h}  {nome}")
    console.print(f"SHA-256 do manifesto: [bold]{r['manifesto_sha256']}[/]")
    if r["copias_divergentes"]:
        console.print(f"[red]{r['copias_divergentes']} cópia(s) com hash divergente da extração.[/]")


@app.command()
def colecoes(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Coleções do aparelho: todos os vídeos, todas as fotos e todos os documentos (anexos de mensagens e arquivos
    do aparelho, reunidos sem mudar de conversa)."""
    from kinsight import colecoes as col

    _, _, _, conn = _caso(config, caso)
    rows = col.listar(conn)
    if como_json:
        return _json(rows)
    t = Table()
    for c in ("chave", "coleção", "itens", "mensagens", "status", "aparelho", "cópias", "período"):
        t.add_column(c)
    for r in rows:
        o = r["origens"]
        t.add_row(
            r["id"],
            r["nome"] + (f" · {r['aparelho']}" if r["fonte_id"] is not None else ""),
            str(r["n"]),
            str(o.get("mensagens", 0)),
            str(o.get("status", 0)),
            str(o.get("aparelho", 0)),
            str(r["copias"]),
            f"{(r['inicio'] or '')[:10]} – {(r['fim'] or '')[:10]}",
        )
    console.print(t)
    return None


@app.command()
def leitor(
    conversa: Annotated[
        list[int] | None, typer.Option(help="Só estas conversas (repetível; padrão: as analisadas).")
    ] = None,
    colecao: Annotated[
        list[str] | None,
        typer.Option(
            help="Incluir a coleção (repetível): todos-video, todos-imagem, todos-documento "
            "(com mais de um aparelho: todos-video-f<fonte>; ver `kinsight colecoes`)."
        ),
    ] = None,
    sem_arquivos: Annotated[bool, typer.Option("--sem-arquivos", help="Não copiar mídias e fotos de perfil.")] = False,
    modelo: Annotated[
        str | None,
        typer.Option(
            help="Marcação pronta: integral (sem análise) | analise (média+ com contexto 3, tudo) | escolhidas "
            "(com --item) | marcados (com --marcador; contexto 3). As opções abaixo ajustam o modelo."
        ),
    ] = None,
    de: Annotated[str | None, typer.Option(help="Só a partir desta data (AAAA-MM-DD).")] = None,
    ate: Annotated[str | None, typer.Option(help="Só até esta data (AAAA-MM-DD).")] = None,
    relevancia: Annotated[int | None, typer.Option(min=0, max=3, help="Relevância mínima (0 todas … 3 alta).")] = None,
    tipo: Annotated[
        list[str] | None,
        typer.Option(
            help="Só este tipo (repetível): texto, audio, imagem, video, documento, figurinha, ligacao, sistema."
        ),
    ] = None,
    remetente: Annotated[
        list[str] | None, typer.Option(help="Só deste remetente (repetível; id como na fonte, ou 'titular').")
    ] = None,
    contexto: Annotated[int | None, typer.Option(min=0, max=50, help="Mensagens de contexto antes e depois.")] = None,
    item: Annotated[list[int] | None, typer.Option(help="Só estas mensagens (repetível; ids dos itens).")] = None,
    marcador: Annotated[
        list[str] | None,
        typer.Option(
            help="Só os itens com algum destes marcadores da página Análise (repetível); sem --conversa, entram "
            "as conversas dos itens marcados."
        ),
    ] = None,
    camada: Annotated[
        list[str] | None,
        typer.Option(
            help="Camadas além do texto original (repetível): transcricao_auto, transcricao_manual (a antiga "
            "'transcricao' vale pelas duas), ia, triagem, comentarios, marcadores, "
            "fatos, dossie, memoria, perguntas, origem, hashes. 'nenhuma': só o texto original. "
            "Padrão: as do modelo (sem modelo: todas)."
        ),
    ] = None,
    video_max_mb: Annotated[int | None, typer.Option(min=1, help="Vídeos maiores ficam fora do pacote.")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Pacote do leitor de conversas (index.html estilo app de mensagens, mídias, SHA256SUMS, manifesto), com
    recorte opcional: o que fica de fora não entra no pacote."""
    from kinsight import marcadores as mk
    from kinsight.export.leitor.recorte import MODELOS

    if modelo and modelo not in MODELOS:
        raise typer.BadParameter(f"modelo: {' | '.join(MODELOS)}", param_hint="--modelo")
    base = MODELOS[modelo]["valores"] if modelo else {}
    camadas = ([] if camada == ["nenhuma"] else camada) if camada else base.get("camadas")
    r = _rodar(
        config,
        caso,
        "leitor",
        {
            "conversas": conversa or [],
            "colecoes": colecao or [],
            "copiar_arquivos": not sem_arquivos and base.get("copiar_arquivos", True),
            "modelo": modelo,
            "de": de,
            "ate": ate,
            "relevancia_min": relevancia if relevancia is not None else base.get("relevancia_min", 0),
            "tipos": tipo or [],
            "remetentes": remetente or [],
            "contexto": contexto if contexto is not None else base.get("contexto", 0),
            "itens": item or [],
            "marcadores": [mk.normalizar(m) for m in marcador or []],
            "camadas": camadas,
            "video_max_mb": video_max_mb,
        },
    )
    console.print(
        f"{r['conversas']} conversas · {r['itens']} itens · {r['arquivos_copiados']} arquivos · "
        f"{r['fotos_perfil']} fotos"
    )
    if r["mensagens_fora_do_recorte"]:
        console.print(f"Recorte: {r['mensagens_fora_do_recorte']} mensagem(ns) fora do pacote")
    console.print(f"Abra no navegador: {r['pasta']}/index.html")
    console.print(f"SHA-256 do manifesto: [bold]{r['manifesto_sha256']}[/]")
    if r["copias_divergentes"]:
        console.print(f"[red]{r['copias_divergentes']} cópia(s) com hash divergente da extração.[/]")


portatil_app = typer.Typer(
    help="Caso portátil: o caso numa pasta que abre em qualquer navegador, sem servidor e sem o kinsight.",
    no_args_is_help=True,
)


def _params_portatil(
    modulo,
    conversa,
    sem_arquivos,
    de,
    ate,
    relevancia,
    tipo,
    remetente,
    contexto,
    item,
    marcador,
    video_max_mb,
    predefinicao=None,
    camada=None,
    fonte=None,
    senha=None,
    midia=None,
    tipos_midia=None,
) -> dict:
    """Os parâmetros da operação. A predefinição só preenche o que não foi pedido: o que veio na linha de comando
    (camadas, ``--midia``, ``--tipos-midia``, ``--sem-arquivos``/``--com-arquivos``, contexto) vale sobre ela."""
    from kinsight import marcadores as mk
    from kinsight.export import portatil
    from kinsight.export.leitor import midia_pacote as mp

    tipos = None
    if tipos_midia:
        tipos = [t.strip() for t in tipos_midia.split(",") if t.strip()]
    if midia is not None and midia not in mp.MODOS:
        raise typer.BadParameter(f"modo: {' | '.join(mp.MODOS)}", param_hint="--midia")
    base: dict = {}
    if predefinicao:
        if predefinicao not in portatil.predefinicoes.PREDEFINICOES:
            raise typer.BadParameter(f"Predefinição inválida: {predefinicao} (veja `kinsight portatil predefinicoes`).")
        base = portatil.predefinicoes.PREDEFINICOES[predefinicao]["valores"]
    return {
        "predefinicao": predefinicao,
        "camadas": list(camada) if camada else base.get("camadas"),
        "modulos": modulo or [],
        "conversas": conversa or [],
        # --midia manda; depois o antigo --sem-arquivos/--com-arquivos; depois a predefinição; sem nada, o padrão
        "midia": midia
        or (None if sem_arquivos is None else (mp.NENHUMA if sem_arquivos else mp.ORIGINAIS))
        or base.get("midia"),
        "tipos_midia": tipos if tipos is not None else base.get("tipos_midia"),
        "de": de,
        "ate": ate,
        "relevancia_min": relevancia,
        "tipos": tipo or [],
        "remetentes": remetente or [],
        "contexto": contexto if contexto is not None else base.get("contexto", 0),
        "itens": item or [],
        "marcadores": [mk.normalizar(m) for m in marcador or []],
        "fontes": fonte or [],
        "video_max_mb": video_max_mb,
        "senha": senha,
    }


ModuloOpt = Annotated[
    list[str] | None,
    typer.Option(help="Módulo a levar (repetível; ver `kinsight portatil modulos`). Padrão: todos os prontos."),
]
ConversaOpt = Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível; padrão: o caso inteiro).")]
SemArquivosOpt = Annotated[
    bool | None,
    typer.Option(
        "--sem-arquivos/--com-arquivos",
        help="Não copiar (ou copiar) mídias e fotos de perfil; vale sobre a predefinição.",
    ),
]
MidiaOpt = Annotated[
    str | None,
    typer.Option(
        help="Como as mídias vão: nenhuma | originais | miniaturas | originais_e_miniaturas (padrão). Miniatura é "
        "um JPEG pequeno feito pelo kinsight, não o original; só miniaturas não serve de prova das mídias."
    ),
]
TiposMidiaOpt = Annotated[
    str | None,
    typer.Option(
        help="Quais tipos de mídia entram, separados por vírgula: imagem, figurinha, video, audio, documento, "
        "outros (padrão: todos)."
    ),
]
ComSenhaOpt = Annotated[
    bool,
    typer.Option(
        "--com-senha",
        help="Cifra o pacote com senha (pedida sem eco; ou na variável KINSIGHT_PORTATIL_SENHA). Não leva mídia.",
    ),
]


def _senha_portatil(com_senha: bool) -> str | None:
    """A senha do pacote: da variável de ambiente ou pedida sem eco (nunca como argumento: ficaria no histórico e na
    lista de processos). Com senha o pacote não leva mídia: ``--sem-arquivos`` fica implícito."""
    import os

    if (s := os.environ.get("KINSIGHT_PORTATIL_SENHA")) and com_senha:
        return s
    if com_senha:
        return typer.prompt("Senha do pacote", hide_input=True, confirmation_prompt=True)
    return None


FonteOpt = Annotated[
    list[int] | None,
    typer.Option(help="Só os itens desta fonte, ou seja, deste aparelho (repetível; ids de `kinsight fontes listar`)."),
]
PredefinicaoOpt = Annotated[
    str | None,
    typer.Option(
        help="Parte de uma predefinição (veja `kinsight portatil predefinicoes`); o que você passar vale sobre ela."
    ),
]
CamadaOpt = Annotated[
    list[str] | None,
    typer.Option(help="Camada da análise a levar (repetível; só estas; padrão: todas ou as da predefinição)."),
]
DeOpt = Annotated[str | None, typer.Option(help="Só a partir desta data (AAAA-MM-DD).")]
AteOpt = Annotated[str | None, typer.Option(help="Só até esta data (AAAA-MM-DD).")]
RelevanciaOpt = Annotated[int, typer.Option(min=0, max=3, help="Relevância mínima (0 todas … 3 alta).")]
TipoOpt = Annotated[list[str] | None, typer.Option(help="Só este tipo de mensagem (repetível).")]
RemetenteOpt = Annotated[list[str] | None, typer.Option(help="Só deste remetente (repetível; 'titular').")]
ContextoOpt = Annotated[int | None, typer.Option(min=0, max=50, help="Mensagens de contexto antes e depois.")]
ItemOpt = Annotated[list[int] | None, typer.Option(help="Só estas mensagens (repetível; ids dos itens).")]
MarcadorOpt = Annotated[list[str] | None, typer.Option(help="Só os itens com este marcador (repetível).")]
VideoMaxOpt = Annotated[int | None, typer.Option(min=1, help="Vídeos maiores ficam fora do pacote (MB).")]


@portatil_app.command("modulos")
def portatil_modulos(como_json: JsonOpt = False) -> None:
    """O que o pacote pode levar e o que ainda não está disponível."""
    from kinsight.export import portatil

    linhas = [
        {"chave": m.chave, "titulo": m.titulo, "fase": m.fase, "pronto": m.pronto, "fixo": m.fixo}
        for m in portatil.MODULOS
    ]
    if como_json:
        return _json(linhas)
    t = Table()
    for c in ("chave", "módulo", "situação"):
        t.add_column(c)
    for m in linhas:
        t.add_row(
            m["chave"], m["titulo"], "fixo" if m["fixo"] else ("pronto" if m["pronto"] else f"chega na {m['fase']}")
        )
    console.print(t)
    return None


@portatil_app.command("predefinicoes")
def portatil_predefinicoes(como_json: JsonOpt = False) -> None:
    """As predefinições do recorte (o que cada nome promete) e os valores que preenchem."""
    from kinsight.export import portatil

    linhas = portatil.predefinicoes.lista()
    if como_json:
        return _json(linhas)
    t = Table()
    for c in ("chave", "predefinição", "camadas", "mídias"):
        t.add_column(c)
    for x in linhas:
        t.add_row(x["chave"], x["titulo"], ", ".join(x["camadas"]), x["midia"])
    console.print(t)
    for x in linhas:
        console.print(f"[bold]{x['chave']}[/]: {x['descricao']}")
    return None


@portatil_app.command("previa")
def portatil_previa(
    modulo: ModuloOpt = None,
    conversa: ConversaOpt = None,
    sem_arquivos: SemArquivosOpt = None,
    midia: MidiaOpt = None,
    tipos_midia: TiposMidiaOpt = None,
    de: DeOpt = None,
    ate: AteOpt = None,
    relevancia: RelevanciaOpt = 0,
    tipo: TipoOpt = None,
    remetente: RemetenteOpt = None,
    contexto: ContextoOpt = None,
    item: ItemOpt = None,
    marcador: MarcadorOpt = None,
    video_max_mb: VideoMaxOpt = None,
    predefinicao: PredefinicaoOpt = None,
    camada: CamadaOpt = None,
    fonte: FonteOpt = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """O que o pacote levaria (itens, mídia, tamanho, avisos), sem gravar nada."""
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    p = _params_portatil(
        modulo,
        conversa,
        sem_arquivos,
        de,
        ate,
        relevancia,
        tipo,
        remetente,
        contexto,
        item,
        marcador,
        video_max_mb,
        predefinicao,
        camada,
        fonte,
        midia=midia,
        tipos_midia=tipos_midia,
    )
    _, _, c, conn = _caso(config, caso)
    op = operacao("portatil")
    pp = op.Params.model_validate(p)
    try:
        op.validar(pp, conn)
        r = op.prever(pp, conn, ler_config(conn, c.nome))
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    if como_json:
        return _json(r)
    console.print(
        f"{r['conversas']} conversas · {r['itens']} de {r['itens_total']} itens · {r['arquivos']} arquivos de mídia "
        f"· {r['miniaturas']} miniaturas ({r['bytes_midia'] / 1024**2:.0f} MB) · "
        f"dados ~{r['bytes_dados'] / 1024**2:.0f} MB"
    )
    for x in r["por_tipo"]:
        if x["arquivos"]:
            console.print(f"  {x['tipo']}: {x['arquivos']} arquivos ({x['bytes'] / 1024**2:.0f} MB no caso)")
    for linha in r["recorte"]:
        console.print(f"  recorte: {linha}")
    for a in r["avisos"]:
        console.print(f"[yellow]  aviso: {a}[/]")
    return None


@portatil_app.command("gerar")
def portatil_gerar(
    modulo: ModuloOpt = None,
    conversa: ConversaOpt = None,
    sem_arquivos: SemArquivosOpt = None,
    midia: MidiaOpt = None,
    tipos_midia: TiposMidiaOpt = None,
    de: DeOpt = None,
    ate: AteOpt = None,
    relevancia: RelevanciaOpt = 0,
    tipo: TipoOpt = None,
    remetente: RemetenteOpt = None,
    contexto: ContextoOpt = None,
    item: ItemOpt = None,
    marcador: MarcadorOpt = None,
    video_max_mb: VideoMaxOpt = None,
    predefinicao: PredefinicaoOpt = None,
    camada: CamadaOpt = None,
    fonte: FonteOpt = None,
    com_senha: ComSenhaOpt = False,
    acessos: Annotated[
        bool | None,
        typer.Option(
            "--com-acessos/--sem-acessos",
            help="Levar ou não os acessos às contas (retorno do Google). Padrão: levar, menos quando o recorte é por "
            "itens ou marcadores.",
        ),
    ] = None,
    emails_sem_anexos: Annotated[
        bool, typer.Option("--emails-sem-anexos", help="Módulo E-mails: não copiar o arquivo dos anexos.")
    ] = False,
    emails_sem_eml: Annotated[
        bool, typer.Option("--emails-sem-eml", help="Módulo E-mails: não levar o .eml de cada e-mail.")
    ] = False,
    emails_sem_html: Annotated[
        bool, typer.Option("--emails-sem-html", help="Módulo E-mails: só o texto, sem o HTML original higienizado.")
    ] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
) -> None:
    """Gera o pacote do Caso portátil na pasta de saída do caso. O que fica fora do recorte não entra em arquivo
    nenhum do pacote."""
    p = _params_portatil(
        modulo,
        conversa,
        sem_arquivos,
        de,
        ate,
        relevancia,
        tipo,
        remetente,
        contexto,
        item,
        marcador,
        video_max_mb,
        predefinicao,
        camada,
        fonte,
        senha := _senha_portatil(com_senha),
        midia,
        tipos_midia,
    )
    p |= {"emails_anexos": not emails_sem_anexos, "emails_eml": not emails_sem_eml, "emails_html": not emails_sem_html}
    if senha:
        p["midia"] = "nenhuma"  # o pacote com senha não leva mídia
    p["acessos"] = acessos
    r = _rodar(config, caso, "portatil", p)
    console.print(
        f"{r['conversas']} conversas · {r['itens']} itens · {r['arquivos_copiados']} arquivos · "
        f"{r['miniaturas']} miniaturas · {r['palavras_indexadas']} palavras no índice de busca"
    )
    if r["mensagens_fora_do_recorte"]:
        console.print(f"Recorte: {r['mensagens_fora_do_recorte']} mensagem(ns) fora do pacote")
    console.print(f"Abra no navegador: {r['pasta']}/index.html")
    console.print(f"SHA-256 do manifesto: [bold]{r['manifesto_sha256']}[/]")
    if r["copias_divergentes"]:
        console.print(f"[red]{r['copias_divergentes']} cópia(s) com hash divergente da extração.[/]")


@portatil_app.command("listar")
def portatil_listar(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Pacotes do Caso portátil já gerados."""
    from kinsight.casos import ler_config, pastas_saida
    from kinsight.export import listar_em, portatil

    _, _, c, conn = _caso(config, caso)
    itens = listar_em(pastas_saida(c, ler_config(conn, c.nome)), portatil.listar)
    if como_json:
        return _json(itens)
    t = Table()
    for col in ("pacote", "gerado em", "por", "conversas", "itens", "tamanho (MB)", "SHA-256 do manifesto"):
        t.add_column(col)
    for p in itens:
        k = p.get("conteudo") or {}
        t.add_row(
            p["nome"],
            str(p["gerado_em"] or ""),
            str(p["gerado_por"] or ""),
            str(k.get("conversas", "")),
            str(k.get("itens", "")),
            f"{p['bytes'] / 1024**2:.0f}",
            p["manifesto_sha256"],
        )
    console.print(t)
    return None


@portatil_app.command("verificar")
def portatil_verificar(pasta: Annotated[Path, typer.Argument(help="Pasta do pacote.")]) -> None:
    """Confere o pacote contra o SHA256SUMS (o mesmo que o verificar.py de dentro dele faz)."""
    from kinsight.export.portatil import verificar_pacote as vp

    problemas, n = vp.conferir(pasta)
    man = pasta / "manifesto.json"
    if man.is_file():
        console.print(f"SHA-256 do manifesto.json: [bold]{vp.sha256(man).upper()}[/]")
    if problemas:
        for p in problemas:
            console.print(f"[red]{p}[/]")
        console.print(f"[red]PACOTE NÃO CONFERE ({len(problemas)} problema(s) em {n} arquivo(s) listados).[/]")
        raise typer.Exit(1)
    console.print(f"Pacote íntegro: {n} arquivo(s) conferidos.")
