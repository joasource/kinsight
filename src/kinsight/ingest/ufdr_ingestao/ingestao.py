"""Ingestão UFDR: grava (ou atualiza) o conteúdo do relatório na fonte, numa única transação."""

from __future__ import annotations

import sqlite3
import zipfile
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from kinsight.db import now_iso, transaction
from kinsight.emails.fios import montar_fios
from kinsight.ingest import arquivos_aparelho as aa
from kinsight.ingest import atualizar_ocorrencias, calcular_sessoes, membros_whatsapp
from kinsight.ingest.fotos_perfil import gravar_fotos
from kinsight.ingest.ufdr import (
    Relatorio,
    app_da_fonte,
    decodificador,
    ler_relatorio,
    modelos,
)
from kinsight.ingest.ufdr_ingestao.atividade import ATIVIDADE_MODELOS
from kinsight.ingest.ufdr_ingestao.atividade import Coletor as AtividadeColetor
from kinsight.ingest.ufdr_ingestao.atividade import registrar as registrar_atividade
from kinsight.nomes import atualizar_nomes

from .comum import TIPOS_MODELO, Progresso, ResultadoUfdr, _ident, _j
from .gravador import _Gravador
from .tars import _fechando, copiar_do_zip
from .titular import unificar_titular


def ingerir_ufdr(
    conn: sqlite3.Connection,
    caminho: str | Path,
    *,
    fonte_id: int,
    pasta_midia: Path | None,
    timezone: str,
    gap_sessao_min: int,
    progresso: Progresso | None = None,
    rel: Relatorio | None = None,
    arquivos_aparelho: bool = False,
    calcular_hashes: bool = True,
) -> tuple[ResultadoUfdr, Relatorio]:
    """Grava (ou atualiza) o conteúdo do UFDR na fonte indicada, numa única transação.

    ``progresso`` recebe o número de modelos processados e pode levantar exceção para cancelar
    (nada é gravado no banco; arquivos já copiados para a pasta do caso ficam e são sobrescritos
    numa nova importação). Com ``arquivos_aparelho``, entram também os arquivos das pastas do usuário que não são
    anexo de mensagem (ver ``ingest.arquivos_aparelho``).
    """
    res = ResultadoUfdr()
    with zipfile.ZipFile(caminho) as zf:
        rel = rel or ler_relatorio(zf)
        g = _Gravador(
            conn,
            fonte_id,
            zf,
            rel,
            pasta_midia,
            ZoneInfo(timezone),
            res,
            calcular_hashes=calcular_hashes,
        )
        with transaction(conn), _fechando(g.tars):
            _gravar_aparelho(conn, fonte_id, rel)
            genie: list[dict] = []
            sem_dono: list[dict] = []
            donos: dict[tuple[str, str], dict[str, dict]] = {}  # (app, decodificador) → identificador → parte
            avulsos: list[dict] = []  # ligações e SMS: depois dos chats
            nativos: set[str] = set()
            contatos_genie: list[dict] = []
            contatos_nativos: set[str] = set()
            n = 0
            atividade = AtividadeColetor()
            for m in modelos(zf, TIPOS_MODELO | ATIVIDADE_MODELOS):
                t = m["_tipo"]
                if t in ATIVIDADE_MODELOS:
                    atividade.somar(m)
                elif t == "Chat":
                    app = app_da_fonte(m.get("Source"))
                    dono = g.dono(m)
                    if dono is not None and _ident(dono):
                        donos.setdefault((app, decodificador(m.get("Source"))), {})[_ident(dono)] = dono
                    if decodificador(m.get("Source")) == "genie":
                        genie.append(m)
                    elif dono is None:
                        nativos.add(app)
                        sem_dono.append(m)
                    else:
                        nativos.add(app)
                        g.chat(m)
                elif t in ("InstantMessage", "Call"):
                    avulsos.append(m)
                elif t == "Email":
                    g.email(m)
                elif t == "Contact":
                    if decodificador(m.get("Source")) == "genie":
                        contatos_genie.append(m)
                    else:
                        contatos_nativos.add(app_da_fonte(m.get("Source")) if m.get("Source") else "telefone")
                        g.contato(m)
                n += 1
                if progresso and n % 50 == 0:
                    progresso(n)

            def dono_do_app(app: str) -> dict | None:
                """O titular do aplicativo na fonte (pelo decodificador nativo, se houver), só se for único."""
                d = donos.get((app, "nativo")) or donos.get((app, "genie")) or {}
                return next(iter(d.values())) if len(d) == 1 else None

            for ch in sem_dono:
                g.chat(ch, dono_do_app(app_da_fonte(ch.get("Source"))))
            # Genie: só para aplicativos sem decodificador nativo; maiores agrupamentos primeiro.
            for ch in sorted(genie, key=lambda c: -len(c.get("Messages") or [])):
                app = app_da_fonte(ch.get("Source"))
                if app in nativos:
                    res.genie_ignoradas[app] = res.genie_ignoradas.get(app, 0) + len(ch.get("Messages") or [])
                else:
                    g.chat(ch, dono_do_app(app))
            for m in avulsos:
                if m["_tipo"] == "Call":
                    g.ligacao(m, dono_do_app(app_da_fonte(m.get("Source")) if m.get("Source") else "telefone"))
                else:
                    g.sms(m)
            for c in contatos_genie:
                if app_da_fonte(c.get("Source")) not in contatos_nativos:
                    g.contato(c)
            res.atividade_aparelho = atividade.gravar(conn, fonte_id)
            registrar_atividade(conn, fonte_id, res.atividade_aparelho)
            if res.emails:
                montar_fios(conn)  # sem Message-ID no UFDR: só assunto e participantes (fio "s") ou e-mail sozinho
            res.titular_atribuido = unificar_titular(conn, fonte_id, g.aparelho_id)
            res.membros_banco = membros_whatsapp.completar(conn, zf, rel, fonte_id, tolerante=True).__dict__

            if arquivos_aparelho and pasta_midia is not None:
                res.arquivos_aparelho = aa.gravar(
                    conn,
                    zf,
                    rel,
                    fonte_id=fonte_id,
                    pasta_midia=pasta_midia,
                    tz=g.tz,
                    copiar=partial(copiar_do_zip, tars=g.tars, calcular_md5=calcular_hashes),
                ).__dict__
            conn.execute(
                "UPDATE audios SET resposta_id = (SELECT r.id FROM audios r WHERE r.fonte_id = "
                "audios.fonte_id AND coalesce(r.app, '') = coalesce(audios.app, '') "
                "AND r.msg_uid = audios.resposta_uid LIMIT 1) "
                "WHERE fonte_id = ? AND resposta_uid IS NOT NULL",
                (fonte_id,),
            )
            atualizar_ocorrencias(conn)
            calcular_sessoes(conn, gap_sessao_min)
            atualizar_nomes(conn)
            fotos = gravar_fotos(conn, zf, rel, fonte_id, pasta_midia, g.tars)
            res.fotos_perfil, res.fotos_hash_divergente = fotos.gravadas, fotos.hash_divergente
            fora = "AND coalesce(app, '') != 'aparelho'"  # arquivos do aparelho não são conta nem conversa
            res.contas = conn.execute(
                f"SELECT count(DISTINCT conta_id) FROM audios WHERE fonte_id = ? {fora}", (fonte_id,)
            ).fetchone()[0]
            res.conversas = conn.execute(
                f"SELECT count(DISTINCT conversa_id) FROM audios WHERE fonte_id = ? {fora}", (fonte_id,)
            ).fetchone()[0]
            conn.execute(
                "UPDATE fontes SET itens = (SELECT count(*) FROM audios WHERE fonte_id = ?), "
                "pasta_audios = ?, atualizado_em = ? WHERE id = ?",
                (fonte_id, str(pasta_midia) if pasta_midia else None, now_iso(), fonte_id),
            )
    if progresso:
        progresso(n)
    return res, rel


def _gravar_aparelho(conn: sqlite3.Connection, fonte_id: int, rel: Relatorio) -> None:
    a = rel.aparelho()
    detalhes = {"metadados": rel.metadados, "extracoes": rel.extracoes, "modelos": rel.modelos_por_tipo}
    caso = {rel.caso_rotulos.get(k, k): v for k, v in rel.caso.items() if v}
    cols = (
        "nome",
        "fabricante",
        "modelo",
        "imei",
        "extracao_tipo",
        "extracao_inicio",
        "extracao_fim",
        "ferramenta",
        "ferramenta_versao",
        "relatorio_versao",
        "examinador",
    )
    conn.execute(
        f"INSERT INTO aparelhos(fonte_id, {', '.join(cols)}, caso_info, detalhes) "
        f"VALUES (?, {', '.join('?' * len(cols))}, ?, ?) ON CONFLICT(fonte_id) DO UPDATE SET "
        + ", ".join(f"{c} = excluded.{c}" for c in (*cols, "caso_info", "detalhes")),
        (fonte_id, *(a.get(c) for c in cols), _j(caso), _j(detalhes)),
    )
