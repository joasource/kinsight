"""Rostos nas saídas do caso (relatório Word e planilha, leitor): só o que o analista **confirmou**.

Grupos sem identidade e sugestões ficam na página de rostos. Rostos marcados como "não é rosto" ou "irrelevante"
não saem; os marcados como "menor" contam na associação, mas o recorte deles nunca vai como imagem. As buscas
registradas vão à cadeia de custódia só com o que identifica cada uma (quem, quando, por quê, de onde veio a foto e
quantos resultados), não com os resultados.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from kinsight.ingest.paths import format_phone

AMOSTRAS = 3
SEM_SAIR = "('nao_e_rosto', 'irrelevante')"
ROTULO_SUGESTAO = {
    "perfil": "foto de perfil do número",
    "documento": "rosto em documento de identidade",
    "selfie": "selfie enviada pelo número",
    "voz": "vídeo com voz confirmada",
}
ROTULO_QUALIDADE = {"boa": "boa", "media": "média", "ruim": "ruim"}


def _por_partes(conn: sqlite3.Connection, sql: str, ids: list[int]) -> list[sqlite3.Row]:
    out: list[sqlite3.Row] = []
    for i in range(0, len(ids), 900):
        parte = ids[i : i + 900]
        out += conn.execute(sql.format(marcas=",".join("?" * len(parte))), parte).fetchall()
    return out


_CONFIRMADOS = f"""
    SELECT r.id AS rosto_id, r.arquivo_id, r.qualidade, r.marca, r.lado_px, r.tempo, r.recorte_sha256,
           m.similaridade, g.id AS grupo_id, g.rotulo, e.id AS entidade_id, e.nome AS pessoa, e.alvo,
           x.id AS anexo_id, x.seq AS anexo_seq, x.tipo AS anexo_tipo, a.id AS item_id, a.conversa_id, a.ts_local,
           a.duplicata_de
    FROM rostos r JOIN rosto_membros m ON m.rosto_id = r.id
    JOIN rosto_grupos g ON g.id = m.grupo_id AND g.estado = 'confirmada'
    JOIN entidades e ON e.id = g.entidade_id
    JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id JOIN anexos x ON x.id = o.anexo_id
    JOIN audios a ON a.id = x.audio_id
    WHERE (r.marca IS NULL OR r.marca NOT IN {SEM_SAIR})"""


def por_item(conn: sqlite3.Connection, item_ids: list[int]) -> dict[int, list[dict]]:
    """Pessoas confirmadas pelo rosto em cada item: {item: [{pessoa, rostos}]}, na ordem em que aparecem."""
    out: dict[int, dict[str, int]] = {}
    for r in _por_partes(conn, _CONFIRMADOS + " AND a.id IN ({marcas}) ORDER BY x.seq, r.seq", item_ids):
        p = out.setdefault(r["item_id"], {})
        p[r["pessoa"]] = p.get(r["pessoa"], 0) + 1
    return {i: [{"pessoa": k, "rostos": n} for k, n in p.items()] for i, p in out.items()}


def linhas(conn: sqlite3.Connection, conversas: list[int] | None = None) -> list[dict]:
    """Cada rosto confirmado num item do escopo (uma linha por rosto e item; a mesma mensagem registrada por
    outra fonte conta uma vez)."""
    from kinsight.rostos.grupos import _nomes_conversas

    filtro = f" AND a.conversa_id IN ({','.join('?' * len(conversas))})" if conversas else ""
    out = [
        dict(r)
        for r in conn.execute(
            _CONFIRMADOS + " AND a.duplicata_de IS NULL" + filtro + " ORDER BY e.nome, a.ts_epoch, a.id, r.seq",
            list(conversas or []),
        )
    ]
    nomes = _nomes_conversas(conn, {r["conversa_id"] for r in out})
    for r in out:
        r["conversa"] = nomes.get(r["conversa_id"])
    return out


def confirmadas(
    conn: sqlite3.Connection, conversas: list[int] | None = None, todas: list[dict] | None = None
) -> list[dict]:
    """Cada pessoa identificada pelo rosto, no escopo: grupos, quem confirmou e quando, em que se apoiou, os itens
    em que aparece e até ``AMOSTRAS`` recortes (caminho conferido dentro de midia/rostos do caso). ``todas``: as
    ``linhas`` do mesmo escopo, se já lidas."""
    from kinsight.rostos import caminho

    ls = linhas(conn, conversas) if todas is None else todas
    pessoas: dict[int, dict] = {}
    for r in ls:
        p = pessoas.setdefault(
            r["entidade_id"],
            {
                "entidade_id": r["entidade_id"],
                "pessoa": r["pessoa"],
                "alvo": bool(r["alvo"]),
                "grupos": {},
                "itens": [],
                "rostos": set(),
                "arquivos": set(),
                "_cand": [],
            },
        )
        p["grupos"].setdefault(r["grupo_id"], None)
        if r["item_id"] not in p["itens"]:
            p["itens"].append(r["item_id"])
        p["rostos"].add(r["rosto_id"])
        p["arquivos"].add(r["arquivo_id"])
        if r["marca"] != "menor":
            p["_cand"].append(r)
    if not conversas:
        # fotos de perfil não são de conversa: só no relatório do caso inteiro
        for r in conn.execute(f"""
                SELECT DISTINCT r.id AS rosto_id, r.arquivo_id, e.id AS entidade_id, e.nome, e.alvo,
                       g.id AS grupo_id
                FROM rostos r JOIN rosto_membros m ON m.rosto_id = r.id
                JOIN rosto_grupos g ON g.id = m.grupo_id AND g.estado = 'confirmada'
                JOIN entidades e ON e.id = g.entidade_id
                JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id AND o.foto_id IS NOT NULL
                WHERE (r.marca IS NULL OR r.marca NOT IN {SEM_SAIR})"""):
            p = pessoas.setdefault(
                r["entidade_id"],
                {
                    "entidade_id": r["entidade_id"],
                    "pessoa": r["nome"],
                    "alvo": bool(r["alvo"]),
                    "grupos": {},
                    "itens": [],
                    "rostos": set(),
                    "arquivos": set(),
                    "_cand": [],
                },
            )
            p["grupos"].setdefault(r["grupo_id"], None)
            p.setdefault("perfis", set()).add(r["arquivo_id"])
    grupos = {
        g["id"]: g
        for g in _por_partes(
            conn,
            """
        SELECT id, rotulo, decidido_por, decidido_em FROM rosto_grupos WHERE id IN ({marcas})""",
            sorted({gid for p in pessoas.values() for gid in p["grupos"]}),
        )
    }
    apoios: dict[int, list[dict]] = {}
    for s in _por_partes(
        conn,
        """SELECT grupo_id, tipo, telefone, nome, justificativa FROM rosto_sugestoes
                                  WHERE estado = 'aceita' AND grupo_id IN ({marcas}) ORDER BY id""",
        list(grupos),
    ):
        apoios.setdefault(s["grupo_id"], []).append(
            {
                "tipo": ROTULO_SUGESTAO.get(s["tipo"], s["tipo"]),
                "detalhe": " · ".join(
                    x for x in (s["nome"], format_phone(s["telefone"]) if s["telefone"] else None) if x
                ),
                "justificativa": s["justificativa"],
            }
        )
    out = []
    for p in pessoas.values():
        cand = sorted(
            p.pop("_cand"),
            key=lambda r: (r["qualidade"] != "boa", -(r["similaridade"] or 1) * min(r["lado_px"] or 0, 160)),
        )
        amostras, vistos = [], set()
        for r in cand:
            if r["rosto_id"] in vistos or (c := caminho(conn, r["rosto_id"])) is None:
                continue
            vistos.add(r["rosto_id"])
            amostras.append(
                {
                    "rosto_id": r["rosto_id"],
                    "caminho": c,
                    "sha256": r["recorte_sha256"],
                    "item_id": r["item_id"],
                    "qualidade": r["qualidade"],
                    "tempo": r["tempo"],
                }
            )
            if len(amostras) >= AMOSTRAS:
                break
        gs = [grupos[g] for g in p["grupos"] if g in grupos]
        out.append(
            p
            | {
                "grupos": [
                    {
                        "rotulo": g["rotulo"],
                        "decidido_por": g["decidido_por"],
                        "decidido_em": g["decidido_em"],
                        "apoios": apoios.get(g["id"], []),
                    }
                    for g in gs
                ],
                "n_rostos": len(p["rostos"]),
                "n_arquivos": len(p["arquivos"]),
                "n_perfis": len(p.pop("perfis", ())),
                "amostras": amostras,
                "rostos": sorted(p["rostos"]),
                "arquivos": sorted(p["arquivos"]),
            }
        )
    return sorted(out, key=lambda p: (not p["alvo"], -len(p["itens"]), p["pessoa"]))


def buscas(conn: sqlite3.Connection) -> list[dict]:
    """As buscas registradas, para a cadeia de custódia: quem, quando, por quê, a origem e quantos resultados."""
    from kinsight.rostos.busca import descricao

    out = []
    for b in conn.execute("""
            SELECT b.id, b.origem, b.rosto_id, b.grupo_id, b.nome_arquivo, b.sha256, b.motor, b.parametros,
                   b.n_resultados, b.motivo, b.usuario, b.criado_em, g.rotulo AS grupo,
                   eg.nome AS pessoa_grupo
            FROM rosto_buscas b LEFT JOIN rosto_grupos g ON g.id = b.grupo_id
            LEFT JOIN entidades eg ON eg.id = g.entidade_id AND g.estado = 'confirmada'
            ORDER BY b.id"""):
        param = json.loads(b["parametros"] or "{}")
        origem = descricao(b)
        f = param.get("filtros") or {}
        out.append(
            {
                "id": b["id"],
                "criado_em": b["criado_em"],
                "usuario": b["usuario"],
                "origem": b["origem"],
                "descricao": origem,
                "motivo": b["motivo"],
                "n_resultados": b["n_resultados"],
                "motor": b["motor"],
                "minimo": f.get("minimo"),
                "sha256": b["sha256"],
                "nome_arquivo": b["nome_arquivo"],
            }
        )
    return out


def numeros(conn: sqlite3.Connection) -> dict:
    """O exame de rostos no caso (para a metodologia)."""
    n = conn.execute
    return {
        "arquivos": n("SELECT count(*) FROM rosto_arquivos").fetchone()[0],
        "com_rosto": n("SELECT count(*) FROM rosto_arquivos WHERE n_rostos > 0").fetchone()[0],
        "rostos": n(f"SELECT count(*) FROM rostos WHERE marca IS NULL OR marca NOT IN {SEM_SAIR}").fetchone()[0],
        "grupos_confirmados": n("SELECT count(*) FROM rosto_grupos WHERE estado = 'confirmada'").fetchone()[0],
        "motores": [r[0] for r in n("SELECT DISTINCT motor FROM rosto_arquivos ORDER BY motor")],
        "buscas": n("SELECT count(*) FROM rosto_buscas").fetchone()[0],
    }


def copiar_amostras(pessoas: list[dict], pasta: Path) -> dict[int, dict]:
    """Copia os recortes que vão no relatório para ``pasta`` (rostos/<rosto>_<sha8>.jpg), conferindo o SHA-256.
    Devolve {rosto_id: {arquivo, sha256_copia, confere}}."""
    from kinsight.ingest import sha256_arquivo

    out: dict[int, dict] = {}
    for p in pessoas:
        for a in p["amostras"]:
            if a["rosto_id"] in out:
                continue
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f"{a['rosto_id']}_{(a['sha256'] or 'semhash')[:8]}{a['caminho'].suffix or '.jpg'}"
            destino.write_bytes(a["caminho"].read_bytes())
            sha = sha256_arquivo(destino).lower()
            out[a["rosto_id"]] = {
                "arquivo": f"{pasta.name}/{destino.name}",
                "sha256_copia": sha,
                "confere": (sha == a["sha256"].lower()) if a["sha256"] else None,
            }
    return out
