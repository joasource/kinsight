"""Grupos de rostos ("Rosto N"): consultas e decisões do analista (como as vozes).

Só associações grupo → pessoa **confirmadas** pelo analista valem fora da página de rostos. Toda decisão é
auditada e mantida nos próximos agrupamentos.
"""

from __future__ import annotations

import json
import sqlite3

import numpy as np

from kinsight.config import Rostos
from kinsight.db import audit, now_iso
from kinsight.entidades import _nome_conversa
from kinsight.ingest.paths import format_phone
from kinsight.rostos import AVISO, _publico
from kinsight.rostos.agrupamento import MARCAS, atualizar_centro, faixa, recontar, relacao, sugerir
from kinsight.rostos.documento import documentos_dos_rostos
from kinsight.vozes import _pessoa_pelo_nome


def _cfg() -> Rostos:
    from kinsight.config import get_config

    return get_config().rostos


def _sem_centro(r: sqlite3.Row) -> dict:
    d = dict(r)
    d.pop("centro", None)
    return d


def _grupo(conn: sqlite3.Connection, grupo_id: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM rosto_grupos WHERE id = ?", (grupo_id,)).fetchone()
    if r is None:
        raise KeyError("Grupo de rostos não encontrado.")
    return r


def situacao(conn: sqlite3.Connection) -> dict:
    return {
        "grupos": conn.execute(
            "SELECT count(*) FROM rosto_grupos WHERE estado != 'fundida' AND n_rostos > 0"
        ).fetchone()[0],
        "confirmados": conn.execute("SELECT count(*) FROM rosto_grupos WHERE estado = 'confirmada'").fetchone()[0],
        "com_grupo": conn.execute("SELECT count(*) FROM rosto_membros").fetchone()[0],
        "sugestoes": conn.execute("SELECT count(*) FROM rosto_sugestoes WHERE estado = 'sugerida'").fetchone()[0],
    }


def _sugestoes(conn: sqlite3.Connection, grupo_id: int) -> list[dict]:
    """Sugestões não rejeitadas. Sem pessoa com o telefone, ``candidata`` é a pessoa já cadastrada com o nome do
    documento ou com o nome que o analista deu ao número. No grupo identificado, ``relacao`` diz se a sugestão
    concorda ou conflita com a pessoa confirmada. A de documento traz ``documento`` (de onde veio) e, se não
    foi gravada com nome, o nome lido agora."""
    from kinsight.entidades import rotulo_do_numero

    g = conn.execute(
        "SELECT entidade_id FROM rosto_grupos WHERE id = ? AND estado = 'confirmada'", (grupo_id,)
    ).fetchone()
    linhas = conn.execute(
        """SELECT s.*, e.nome AS entidade FROM rosto_sugestoes s LEFT JOIN entidades e
                             ON e.id = s.entidade_id AND e.estado != 'mesclada'
                             WHERE s.grupo_id = ? AND s.estado != 'rejeitada'
                             ORDER BY s.estado = 'aceita' DESC, s.tipo = 'documento' DESC, s.apoio DESC, s.id""",
        (grupo_id,),
    ).fetchall()
    docs = _documentos(conn, linhas)
    nomes = _nomes_conversas(conn, {d["conversa_id"] for d in docs.values()})
    out = []
    for r in linhas:
        d = dict(r)
        if r["entidade"] is None:
            d["entidade_id"] = None
        d["telefone_fmt"] = format_phone(r["telefone"]) if r["telefone"] else None
        doc = docs.get(r["id"])
        d["documento"] = doc and doc | {"conversa": nomes.get(doc["conversa_id"])}
        nome = r["nome"] or (doc and doc["nome_lido"])
        d["nome_sugerido"] = nome or (rotulo_do_numero(conn, r["telefone"]) if r["telefone"] else None)
        c = None if d["entidade_id"] else _pessoa_pelo_nome(conn, d["nome_sugerido"])
        d["candidata"] = {"id": c["id"], "nome": c["nome"]} if c else None
        d["relacao"] = relacao(conn, r["telefone"], nome, g[0]) if g else None
        out.append(d)
    return out


def _documentos(conn: sqlite3.Connection, sugestoes: list[sqlite3.Row]) -> dict[int, dict]:
    """O documento de cada sugestão desse tipo (por id da sugestão)."""
    de_documento = {s["id"]: s["rosto_id"] for s in sugestoes if s["tipo"] == "documento" and s["rosto_id"]}
    if not de_documento:
        return {}
    por_rosto = documentos_dos_rostos(conn, sorted(set(de_documento.values())))
    return {sid: por_rosto[rid] for sid, rid in de_documento.items() if rid in por_rosto}


def _amostras(conn: sqlite3.Connection, grupo_id: int, n: int = 6) -> list[int]:
    return [
        x[0]
        for x in conn.execute(
            "SELECT r.id FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id WHERE m.grupo_id = ? "
            "ORDER BY r.qualidade = 'boa' DESC, coalesce(m.similaridade, 1) * min(r.lado_px, 160) DESC LIMIT ?",
            (grupo_id, n),
        )
    ]


def listar(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for r in conn.execute("""SELECT g.*, e.nome AS entidade, e.alvo FROM rosto_grupos g
                             LEFT JOIN entidades e ON e.id = g.entidade_id
                             WHERE g.estado != 'fundida' AND (g.n_rostos > 0 OR g.estado = 'confirmada')
                             ORDER BY g.estado = 'confirmada' DESC, g.n_arquivos DESC, g.n_rostos DESC, g.id"""):
        d = _sem_centro(r)
        d["alvo"] = bool(r["alvo"])
        d["sugestoes"] = _sugestoes(conn, r["id"])
        d["amostras"] = _amostras(conn, r["id"])
        out.append(d)
    return out


def _origens(conn: sqlite3.Connection, arquivo_ids: list[int]) -> dict[int, list[dict]]:
    """Onde cada arquivo aparece no caso: anexos de mensagens (conversa, data, remetente) e fotos de perfil."""
    from kinsight.vozes.remetentes import chave, rotulo

    out: dict[int, list[dict]] = {}
    for i in range(0, len(arquivo_ids), 900):
        parte = arquivo_ids[i : i + 900]
        marcas = ",".join("?" * len(parte))
        for r in conn.execute(
            f"""
                SELECT o.arquivo_id, x.id AS anexo_id, x.audio_id, a.conversa_id, a.ts_local, a.remetente,
                       a.de_titular, a.encaminhada, ct.numero AS conta_numero
                FROM rosto_origens o JOIN anexos x ON x.id = o.anexo_id JOIN audios a ON a.id = x.audio_id
                LEFT JOIN contas ct ON ct.id = a.conta_id WHERE o.arquivo_id IN ({marcas})
                ORDER BY a.ts_epoch, x.id""",
            parte,
        ):
            k = chave(r["remetente"], r["de_titular"], r["conta_numero"])
            out.setdefault(r["arquivo_id"], []).append(
                {
                    "tipo": "anexo",
                    "anexo_id": r["anexo_id"],
                    "audio_id": r["audio_id"],
                    "conversa_id": r["conversa_id"],
                    "ts_local": r["ts_local"],
                    "encaminhada": r["encaminhada"],
                    "remetente": rotulo(k) if k else None,
                }
            )
        for r in conn.execute(
            f"""SELECT o.arquivo_id, f.id, f.chave, f.titular FROM rosto_origens o
                                  JOIN fotos_perfil f ON f.id = o.foto_id WHERE o.arquivo_id IN ({marcas})""",
            parte,
        ):
            from kinsight.ingest.ufdr import telefone_do_id

            tel = telefone_do_id(r["chave"])
            out.setdefault(r["arquivo_id"], []).append(
                {
                    "tipo": "perfil",
                    "foto_id": r["id"],
                    "titular": bool(r["titular"]),
                    "telefone": format_phone(tel) if tel else r["chave"],
                }
            )
    return out


def _nomes_conversas(conn: sqlite3.Connection, ids: set[int]) -> dict[int, str]:
    out = {}
    for cid in ids - {None}:
        r = conn.execute("SELECT * FROM conversas WHERE id = ?", (cid,)).fetchone()
        if r is not None:
            out[cid] = _nome_conversa(r)
    return out


def ver(conn: sqlite3.Connection, grupo_id: int, limite: int = 2000) -> dict:
    r = conn.execute(
        "SELECT g.*, e.nome AS entidade FROM rosto_grupos g LEFT JOIN entidades e "
        "ON e.id = g.entidade_id WHERE g.id = ?",
        (grupo_id,),
    ).fetchone()
    if r is None:
        raise KeyError("Grupo de rostos não encontrado.")
    cfg = _cfg()
    rostos = []
    for x in conn.execute(
        """SELECT r.*, a.tipo AS arquivo_tipo, a.motor, m.similaridade, m.fixo
                             FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id
                             JOIN rosto_arquivos a ON a.id = r.arquivo_id WHERE m.grupo_id = ?
                             ORDER BY m.fixo DESC, m.similaridade DESC LIMIT ?""",
        (grupo_id, limite),
    ):
        d = _publico(x)
        d["faixa"] = faixa(x["similaridade"], cfg)
        rostos.append(d)
    origens = _origens(conn, sorted({d["arquivo_id"] for d in rostos}))
    nomes = _nomes_conversas(conn, {o.get("conversa_id") for v in origens.values() for o in v})
    for v in origens.values():
        for o in v:
            if o.get("conversa_id"):
                o["conversa"] = nomes.get(o["conversa_id"])
    for d in rostos:
        d["origens"] = origens.get(d["arquivo_id"], [])
    conversas = [
        {"conversa_id": c, "conversa": nomes.get(c), "rostos": n}
        for c, n in conn.execute(
            """
        SELECT a.conversa_id, count(DISTINCT m.rosto_id) FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id
        JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id JOIN anexos x ON x.id = o.anexo_id
        JOIN audios a ON a.id = x.audio_id WHERE m.grupo_id = ? AND a.conversa_id IS NOT NULL
        GROUP BY a.conversa_id ORDER BY 2 DESC""",
            (grupo_id,),
        )
    ]
    for c in conversas:
        c["conversa"] = c["conversa"] or _nomes_conversas(conn, {c["conversa_id"]}).get(c["conversa_id"])
    fundidos = [
        dict(x)
        for x in conn.execute(
            "SELECT id, rotulo, decidido_por, decidido_em FROM rosto_grupos "
            "WHERE estado = 'fundida' AND fundido_em = ? ORDER BY id",
            (grupo_id,),
        )
    ]
    return _sem_centro(r) | {
        "sugestoes": _sugestoes(conn, grupo_id),
        "rostos": rostos,
        "conversas": conversas,
        "fundidos": fundidos,
        "parecidos": parecidos(conn, grupo_id),
        "aviso": AVISO,
    }


def parecidos(conn: sqlite3.Connection, grupo_id: int, limite: int = 8) -> list[dict]:
    """Outros grupos de centro parecido (faixa fraca para cima): candidatos a serem a mesma pessoa."""
    r = conn.execute("SELECT centro FROM rosto_grupos WHERE id = ?", (grupo_id,)).fetchone()
    if r is None or r[0] is None:
        return []
    cfg = _cfg()
    c = np.frombuffer(r[0], np.float32)
    separados = {
        x[0] if x[1] == grupo_id else x[1]
        for x in conn.execute("SELECT a, b FROM rosto_separacoes WHERE a = ? OR b = ?", (grupo_id, grupo_id))
    }
    out = []
    for o in conn.execute(
        """SELECT g.id, g.rotulo, g.n_rostos, g.n_arquivos, g.estado, g.capa_id, g.centro,
                                    e.nome AS entidade FROM rosto_grupos g LEFT JOIN entidades e ON e.id = g.entidade_id
                             WHERE g.id != ? AND g.estado != 'fundida' AND g.n_rostos > 0 AND g.centro IS NOT NULL""",
        (grupo_id,),
    ):
        sim = float(np.frombuffer(o["centro"], np.float32) @ c)
        if sim >= cfg.faixa_fraca:
            out.append(
                {k: o[k] for k in ("id", "rotulo", "n_rostos", "n_arquivos", "estado", "capa_id", "entidade")}
                | {"similaridade": round(sim, 3), "faixa": faixa(sim, cfg), "separado": o["id"] in separados}
            )
    out.sort(key=lambda d: -d["similaridade"])
    return out[:limite]


def do_rosto(conn: sqlite3.Connection, rosto_id: int) -> dict | None:
    r = conn.execute(
        """SELECT g.id, g.rotulo, g.estado, g.entidade_id, e.nome AS entidade, m.similaridade, m.fixo
                        FROM rosto_membros m JOIN rosto_grupos g ON g.id = m.grupo_id
                        LEFT JOIN entidades e ON e.id = g.entidade_id WHERE m.rosto_id = ?""",
        (rosto_id,),
    ).fetchone()
    return dict(r) if r else None


def pessoas_confirmadas(conn: sqlite3.Connection, rosto_ids: list[int]) -> dict[int, str]:
    """Pessoa (confirmada pelo analista) de cada rosto, pelo grupo. Só isto sai da página de rostos."""
    out: dict[int, str] = {}
    for i in range(0, len(rosto_ids), 900):
        parte = rosto_ids[i : i + 900]
        out |= {
            r[0]: r[1]
            for r in conn.execute(
                f"""
            SELECT m.rosto_id, e.nome FROM rosto_membros m JOIN rosto_grupos g ON g.id = m.grupo_id
            JOIN entidades e ON e.id = g.entidade_id
            WHERE g.estado = 'confirmada' AND m.rosto_id IN ({",".join("?" * len(parte))})""",
                parte,
            )
        }
    return out


# ─── Decisões ────────────────────────────────────────────────────────────────


def _resugerir(conn: sqlite3.Connection) -> None:
    sugerir(conn, _cfg())


def identificar(
    conn: sqlite3.Connection,
    grupo_id: int,
    entidade_id: int,
    *,
    usuario: str | None,
    sugestao_id: int | None = None,
    ip: str | None = None,
) -> None:
    _grupo(conn, grupo_id)
    e = conn.execute("SELECT estado, mesclada_em FROM entidades WHERE id = ?", (entidade_id,)).fetchone()
    if e is not None and e["estado"] == "mesclada" and e["mesclada_em"]:
        entidade_id = e["mesclada_em"]
        e = conn.execute("SELECT estado, mesclada_em FROM entidades WHERE id = ?", (entidade_id,)).fetchone()
    if e is None or e["estado"] in ("mesclada", "descartada"):
        raise KeyError("Pessoa não encontrada.")
    if e["estado"] == "sugerida":
        # o analista reconheceu a pessoa ao identificar o rosto: a pessoa sugerida passa a valer
        conn.execute("UPDATE entidades SET estado = 'ativa', atualizado_em = ? WHERE id = ?", (now_iso(), entidade_id))
        conn.execute(
            "UPDATE entidade_ids SET estado = 'confirmado', decidido_por = ?, decidido_em = ? WHERE "
            "entidade_id = ? AND estado = 'sugerido' AND tipo IN ('nome', 'apelido')",
            (usuario, now_iso(), entidade_id),
        )
    conn.execute(
        "UPDATE rosto_grupos SET entidade_id = ?, estado = 'confirmada', decidido_por = ?, decidido_em = ? "
        "WHERE id = ?",
        (entidade_id, usuario, now_iso(), grupo_id),
    )
    if sugestao_id:
        conn.execute(
            "UPDATE rosto_sugestoes SET estado = 'aceita', entidade_id = ? WHERE id = ? AND grupo_id = ?",
            (entidade_id, sugestao_id, grupo_id),
        )
    # as outras sugestões que concordam com a pessoa (mesmo telefone ou nome) passam a apoiar a identificação
    pendentes = conn.execute(
        "SELECT id, tipo, telefone, nome, rosto_id FROM rosto_sugestoes WHERE grupo_id = ? AND estado = 'sugerida'",
        (grupo_id,),
    ).fetchall()
    docs = _documentos(conn, pendentes)
    concordam = [
        r["id"]
        for r in pendentes
        if relacao(conn, r["telefone"], r["nome"] or docs.get(r["id"], {}).get("nome_lido"), entidade_id) == "concorda"
    ]
    for sid in concordam:
        conn.execute("UPDATE rosto_sugestoes SET estado = 'aceita', entidade_id = ? WHERE id = ?", (entidade_id, sid))
    conn.commit()
    audit(
        conn,
        usuario,
        "rosto_identificar",
        str(grupo_id),
        json.dumps(
            {
                "entidade_id": entidade_id,
                "sugestao_id": sugestao_id,
                **({"aceitas_por_concordar": concordam} if concordam else {}),
            }
        ),
        ip,
    )


def desfazer_identificacao(
    conn: sqlite3.Connection, grupo_id: int, *, usuario: str | None, ip: str | None = None
) -> None:
    g = _grupo(conn, grupo_id)
    conn.execute(
        "UPDATE rosto_grupos SET entidade_id = NULL, estado = 'sem_identidade', decidido_por = ?, "
        "decidido_em = ? WHERE id = ?",
        (usuario, now_iso(), grupo_id),
    )
    conn.execute("UPDATE rosto_sugestoes SET estado = 'sugerida' WHERE grupo_id = ? AND estado = 'aceita'", (grupo_id,))
    conn.commit()
    audit(conn, usuario, "rosto_desfazer", str(grupo_id), json.dumps({"entidade_id": g["entidade_id"]}), ip)


def rejeitar_sugestao(
    conn: sqlite3.Connection, sugestao_id: int, *, usuario: str | None, ip: str | None = None
) -> None:
    if not conn.execute("UPDATE rosto_sugestoes SET estado = 'rejeitada' WHERE id = ?", (sugestao_id,)).rowcount:
        raise KeyError("Sugestão não encontrada.")
    conn.commit()
    audit(conn, usuario, "rosto_rejeitar_sugestao", str(sugestao_id), None, ip)


def renomear(
    conn: sqlite3.Connection, grupo_id: int, rotulo: str, *, usuario: str | None, ip: str | None = None
) -> None:
    g = _grupo(conn, grupo_id)
    conn.execute("UPDATE rosto_grupos SET rotulo = ? WHERE id = ?", (rotulo, grupo_id))
    conn.commit()
    audit(
        conn,
        usuario,
        "rosto_renomear",
        str(grupo_id),
        json.dumps({"de": g["rotulo"], "para": rotulo}, ensure_ascii=False),
        ip,
    )


def tirar_rosto(conn: sqlite3.Connection, rosto_id: int, *, usuario: str | None, ip: str | None = None) -> None:
    r = conn.execute("SELECT grupo_id FROM rosto_membros WHERE rosto_id = ?", (rosto_id,)).fetchone()
    if r is None:
        raise KeyError("O rosto não está em nenhum grupo.")
    conn.execute("DELETE FROM rosto_membros WHERE rosto_id = ?", (rosto_id,))
    conn.execute(
        "INSERT OR IGNORE INTO rosto_exclusoes(rosto_id, grupo_id, usuario, criado_em) VALUES (?,?,?,?)",
        (rosto_id, r[0], usuario, now_iso()),
    )
    recontar(conn, r[0])
    conn.commit()
    audit(conn, usuario, "rosto_tirar", str(rosto_id), json.dumps({"grupo_id": r[0]}), ip)


def mover_rosto(
    conn: sqlite3.Connection, rosto_id: int, grupo_id: int, *, usuario: str | None, ip: str | None = None
) -> None:
    g = _grupo(conn, grupo_id)
    if g["estado"] == "fundida":
        raise ValueError("Este grupo foi fundido em outro.")
    if conn.execute("SELECT 1 FROM rostos WHERE id = ?", (rosto_id,)).fetchone() is None:
        raise KeyError("Rosto não encontrado.")
    antes = conn.execute("SELECT grupo_id FROM rosto_membros WHERE rosto_id = ?", (rosto_id,)).fetchone()
    conn.execute(
        "INSERT INTO rosto_membros(rosto_id, grupo_id, similaridade, fixo) VALUES (?,?,NULL,1) "
        "ON CONFLICT(rosto_id) DO UPDATE SET grupo_id = excluded.grupo_id, similaridade = NULL, fixo = 1",
        (rosto_id, grupo_id),
    )
    conn.execute("DELETE FROM rosto_exclusoes WHERE rosto_id = ? AND grupo_id = ?", (rosto_id, grupo_id))
    for gid in {grupo_id, antes[0] if antes else None} - {None}:
        recontar(conn, gid)
    conn.commit()
    audit(
        conn,
        usuario,
        "rosto_mover",
        str(rosto_id),
        json.dumps({"de": antes[0] if antes else None, "para": grupo_id}),
        ip,
    )


def novo_grupo(
    conn: sqlite3.Connection,
    rosto_ids: list[int],
    *,
    rotulo: str | None = None,
    usuario: str | None,
    ip: str | None = None,
) -> int:
    """Grupo criado pelo analista com estes rostos (ex.: a mesma pessoa só em fotos ruins ou num vídeo só)."""
    if not rosto_ids:
        raise ValueError("Escolha ao menos um rosto.")
    agora = now_iso()
    prox = (conn.execute("SELECT max(id) FROM rosto_grupos").fetchone()[0] or 0) + 1
    gid = conn.execute(
        "INSERT INTO rosto_grupos(id, rotulo, criado_em, atualizado_em, decidido_por, decidido_em) "
        "VALUES (?,?,?,?,?,?)",
        (prox, rotulo or f"Rosto {prox}", agora, agora, usuario, agora),
    ).lastrowid
    antes = set()
    for rid in rosto_ids:
        if conn.execute("SELECT 1 FROM rostos WHERE id = ?", (rid,)).fetchone() is None:
            raise KeyError(f"Rosto {rid} não encontrado.")
        a = conn.execute("SELECT grupo_id FROM rosto_membros WHERE rosto_id = ?", (rid,)).fetchone()
        if a:
            antes.add(a[0])
        conn.execute(
            "INSERT INTO rosto_membros(rosto_id, grupo_id, similaridade, fixo) VALUES (?,?,NULL,1) "
            "ON CONFLICT(rosto_id) DO UPDATE SET grupo_id = excluded.grupo_id, similaridade = NULL, fixo = 1",
            (rid, gid),
        )
    atualizar_centro(conn, gid)
    for g in antes | {gid}:
        recontar(conn, g)
    conn.commit()
    audit(conn, usuario, "rosto_novo_grupo", str(gid), json.dumps({"rostos": rosto_ids}), ip)
    return gid


def fundir(conn: sqlite3.Connection, origem: int, destino: int, *, usuario: str | None, ip: str | None = None) -> None:
    """Junta o grupo ``origem`` no ``destino`` (decisão do analista, mantida nos próximos agrupamentos)."""
    if origem == destino:
        raise ValueError("Escolha outro grupo.")
    o, d = _grupo(conn, origem), _grupo(conn, destino)
    if "fundida" in (o["estado"], d["estado"]):
        raise ValueError("Este grupo já foi fundido em outro.")
    if o["estado"] == "confirmada" and o["entidade_id"] != d["entidade_id"]:
        raise ValueError("O grupo a fundir está identificado como outra pessoa: desfaça a identificação antes.")
    agora = now_iso()
    conn.execute("UPDATE rosto_membros SET grupo_id = ? WHERE grupo_id = ?", (destino, origem))
    conn.execute(
        "INSERT OR IGNORE INTO rosto_exclusoes(rosto_id, grupo_id, usuario, criado_em) "
        "SELECT rosto_id, ?, usuario, criado_em FROM rosto_exclusoes WHERE grupo_id = ?",
        (destino, origem),
    )
    conn.execute(
        "UPDATE rosto_grupos SET fundido_em = ?, decidido_por = ?, decidido_em = ? "
        "WHERE fundido_em = ? AND estado = 'fundida'",
        (destino, usuario, agora, origem),
    )
    conn.execute(
        "UPDATE rosto_grupos SET estado = 'fundida', fundido_em = ?, entidade_id = NULL, decidido_por = ?, "
        "decidido_em = ? WHERE id = ?",
        (destino, usuario, agora, origem),
    )
    conn.execute("DELETE FROM rosto_separacoes WHERE a = ? AND b = ?", tuple(sorted((origem, destino))))
    conn.execute(
        "UPDATE rosto_sugestoes SET grupo_id = ? WHERE grupo_id = ? AND estado != 'sugerida'", (destino, origem)
    )
    recontar(conn, origem)
    recontar(conn, destino)
    atualizar_centro(conn, destino)
    _resugerir(conn)
    audit(
        conn,
        usuario,
        "rosto_fundir",
        str(destino),
        json.dumps({"origem": origem, "rotulo_origem": o["rotulo"]}, ensure_ascii=False),
        ip,
    )
    conn.commit()


def separar(conn: sqlite3.Connection, origem: int, *, usuario: str | None, ip: str | None = None) -> None:
    """Desfaz a fusão: o grupo volta a existir com os rostos mais parecidos com ele, e os dois não se fundem mais."""
    o = _grupo(conn, origem)
    if o["estado"] != "fundida" or not o["fundido_em"]:
        raise ValueError("Este grupo não está fundido em outro.")
    destino = o["fundido_em"]
    d = _grupo(conn, destino)
    voltam = []
    if o["centro"] is not None and d["centro"] is not None:
        co, cd = np.frombuffer(o["centro"], np.float32), np.frombuffer(d["centro"], np.float32)
        for r in conn.execute(
            "SELECT m.rosto_id, r.vetor FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id "
            "WHERE m.grupo_id = ? AND m.fixo = 0",
            (destino,),
        ):
            v = np.frombuffer(r[1], np.float32)
            if float(v @ co) > float(v @ cd):
                voltam.append((round(float(v @ co), 4), r[0]))
    conn.executemany(
        "UPDATE rosto_membros SET grupo_id = ?, similaridade = ? WHERE rosto_id = ?",
        [(origem, s, a) for s, a in voltam],
    )
    conn.execute(
        "UPDATE rosto_grupos SET estado = 'sem_identidade', fundido_em = NULL, decidido_por = ?, "
        "decidido_em = ? WHERE id = ?",
        (usuario, now_iso(), origem),
    )
    conn.execute(
        "INSERT OR IGNORE INTO rosto_separacoes(a, b, usuario, criado_em) VALUES (?,?,?,?)",
        (*sorted((origem, destino)), usuario, now_iso()),
    )
    recontar(conn, origem)
    recontar(conn, destino)
    atualizar_centro(conn, destino)
    _resugerir(conn)
    audit(conn, usuario, "rosto_separar", str(origem), json.dumps({"de": destino, "rostos": len(voltam)}), ip)
    conn.commit()


def marcar(
    conn: sqlite3.Connection, rosto_ids: list[int], marca: str | None, *, usuario: str | None, ip: str | None = None
) -> int:
    """Marca rostos: ``nao_e_rosto`` e ``irrelevante`` (artista, vídeo da internet…) saem dos grupos e do próximo
    agrupamento; ``menor`` fica no grupo (aviso para o relatório). ``None`` tira a marca."""
    if marca is not None and marca not in MARCAS:
        raise ValueError(f"Marca inválida: {marca}.")
    if not rosto_ids:
        return 0
    marcas = ",".join("?" * len(rosto_ids))
    grupos = {
        r[0]
        for r in conn.execute(f"SELECT DISTINCT grupo_id FROM rosto_membros WHERE rosto_id IN ({marcas})", rosto_ids)
    }
    n = conn.execute(
        f"UPDATE rostos SET marca = ?, marcado_por = ?, marcado_em = ? WHERE id IN ({marcas})",
        (marca, usuario if marca else None, now_iso() if marca else None, *rosto_ids),
    ).rowcount
    if marca in ("nao_e_rosto", "irrelevante"):
        conn.execute(f"DELETE FROM rosto_membros WHERE rosto_id IN ({marcas})", rosto_ids)
        for g in grupos:
            recontar(conn, g)
            atualizar_centro(conn, g)
    conn.commit()
    audit(
        conn,
        usuario,
        "rosto_marcar",
        ",".join(map(str, rosto_ids[:50])),
        json.dumps({"marca": marca, "n": n, "grupos": sorted(grupos)}),
        ip,
    )
    return n


def marcar_grupo(
    conn: sqlite3.Connection, grupo_id: int, marca: str, *, usuario: str | None, ip: str | None = None
) -> int:
    """Marca todos os rostos do grupo (ex.: "irrelevante" para um artista que aparece em vídeos da internet)."""
    _grupo(conn, grupo_id)
    ids = [r[0] for r in conn.execute("SELECT rosto_id FROM rosto_membros WHERE grupo_id = ?", (grupo_id,))]
    return marcar(conn, ids, marca, usuario=usuario, ip=ip)
