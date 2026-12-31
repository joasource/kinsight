"""Retorno do Google: a passada por zip externo (SHA-256, SHA-512, índice) e a leitura dos itens de cada zip."""

from __future__ import annotations

import hashlib
import json
import zipfile
from zoneinfo import ZoneInfo

from kinsight.db import audit
from kinsight.ingest.google import Externo, acesso
from kinsight.ingest.google.backup import ler_backup
from kinsight.ingest.google.dados import ler_dados
from kinsight.ingest.google.drive import ler_drive
from kinsight.ingest.google.fotos import ler_fotos
from kinsight.ingest.google.gmail import ler_gmail
from kinsight.ingest.google.minha_atividade import ler_atividade
from kinsight.tarefas.base import Contexto
from kinsight.tarefas.operacoes.google.comum import _BLOCO


def _passada(ctx: Contexto, e: Externo, membros: set[str], antes: int, total: int):
    """Lê o externo inteiro uma vez: SHA-256 dele e, dos ``membros`` pedidos, o índice com SHA-256 e SHA-512."""
    with zipfile.ZipFile(e.caminho) as z:
        infos = [i for i in z.infolist() if i.filename in membros]
    indices: dict[str, acesso.Indice] = {}
    ruins: dict[str, str] = {}
    sha = hashlib.sha256()
    lido = 0

    def ler(f, n: int, indexador=None):
        nonlocal lido
        if n < 0:  # membros sobrepostos no diretório central: read() negativo leria o resto do zip
            raise OSError(f"{e.nome}: membros sobrepostos no zip")
        while n:
            d = f.read(min(_BLOCO, n))
            if not d:
                raise OSError(f"{e.nome}: acabou antes do esperado")
            sha.update(d)
            n -= len(d)
            lido += len(d)  # antes do indexador: se ele recusar o fluxo, o pedaço já saiu do arquivo
            if indexador:
                indexador.alimentar(d)
            ctx.progresso(antes + lido, total)

    with open(e.caminho, "rb") as f, open(e.caminho, "rb") as cabecalhos:
        trechos = sorted((acesso.deslocamento_dado(cabecalhos, i.header_offset), i.filename, i) for i in infos)
        for inicio, nome, info in trechos:
            ler(f, inicio - lido)
            if info.compress_type != zipfile.ZIP_DEFLATED:
                ruins[nome] = "membro não está em deflate (formato não previsto)"
                continue
            ix = acesso.Indexador()
            try:
                ler(f, info.compress_size, ix)
                indices[nome] = ix.concluir(info.file_size, info.CRC)
            except acesso.FluxoCorrompido as erro:
                ruins[nome] = str(erro)
                ler(f, inicio + info.compress_size - lido)
        ler(f, e.tamanho - lido)
    return sha.hexdigest(), indices, ruins


def _ler_dados(
    ctx: Contexto,
    fonte_id: int,
    *,
    gmail: bool = True,
    drive: bool = True,
    backup: bool = True,
    atividade: bool = True,
    fotos: bool = True,
    calcular_hashes: bool = True,
) -> dict:
    """Conta, aparelhos, acessos, agenda, e-mails, Drive, backups de celular, Minha Atividade e Google Fotos de uma
    fonte, com auditoria."""
    ctx.etapa(f"Lendo os dados da fonte #{fonte_id}", 1)
    r = ler_dados(
        ctx.conn,
        fonte_id,
        tz=ZoneInfo(ctx.config.timezone),
        gap_min=ctx.config.sessao_gap_minutos,
        calcular_hashes=calcular_hashes,
        progresso=lambda n, total, nome: ctx.progresso(n, total),
        log=ctx.log,
    ).como_dict()
    if gmail:
        ctx.etapa(f"Lendo o Gmail da fonte #{fonte_id}")
        g = ler_gmail(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            calcular_hashes=calcular_hashes,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["gmail"] = g
        r["itens"] = g["itens"] or r["itens"]
        r["avisos"] += g["avisos"]
        if g["mboxes"]:
            ctx.log(
                f"Fonte #{fonte_id}: Gmail com {g['emails']} e-mails, {g['anexos']} anexos, {g['repetidos']} "
                f"repetidos na entrega e {g['acoes']} ações com IP"
            )
    if drive:
        ctx.etapa(f"Lendo o Drive da fonte #{fonte_id}")
        d = ler_drive(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            calcular_hashes=calcular_hashes,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["drive"] = d
        r["itens"] = d["itens"] or r["itens"]
        r["avisos"] += d["avisos"]
        if d["internos"]:
            ctx.log(
                f"Fonte #{fonte_id}: Drive com {d['arquivos']} arquivos, {d['versoes']} versões anteriores e "
                f"{d['acoes']} ações com IP"
            )
    if backup:
        ctx.etapa(f"Lendo os backups de celular da fonte #{fonte_id}")
        b = ler_backup(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["backup"] = b
        r["itens"] = b["itens"] or r["itens"]
        r["avisos"] += b["avisos"]
        if b["acertados"]:
            ctx.log(f"Fonte #{fonte_id}: {b['acertados']} mídias do WhatsApp com direção e data pela pasta")
        if b["internos"]:
            ctx.log(
                f"Fonte #{fonte_id}: backups com {b['midias']} mídias do WhatsApp, {b['repetidos']} repetidas, "
                f"{b['avulsos']} arquivos avulsos e {b['apps']} aplicativos (só a lista)"
            )
    if atividade:
        ctx.etapa(f"Lendo a Minha Atividade da fonte #{fonte_id}")
        m = ler_atividade(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            calcular_hashes=calcular_hashes,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["atividade"] = m
        r["itens"] = m["itens"] or r["itens"]
        r["avisos"] += m["avisos"]
        if m["internos"]:
            ctx.log(
                f"Fonte #{fonte_id}: Minha Atividade com {m['atividades']} atividades, {m['avisos_google']} avisos "
                f"(só contados), {m['exclusoes']} ações de apagar e {m['apagadas']} atividades apagadas"
            )
    if fotos:
        ctx.etapa(f"Lendo o Google Fotos da fonte #{fonte_id}")
        f = ler_fotos(
            ctx.conn,
            fonte_id,
            pasta_caso=ctx.caso.pasta,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            calcular_hashes=calcular_hashes,
            progresso=lambda feito, total, nome: ctx.progresso(feito, total),
            log=ctx.log,
        ).como_dict()
        r["fotos"] = f
        r["itens"] = f["itens"] or r["itens"]
        r["avisos"] += f["avisos"]
        if f["internos"]:
            ctx.log(
                f"Fonte #{fonte_id}: Google Fotos com {f['midias']} mídias novas, {f['videos_live']} vídeos de Live "
                f"Photo ligados, {f['excluidas']} excluídas e {f['sem_ficha']} sem ficha"
            )
    audit(ctx.conn, ctx.usuario, "ler_dados_google", str(fonte_id), json.dumps(r, ensure_ascii=False))
    ctx.conn.commit()
    for a in r["avisos"]:
        ctx.log(a, "aviso")
    ctx.log(f"Fonte #{fonte_id}: {r['aparelhos']} aparelhos, {r['acessos']} acessos, {r['eventos']} eventos da agenda")
    return r


def _recusados(fontes: list[dict]) -> list[str]:
    """O que a leitura dos dados não conseguiu abrir, de todas as fontes."""
    return [
        x
        for f in fontes
        for d in [f["dados"]]
        for x in [
            *d["recusados"],
            *(
                x
                for k in ("gmail", "drive", "backup", "atividade", "fotos")
                for x in (d.get(k) or {}).get("recusados") or []
            ),
        ]
    ]
