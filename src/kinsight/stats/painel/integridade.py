"""Aba Integridade e custódia."""

from __future__ import annotations

import json
import os
import re
import sqlite3

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.ingest.apple import grupos
from kinsight.ingest.google import backup, drive, fotos, minha_atividade
from kinsight.ingest.google import grupos as grupos_google
from kinsight.ingest.google import retornos as retornos_google
from kinsight.ingest.google.citacao import contagens_atividade, contagens_internos

from .base import _rows


def _backup_icloud(conn: sqlite3.Connection, fonte_id: int, par: dict) -> dict | None:
    """Bloco "Backup do iCloud" da Integridade: a junção do manifesto com os arquivos, o SHA-256 do manifesto e do
    keyBag (prova de onde vêm caminhos e datas) e o inventário. ``None`` se a fonte nunca leu o BACKUP."""
    bk = par.get("backup_icloud")
    if not bk or not bk.get("juncao"):
        return None
    j, kb = bk["juncao"], bk.get("keybag") or {}
    n = lambda cond: conn.execute(  # noqa: E731
        f"SELECT count(*) FROM audios WHERE fonte_id = ? AND {cond}", (fonte_id,)
    ).fetchone()[0]
    return {
        "fichas": j["fichas"],
        "membros": j["membros"],
        "sem_ficha": j["sem_ficha"],
        "ficha_sem_membro": j["ficha_sem_membro"],
        "nome_repetido": j.get("nome_repetido", 0),
        "lido_em": j.get("lido_em"),
        "manifesto_sha256": (bk.get("fichas") or {}).get("sha256"),
        "keybag_sha256": (kb or {}).get("sha256"),
        "itens": n("json_extract(detalhes, '$.criado_pelo_backup') IS NOT NULL"),
        "acrescentados": n(
            "json_extract(detalhes, '$.criado_pelo_backup') IS NULL "
            "AND json_type(detalhes, '$.backup_icloud') IS NOT NULL"
        ),
        "snapshots": [
            {
                "id": s["id"],
                "criado_em": s.get("criado_em"),
                "ios": s.get("ios"),
                "arquivos": (bk.get("snapshots_arquivos") or {}).get(str(s["id"]).upper(), 0),
            }
            for s in kb.get("snapshots") or []
        ],
        "dispositivos": [
            {"nome": d.get("nome"), "modelo": d.get("modelo"), "serie": d.get("serie")}
            for d in kb.get("dispositivos") or []
        ],
        "apps": len(bk.get("apps") or []),
        "dominios": len(kb.get("dominios") or []),
    }


def zips_apple(conn: sqlite3.Connection) -> list[dict]:
    """Por fonte do retorno da Apple: os zips estão onde o caso os lê, com o tamanho gravado? Só olha o disco (sem
    recalcular SHA-256: são dezenas de GB); ``conferido_em`` é a última vez que a importação calculou o SHA-256."""
    fontes = conn.execute(
        "SELECT id, rotulo, caminho, parametros FROM fontes WHERE tipo = 'apple_telematico' ORDER BY id"
    ).fetchall()
    saida = []
    for f in fontes:
        zips = conn.execute(
            "SELECT zip_nome, zip_caminho, tamanho, alvo FROM fonte_arquivos WHERE fonte_id = ? ORDER BY zip_nome",
            (f["id"],),
        ).fetchall()
        ausentes, alterados = _no_disco(zips)
        conferido = _conferido_em(conn, "importar_apple", f["id"])
        par = json.loads(f["parametros"] or "{}")
        saida.append(
            {
                "fonte_id": f["id"],
                "rotulo": f["rotulo"],
                "whatsapp_cifrados": len(par.get("whatsapp_cifrados") or []),
                "whatsapp_reconstruidas": conn.execute(
                    "SELECT count(DISTINCT conversa_id) FROM audios WHERE fonte_id = ? AND app = 'whatsapp'",
                    (f["id"],),
                ).fetchone()[0],
                "backup": _backup_icloud(conn, f["id"], par),
                "nao_importados": [
                    {"rotulo": g["rotulo"], "zips": g["zips"], "tamanho": g["tamanho"]}
                    for g in grupos.resumo(conn, f["id"])
                    if g["estado"] == "depois" and g["zips"]
                ],
                "pasta": f["caminho"],
                "alvo": next((z["alvo"] for z in zips if z["alvo"]), None),
                "total": len(zips),
                "presentes": len(zips) - len(ausentes) - len(alterados),
                "ausentes": len(ausentes),
                "tamanho_alterado": len(alterados),
                "problemas": [*(f"{n} (ausente)" for n in ausentes), *(f"{n} (tamanho diferente)" for n in alterados)][
                    :30
                ],
                "conferido_em": conferido,
            }
        )
    return saida


