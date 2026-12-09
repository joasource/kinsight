"""Os itens citados com conteúdo, anexos e as mensagens vizinhas."""

from __future__ import annotations

import json
import sqlite3

from kinsight.anexos_io import aninhado_sql, pasta_cache
from kinsight.entidades import _nome_conversa
from kinsight.ingest.google import citacao as citacao_google
from kinsight.midia import texto_limpo
from kinsight.pipeline.conteudo import (
    _AVISO_LIGACAO,
    _AVISO_VAZIO,
    ROTULO_EXTRACAO,
    ROTULO_TIPO,
    Remetentes,
    conteudos,
)
from kinsight.query import (
    ativa,
)
from kinsight.transcricao.manual import eh_manual

from .base import CONTEXTO, MAX_TEXTO_CONTEXTO, Dados, apagado, nome_conta
from .origem import referencia_origem


def _audios(conn: sqlite3.Connection, ids: set[int]) -> dict[int, dict]:
    if not ids:
        return {}
    out: dict[int, dict] = {}
    citador = citacao_google.Citador(conn)
    lista = sorted(ids)
    for i in range(0, len(lista), 900):
        parte = lista[i : i + 900]
        for r in conn.execute(
            f"""
                SELECT a.id, a.iped_id, a.nome, a.ext, a.sha256, a.md5, a.tamanho, a.duracao, a.path, a.ts_local,
                       a.ts_utc, a.ts_fonte, a.transcricao, a.confianca, a.status_transcricao, a.arquivo_local,
                       a.contentor_id, a.contentor_offset, a.contentor_tamanho, a.contentor_membro, fz.zip_caminho,
                       fz.tamanho AS zip_tamanho, {aninhado_sql("fz")},
                       a.hash_ok, a.conversa_id, c.jid, c.tipo AS conversa_tipo, c.rotulo, c.numero,
                       ct.numero AS conta, ct.rotulo AS conta_rotulo, ct.nome AS conta_perfil,
                       ct.email AS conta_email, f.rotulo AS fonte_rotulo, a.fonte_id,
                       coalesce(rv.relevancia, l.relevancia) AS relevancia, rv.relevancia IS NOT NULL AS revisado,
                       l.resumo, a.tipo, a.app, a.origem_id, a.msg_uid, a.decodificador, a.estado_origem, a.deleted,
                       a.carved, a.remetente, a.remetente_nome, a.de_titular, a.texto, a.encaminhada, a.status_msg,
                       a.detalhes, a.transcricao_versao, a.ts_epoch, f.tipo AS fonte_tipo, f.caminho AS fonte_caminho,
                       f.sha256 AS fonte_sha256, a.duplicata_de, a.container,
                       (SELECT fa.sha256 FROM fonte_arquivos fa WHERE fa.fonte_id = a.fonte_id
                          AND fa.zip_nome = a.container) AS zip_sha256,
                       (SELECT group_concat(dd.id || ':' || dd.fonte_id) FROM audios dd WHERE dd.duplicata_de = a.id
                          AND {ativa("dd.fonte_id")}) AS tambem
                FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id LEFT JOIN contas ct ON ct.id = a.conta_id
                LEFT JOIN fontes f ON f.id = a.fonte_id LEFT JOIN llm_itens l ON l.audio_id = a.id
                LEFT JOIN revisoes rv ON rv.audio_id = a.id LEFT JOIN fonte_arquivos fz ON fz.id = a.contentor_id
                WHERE a.id IN ({",".join("?" * len(parte))})""",
            parte,
        ):
            x = dict(r)
            x["cache_anexos"] = pasta_cache(conn)
            x["conversa"] = _nome_conversa(r) if r["conversa_id"] else None
            x["conta_nome"] = nome_conta(r["conta"], r["conta_rotulo"], r["conta_perfil"], r["conta_email"])
            if r["fonte_tipo"] == "google_telematico":
                x["origem_google"] = citador.origem(x)
            x["apagado"] = apagado(r)
            # Mesma mensagem registrada por outra(s) fonte(s): [(item, fonte)]
            x["tambem"] = [tuple(int(v) for v in p.split(":")) for p in (r["tambem"] or "").split(",") if p]
            out[r["id"]] = x
    from kinsight.vozes import falantes_confirmados

    falantes = falantes_confirmados(conn, list(out))
    for aid, x in out.items():
        x["falante_voz"] = falantes.get(aid)
    return dict(sorted(out.items(), key=lambda kv: (kv[1]["ts_local"] is None, kv[1]["ts_local"] or "", kv[0])))


