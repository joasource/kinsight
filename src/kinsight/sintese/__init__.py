"""Síntese do caso (Etapa 3c): dossiês por conversa, fatos, linha do tempo, temas e fios abertos.

A geração fica nos submódulos (``fatos``, ``dossie``, ``temas``, ``fios``); aqui estão as consultas
usadas pela interface e as decisões do analista, todas auditadas.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Literal

from kinsight.db import audit, now_iso
from kinsight.entidades import _nome_conversa
from kinsight.pipeline.analise import normalizar
from kinsight.query import ativa
from kinsight.sintese.base import Comuns, material

EstadoFato = Literal["sugerido", "confirmado", "descartado"]
EstadoFio = Literal["pendente", "acompanhar", "resolvido", "descartado"]


# ─── Apoio ───────────────────────────────────────────────────────────────────


def _conversas(conn: sqlite3.Connection, ids: set[int]) -> dict[int, dict]:
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    return {
        r["id"]: {"id": r["id"], "nome": _nome_conversa(r), "tipo": r["tipo"]}
        for r in conn.execute(f"SELECT * FROM conversas WHERE id IN ({q})", list(ids))
    }


def _audios(conn: sqlite3.Connection, ids: set[int]) -> dict[int, dict]:
    """Dados mínimos para mostrar uma referência a áudio (data, relevância, resumo)."""
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    return {
        r["id"]: {
            "id": r["id"],
            "ts_local": r["ts_local"],
            "duracao": r["duracao"],
            "conversa_id": r["conversa_id"],
            "relevancia": r["rel"],
            "resumo": r["resumo"],
        }
        for r in conn.execute(
            f"""
                SELECT a.id, a.ts_local, a.duracao, a.conversa_id, coalesce(rv.relevancia, l.relevancia) AS rel,
                       l.resumo FROM audios a LEFT JOIN llm_itens l ON l.audio_id = a.id
                LEFT JOIN revisoes rv ON rv.audio_id = a.id WHERE a.id IN ({q})""",
            list(ids),
        )
    }


def _fora(conn: sqlite3.Connection, ids: set[int]) -> list[int]:
    """Dos itens citados, os que são de uma fonte deixada fora do caso (o texto gerado ainda os usa)."""
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return [
        r[0]
        for r in conn.execute(
            f"SELECT a.id FROM audios a WHERE a.id IN ({q}) AND NOT {ativa()} ORDER BY a.id", list(ids)
        )
    ]


def _identificar(conn: sqlite3.Connection, nome: str, conversa_id: int | None) -> dict:
    """Pessoa ou empresa do cadastro a que um nome citado foi associado (confirmado > sugerido)."""
    r = conn.execute(
        """
        SELECT e.id, e.nome, e.estado AS ent_estado, e.mesclada_em, r.estado FROM resolucoes r
        JOIN entidades e ON e.id = r.entidade_id
        WHERE r.mencao_tipo IN ('pessoa', 'empresa') AND r.mencao_norm = ? AND r.conversa_id IN (0, ?)
          AND r.estado IN ('confirmado', 'sugerido')
        ORDER BY r.estado = 'confirmado' DESC, r.conversa_id DESC LIMIT 1""",
        (normalizar(nome), conversa_id or 0),
    ).fetchone()
    if r is None:
        return {"texto": nome}
    eid, enome = r["id"], r["nome"]
    if r["ent_estado"] == "mesclada" and r["mesclada_em"]:
        m = conn.execute("SELECT id, nome FROM entidades WHERE id = ?", (r["mesclada_em"],)).fetchone()
        if m:
            eid, enome = m["id"], m["nome"]
    return {"texto": nome, "entidade_id": eid, "entidade": enome, "estado": r["estado"]}


# ─── Panorama ────────────────────────────────────────────────────────────────

# Fatos e fios de itens de uma fonte deixada fora do caso não aparecem (voltam com ela).
_FATO_ATIVO = f"f.audio_id IN (SELECT a.id FROM audios a WHERE {ativa()})"
_FIO_ATIVO = f"(f.audio_inicio IS NULL OR f.audio_inicio IN (SELECT a.id FROM audios a WHERE {ativa()}))"


def panorama(conn: sqlite3.Connection) -> dict:
    def contagem(sql: str) -> dict:
        return {k or "": n for k, n in conn.execute(sql)}

    return {
        "dossies": conn.execute("SELECT count(*) FROM dossies").fetchone()[0],
        "fatos": contagem(f"SELECT estado, count(*) FROM fatos f WHERE {_FATO_ATIVO} GROUP BY estado"),
        "fatos_tipo": contagem(
            f"SELECT tipo, count(*) FROM fatos f WHERE estado != 'descartado' AND {_FATO_ATIVO} GROUP BY tipo"
        ),
        "temas": conn.execute("SELECT count(*) FROM temas").fetchone()[0],
        "fios": contagem(
            f"SELECT situacao, count(*) FROM fios f WHERE estado != 'descartado' AND {_FIO_ATIVO} GROUP BY situacao"
        ),
        "fios_estado": contagem(f"SELECT estado, count(*) FROM fios f WHERE {_FIO_ATIVO} GROUP BY estado"),
    }


# ─── Dossiês ─────────────────────────────────────────────────────────────────


def listar_dossies(conn: sqlite3.Connection, *, verificar: bool = True) -> list[dict]:
    """Conversas com áudios relevantes e a situação do dossiê de cada uma. ``verificar=False`` não refaz o material de
    cada conversa para saber se o dossiê ficou desatualizado (``desatualizado`` sai nulo): o Caso portátil lista o caso
    todo de uma vez e o pacote guarda uma fotografia, não o estado de hoje."""
    rows = conn.execute(f"""
        SELECT c.*, count(*) AS relevantes, sum(coalesce(rv.relevancia, l.relevancia) = 3) AS rel3,
               min(a.ts_local) AS inicio, max(a.ts_local) AS fim,
               d.gerado_em, d.revisado_por, d.revisado_em, d.entrada_hash, d.itens AS d_itens,
               (SELECT count(*) FROM fatos f WHERE f.conversa_id = c.id AND f.estado != 'descartado'
                  AND {_FATO_ATIVO}) AS fatos,
               (SELECT count(*) FROM fios f WHERE f.conversa_id = c.id AND f.situacao = 'aberto'
                  AND f.estado NOT IN ('resolvido', 'descartado') AND {_FIO_ATIVO}) AS fios_abertos
        FROM conversas c JOIN audios a ON a.conversa_id = c.id JOIN llm_itens l ON l.audio_id = a.id
        LEFT JOIN revisoes rv ON rv.audio_id = a.id LEFT JOIN dossies d ON d.conversa_id = c.id
        WHERE coalesce(rv.relevancia, l.relevancia) >= 2 AND {ativa()}
        GROUP BY c.id ORDER BY rel3 DESC, relevantes DESC""").fetchall()
    out = []
    comuns = Comuns(conn) if verificar and any(r["entrada_hash"] for r in rows) else None
    for r in rows:
        desatualizado = None
        if r["entrada_hash"] and verificar:
            mat = material(conn, r["id"], comuns=comuns)
            desatualizado = mat is not None and mat.hash() != r["entrada_hash"]
        out.append(
            {
                "conversa_id": r["id"],
                "nome": _nome_conversa(r),
                "tipo": r["tipo"],
                "relevantes": r["relevantes"],
                "rel3": r["rel3"],
                "inicio": r["inicio"],
                "fim": r["fim"],
                "gerado_em": r["gerado_em"],
                "revisado_por": r["revisado_por"],
                "revisado_em": r["revisado_em"],
                "desatualizado": desatualizado,
                "fatos": r["fatos"],
                "fios_abertos": r["fios_abertos"],
            }
        )
    return out


def ver_dossie(conn: sqlite3.Connection, conversa_id: int, *, verificar: bool = True) -> dict:
    conv = conn.execute("SELECT * FROM conversas WHERE id = ?", (conversa_id,)).fetchone()
    if conv is None:
        raise KeyError("Conversa não encontrada.")
    d = conn.execute("SELECT * FROM dossies WHERE conversa_id = ?", (conversa_id,)).fetchone()
    base = {"conversa": {"id": conv["id"], "nome": _nome_conversa(conv), "tipo": conv["tipo"]}}
    if d is None:
        return base | {"dossie": None}
    conteudo = json.loads(d["conteudo"])
    refs = {
        a
        for s in ("sintese", "pessoas", "cronologia", "pontos_atencao")
        for e in conteudo.get(s) or []
        for a in e.get("audios") or []
    }
    for p in conteudo.get("pessoas") or []:
        p["identificacao"] = _identificar(conn, p["nome"], conversa_id)
    mat = material(conn, conversa_id) if verificar else None
    fios = [
        dict(r)
        for r in conn.execute(
            "SELECT id, texto, situacao, estado, audio_inicio, audio_fim, nota FROM fios WHERE conversa_id = ? "
            "ORDER BY situacao = 'aberto' DESC, id",
            (conversa_id,),
        )
    ]
    refs |= {f["audio_inicio"] for f in fios if f["audio_inicio"]}
    return base | {
        "dossie": conteudo,
        "gerado_em": d["gerado_em"],
        "modelo": d["modelo"],
        "itens": d["itens"],
        "refs_invalidas": d["refs_invalidas"],
        "revisado_por": d["revisado_por"],
        "revisado_em": d["revisado_em"],
        "nota": d["nota"],
        "desatualizado": (mat is not None and mat.hash() != d["entrada_hash"]) if verificar else None,
        "audios": _audios(conn, refs),
        "fios": fios,
        "refs_fora": _fora(conn, refs),
        "fatos": listar_fatos(conn, conversa_id=conversa_id, limite=500)["itens"],
    }


def revisar_dossie(
    conn: sqlite3.Connection,
    conversa_id: int,
    revisado: bool,
    nota: str | None,
    *,
    usuario: str | None,
    ip: str | None = None,
) -> None:
    if conn.execute("SELECT 1 FROM dossies WHERE conversa_id = ?", (conversa_id,)).fetchone() is None:
        raise KeyError("Esta conversa ainda não tem dossiê.")
    conn.execute(
        "UPDATE dossies SET revisado_por = ?, revisado_em = ?, nota = ? WHERE conversa_id = ?",
        (usuario if revisado else None, now_iso() if revisado else None, nota, conversa_id),
    )
    conn.commit()
    audit(
        conn,
        usuario,
        "dossie_revisao",
        str(conversa_id),
        json.dumps({"revisado": revisado, "nota": nota}, ensure_ascii=False),
        ip,
    )


# ─── Fatos ───────────────────────────────────────────────────────────────────


def _fato(conn: sqlite3.Connection, r: sqlite3.Row, conversas: dict[int, dict]) -> dict:
    d = dict(r)
    d["partes"] = [_identificar(conn, p, r["conversa_id"]) for p in json.loads(r["partes"] or "[]")]
    d["conversa"] = conversas.get(r["conversa_id"])
    return d


def listar_fatos(
    conn: sqlite3.Connection,
    *,
    tipo: str | None = None,
    estado: str | None = None,
    conversa_id: int | None = None,
    busca: str | None = None,
    limite: int = 1000,
) -> dict:
    w, p = [_FATO_ATIVO], []
    if tipo:
        w.append("f.tipo = ?")
        p.append(tipo)
    if estado:
        w.append("f.estado = ?")
        p.append(estado)
    else:
        w.append("f.estado != 'descartado'")
    if conversa_id:
        w.append("f.conversa_id = ?")
        p.append(conversa_id)
    if busca:
        w.append("(f.descricao LIKE ? OR f.partes LIKE ? OR f.valor LIKE ? OR f.trecho LIKE ?)")
        p += [f"%{busca}%"] * 4
    rows = conn.execute(
        f"""
        SELECT f.*, a.ts_local AS data_audio FROM fatos f JOIN audios a ON a.id = f.audio_id
        WHERE {" AND ".join(w)} ORDER BY a.ts_epoch IS NULL, a.ts_epoch, f.id LIMIT ?""",
        (*p, limite),
    ).fetchall()
    conversas = _conversas(conn, {r["conversa_id"] for r in rows if r["conversa_id"]})
    total = conn.execute(f"SELECT count(*), sum(f.valor_num) FROM fatos f WHERE {' AND '.join(w)}", p).fetchone()
    return {"itens": [_fato(conn, r, conversas) for r in rows], "total": total[0], "soma_valores": total[1]}


def decidir_fato(
    conn: sqlite3.Connection,
    fato_id: int,
    estado: EstadoFato,
    nota: str | None,
    *,
    usuario: str | None,
    ip: str | None = None,
) -> dict:
    r = conn.execute("SELECT * FROM fatos WHERE id = ?", (fato_id,)).fetchone()
    if r is None:
        raise KeyError("Fato não encontrado.")
    conn.execute(
        "UPDATE fatos SET estado = ?, nota = ?, decidido_por = ?, decidido_em = ? WHERE id = ?",
        (estado, nota, usuario if estado != "sugerido" else None, now_iso() if estado != "sugerido" else None, fato_id),
    )
    conn.commit()
    audit(
        conn,
        usuario,
        "fato_decisao",
        str(fato_id),
        json.dumps({"de": r["estado"], "para": estado, "nota": nota}, ensure_ascii=False),
        ip,
    )
    return ver_fato(conn, fato_id)


def ver_fato(conn: sqlite3.Connection, fato_id: int) -> dict:
    """Um fato no mesmo formato da lista (partes identificadas, conversa, data do item-fonte)."""
    r = conn.execute(
        "SELECT f.*, a.ts_local AS data_audio FROM fatos f JOIN audios a ON a.id = f.audio_id WHERE f.id = ?",
        (fato_id,),
    ).fetchone()
    if r is None:
        raise KeyError("Fato não encontrado.")
    return _fato(conn, r, _conversas(conn, {r["conversa_id"]} if r["conversa_id"] else set()))


# ─── Linha do tempo ──────────────────────────────────────────────────────────


def linha_do_tempo(
    conn: sqlite3.Connection,
    *,
    conversa_id: int | None = None,
    tipos: list[str] | None = None,
    incluir_audios: bool = True,
    so_confirmados: bool = False,
    limite: int = 3000,
) -> dict:
    """Fatos (datados pelo áudio-fonte) e áudios de relevância 3, em ordem cronológica."""
    eventos: list[dict] = []
    w, p = ["f.estado " + ("= 'confirmado'" if so_confirmados else "!= 'descartado'"), _FATO_ATIVO], []
    if conversa_id:
        w.append("f.conversa_id = ?")
        p.append(conversa_id)
    if tipos:
        w.append(f"f.tipo IN ({','.join('?' * len(tipos))})")
        p += tipos
    fatos = conn.execute(
        f"""SELECT f.*, a.ts_local, a.ts_epoch FROM fatos f JOIN audios a ON a.id = f.audio_id
                             WHERE {" AND ".join(w)}""",
        p,
    ).fetchall()
    fatos_por_audio: set[int] = set()
    for r in fatos:
        fatos_por_audio.add(r["audio_id"])
        eventos.append(
            {
                "tipo": "fato",
                "subtipo": r["tipo"],
                "id": r["id"],
                "ts_local": r["ts_local"],
                "ts_epoch": r["ts_epoch"],
                "texto": r["descricao"],
                "quando": r["quando"],
                "valor": r["valor"],
                "valor_num": r["valor_num"],
                "estado": r["estado"],
                "partes": json.loads(r["partes"] or "[]"),
                "audio_id": r["audio_id"],
                "conversa_id": r["conversa_id"],
            }
        )
    if incluir_audios:
        w2, p2 = ["coalesce(rv.relevancia, l.relevancia) = 3", "l.herdado_de IS NULL", ativa()], []
        if conversa_id:
            w2.append("a.conversa_id = ?")
            p2.append(conversa_id)
        for r in conn.execute(
            f"""
                SELECT a.id, a.ts_local, a.ts_epoch, a.conversa_id, l.resumo FROM audios a
                JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes rv ON rv.audio_id = a.id
                WHERE {" AND ".join(w2)}""",
            p2,
        ):
            if r["id"] in fatos_por_audio:
                continue  # o fato já representa o áudio
            eventos.append(
                {
                    "tipo": "audio",
                    "id": r["id"],
                    "ts_local": r["ts_local"],
                    "ts_epoch": r["ts_epoch"],
                    "texto": r["resumo"] or "(sem resumo)",
                    "audio_id": r["id"],
                    "conversa_id": r["conversa_id"],
                }
            )
    eventos.sort(key=lambda e: (e["ts_epoch"] is None, e["ts_epoch"] or 0, e["tipo"], e["id"]))
    conversas = _conversas(conn, {e["conversa_id"] for e in eventos if e["conversa_id"]})
    for e in eventos:
        e["conversa"] = (conversas.get(e["conversa_id"]) or {}).get("nome")
    return {"itens": eventos[:limite], "total": len(eventos)}


# ─── Temas ───────────────────────────────────────────────────────────────────


def listar_temas(conn: sqlite3.Connection) -> list[dict]:
    """Temas com os números só das fontes ativas (``n_audios``; o tema só de itens de fonte fora fica de fora)."""
    rows = conn.execute(f"""
        SELECT t.*, (SELECT count(*) FROM tema_audios ta JOIN audios a ON a.id = ta.audio_id
                     WHERE ta.tema_id = t.id AND {ativa()}) AS n_ativos,
               (SELECT count(DISTINCT a.conversa_id) FROM tema_audios ta JOIN audios a ON a.id = ta.audio_id
                     WHERE ta.tema_id = t.id AND {ativa()}) AS conversas,
               (SELECT min(a.ts_local) FROM tema_audios ta JOIN audios a ON a.id = ta.audio_id
                WHERE ta.tema_id = t.id AND {ativa()}) AS inicio,
               (SELECT max(a.ts_local) FROM tema_audios ta JOIN audios a ON a.id = ta.audio_id
                WHERE ta.tema_id = t.id AND {ativa()}) AS fim
        FROM temas t ORDER BY t.nome_origem = 'sistema' AND t.nome = 'Outros assuntos', t.n_audios DESC""")
    out = []
    for r in rows:
        if r["n_ativos"] or not r["n_audios"]:
            d = dict(r)
            d["n_audios"] = d.pop("n_ativos")
            out.append(d)
    return out


def tema(conn: sqlite3.Connection, tema_id: int) -> dict:
    t = conn.execute("SELECT * FROM temas WHERE id = ?", (tema_id,)).fetchone()
    if t is None:
        raise KeyError("Tema não encontrado.")
    rows = conn.execute(
        f"""
        SELECT a.id, a.ts_local, a.duracao, a.conversa_id, ta.similaridade, l.resumo,
               coalesce(rv.relevancia, l.relevancia) AS relevancia
        FROM tema_audios ta JOIN audios a ON a.id = ta.audio_id LEFT JOIN llm_itens l ON l.audio_id = a.id
        LEFT JOIN revisoes rv ON rv.audio_id = a.id WHERE ta.tema_id = ? AND {ativa()} ORDER BY ta.similaridade DESC""",
        (tema_id,),
    ).fetchall()
    conversas = _conversas(conn, {r["conversa_id"] for r in rows if r["conversa_id"]})
    datas = [r["ts_local"] for r in rows if r["ts_local"]]
    # Os mesmos números da lista: só os itens das fontes ativas.
    return dict(t) | {
        "n_audios": len(rows),
        "conversas": len(conversas),
        "inicio": min(datas, default=None),
        "fim": max(datas, default=None),
        "audios": [dict(r) | {"conversa": (conversas.get(r["conversa_id"]) or {}).get("nome")} for r in rows],
    }


def renomear_tema(
    conn: sqlite3.Connection,
    tema_id: int,
    nome: str,
    descricao: str | None,
    *,
    usuario: str | None,
    ip: str | None = None,
) -> None:
    t = conn.execute("SELECT nome FROM temas WHERE id = ?", (tema_id,)).fetchone()
    if t is None:
        raise KeyError("Tema não encontrado.")
    conn.execute(
        "UPDATE temas SET nome = ?, descricao = ?, nome_origem = 'analista' WHERE id = ?", (nome, descricao, tema_id)
    )
    conn.commit()
    audit(
        conn,
        usuario,
        "tema_renomear",
        str(tema_id),
        json.dumps({"de": t["nome"], "para": nome}, ensure_ascii=False),
        ip,
    )


# ─── Fios abertos ────────────────────────────────────────────────────────────


def listar_fios(
    conn: sqlite3.Connection, *, situacao: str | None = None, estado: str | None = None, conversa_id: int | None = None
) -> list[dict]:
    w, p = [_FIO_ATIVO], []
    for col, v in (("situacao", situacao), ("estado", estado), ("conversa_id", conversa_id)):
        if v:
            w.append(f"f.{col} = ?")
            p.append(v)
    if not estado:
        w.append("f.estado != 'descartado'")
    rows = conn.execute(
        f"""
        SELECT f.*, a1.ts_local AS inicio, a2.ts_local AS fim FROM fios f
        LEFT JOIN audios a1 ON a1.id = f.audio_inicio LEFT JOIN audios a2 ON a2.id = f.audio_fim
        WHERE {" AND ".join(w)}
        ORDER BY f.situacao = 'aberto' DESC, f.estado = 'acompanhar' DESC, a1.ts_epoch DESC""",
        p,
    ).fetchall()
    conversas = _conversas(conn, {r["conversa_id"] for r in rows})
    return [
        dict(r)
        | {"audios": json.loads(r["audios"] or "[]"), "conversa": (conversas.get(r["conversa_id"]) or {}).get("nome")}
        for r in rows
    ]


def decidir_fio(
    conn: sqlite3.Connection,
    fio_id: int,
    estado: EstadoFio,
    nota: str | None,
    *,
    usuario: str | None,
    ip: str | None = None,
) -> None:
    r = conn.execute("SELECT estado FROM fios WHERE id = ?", (fio_id,)).fetchone()
    if r is None:
        raise KeyError("Fio não encontrado.")
    conn.execute(
        "UPDATE fios SET estado = ?, nota = ?, decidido_por = ?, decidido_em = ? WHERE id = ?",
        (estado, nota, usuario, now_iso(), fio_id),
    )
    conn.commit()
    audit(
        conn,
        usuario,
        "fio_decisao",
        str(fio_id),
        json.dumps({"de": r["estado"], "para": estado, "nota": nota}, ensure_ascii=False),
        ip,
    )
