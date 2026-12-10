"""Rostos nas imagens e vídeos do caso: consultas.

Atenção: o exame de rostos é **pista para orientar a análise**, não perícia de comparação facial. Não há estimativa
de idade, gênero ou etnia. Só associações rosto → pessoa **confirmadas** pelo analista são usadas fora da página de
rostos.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.query import SQL_ANEXO_LIVE, SQL_GOOGLE_FOTOS


def fora_do_lote(google_fotos: bool = False) -> str:
    """O que não roda sozinho (e por isso não conta como pendente), se ainda não foi examinado: o vídeo da Live
    Photo (a foto dela já é examinada) e, sem ``google_fotos``, o Google Fotos, que pode ter dezenas de milhares de
    mídias e só entra quando se pede. A mesma regra vale na fila (``deteccao.fila``) e na contagem."""
    fora = SQL_ANEXO_LIVE if google_fotos else f"({SQL_GOOGLE_FOTOS} OR {SQL_ANEXO_LIVE})"
    return f"({fora} AND NOT EXISTS (SELECT 1 FROM rosto_origens o WHERE o.anexo_id = x.id))"


AVISO = (
    "Rostos detectados e comparados automaticamente: pista para orientar a análise, não perícia de comparação facial."
)
QUALIDADES = ("boa", "media", "ruim")


def rostos_por_qualidade(conn: sqlite3.Connection) -> dict[str, int]:
    """Rostos achados e ainda sem marca do analista, por qualidade (a Central só precisa disto da ``situacao``)."""
    return {q: 0 for q in QUALIDADES} | {
        r[0]: r[1]
        for r in conn.execute("SELECT qualidade, count(*) FROM rostos WHERE marca IS NULL GROUP BY qualidade")
    }


def situacao(conn: sqlite3.Connection, google_fotos: bool = False) -> dict:
    """O que já foi examinado (anexos de imagem e vídeo com arquivo, solto ou dentro de um zip, e fotos de perfil)
    e o que foi achado. ``google_fotos``: o Google Fotos ainda não examinado conta como pendente."""
    anexos = {
        r[0]: {"com_arquivo": r[1], "examinados": r[2]}
        for r in conn.execute(f"""
        SELECT x.tipo, count(*), sum(EXISTS (SELECT 1 FROM rosto_origens o WHERE o.anexo_id = x.id))
        FROM anexos x JOIN audios a ON a.id = x.audio_id
        WHERE x.tipo IN ('imagem', 'video') AND {tem_arquivo_sql("x")} AND NOT {fora_do_lote(google_fotos)}
        GROUP BY x.tipo""")
    }
    perfis = conn.execute("""
        SELECT count(*), coalesce(sum(EXISTS (SELECT 1 FROM rosto_origens o WHERE o.foto_id = f.id)), 0)
        FROM fotos_perfil f WHERE f.arquivo_local IS NOT NULL""").fetchone()
    por = {
        "imagem": anexos.get("imagem", {"com_arquivo": 0, "examinados": 0}),
        "video": anexos.get("video", {"com_arquivo": 0, "examinados": 0}),
        "perfil": {"com_arquivo": perfis[0], "examinados": perfis[1]},
    }
    for d in por.values():
        d["pendentes"] = d["com_arquivo"] - (d["examinados"] or 0)
    return {
        "por_origem": por,
        "com_arquivo": sum(d["com_arquivo"] for d in por.values()),
        "examinados": sum(d["examinados"] or 0 for d in por.values()),
        "pendentes": sum(d["pendentes"] for d in por.values()),
        "conteudos": {r[0]: r[1] for r in conn.execute("SELECT status, count(*) FROM rosto_arquivos GROUP BY status")},
        "rostos": rostos_por_qualidade(conn),
        "marcados": conn.execute("SELECT count(*) FROM rostos WHERE marca IS NOT NULL").fetchone()[0],
        "motores": [r[0] for r in conn.execute("SELECT DISTINCT motor FROM rosto_arquivos ORDER BY motor")],
        "erros": [
            dict(r)
            for r in conn.execute(
                "SELECT id, sha256, erro FROM rosto_arquivos WHERE status = 'erro' ORDER BY id LIMIT 20"
            )
        ],
        "agrupamento": _grupos_situacao(conn),
        "aviso": AVISO,
    }


def _grupos_situacao(conn: sqlite3.Connection) -> dict:
    from kinsight.rostos.grupos import situacao as sit

    return sit(conn)


def _publico(r: sqlite3.Row) -> dict:
    d = {k: r[k] for k in r.keys() if k not in ("vetor", "recorte", "quadro")}  # noqa: SIM118 — Row itera valores
    for k in ("caixa", "pontos", "motivos"):
        d[k] = json.loads(d[k]) if d.get(k) else ([] if k == "motivos" else None)
    d["tem_quadro"] = bool(r["quadro"])
    return d


def do_anexo(conn: sqlite3.Connection, anexo_id: int) -> list[dict]:
    """Rostos achados no arquivo de um anexo (para desenhar as caixas sobre a imagem ou o quadro do vídeo)."""
    return [
        _publico(r)
        for r in conn.execute(
            """
        SELECT r.*, a.tipo AS arquivo_tipo, a.motor, g.id AS grupo_id, g.rotulo AS grupo, g.estado AS grupo_estado,
               e.nome AS pessoa
        FROM rosto_origens o JOIN rosto_arquivos a ON a.id = o.arquivo_id JOIN rostos r ON r.arquivo_id = a.id
        LEFT JOIN rosto_membros m ON m.rosto_id = r.id LEFT JOIN rosto_grupos g ON g.id = m.grupo_id
        LEFT JOIN entidades e ON e.id = g.entidade_id AND g.estado = 'confirmada'
        WHERE o.anexo_id = ? ORDER BY r.seq""",
            (anexo_id,),
        )
    ]


def exame_do_anexo(conn: sqlite3.Connection, anexo_id: int) -> dict | None:
    r = conn.execute(
        """SELECT a.id, a.status, a.tipo, a.n_rostos, a.motor, a.quadros, a.criado_em
                        FROM rosto_origens o JOIN rosto_arquivos a ON a.id = o.arquivo_id WHERE o.anexo_id = ?
                        ORDER BY a.id DESC LIMIT 1""",
        (anexo_id,),
    ).fetchone()
    return dict(r) if r else None


def caminho(conn: sqlite3.Connection, rosto_id: int, qual: str = "recorte") -> Path | None:
    """Arquivo do recorte (ou do quadro do vídeo) de um rosto, só se estiver dentro de midia/rostos do caso."""
    from kinsight.midia import pasta_do_caso
    from kinsight.rostos.deteccao import PASTA_ROSTOS

    if qual not in ("recorte", "quadro"):
        raise ValueError(qual)
    r = conn.execute(f"SELECT {qual} FROM rostos WHERE id = ?", (rosto_id,)).fetchone()
    if r is None or not r[0]:
        return None
    pasta = pasta_do_caso(conn)
    base = (pasta / PASTA_ROSTOS).resolve()
    p = (pasta / r[0]).resolve()
    return p if p.is_relative_to(base) and p.is_file() else None
