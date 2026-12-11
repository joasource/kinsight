"""Leitor: nomes, lista de conversas e coleções, busca e cabeçalho do caso."""

from __future__ import annotations

import sqlite3
from collections import Counter

from kinsight import colecoes as col
from kinsight.casos import ConfigCaso
from kinsight.ingest import fotos_perfil
from kinsight.ingest.paths import format_phone
from kinsight.ingest.ufdr import telefone_do_id
from kinsight.pipeline.conteudo import Remetentes
from kinsight.query import ativa, fts_query, principal, sql_dialogo

from .compartilhado import compartilhar

# Relevância que vale: a do analista quando ele ajustou ou descartou o item na triagem; senão, a da IA.
_REL = (
    "CASE WHEN l.triagem IN ('ajustado', 'descartado') THEN coalesce(r.relevancia, l.relevancia) ELSE l.relevancia END"
)


# ─── Nomes ───────────────────────────────────────────────────────────────────


def _nome_conversa(c: sqlite3.Row, nomes: dict[str, str]) -> tuple[str, str]:
    """(nome, subtítulo): rótulo do analista > nome do grupo > nome segundo o aparelho > telefone."""
    tel = format_phone(c["numero"]) if c["numero"] else ""
    if c["tipo"] == "grupo":
        return c["rotulo"] or c["nome"] or "Grupo", "grupo"
    if c["tipo"] == "proprio":
        return c["rotulo"] or "Conversa consigo mesmo", tel
    if c["tipo"] == "arquivos":
        return c["rotulo"] or c["nome"] or "Arquivos do aparelho", "arquivos do aparelho, sem conversa"
    return c["rotulo"] or nomes.get(c["numero"] or "") or tel or c["jid"], tel


def _nome_conta(ct: sqlite3.Row | None) -> str | None:
    if ct is None:
        return None
    return ct["rotulo"] or ct["nome"] or format_phone(ct["numero"]) or ct["numero"]


def _previa(r: sqlite3.Row) -> str:
    tipo = r["tipo"] or "audio"
    texto = " ".join((r["texto"] or r["transcricao"] or "").split())
    rotulo = {"audio": "🎤 ", "imagem": "📷 ", "video": "🎥 ", "documento": "📄 ", "ligacao": "📞 "}.get(tipo, "")
    padrao = {
        "audio": "Áudio",
        "imagem": "Foto",
        "video": "Vídeo",
        "documento": "Documento",
        "figurinha": "Figurinha",
        "texto": "Mensagem sem texto",
    }.get(tipo, "")
    return (rotulo + (texto or padrao))[:160]


# ─── Marcadores do analista ──────────────────────────────────────────────────

LIMITE_ITENS_MARCADOR = 300


def itens_dos_marcadores(conn: sqlite3.Connection, limite: int = LIMITE_ITENS_MARCADOR) -> list[dict]:
    """Cada marcador com os seus itens (das fontes ativas, do mais antigo ao mais novo), para o painel do leitor ao
    vivo: de qual conversa é, quando e a prévia. Só os primeiros ``limite`` por marcador (``n`` diz quantos são)."""
    from kinsight import marcadores as mk

    nomes = compartilhar(conn, "nomes_fonte", lambda: dict(conn.execute("SELECT chave, nome_fonte FROM nomes_fonte")))
    conversas = {r["id"]: r for r in conn.execute("SELECT * FROM conversas")}
    por_marcador: dict[str, list[dict]] = {}
    totais: Counter[str] = Counter()  # sem as cópias de outra fonte, como a lista
    for r in conn.execute(
        f"""SELECT t.tag, a.id, a.conversa_id, a.tipo, a.texto, a.transcricao, a.ts_local
            FROM audio_tags t JOIN audios a ON a.id = t.audio_id WHERE {ativa()} AND {principal()}
            ORDER BY t.tag, a.ts_epoch IS NULL, a.ts_epoch, a.id"""
    ):
        totais[r["tag"]] += 1
        lote = por_marcador.setdefault(r["tag"], [])
        if len(lote) >= limite:
            continue
        c = conversas.get(r["conversa_id"])
        lote.append(
            {
                "id": r["id"],
                "conversa_id": r["conversa_id"],
                "conversa": _nome_conversa(c, nomes)[0] if c else "",
                "ts": r["ts_local"],
                "previa": _previa(r),
            }
        )
    return [
        {
            "nome": m["nome"],
            "cor": m["cor"],
            "comentario": m["comentario"],
            "n": totais[m["nome"]],
            "itens": por_marcador.get(m["nome"], []),
        }
        for m in mk.listar(conn)
        if m["n"]
    ]


