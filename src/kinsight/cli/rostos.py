"""Rostos nas imagens e vídeos."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn
from rich.table import Table

from kinsight.cli.comum import (
    CasoOpt,
    ConfigOpt,
    JsonOpt,
    _caso,
    _cfg,
    _erro,
    _json,
    _rodar,
    _usuario_cli,
    console,
)

rostos_app = typer.Typer(
    help="Rostos nas imagens e vídeos (pista para orientar a análise, não perícia facial).", no_args_is_help=True
)


@rostos_app.command("preparar")
def rostos_preparar(
    gpu: Annotated[
        bool, typer.Option("--gpu", help="Troca o onnxruntime da CPU pelo da GPU (com o servir parado).")
    ] = False,
    forcar: Annotated[bool, typer.Option("--forcar", help="Baixa os modelos de novo mesmo se já conferem.")] = False,
    config: ConfigOpt = None,
) -> None:
    """Baixa os modelos de rosto (InsightFace buffalo_l: só o detector e o vetor, conferidos pelo SHA-256) e, com
    --gpu, instala o onnxruntime da GPU. Pode rodar de novo: o que já está certo fica."""
    from kinsight.rostos import instalacao as ins

    cfg = _cfg(config)
    pasta = cfg.resolve(cfg.rostos.dir_modelos)
    with Progress(TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), console=console) as prog:
        tarefa = prog.add_task("Modelos de rosto (MB)", total=None)
        try:
            sit = ins.baixar_modelos(
                pasta,
                forcar=forcar,
                progresso=lambda f, t: prog.update(tarefa, completed=f >> 20, total=(t >> 20) if t else None),
            )
        except Exception as e:
            raise _erro(f"Não foi possível baixar os modelos: {e}") from e
    for nome, st in sit.items():
        console.print(f"{nome}: {st}")
    console.print(f"Pasta: {pasta}. Licença: uso não comercial / pesquisa (InsightFace); confira com o órgão.")
    if gpu:
        if ins.servidor_no_ar(cfg.servidor.host, cfg.servidor.port):
            raise _erro(
                f"O kinsight servir está no ar (porta {cfg.servidor.port}): pare-o antes de trocar o "
                "onnxruntime (o Whisper também o usa)."
            )
        console.print("Trocando o onnxruntime pelo da GPU…")
        ins.trocar_para_gpu()
    r = ins.onnxruntime_instalado()
    pacotes = ", ".join(f"{k} {v}" for k, v in r["pacotes"].items()) or "nenhum"
    console.print(
        f"onnxruntime: {pacotes} · "
        + ("[green]GPU disponível[/green]" if r["gpu"] else "só CPU (para a GPU: kinsight rostos preparar --gpu)")
    )


@rostos_app.command("testar")
def rostos_testar(
    arquivos: Annotated[list[Path], typer.Argument(help="Imagens ou vídeos.", exists=True, dir_okay=False)],
    saida: Annotated[Path | None, typer.Option(help="Pasta para gravar o recorte de cada rosto.")] = None,
    cpu: Annotated[bool, typer.Option("--cpu", help="Rodar na CPU mesmo com GPU.")] = False,
    threads: Annotated[int, typer.Option(help="CPU: número de threads (0 = automático).")] = 0,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Detecta os rostos de arquivos avulsos e compara os vetores entre eles. Não grava nada no caso."""
    import numpy as np

    from kinsight.midia.motores import sondar
    from kinsight.rostos.motor import FaltaModelo, Motor, jpeg, ler_imagem, trilhas_video

    cfg = _cfg(config)
    rc = cfg.rostos.model_copy(update={"device": "cpu"} if cpu else {})
    if threads:
        rc = rc.model_copy(update={"threads": threads})
    try:
        motor = Motor(rc, cfg.base_dir)
    except FaltaModelo as e:
        raise _erro(str(e)) from e
    linhas, vetores = [], []
    for arq in arquivos:
        tipo = sondar(str(arq)).tipo
        achados = []
        if tipo == "imagem":
            img = ler_imagem(arq, rc.lado_max)
            achados = [(None, img, r) for r in motor.rostos(img)]
        elif tipo == "video":
            trilhas, _ = trilhas_video(motor, arq)
            achados = [(tr.tempo, tr.imagem, tr.rosto) for tr in trilhas]
        for j, (tempo, img, r) in enumerate(achados):
            rotulo = f"{arq.name}#{j + 1}" + (f"@{tempo:.1f}s" if tempo is not None else "")
            d = {
                "rosto": rotulo,
                "qualidade": r.qualidade,
                "motivos": r.motivos(),
                "lado_px": round(r.lado_px),
                "deteccao": r.det,
                "nitidez": r.nitidez,
                "yaw": r.yaw,
                "caixa": r.caixa_rel,
            }
            if saida:
                d["recorte"] = str(saida / f"{arq.stem}_{j + 1}.jpg")
                d["recorte_sha256"] = jpeg(motor.recorte(img, r), Path(d["recorte"]))
            linhas.append(d)
            vetores.append(r.vetor)
    sim = (np.asarray(vetores) @ np.asarray(vetores).T).round(3).tolist() if vetores else []
    if como_json:
        _json({"motor": motor.versao, "dispositivo": motor.dispositivo, "rostos": linhas, "semelhanca": sim})
        return
    console.print(f"Motor {motor.versao} ({motor.dispositivo}). Pista, não perícia de comparação facial.")
    t = Table("Rosto", "Qualidade", "Lado (px)", "Detecção", "Nitidez", "Motivos")
    for d in linhas:
        t.add_row(
            d["rosto"],
            d["qualidade"],
            str(d["lado_px"]),
            f"{d['deteccao']:.2f}",
            f"{d['nitidez']:.0f}",
            ", ".join(d["motivos"]),
        )
    console.print(t)
    if len(linhas) > 1:
        console.print("Semelhança (cosseno; acima de ~0,45 costuma ser a mesma pessoa):")
        for i in range(len(linhas)):
            for j in range(i + 1, len(linhas)):
                console.print(f"  {linhas[i]['rosto']} × {linhas[j]['rosto']}: {sim[i][j]:.3f}")