def _zips_google(conn: sqlite3.Connection, fonte_id: int, par: dict) -> dict:
    """Como ``zips_apple``, para o Google: externos no disco (só presença e tamanho) e internos contra o PDF."""
    zips = conn.execute(
        "SELECT zip_nome, zip_caminho, tamanho FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NULL "
        "ORDER BY zip_nome",
        (fonte_id,),
    ).fetchall()
    ausentes, alterados = _no_disco(zips)
    c = contagens_internos(conn, fonte_id)
    return {
        "total": len(zips),
        "presentes": len(zips) - len(ausentes) - len(alterados),
        "ausentes": len(ausentes),
        "tamanho_alterado": len(alterados),
        "problemas": [*(f"{n} (ausente)" for n in ausentes), *(f"{n} (tamanho diferente)" for n in alterados)][:30],
        "internos": c["arquivos"],
        "iguais_pdf": c["iguais_pdf"],
        "divergentes": c["divergentes"],
        "pendentes": c["pendentes"],
        "sem_hash_pdf": c["sem_hash_pdf"],
        "pdf": par.get("pdf_hashes"),
        "conferido_em": _conferido_em(conn, "importar_google", fonte_id),
        "nao_importados": [
            {"rotulo": g["rotulo"], "zips": g["zips"], "tamanho": g["tamanho"]}
            for g in grupos_google.resumo(conn, fonte_id)
            if g["estado"] == "depois" and g["zips"]
        ],
    }


def _no_disco(zips) -> tuple[list[str], list[str]]:
    """Nomes dos zips ausentes e dos que estão com tamanho diferente do gravado."""
    ausentes, alterados = [], []
    for z in zips:
        try:
            if z["tamanho"] is not None and os.path.getsize(z["zip_caminho"]) != z["tamanho"]:
                alterados.append(z["zip_nome"])
        except OSError:
            ausentes.append(z["zip_nome"])
    return ausentes, alterados


def _conferido_em(conn: sqlite3.Connection, acao: str, fonte_id: int) -> str | None:
    for a in conn.execute(
        "SELECT ts, detalhes FROM auditoria WHERE acao = ? AND alvo = ? ORDER BY id DESC", (acao, str(fonte_id))
    ):
        try:
            if json.loads(a["detalhes"] or "{}").get("conferidos"):
                return a["ts"]
        except ValueError:
            continue
    return None


def google(conn: sqlite3.Connection) -> list[dict]:
    """Por fonte do Google: conferência com o PDF, se os dados cadastrais foram lidos e o que foi recusado."""
    saida = []
    for f in conn.execute(
        "SELECT id, rotulo, parametros FROM fontes WHERE tipo = 'google_telematico' ORDER BY id"
    ).fetchall():
        par = json.loads(f["parametros"] or "{}")
        lidos = par.get("dados_lidos") or {}
        divergentes = [
            r[0]
            for r in conn.execute(
                "SELECT zip_nome FROM fonte_arquivos WHERE fonte_id = ? AND sha512 <> sha512_google ORDER BY zip_nome",
                (f["id"],),
            )
        ]
        gmail = par.get("gmail") or {}
        contagens = {m["nome"]: m for m in gmail.get("mboxes") or []}
        mboxes = [
            {
                "nome": r["zip_nome"],
                "sha256": r["sha256"],
                "sha512": r["sha512"],
                "emails": (c := contagens.get(r["zip_nome"], {})).get("emails", 0),
                "repetidos": c.get("repetidos", 0),
                "alterados": c.get("alterados", 0),
                "avisos": c.get("avisos") or [],
            }
            for r in conn.execute(
                "SELECT zip_nome, sha256, sha512 FROM fonte_arquivos WHERE fonte_id = ? AND categoria = 'mbox' "
                "ORDER BY zip_nome",
                (f["id"],),
            )
        ]
        acessos, acoes, acoes_drive = contagens_atividade(conn, f["id"])
        outros = {k: par.get(k) or {} for k in ("drive", "backup_google", "atividade", "google_fotos")}
        saida.append(
            {
                "zips": _zips_google(conn, f["id"], par),
                "drive": drive.resumo(conn, f["id"]),
                "backup": backup.resumo(conn, f["id"]),
                "atividade": minha_atividade.resumo(conn, f["id"]),
                "fotos": fotos.resumo(conn, f["id"]),
                "zips_fotos": len(outros["google_fotos"].get("lidos") or {}),
                "zips_atividade": len(outros["atividade"].get("lidos") or {}),
                "zips_drive": len(outros["drive"].get("lidos") or {}),
                "zips_backup": len(outros["backup_google"].get("lidos") or {}),
                "outros_recusados": [str(x) for v in outros.values() for x in v.get("recusados") or []][:30],
                "fonte_id": f["id"],
                "rotulo": f["rotulo"],
                "divergentes": divergentes[:30],
                "lidos_em": lidos.get("em"),
                "recusados": (lidos.get("recusados") or [])[:30],
                "acessos": acessos,
                "acoes_email": acoes,
                "acoes_drive": acoes_drive,
                "mboxes": mboxes,
                "emails_recusados": [str(x) for x in (gmail.get("recusados") or [])[:30]],
                "sem_informacao": bool(mboxes and gmail.get("sem_informacao")),
            }
        )
    return saida