def _nomes_do_aparelho(conn: sqlite3.Connection, d: Dados) -> None:
    """Casos com mensagens: conversa sem rótulo do analista leva o nome segundo o aparelho (como na interface)."""
    nomes = {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT c.id, nf.nome_fonte FROM conversas c JOIN nomes_fonte nf ON nf.chave = c.numero "
            "WHERE c.rotulo IS NULL AND nf.nome_fonte IS NOT NULL"
        )
    }
    if not nomes:
        return

    def nome(cid: int | None, atual: str | None) -> str | None:
        return nomes.get(cid, atual) if cid else atual

    for a in d.audios.values():
        a["conversa"] = nome(a["conversa_id"], a["conversa"])
    for ds in d.dossies:
        ds["conversa"]["nome"] = nome(ds["conversa"]["id"], ds["conversa"]["nome"])
    for f in d.fatos:
        if f.get("conversa"):
            f["conversa"]["nome"] = nome(f["conversa_id"], f["conversa"].get("nome"))
    for e in d.linha_do_tempo + d.fios:
        e["conversa"] = nome(e["conversa_id"], e["conversa"])


def _itens_mensagens(conn: sqlite3.Connection, itens: dict[int, dict]) -> None:
    """Conteúdo por tipo, remetente, referência de origem, anexos e contexto de cada item citado."""
    if not itens:
        return
    rem = Remetentes(conn)
    conts = conteudos(conn, list(itens.values()))  # type: ignore[arg-type]
    anexos = _anexos(conn, list(itens))
    emails = _destinatarios_email(conn, list(itens))
    for aid, x in itens.items():
        c = conts[aid]
        x["destinatarios"] = emails.get(aid)  # só e-mail: o assunto está no nome do item
        x["tipo_rotulo"] = ROTULO_TIPO.get(x["tipo"], x["tipo"])
        x["de"] = rem.rotulo(x["remetente"], x["remetente_nome"], x["de_titular"])
        x["conteudo"] = _conteudo(x, c, anexos.get(aid, []))
        x["citavel"] = c.citavel
        x["anexos"] = anexos.get(aid, [])
        x["origem_ref"] = referencia_origem(x)
        # Arquivos do aparelho não têm diálogo: os vizinhos na pasta não são contexto.
        sem_contexto = not x["conversa_id"] or x.get("conversa_tipo") == "arquivos"
        x["contexto"] = {"antes": [], "depois": []} if sem_contexto else _contexto(conn, x, rem)


def _destinatarios_email(conn: sqlite3.Connection, ids: list[int]) -> dict[int, str]:
    """Para, Cc e Cco (quando o original o traz) de cada item que é e-mail: "Para: a, b · Cc: c · Cco: d"."""
    out: dict[int, str] = {}
    for i in range(0, len(ids), 900):
        lote = ids[i : i + 900]
        for item_id, para, cc, cco in conn.execute(
            f"SELECT item_id, para, cc, cco FROM emails WHERE item_id IN ({','.join('?' * len(lote))})", lote
        ):
            partes = [
                f"{rotulo}: {', '.join(json.loads(v))}"
                for rotulo, v in (("Para", para), ("Cc", cc), ("Cco", cco))
                if v and json.loads(v)
            ]
            if partes:
                out[item_id] = " · ".join(partes)
    return out


