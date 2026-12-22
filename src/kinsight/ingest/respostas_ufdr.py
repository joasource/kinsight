"""Completa os vínculos de resposta (``resposta_uid`` e ``resposta_id``) de uma fonte UFDR já importada.

Relê apenas ``MessageExtraData`` dos modelos ``Chat`` no ``report.xml`` (e, só se faltar ``OriginalMessageID``
no WhatsApp, o banco ``msgstore.db`` / ``ChatStorage.sqlite``). Atualiza somente ``audios.resposta_uid``,
``audios.resposta_id`` e a marca ``resposta_sem_alvo`` em ``audios.detalhes``, **sem tocar em ``anexos``**
(reimportar o UFDR inteiro apagaria extrações de OCR/visão/PDF/rostos por ``ON DELETE CASCADE``).
"""

from __future__ import annotations

import json
import sqlite3
import zipfile
from dataclasses import dataclass

from kinsight.db import now_iso
from kinsight.ingest.ufdr import Relatorio, app_da_fonte, banco_whatsapp, modelos
from kinsight.ingest.ufdr_ingestao.comum import resposta_do_modelo


@dataclass
class ResultadoRespostas:
    no_relatorio: int = 0
    do_banco: int = 0
    atualizadas: int = 0
    resolvidas: int = 0
    sem_alvo: int = 0
    banco: str | None = None
    lido_em: str | None = None


def _estado_atual(conn: sqlite3.Connection, fonte_id: int) -> tuple[int, int]:
    resolvidas, sem_alvo = conn.execute(
        "SELECT count(*) FILTER (WHERE resposta_id IS NOT NULL), "
        "count(*) FILTER ("
        "  WHERE resposta_id IS NULL AND (resposta_uid IS NOT NULL OR detalhes LIKE '%\"resposta_sem_alvo\"%')"
        ") FROM audios WHERE fonte_id = ?",
        (fonte_id,),
    ).fetchone()
    return resolvidas or 0, sem_alvo or 0


def ler(
    zf: zipfile.ZipFile,
    rel: Relatorio,
) -> tuple[dict[str, str], dict[str, str], str | None]:
    """Lê ``origem_id -> resposta_uid`` do ``report.xml`` e, se necessário, ``msg_uid -> resposta_uid`` do WhatsApp."""
    por_origem: dict[str, str] = {}
    precisa_wa = False
    for ch in modelos(zf, {"Chat"}):
        app = app_da_fonte(ch.get("Source"))
        for m in ch.get("Messages") or []:
            oid = m.get("_id")
            if not oid:
                continue
            extras = m.get("MessageExtraData") or []
            resp = resposta_do_modelo(extras)
            alvo = (resp or {}).get("OriginalMessageID")
            if alvo:
                por_origem[oid] = alvo
                continue
            rotulos = [e.get("Label") for e in extras if e.get("_tipo") == "MessageLabel" and e.get("Label")]
            if app == "whatsapp" and m.get("Identifier") and (resp is not None or "Reply" in rotulos):
                precisa_wa = True
    citacoes_wa: dict[str, str] = {}
    nome_banco: str | None = None
    if precisa_wa:
        wa = banco_whatsapp(zf, rel)
        citacoes_wa = wa.citacoes
        nome_banco = wa.nome
    return por_origem, citacoes_wa, nome_banco


def prever(conn: sqlite3.Connection, fonte_id: int, zf: zipfile.ZipFile, rel: Relatorio) -> dict:
    """Resumo sem gravar nada: quantas respostas o relatório e o banco do WhatsApp identificam."""
    por_origem, citacoes_wa, nome_banco = ler(zf, rel)
    atuais_resolvidas, atuais_sem_alvo = _estado_atual(conn, fonte_id)
    row = conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
    anterior = (json.loads((row["parametros"] if row else None) or "{}").get("respostas_ufdr") or {}).get("lido_em")
    return {
        "no_relatorio": len(por_origem),
        "do_banco": len(citacoes_wa),
        "banco": nome_banco,
        "atuais_resolvidas": atuais_resolvidas,
        "atuais_sem_alvo": atuais_sem_alvo,
        "lido_em": anterior,
    }


def completar(conn: sqlite3.Connection, zf: zipfile.ZipFile, rel: Relatorio, fonte_id: int) -> ResultadoRespostas:
    """Atualiza ``resposta_uid`` e ``resposta_id`` na fonte sem mexer em anexos nem em extrações."""
    por_origem, citacoes_wa, nome_banco = ler(zf, rel)
    res = ResultadoRespostas(no_relatorio=len(por_origem), do_banco=len(citacoes_wa), banco=nome_banco)

    alteradas = 0
    if por_origem:
        pares = list(por_origem.items())
        for i in range(0, len(pares), 5000):
            cur = conn.executemany(
                "UPDATE audios SET resposta_uid = ? WHERE fonte_id = ? AND origem_id = ? "
                "AND coalesce(resposta_uid, '') != ?",
                [(uid, fonte_id, oid, uid) for oid, uid in pares[i : i + 5000]],
            )
            alteradas += cur.rowcount

    if citacoes_wa:
        pares_wa = list(citacoes_wa.items())
        for i in range(0, len(pares_wa), 5000):
            cur = conn.executemany(
                "UPDATE audios SET resposta_uid = ? WHERE fonte_id = ? AND app = 'whatsapp' "
                "AND msg_uid = ? AND resposta_uid IS NULL",
                [(alvo, fonte_id, msg_uid) for msg_uid, alvo in pares_wa[i : i + 5000]],
            )
            alteradas += cur.rowcount

    cur = conn.execute(
        "UPDATE audios SET resposta_id = (SELECT r.id FROM audios r WHERE r.fonte_id = "
        "audios.fonte_id AND coalesce(r.app, '') = coalesce(audios.app, '') "
        "AND r.msg_uid = audios.resposta_uid LIMIT 1) "
        "WHERE fonte_id = ? AND resposta_uid IS NOT NULL "
        "AND coalesce(resposta_id, -1) != coalesce((SELECT r.id FROM audios r WHERE r.fonte_id = "
        "audios.fonte_id AND coalesce(r.app, '') = coalesce(audios.app, '') "
        "AND r.msg_uid = audios.resposta_uid LIMIT 1), -1)",
        (fonte_id,),
    )
    alteradas += cur.rowcount

    # Remove a marca "resposta_sem_alvo" do JSON detalhes nos itens que agora têm resposta_id resolvido.
    linhas_limpar = conn.execute(
        "SELECT id, detalhes FROM audios WHERE fonte_id = ? AND resposta_id IS NOT NULL "
        "AND detalhes LIKE '%\"resposta_sem_alvo\"%'",
        (fonte_id,),
    ).fetchall()
    if linhas_limpar:
        updates = []
        for r in linhas_limpar:
            det = json.loads(r["detalhes"])
            if det.pop("resposta_sem_alvo", None) is not None:
                novo_det = json.dumps(det, ensure_ascii=False) if det else None
                updates.append((novo_det, r["id"]))
        if updates:
            conn.executemany("UPDATE audios SET detalhes = ? WHERE id = ?", updates)

    res.atualizadas = alteradas
    res.resolvidas, res.sem_alvo = _estado_atual(conn, fonte_id)
    res.lido_em = now_iso()

    row = conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
    par = json.loads((row["parametros"] if row else None) or "{}")
    par["respostas_ufdr"] = res.__dict__
    conn.execute(
        "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
        (json.dumps(par, ensure_ascii=False), res.lido_em, fonte_id),
    )
    return res