@rostos_app.command("detectar")
def rostos_detectar(
    tipos: Annotated[str, typer.Option(help="imagem,video,perfil (separados por vírgula).")] = "imagem,video,perfil",
    conversa: Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível).")] = None,
    anexo: Annotated[list[int] | None, typer.Option(help="Só estes anexos, pelo ID (repetível).")] = None,
    limite: Annotated[int | None, typer.Option(help="No máximo N arquivos.")] = None,
    refazer: Annotated[bool, typer.Option("--refazer", help="Examinar de novo os que deram erro.")] = False,
    sem_agrupar: Annotated[bool, typer.Option("--sem-agrupar", help="Não agrupar os rostos no fim.")] = False,
    google_fotos: Annotated[
        bool,
        typer.Option(
            "--google-fotos", help="Incluir as mídias do Google Fotos (ficam fora, a menos que se escolham conversas)."
        ),
    ] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Só a prévia.")] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Acha os rostos nas imagens, vídeos e fotos de perfil do caso (cada conteúdo é examinado uma vez) e, no fim,
    agrupa os parecidos."""
    escolhidos = {t.strip() for t in tipos.split(",") if t.strip()}
    if invalidos := escolhidos - {"imagem", "video", "perfil"}:
        raise _erro(f"Tipo inválido: {', '.join(sorted(invalidos))} (use imagem, video, perfil).")
    params = {
        "imagens": "imagem" in escolhidos,
        "videos": "video" in escolhidos,
        "perfis": "perfil" in escolhidos,
        "conversas": conversa or [],
        "anexos": anexo or [],
        "limite": limite,
        "refazer": refazer,
        "agrupar": not sem_agrupar,
        "incluir_google_fotos": google_fotos,
    }
    if simular:
        from kinsight.casos import ler_config
        from kinsight.tarefas.base import operacao

        _, _, c, conn = _caso(config, caso)
        op = operacao("detectar_rostos")
        try:
            pr = op.Params.model_validate(params)
            r = op.prever(pr, conn, ler_config(conn, c.nome))
        except (ValueError, RuntimeError) as e:
            raise _erro(str(e)) from e
        if como_json:
            _json(r)
            return
        n = r["por_tipo"]
        console.print(
            f"A examinar: {n['imagem']} imagens · {n['video']} vídeos (~{r['quadros_estimados']} quadros) · "
            f"{n['perfil']} fotos de perfil · já examinados {r['ja_examinados']}"
        )
        console.print(f"Na {r['dispositivo'].upper()}: ~{max(r['segundos'] // 60, 1)} min")
        return
    r = _rodar(config, caso, "detectar_rostos", params)
    if como_json:
        _json(r)
        return
    if not r.get("arquivos", 1):
        console.print("Nada a examinar.")
        return
    q = r["qualidade"]
    console.print(
        f"{r['examinados']} examinados · {r['herdados']} herdados · {r['rostos']} rostos (boa {q['boa']}, "
        f"média {q['media']}, ruim {q['ruim']}) · {r['erros']} erros · {r['dispositivo']}"
    )
    if g := r.get("agrupamento"):
        console.print(
            f"{g['grupos']} grupos de rostos · {g['com_grupo']} rostos em grupo · {g['sugestoes']} "
            "sugestões de identidade"
        )


@rostos_app.command("agrupar")
def rostos_agrupar(caso: CasoOpt = None, config: ConfigOpt = None, como_json: JsonOpt = False) -> None:
    """Agrupa os rostos parecidos ("Rosto N") e sugere identidades, mantendo as decisões do analista."""
    r = _rodar(config, caso, "agrupar_rostos", {})
    if como_json:
        _json(r)
        return
    console.print(
        f"{r['grupos']} grupos ({r.get('herdados', 0)} mantidos) · {r.get('com_grupo', 0)} de "
        f"{r.get('rostos', 0)} rostos (boa ou média) em grupo · {r.get('sugestoes', 0)} sugestões de "
        "identidade"
    )


def _mostrar_busca(b: dict) -> None:
    from kinsight.rostos import AVISO

    alvo = b["descricao"]
    pf = b["por_faixa"]
    console.print(
        f"[bold]Busca #{b['id']}[/bold] · {alvo} · {b['usuario'] or ''} · {b['criado_em']}"
        + (f" · motivo: {b['motivo']}" if b["motivo"] else "")
    )
    console.print(
        f"{b['n_resultados']} resultados: alta {pf['alta']} · provável {pf['provavel']} · fraca {pf['fraca']}"
    )
    t = Table("Rosto", "Semelhança", "Faixa", "Qualidade", "Grupo / pessoa", "Onde aparece")
    for x in b["resultados"]:
        if x.get("apagado"):
            t.add_row(str(x["rosto_id"]), f"{x['similaridade']:.2f}", x["faixa"] or "", "apagado", "", "")
            continue
        r = x["rosto"]
        onde = "; ".join(
            (
                f"#{o['audio_id']} {o.get('conversa') or ''} {o['ts_local'] or ''}".strip()
                if o["tipo"] == "anexo"
                else f"perfil {o['telefone']}"
            )
            for o in x["origens"][:3]
        )
        t.add_row(
            str(r["id"]),
            f"{x['similaridade']:.2f}",
            x["faixa"] or "",
            r["qualidade"],
            r.get("pessoa") or r.get("grupo") or "",
            onde,
        )
    console.print(t)
    console.print(AVISO)


@rostos_app.command("buscar")
def rostos_buscar(
    foto: Annotated[Path | None, typer.Argument(help="Foto externa com o rosto a procurar.")] = None,
    rosto: Annotated[int | None, typer.Option(help="Procura a partir deste rosto do caso.")] = None,
    grupo: Annotated[int | None, typer.Option(help="Procura a partir do centro deste grupo (fora os membros).")] = None,
    escolher: Annotated[int | None, typer.Option(help="Foto com vários rostos: qual (1 = o maior).")] = None,
    minimo: Annotated[float | None, typer.Option(help="Semelhança mínima (padrão: faixa fraca, 0,35).")] = None,
    limite: Annotated[int, typer.Option(help="No máximo N resultados.")] = 300,
    tipos: Annotated[str, typer.Option(help="imagem,video,perfil")] = "imagem,video,perfil",
    conversa: Annotated[list[int] | None, typer.Option(help="Só estas conversas (repetível).")] = None,
    desde: Annotated[str | None, typer.Option(help="Data local inicial (AAAA-MM-DD).")] = None,
    ate: Annotated[str | None, typer.Option(help="Data local final (AAAA-MM-DD).")] = None,
    motivo: Annotated[str | None, typer.Option(help="Por que a busca foi feita (fica registrado).")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Procura um rosto no caso (foto externa, rosto ou grupo). A busca fica registrada para a cadeia de custódia."""
    from kinsight.rostos import busca as bs

    if sum(x is not None for x in (foto, rosto, grupo)) != 1:
        raise _erro("Informe uma foto, ou --rosto, ou --grupo.")
    escolhidos = [t.strip() for t in tipos.split(",") if t.strip()]
    if invalidos := set(escolhidos) - set(bs.TIPOS):
        raise _erro(f"Tipo inválido: {', '.join(sorted(invalidos))} (use imagem, video, perfil).")
    cfg, _, _, conn = _caso(config, caso)
    f = bs.Filtros(minimo=minimo, limite=limite, tipos=escolhidos, conversas=conversa or [], desde=desde, ate=ate)
    kw = {"usuario": _usuario_cli(), "motivo": motivo}
    try:
        if foto is not None:
            from kinsight.rostos.motor import FaltaModelo

            if not foto.is_file():
                raise _erro(f"Arquivo não encontrado: {foto}")
            try:
                motor = bs.motor_da_busca(cfg.rostos, cfg.base_dir)
            except FaltaModelo as e:
                raise _erro(str(e)) from e
            env = bs.enviar_foto(conn, motor, foto.read_bytes(), foto.name)
            if len(env["rostos"]) > 1 and escolher is None:
                console.print(f"A foto tem {len(env['rostos'])} rostos (do maior para o menor):")
                for r in env["rostos"]:
                    console.print(f"  {r['seq']}: {r['qualidade']}, {r['lado_px']:.0f} px · {r['recorte']}")
                raise _erro("Escolha um com --escolher N.")
            bid = bs.buscar_foto(conn, motor, cfg.rostos, env["sha256"], escolher, f, nome=foto.name, **kw)
        elif rosto is not None:
            bid = bs.buscar_rosto(conn, cfg.rostos, rosto, f, **kw)
        else:
            bid = bs.buscar_grupo(conn, cfg.rostos, grupo, f, **kw)
    except KeyError as e:
        raise _erro(str(e).strip("'\"")) from e
    except bs.ErroBusca as e:
        raise _erro(str(e)) from e
    b = bs.ver(conn, bid)
    if como_json:
        _json(b)
        return
    _mostrar_busca(b)