def _anexos(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for i in range(0, len(ids), 900):
        parte = ids[i : i + 900]
        q = ",".join("?" * len(parte))
        ext: dict[int, list[dict]] = {}
        for r in conn.execute(
            f"""
                SELECT e.anexo_id, e.tipo, e.versao, e.status, e.texto, e.confianca, e.criado_por, e.dados
                FROM extracoes e JOIN anexos x ON x.id = e.anexo_id
                WHERE x.audio_id IN ({q}) AND e.em_uso = 1 AND e.status = 'ok' AND trim(coalesce(e.texto, '')) != ''
                ORDER BY CASE e.tipo WHEN 'descricao' THEN 1 ELSE 0 END, e.id""",
            parte,
        ):
            e = dict(r)
            if e["tipo"] == "descricao" and e["dados"]:
                e["texto"] = texto_limpo(e["texto"], json.loads(e["dados"]))
            ext.setdefault(r["anexo_id"], []).append(e)
        for r in conn.execute(
            f"""
                SELECT x.id, x.audio_id, x.seq, x.tipo, x.nome, x.mime, x.tamanho, x.sha256, x.md5, x.caminho_origem,
                       x.membro, x.arquivo_local, x.hash_ok, x.vinculo, x.url, x.origem_id,
                       x.contentor_offset, x.contentor_tamanho, x.contentor_parte, x.contentor_membro,
                       fa.zip_caminho, fa.tamanho AS zip_tamanho, fa.zip_nome AS contentor_nome, {aninhado_sql()}
                FROM anexos x LEFT JOIN fonte_arquivos fa ON fa.id = x.contentor_id
                WHERE x.audio_id IN ({q}) ORDER BY x.audio_id, x.seq""",
            parte,
        ):
            a = dict(r)
            a["cache_anexos"] = pasta_cache(conn)  # o mbox do Gmail abre pelos índices da pasta do caso
            a["extracoes"] = ext.get(r["id"], [])
            a["quadros"] = _quadros(conn, a) if a["tipo"] == "video" else []
            out.setdefault(r["audio_id"], []).append(a)
    return out


def _quadros(conn: sqlite3.Connection, anexo: dict) -> list[dict]:
    """Quadros da análise do vídeo pela IA (também quando o analista corrigiu o texto), com o caminho no caso."""
    from kinsight.midia import caminho_quadro, quadros_do_anexo

    if not any(e["tipo"] == "descricao" for e in anexo["extracoes"]):
        return []
    out = []
    for q in quadros_do_anexo(conn, anexo["id"]):
        p = caminho_quadro(conn, q["arquivo"])
        out.append(
            {
                "tempo": q["tempo"],
                "sha256": q["sha256"],
                "descricao": q.get("descricao") or "",
                "caminho": str(p) if p else None,
            }
        )
    return out


def _conteudo(x: dict, c, anexos: list[dict]) -> list[dict]:
    """Blocos de conteúdo do item, em ordem: [{rotulo, texto, motor?, confianca?, ia?}]."""
    tipo = x["tipo"]
    if tipo == "audio":
        if eh_manual(x["transcricao_versao"]):
            return [{"rotulo": "Transcrição manual", "texto": c.citavel, "motor": "analista"}] if c.citavel else []
        motor = x["transcricao_versao"] or "IPED (transcrição importada)"
        return [{"rotulo": "Transcrição automática", "texto": c.citavel, "motor": motor}] if c.citavel else []
    if tipo in ("texto", "sistema", "ligacao", "outro"):
        return (
            [{"rotulo": "Texto da mensagem" if tipo == "texto" else "Texto", "texto": c.citavel}] if c.citavel else []
        )
    out = []
    if (x["texto"] or "").strip():
        out.append({"rotulo": "Legenda", "texto": x["texto"].strip()})
    for a in anexos:
        for e in a["extracoes"]:
            bloco = {
                "rotulo": ROTULO_EXTRACAO.get(e["tipo"], e["tipo"]),
                "texto": e["texto"].strip(),
                "motor": e["versao"],
                "confianca": e["confianca"],
            }
            if e["tipo"] == "descricao" and a.get("quadros"):
                bloco |= {
                    "rotulo": "Análise do vídeo por IA (quadros, texto na tela e fala)",
                    "ia": True,
                    "quadros": a["quadros"],
                    "seq": a["seq"],
                }
            elif e["tipo"] == "descricao":
                bloco |= {"rotulo": "Descrição automática por IA", "ia": True}
            out.append(bloco)
    return out


def _contexto(conn: sqlite3.Connection, x: dict, rem: Remetentes) -> dict[str, list[dict]]:
    """Até ``CONTEXTO`` itens antes e depois na mesma conversa (sem avisos vazios nem figurinhas)."""
    cols = (
        "id, tipo, ts_local, ts_epoch, texto, transcricao, duracao, remetente, remetente_nome, de_titular, "
        "encaminhada, estado_origem, deleted, carved"
    )
    filtro = f"conversa_id = ? AND id != ? AND tipo != 'figurinha' AND {ativa('fonte_id')}"
    ep, i, lim = x["ts_epoch"], x["id"], CONTEXTO * 4  # sobra para os avisos descartados abaixo
    if ep is None:
        antes = conn.execute(
            f"SELECT {cols} FROM audios WHERE {filtro} AND ts_epoch IS NULL AND id < ? ORDER BY id DESC LIMIT ?",
            (x["conversa_id"], i, i, lim),
        ).fetchall()
        depois = conn.execute(
            f"SELECT {cols} FROM audios WHERE {filtro} AND ts_epoch IS NULL AND id > ? ORDER BY id LIMIT ?",
            (x["conversa_id"], i, i, lim),
        ).fetchall()
    else:
        antes = conn.execute(
            f"SELECT {cols} FROM audios WHERE {filtro} AND "
            "(ts_epoch < ? OR (ts_epoch = ? AND id < ?)) ORDER BY ts_epoch DESC, id DESC LIMIT ?",
            (x["conversa_id"], i, ep, ep, i, lim),
        ).fetchall()
        depois = conn.execute(
            f"SELECT {cols} FROM audios WHERE {filtro} AND "
            "(ts_epoch > ? OR (ts_epoch = ? AND id > ?) OR ts_epoch IS NULL) "
            "ORDER BY ts_epoch IS NULL, ts_epoch, id LIMIT ?",
            (x["conversa_id"], i, ep, ep, i, lim),
        ).fetchall()

    def util(r) -> bool:
        # Avisos de criptografia não dizem nada; os de chamada repetem o registro da ligação.
        t = (r["texto"] or "").strip()
        return r["tipo"] != "sistema" or bool(t and not _AVISO_VAZIO.search(t) and not _AVISO_LIGACAO.search(t))

    def linha(r) -> dict:
        tipo = r["tipo"] or "audio"
        if tipo == "audio":
            t = (r["transcricao"] or "").strip() or "(áudio sem transcrição)"
        elif tipo == "ligacao":
            t = (r["texto"] or "ligação").strip() + (f", {round(r['duracao'])}s" if r["duracao"] else "")
        else:
            t = (r["texto"] or "").strip() or f"({ROTULO_TIPO.get(tipo, tipo)} sem texto)"
        t = " ".join(t.split())
        return {
            "id": r["id"],
            "ts_local": r["ts_local"],
            "tipo": ROTULO_TIPO.get(tipo, tipo),
            "de": None if tipo == "sistema" else rem.rotulo(r["remetente"], r["remetente_nome"], r["de_titular"]),
            "encaminhada": bool(r["encaminhada"]),
            "apagado": apagado(r),
            "texto": t[:MAX_TEXTO_CONTEXTO] + ("…" if len(t) > MAX_TEXTO_CONTEXTO else ""),
        }

    return {
        "antes": [linha(r) for r in reversed([r for r in antes if util(r)][:CONTEXTO])],
        "depois": [linha(r) for r in [r for r in depois if util(r)][:CONTEXTO]],
    }