# ─── Lista de conversas ──────────────────────────────────────────────────────


def lista(
    conn: sqlite3.Connection,
    conversas: list[int] | None = None,
    com_marcas: bool = False,
    so_dialogos: bool = False,
) -> list[dict]:
    """Conversas com itens, com contagens da análise, último item e foto. ``conversas``: só estas.

    ``so_dialogos``: deixa de fora as conversas de e-mail (página /emails; sai para fora pelo módulo E-mails do Caso
    portátil, ``docs/emails.md``) e os acervos (Drive, Fotos, Atividade, Notas, Calendário: ``query.sql_dialogo``,
    ``docs/acervos.md``); os itens deles seguem na Análise e no Explorador.

    ``com_marcas``: acrescenta ``marcas`` (marcador → itens marcados) para o filtro da lista do leitor ao vivo;
    o pacote monta as dele em pacote._marcas_da_conversa (seguem o recorte)."""
    nomes = compartilhar(conn, "nomes_fonte", lambda: dict(conn.execute("SELECT chave, nome_fonte FROM nomes_fonte")))
    contas = compartilhar(conn, "contas", lambda: {r["id"]: r for r in conn.execute("SELECT * FROM contas")})
    fotos = compartilhar(conn, "fotos", lambda: fotos_perfil.mapa(conn))
    w = f"WHERE c.id IN ({','.join('?' * len(conversas))})" if conversas else ""
    if so_dialogos:
        w += f"{' AND' if w else 'WHERE'} {sql_dialogo('c')}"
    rows = conn.execute(
        f"""
        SELECT c.*, count(a.id) AS n, count(l.audio_id) AS analisados,
               coalesce(sum({_REL} = 3), 0) AS altas, coalesce(sum({_REL} = 2), 0) AS medias,
               coalesce(sum(l.audio_id IS NOT NULL AND l.triagem IS NULL AND l.relevancia >= 2), 0) AS a_triar,
               (SELECT x.id FROM audios x WHERE x.conversa_id = c.id AND x.tipo != 'sistema'
                  AND {ativa("x.fonte_id")}
                ORDER BY x.ts_epoch IS NULL, x.ts_epoch DESC, x.id DESC LIMIT 1) AS ultimo_id,
               (SELECT count(*) FROM fatos f WHERE f.conversa_id = c.id) AS fatos,
               EXISTS (SELECT 1 FROM dossies d WHERE d.conversa_id = c.id) AS dossie
        FROM conversas c JOIN audios a ON a.conversa_id = c.id AND {ativa()}
        LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes r ON r.audio_id = a.id
        {w} GROUP BY c.id""",
        conversas or [],
    ).fetchall()
    # As mesmas contagens separadas por fonte: o filtro por fonte da lista soma as escolhidas (também no pacote).
    por_fonte: dict[int, dict[str, dict]] = {}
    for r in conn.execute(
        f"""
        SELECT a.conversa_id, a.fonte_id, count(a.id) AS n, count(l.audio_id) AS analisados,
               coalesce(sum({_REL} = 3), 0) AS altas, coalesce(sum({_REL} = 2), 0) AS medias,
               coalesce(sum(l.audio_id IS NOT NULL AND l.triagem IS NULL AND l.relevancia >= 2), 0) AS a_triar
        FROM audios a LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes r ON r.audio_id = a.id
        WHERE {ativa()} {w.replace("c.id", "a.conversa_id").replace("c.app", "a.app").replace("WHERE", "AND")}
        GROUP BY a.conversa_id, a.fonte_id""",
        conversas or [],
    ):
        por_fonte.setdefault(r["conversa_id"], {})[str(r["fonte_id"])] = {
            k: r[k] for k in ("n", "analisados", "altas", "medias", "a_triar")
        }
    marcas: dict[int, dict[str, int]] = {}
    if com_marcas:
        for r in conn.execute(
            f"""
            SELECT a.conversa_id, t.tag, count(DISTINCT a.id) AS n
            FROM audio_tags t JOIN audios a ON a.id = t.audio_id AND {ativa()}
            WHERE a.conversa_id IS NOT NULL GROUP BY a.conversa_id, t.tag ORDER BY t.tag"""
        ):
            marcas.setdefault(r["conversa_id"], {})[r["tag"]] = r["n"]
    ultimos = {
        r["id"]: r
        for r in _por_ids(
            conn,
            "SELECT id, tipo, texto, transcricao, de_titular, remetente, remetente_nome, ts_local FROM audios",
            [r["ultimo_id"] for r in rows],
        )
    }
    rem = compartilhar(conn, "remetentes", lambda: Remetentes(conn))
    out = []
    for c in rows:
        nome, sub = _nome_conversa(c, nomes)
        u = ultimos.get(c["ultimo_id"])
        out.append(
            {
                "id": c["id"],
                "nome": nome,
                "sub": sub,
                "tipo": c["tipo"],
                "app": c["app"],
                "jid": c["jid"],
                "conta": _nome_conta(contas.get(c["conta_id"])),
                "foto": fotos.get(c["jid"]) or fotos.get(c["numero"] or ""),
                "n": c["n"],
                "analisados": c["analisados"],
                "altas": c["altas"],
                "medias": c["medias"],
                "a_triar": c["a_triar"],
                "fatos": c["fatos"],
                "dossie": bool(c["dossie"]),
                "por_fonte": por_fonte.get(c["id"], {}),
                **({"marcas": marcas.get(c["id"], {})} if com_marcas else {}),
                "ultimo": {
                    "ts": u["ts_local"],
                    "previa": _previa(u),
                    "de_titular": u["de_titular"],
                    "de": rem.rotulo(u["remetente"], u["remetente_nome"], u["de_titular"]),
                }
                if u
                else None,
            }
        )
    out.sort(key=lambda x: (-x["altas"], -x["medias"], -x["analisados"], -x["n"], x["nome"].lower()))
    return out