@rostos_app.command("buscas")
def rostos_buscas(
    busca: Annotated[int | None, typer.Argument(help="Mostra esta busca com os resultados.")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Buscas por rosto já feitas (registro: quem, quando, por quê, com quais parâmetros e o resultado)."""
    from kinsight.rostos import busca as bs

    _, _, _, conn = _caso(config, caso)
    if busca is not None:
        try:
            b = bs.ver(conn, busca)
        except KeyError as e:
            raise _erro(str(e).strip("'\"")) from e
        if como_json:
            _json(b)
        else:
            _mostrar_busca(b)
        return
    itens = bs.listar(conn)
    if como_json:
        _json({"itens": itens})
        return
    t = Table("Busca", "Quando", "Quem", "Origem", "Resultados", "Motivo")
    for b in itens:
        alvo = (b.get("nome_arquivo") or "foto") if b["origem"] == "foto" else b["descricao"]
        t.add_row(str(b["id"]), b["criado_em"], b["usuario"] or "", alvo, str(b["n_resultados"]), b["motivo"] or "")
    console.print(t)


_TIPO_SUG = {"perfil": "foto de perfil", "documento": "documento", "selfie": "selfies"}


@rostos_app.command("grupos")
def rostos_grupos(
    grupo: Annotated[int | None, typer.Argument(help="Mostra este grupo com os seus rostos.")] = None,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """Grupos de rostos com as sugestões de identidade (ou um grupo, com os rostos e onde aparecem)."""
    from kinsight.rostos import AVISO
    from kinsight.rostos import grupos as gr

    _, _, _, conn = _caso(config, caso)
    if grupo is not None:
        try:
            g = gr.ver(conn, grupo)
        except KeyError as e:
            raise _erro(str(e).strip("'\"")) from e
        if como_json:
            _json(g)
            return
        console.print(
            f"[bold]{g['rotulo']}[/bold] · {g['n_rostos']} rostos em {g['n_arquivos']} arquivos · "
            f"{g['n_conversas']} conversas · coesão {g['coesao']}"
            + (f" · [green]{g['entidade']}[/green]" if g["entidade"] else "")
        )
        for s in g["sugestoes"]:
            console.print(
                f"  sugestão #{s['id']} ({_TIPO_SUG.get(s['tipo'], s['tipo'])}, {s['estado']}): {s['justificativa']}"
            )
        t = Table("Rosto", "Qualidade", "Semelhança", "Arquivo", "Onde aparece")
        for r in g["rostos"]:
            onde = "; ".join(
                (
                    f"#{o['audio_id']} {o.get('conversa') or ''} {o['ts_local'] or ''}".strip()
                    if o["tipo"] == "anexo"
                    else f"perfil {o['telefone']}"
                )
                for o in r["origens"][:3]
            )
            t.add_row(
                str(r["id"]),
                r["qualidade"],
                f"{r['similaridade']:.2f}" if r["similaridade"] is not None else "posto",
                f"{r['arquivo_tipo']} {r['arquivo_id']}",
                onde,
            )
        console.print(t)
        for p in g["parecidos"]:
            console.print(
                f"  parecido: {p['rotulo']} ({p['similaridade']:.2f}, {p['faixa']})"
                + (" — separado pelo analista" if p["separado"] else "")
            )
        console.print(AVISO)
        return
    itens = gr.listar(conn)
    if como_json:
        _json({"itens": itens} | gr.situacao(conn))
        return
    t = Table("Grupo", "Rostos", "Arquivos", "Conversas", "Coesão", "Pessoa / sugestões")
    for g in itens:
        sug = "; ".join(
            f"{_TIPO_SUG.get(s['tipo'], s['tipo'])}: {s['telefone_fmt'] or s['nome_sugerido'] or ''}"
            for s in g["sugestoes"]
        )
        t.add_row(
            f"{g['id']} {g['rotulo']}",
            str(g["n_rostos"]),
            str(g["n_arquivos"]),
            str(g["n_conversas"]),
            str(g["coesao"] or ""),
            f"[green]{g['entidade']}[/green]" if g["entidade"] else sug,
        )
    console.print(t)
    console.print(AVISO)


@rostos_app.command("situacao")
def rostos_situacao(
    google_fotos: Annotated[
        bool, typer.Option("--google-fotos", help="Contar o Google Fotos ainda não examinado como pendente.")
    ] = False,
    caso: CasoOpt = None,
    config: ConfigOpt = None,
    como_json: JsonOpt = False,
) -> None:
    """O que já foi examinado e quantos rostos foram achados."""
    from kinsight.rostos import situacao

    _, _, _, conn = _caso(config, caso)
    r = situacao(conn, google_fotos)
    if como_json:
        _json(r)
        return
    rot = {"imagem": "Imagens", "video": "Vídeos", "perfil": "Fotos de perfil"}
    for k, d in r["por_origem"].items():
        console.print(f"{rot[k]}: {d['examinados'] or 0}/{d['com_arquivo']} examinados · {d['pendentes']} pendentes")
    q = r["rostos"]
    console.print(
        f"Rostos: boa {q['boa']} · média {q['media']} · ruim {q['ruim']} · marcados pelo analista {r['marcados']}"
    )
    console.print(" · ".join(f"{k} {v}" for k, v in sorted(r["conteudos"].items())) or "Nenhum conteúdo examinado.")
    g = r["agrupamento"]
    console.print(
        f"Grupos: {g['grupos']} ({g['confirmados']} identificados) · {g['com_grupo']} rostos em grupo · "
        f"{g['sugestoes']} sugestões a decidir"
    )
    console.print(r["aviso"])
    from kinsight.rostos.instalacao import avisos

    for a in avisos(_cfg(config)):
        console.print(f"[yellow]{a['mensagem']}[/yellow] Resolva com: [bold]{a['comando']}[/bold]")
