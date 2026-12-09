"""Coleções: todos os vídeos, todas as fotos e todos os documentos do aparelho numa "conversa" só.

São virtuais — montadas na hora a partir dos itens que já existem; nenhum item muda de conversa e nada é gravado.
Juntam os anexos de mensagens (de qualquer conversa, inclusive status) e os arquivos do aparelho sem mensagem
(conversas ``tipo = 'arquivos'``), em ordem de data, com a origem de cada item. Ficam fora da IA, da rede e das
contagens de conversas justamente por não existirem na tabela ``conversas``.

Uma coleção de cada tipo por aparelho (fonte) quando o caso tem mais de um; com um só, a chave não leva a fonte.
Chaves: ``todos-video``, ``todos-imagem``, ``todos-documento`` ou ``todos-video-f2`` (fonte 2).
"""

from __future__ import annotations

import re
import sqlite3

from kinsight.query import ativa

# tipo do item → (nome, nome curto no plural, ícone)
TIPOS = {
    "video": ("Todos os vídeos", "vídeos", "🎬"),
    "imagem": ("Todas as fotos", "fotos", "🖼️"),
    "documento": ("Todos os documentos", "documentos", "📄"),
}
PREFIXO = "todos-"
_RE_CHAVE = re.compile(r"^todos-(video|imagem|documento)(?:-f(\d+))?$")

# Origem do item segundo o tipo da conversa onde ele está.
ORIGENS = {"mensagens": "Mensagens", "status": "Status", "aparelho": "Arquivos do aparelho"}
_ORIGEM_SQL = "CASE c.tipo WHEN 'arquivos' THEN 'aparelho' WHEN 'status' THEN 'status' ELSE 'mensagens' END"
# Conteúdo do item para achar cópias: o hash do item ou, sem ele, o do primeiro anexo.
_SHA_SQL = (
    "lower(coalesce(a.sha256, (SELECT x.sha256 FROM anexos x WHERE x.audio_id = a.id "
    "AND x.sha256 IS NOT NULL ORDER BY x.seq LIMIT 1)))"
)


def eh_chave(chave: object) -> bool:
    return isinstance(chave, str) and chave.startswith(PREFIXO)


def ler_chave(chave: str) -> tuple[str, int | None]:
    """(tipo, fonte ou None). KeyError se a chave não é de coleção."""
    m = _RE_CHAVE.match(chave or "")
    if not m:
        raise KeyError("Coleção não encontrada.")
    return m.group(1), int(m.group(2)) if m.group(2) else None


def _fontes(conn: sqlite3.Connection) -> list[int | None]:
    """Fontes com itens dos tipos das coleções; [None] quando há uma só (ou nenhuma)."""
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT DISTINCT fonte_id FROM audios a WHERE tipo IN ({','.join('?' * len(TIPOS))}) AND {ativa()} "
            "ORDER BY 1",
            list(TIPOS),
        )
    ]
    return ids if len(ids) > 1 else [None]


def _nome_fonte(conn: sqlite3.Connection, fonte_id: int | None) -> str | None:
    if fonte_id is None:
        return None
    r = conn.execute(
        """SELECT coalesce(nullif(trim(coalesce(ap.fabricante, '') || ' ' || coalesce(ap.modelo, '')), ''),
                               ap.nome, f.rotulo) FROM fontes f LEFT JOIN aparelhos ap ON ap.fonte_id = f.id
                        WHERE f.id = ?""",
        (fonte_id,),
    ).fetchone()
    return (r[0] if r and r[0] else None) or f"Fonte {fonte_id}"


def chave(tipo: str, fonte_id: int | None = None) -> str:
    return f"{PREFIXO}{tipo}" + (f"-f{fonte_id}" if fonte_id is not None else "")


def _filtro(tipo: str, fonte_id: int | None) -> tuple[str, list]:
    w, p = ["a.tipo = ?"], [tipo]
    if fonte_id is not None:
        w.append("a.fonte_id = ?")
        p.append(fonte_id)
    else:
        w.append(ativa())  # só as fontes ativas no caso
    return " AND ".join(w), p