def lista_colecoes(conn: sqlite3.Connection, chaves: list[str] | None = None) -> list[dict]:
    """Coleções (todos os vídeos, fotos, documentos) no formato da lista de conversas; ``chaves``: só estas."""
    out = []
    for c in col.listar(conn):
        if chaves is not None and c["id"] not in chaves:
            continue
        out.append(
            {
                "id": c["id"],
                "nome": c["nome"],
                "sub": c["sub"],
                "tipo": "colecao",
                "colecao": c["tipo_item"],
                "app": None,
                "jid": None,
                "conta": None,
                "foto": None,
                "icone": c["icone"],
                "n": c["n"],
                "analisados": 0,
                "altas": 0,
                "medias": 0,
                "a_triar": 0,
                "fatos": 0,
                "dossie": False,
                "origens": c["origens"],
                "copias": c["copias"],
                "fonte": c["fonte"],
                "ultimo": {"ts": c["fim"], "previa": f"{c['n']} {c['curto']}"},
            }
        )
    return out


def _trecho(r: sqlite3.Row) -> str:
    """Prévia do acerto: o trecho em volta das palavras buscadas (``snippet`` do FTS5, na coluna que casou). Quando o
    acerto está só no texto extraído da mídia (OCR, descrição), o trecho leva o selo da mídia: a prévia comum
    mostraria o início da mensagem, que não tem as palavras."""
    trecho = " ".join((r["trecho"] or "").split())
    if not trecho:
        return _previa(r)
    puro = trecho.strip("…").strip()
    em_midia = (
        puro
        and puro in " ".join((r["midia"] or "").split())
        and not any(puro in " ".join((r[c] or "").split()) for c in ("texto", "transcricao"))
    )
    return ("🖼 " if em_midia else "") + trecho[:200]