def custodia(conn: sqlite3.Connection, relatorios: list[dict], admin: bool) -> dict:
    def hashes(tabela: str, extra: str = "") -> dict:
        tem = tem_arquivo_sql(tabela, tabela)
        r = conn.execute(
            f"SELECT sum(hash_ok = 1), sum(hash_ok = 0), "
            f"sum(hash_ok IS NULL AND {tem}), sum(NOT {tem}), count(*) "
            f"FROM {tabela} {extra}"
        ).fetchone()
        return {
            "conferem": r[0] or 0,
            "divergem": r[1] or 0,
            "sem_hash": r[2] or 0,
            "sem_arquivo": r[3] or 0,
            "total": r[4] or 0,
        }

    fontes = _rows(
        conn,
        """
        SELECT f.id, f.tipo, f.rotulo, f.caminho, f.sha256, f.tamanho, f.itens, f.importado_em, f.importado_por,
               f.atualizado_em, ap.nome AS aparelho, ap.fabricante, ap.modelo, ap.imei, ap.extracao_tipo,
               ap.extracao_inicio, ap.extracao_fim, ap.ferramenta, ap.ferramenta_versao, ap.relatorio_versao,
               ap.examinador, f.fora_em
        FROM fontes f LEFT JOIN aparelhos ap ON ap.fonte_id = f.id ORDER BY f.id""",
    )
    for d in fontes:
        d["arquivo"] = re.split(r"[\\/]", d.pop("caminho") or "")[-1]
    divergentes = _rows(
        conn,
        """
        SELECT 'item' AS tipo, a.id AS item_id, a.nome, a.sha256 FROM audios a WHERE a.hash_ok = 0
        UNION ALL
        SELECT 'anexo', x.audio_id, x.nome, x.sha256 FROM anexos x WHERE x.hash_ok = 0 LIMIT 50""",
    )
    out = {
        "hashes": {
            "itens": hashes("audios", f"WHERE {tem_arquivo_sql('audios', 'audios')} OR sha256 IS NOT NULL"),
            "anexos": hashes("anexos"),
            "fotos": hashes("fotos_perfil"),
        },
        "fontes": fontes,
        "zips": zips_apple(conn),
        "google": google(conn),
        "retornos_google": retornos_google.custodia(conn),
        "divergentes": divergentes,
        "relatorios": [
            {
                "nome": r["nome"],
                "gerado_em": r.get("gerado_em"),
                "gerado_por": r.get("gerado_por"),
                "manifesto_sha256": r.get("manifesto_sha256"),
                "copias": r.get("audios_copiados"),
            }
            for r in relatorios[:10]
        ],
    }
    if admin:
        out["auditoria"] = _rows(conn, "SELECT ts, usuario, acao, alvo, ip FROM auditoria ORDER BY id DESC LIMIT 25")
        out["acoes"] = _rows(conn, "SELECT acao, count(*) AS n FROM auditoria GROUP BY 1 ORDER BY 2 DESC LIMIT 12")
    return out