def listar(conn: sqlite3.Connection) -> list[dict]:
    """As coleções do caso que têm algum item, com contagens por origem, período e cópias."""
    out = []
    multi = conn.execute(f"SELECT count(*) FROM fontes f WHERE {ativa('f.id')}").fetchone()[0] > 1
    for fonte_id in _fontes(conn):
        aparelho = _nome_fonte(conn, fonte_id)
        for tipo, (nome, curto, icone) in TIPOS.items():
            w, p = _filtro(tipo, fonte_id)
            r = conn.execute(
                f"""
                SELECT count(*) AS n, min(a.ts_local) AS inicio, max(a.ts_local) AS fim, min(a.fonte_id) AS fonte,
                       coalesce(sum(o = 'mensagens'), 0) AS mensagens, coalesce(sum(o = 'status'), 0) AS status,
                       coalesce(sum(o = 'aparelho'), 0) AS aparelho, count(DISTINCT sha) AS distintos,
                       coalesce(sum(sha IS NULL), 0) AS sem_hash
                FROM (SELECT a.ts_local, a.fonte_id, {_ORIGEM_SQL} AS o, {_SHA_SQL} AS sha FROM audios a
                      LEFT JOIN conversas c ON c.id = a.conversa_id WHERE {w}) a""",
                p,
            ).fetchone()
            if not r["n"]:
                continue
            out.append(
                {
                    "id": chave(tipo, fonte_id),
                    "colecao": True,
                    "tipo_item": tipo,
                    "nome": nome,
                    "icone": icone,
                    "curto": curto,
                    "fonte_id": fonte_id,
                    # o aparelho de onde vêm os itens, mesmo quando a chave não leva a fonte (uma só tem esse tipo)
                    "fonte": r["fonte"],
                    "aparelho": aparelho or (_nome_fonte(conn, r["fonte"]) if multi else None),
                    "sub": " · ".join(x for x in ("coleção do aparelho", aparelho) if x),
                    "n": r["n"],
                    "inicio": r["inicio"],
                    "fim": r["fim"],
                    "origens": {k: r[k] for k in ORIGENS if r[k]},
                    "copias": r["n"] - r["distintos"] - r["sem_hash"],
                }
            )
    return out


def itens(conn: sqlite3.Connection, chave_colecao: str, campos: str, base_from: str) -> list[sqlite3.Row]:
    """Linhas dos itens da coleção em ordem de data, com ``campos`` (que podem usar os apelidos de ``base_from``,
    onde ``a`` = item e ``c`` = conversa) e as colunas extras ``colecao_origem`` e ``colecao_sha``."""
    tipo, fonte_id = ler_chave(chave_colecao)
    w, p = _filtro(tipo, fonte_id)
    return conn.execute(
        f"""SELECT {campos}, {_ORIGEM_SQL} AS colecao_origem, {_SHA_SQL} AS colecao_sha
                            {base_from} WHERE {w} ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id""",
        p,
    ).fetchall()


def copias(itens_: list[dict], sha: str = "colecao_sha") -> None:
    """Marca em cada item quantas vezes o mesmo arquivo (SHA-256) aparece na coleção (``copias``) e, nas repetições,
    o item onde ele aparece primeiro (``copia_de``). Itens sem hash nunca são cópia."""
    primeiro: dict[str, int] = {}
    total: dict[str, int] = {}
    for it in itens_:
        h = it.get(sha)
        if h:
            total[h] = total.get(h, 0) + 1
            primeiro.setdefault(h, it["id"])
    for it in itens_:
        h = it.get(sha)
        it["copias"] = total.get(h, 1) if h else 1
        it["copia_de"] = primeiro[h] if h and primeiro[h] != it["id"] else None


def cabecalho(conn: sqlite3.Connection, chave_colecao: str) -> dict:
    """O item da lista correspondente à chave (KeyError se não existe ou está vazia)."""
    ler_chave(chave_colecao)
    for c in listar(conn):
        if c["id"] == chave_colecao:
            return c
    raise KeyError("Coleção não encontrada.")