def buscar(conn: sqlite3.Connection, q: str, so_dialogos: bool = False) -> dict[int, dict]:
    """Conversa → melhor item que casa com a busca (mesma sintaxe do Explorador), com o trecho do acerto e a
    contagem de itens que casam. Pelo ``bm25``: a conversa do melhor acerto vem primeiro (a ordem do dicionário é a
    da relevância; empate pela data mais recente). Olha texto, transcrição e texto das mídias."""
    fq = fts_query(q)
    if not fq:
        return {}
    out: dict[int, dict] = {}
    for r in conn.execute(
        f"""SELECT a.id, a.conversa_id, a.tipo, a.texto, a.transcricao, a.midia,
                   snippet(audios_fts, -1, '', '', '…', 14) AS trecho
            FROM audios_fts JOIN audios a ON a.id = audios_fts.rowid
            {"LEFT JOIN conversas c ON c.id = a.conversa_id" if so_dialogos else ""}
            WHERE audios_fts MATCH ? AND {ativa()}{f" AND {sql_dialogo('c')}" if so_dialogos else ""}
            ORDER BY bm25(audios_fts), a.ts_epoch DESC, a.id DESC""",
        (fq,),
    ):
        achado = out.get(r["conversa_id"])
        if achado is None:
            out[r["conversa_id"]] = {"id": r["id"], "previa": _trecho(r), "n": 1}
        else:
            achado["n"] += 1
    return out


def _privadas(conn: sqlite3.Connection, c: sqlite3.Row, remetentes: set[str]) -> dict[str, int]:
    """Remetente do grupo → conversa privada com ele (mesmo telefone) com algo além de avisos do sistema,
    preferindo a da mesma conta do grupo."""
    tels = {r: telefone_do_id(r) or r for r in sorted(remetentes)}
    achadas: dict[str, sqlite3.Row] = {}
    for p in _por_ids(
        conn,
        """SELECT id, numero, conta_id FROM conversas p WHERE tipo = 'individual' AND EXISTS
                               (SELECT 1 FROM audios a WHERE a.conversa_id = p.id AND a.tipo != 'sistema')""",
        sorted(set(tels.values())),
        "numero",
    ):
        atual = achadas.get(p["numero"])
        if atual is None or (atual["conta_id"] != c["conta_id"] and p["conta_id"] == c["conta_id"]):
            achadas[p["numero"]] = p
    return {r: achadas[t]["id"] for r, t in tels.items() if t in achadas}


def _por_ids(conn: sqlite3.Connection, sql: str, ids: list, coluna: str = "id") -> list[sqlite3.Row]:
    ids = [i for i in ids if i is not None]
    out: list[sqlite3.Row] = []
    for i in range(0, len(ids), 500):
        lote = ids[i : i + 500]
        liga = "AND" if " WHERE " in f" {' '.join(sql.split())} " else "WHERE"
        out += conn.execute(f"{sql} {liga} {coluna} IN ({','.join('?' * len(lote))})", lote).fetchall()
    return out


def info(conn: sqlite3.Connection, config: ConfigCaso) -> dict:
    """Cabeçalho do leitor: caso, aparelho(s), fontes, análises, categorias e marcadores do analista."""
    from kinsight import marcadores as mk
    from kinsight.casos import CATEGORIAS_PADRAO

    cats = {k.chave: k.descricao for k in CATEGORIAS_PADRAO} | {k.chave: k.descricao for k in config.categorias}
    aparelhos = [
        dict(r)
        for r in conn.execute(
            "SELECT fonte_id, nome, fabricante, modelo, imei, extracao_inicio FROM aparelhos "
            f"WHERE {ativa('fonte_id')} ORDER BY fonte_id"
        )
    ]
    return {
        "caso": config.nome,
        "descricao": config.descricao,
        "categorias": cats,
        "aparelhos": aparelhos,
        "fontes": [
            dict(r)
            for r in conn.execute("SELECT id, tipo, rotulo, sha256 FROM fontes WHERE fora_em IS NULL ORDER BY id")
        ],
        "analises": [
            dict(r)
            for r in conn.execute(
                "SELECT id, modelo, prompt_versao, estado, finalizado_em "
                "FROM analises WHERE estado != 'cancelada' ORDER BY id"
            )
        ],
        "mensagens": conn.execute(
            "SELECT 1 FROM audios WHERE tipo != 'audio' OR de_titular IS NOT NULL LIMIT 1"
        ).fetchone()
        is not None,
        "marcadores": [{k: m[k] for k in ("nome", "cor", "comentario", "n", "tecla")} for m in mk.listar(conn)],
    }
