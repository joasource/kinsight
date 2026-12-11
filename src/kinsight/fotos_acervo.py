"""Página Fotos: galeria das fotos e vídeos da nuvem (``audios.app`` = ``fotos_icloud`` ou ``google_fotos``).

É uma forma de ver: o item continua na tabela ``audios`` e nada é copiado nem muda no esquema. (O nome do módulo evita
``fotos.py``, que é das fotos de perfil do WhatsApp, e ``/api/fotos``, idem.)

O que os ingestores guardam, e portanto o que dá para mostrar:

* **Fotos do iCloud** (``ingest/apple/itens/fotos.py``): um item por arquivo da fototeca (``imagem``/``video``), uma
  conversa por conta; ``nome`` = nome original, ``ts`` = data original da ficha do ``Metadata.txt`` (``ts_fonte``;
  sem ficha vale a data do arquivo no zip e ``detalhes.data_aproximada`` avisa), ``deleted`` = estava em "Apagados
  recentemente" ou "Expurgado". ``detalhes``: ``pasta`` (PersonalLibrary, Deleted, Expunged…), ``favorita``, ``oculta``,
  ``visualizacoes``, ``par_live`` (o outro arquivo da Live Photo, HEIC + MOV: **cada metade é um item**), checksum da
  Apple. **Não há GPS, câmera nem álbum por foto**: o ``Metadata.txt`` só lista os nomes dos álbuns, sem dizer de qual
  foto são. Por isso "com lugar" e o filtro de álbum só existem no Google Fotos.
* **Google Fotos** (``ingest/google/fotos.py``): um item por mídia; ``detalhes.google_fotos`` traz o título, a data
  (``data_fonte``: EXIF ou informada pelo aparelho), o envio (data, IP, aparelho), a câmera, os ``albuns`` (nomes), a
  exclusão, ``copia`` e dois campos de lugar **que nunca se misturam**: ``local`` = a coordenada gravada no arquivo
  (EXIF; é o GPS de verdade, e só aparece quando há) e ``ponto_sugerido`` = o "lugar reconhecido na imagem", um
  palpite do Google pelo conteúdo, que não diz onde a mídia foi feita. A Live Photo é **um** item com o vídeo como
  segundo anexo (``vinculo = 'live'``).

Só itens ``principal()`` de fontes ``ativa()``, como o resto do caso. Ordem: data (a mais recente primeiro, ou a mais
antiga), item sem data no fim, ``id`` desempata. O mês de cada foto é o do fuso do caso."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.arquivos import marcas_por_id
from kinsight.marcadores import listar as listar_marcadores
from kinsight.query import SQL_LUGAR_RECONHECIDO, ativa, principal

APPS = ("fotos_icloud", "google_fotos")
ORIGEM = {"fotos_icloud": "Fotos do iCloud", "google_fotos": "Google Fotos"}
TIPOS = ("foto", "video", "live")
MAX_LIMITE = 500

# GPS gravado no arquivo (só o Google Fotos o traz); o JSON só é lido nos itens dele
SQL_GPS = "(json_extract(CASE WHEN a.app = 'google_fotos' THEN a.detalhes END, '$.google_fotos.local.lat') IS NOT NULL)"
# Live Photo: o iCloud liga o par pelo nome (``par_live``); o Google guarda o vídeo como segundo anexo
SQL_LIVE = (
    "(coalesce(json_array_length(CASE WHEN a.app = 'fotos_icloud' THEN a.detalhes END, '$.par_live'), 0) > 0 "
    "OR EXISTS (SELECT 1 FROM anexos xl WHERE xl.audio_id = a.id AND xl.vinculo = 'live'))"
)
_DE = (
    "FROM audios a JOIN conversas c ON c.id = a.conversa_id LEFT JOIN contas ct ON ct.id = c.conta_id "
    f"WHERE a.app IN ('fotos_icloud', 'google_fotos') AND c.app = a.app AND {ativa()} AND {principal()}"
)
# o anexo da miniatura: a foto (ou o vídeo) com arquivo, deixando o vídeo da Live Photo por último
_MINIATURA = (
    "(SELECT x.id FROM anexos x WHERE x.audio_id = a.id AND x.tipo IN ('imagem', 'video') AND "
    f"{tem_arquivo_sql('x')} ORDER BY coalesce(x.vinculo, '') = 'live', x.seq, x.id LIMIT 1)"
)


def _conta(r: sqlite3.Row) -> str:
    return r["conta_rotulo"] or r["conta_email"] or r["conta_numero"] or "conta sem nome"


def _epoch_do_dia(dia: str, fim: bool, tz: ZoneInfo) -> int:
    d = datetime.fromisoformat(dia)
    if fim:
        d = d.replace(hour=23, minute=59, second=59)
    return int(d.replace(tzinfo=tz).timestamp())


def _onde(
    tz: ZoneInfo,
    *,
    origem: str | None = None,
    conta: int | None = None,
    album: str | None = None,
    tipo: str | None = None,
    de: str | None = None,
    ate: str | None = None,
    com_gps: bool = False,
    com_lugar: bool = False,
    apagadas: bool = False,
    q: str | None = None,
) -> tuple[str, list]:
    w, p = "", []
    if origem in APPS:
        w += " AND a.app = ?"
        p.append(origem)
    if conta is not None:
        w += " AND c.conta_id = ?"
        p.append(conta)
    if album:
        w += (
            " AND EXISTS (SELECT 1 FROM json_each(CASE WHEN a.app = 'google_fotos' THEN a.detalhes END, "
            "'$.google_fotos.albuns') j WHERE j.value = ?)"
        )
        p.append(album)
    if tipo == "foto":
        w += " AND a.tipo = 'imagem'"
    elif tipo == "video":
        w += " AND a.tipo = 'video'"
    elif tipo == "live":
        w += f" AND {SQL_LIVE}"
    if de:
        w += " AND a.ts_epoch >= ?"
        p.append(_epoch_do_dia(de, False, tz))
    if ate:
        w += " AND a.ts_epoch <= ?"
        p.append(_epoch_do_dia(ate, True, tz))
    if com_gps:
        w += f" AND {SQL_GPS}"
    if com_lugar:
        w += f" AND {SQL_LUGAR_RECONHECIDO}"
    if apagadas:
        w += " AND a.deleted != 0"
    if q and q.strip():
        w += " AND a.nome LIKE ? ESCAPE '\\'"
        p.append("%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    return w, p


def filtros(conn: sqlite3.Connection) -> dict:
    """O que a barra de filtros oferece: as contas, os álbuns (Google) e quantas fotos têm cada característica."""
    contas = [
        {
            "id": r["id"],
            "app": r["app"],
            "origem": ORIGEM[r["app"]],
            "rotulo": f"{ORIGEM[r['app']]} — {_conta(r)}",
            "n": r["n"],
        }
        for r in conn.execute(
            "SELECT c.conta_id AS id, a.app, ct.rotulo AS conta_rotulo, ct.email AS conta_email, "
            f"ct.numero AS conta_numero, count(*) AS n {_DE} GROUP BY c.conta_id, a.app"
        )
    ]
    contas.sort(key=lambda x: (APPS.index(x["app"]), x["rotulo"].casefold(), x["id"] or 0))
    albuns = [
        {"nome": r[0], "n": r[1]}
        for r in conn.execute(
            "SELECT j.value, count(*) FROM audios a JOIN conversas c ON c.id = a.conversa_id, "
            "json_each(CASE WHEN a.app = 'google_fotos' THEN a.detalhes END, '$.google_fotos.albuns') j "
            f"WHERE a.app = 'google_fotos' AND c.app = a.app AND {ativa()} AND {principal()} "
            "GROUP BY j.value ORDER BY j.value COLLATE NOCASE, j.value"
        )
    ]
    t = conn.execute(
        f"SELECT count(*), coalesce(sum({SQL_GPS}), 0), coalesce(sum({SQL_LUGAR_RECONHECIDO}), 0), "
        f"coalesce(sum({SQL_LIVE}), 0), coalesce(sum(a.deleted != 0), 0), coalesce(sum(a.tipo = 'video'), 0) {_DE}"
    ).fetchone()
    return {
        "contas": contas,
        "albuns": albuns,
        "total": t[0],
        "com_gps": t[1],
        "com_lugar": t[2],
        "live": t[3],
        "apagadas": t[4],
        "videos": t[5],
    }


def _mes(ts: int | None, tz: ZoneInfo) -> str | None:
    if ts is None:
        return None
    d = datetime.fromtimestamp(ts, tz)
    return f"{d.year:04d}-{d.month:02d}"


def listar(
    conn: sqlite3.Connection,
    tz: ZoneInfo,
    *,
    ordem: str = "recentes",
    pagina: int = 0,
    limite: int = 120,
    **filtro,
) -> dict:
    """Uma página da galeria. ``meses`` (quantas fotos por mês do filtro todo, o mais novo primeiro conforme a ordem) só
    vem na primeira página: a interface o usa nos cabeçalhos e a soma não muda ao rolar."""
    onde, par = _onde(tz, **filtro)
    sentido = "ASC" if ordem == "antigas" else "DESC"
    limite = max(0, min(limite, MAX_LIMITE))
    pagina = max(0, pagina)
    total = conn.execute(f"SELECT count(*) {_DE}{onde}", par).fetchone()[0]
    itens: list[dict] = []
    if limite:
        linhas = conn.execute(
            "SELECT a.id, a.app, a.nome, a.tipo, a.ts_epoch, a.ts_utc, a.deleted, a.conversa_id, c.conta_id, "
            "ct.rotulo AS conta_rotulo, ct.email AS conta_email, ct.numero AS conta_numero, "
            f"{_MINIATURA} AS anexo_id, {SQL_GPS} AS gps, {SQL_LUGAR_RECONHECIDO} AS lugar, {SQL_LIVE} AS live "
            f"{_DE}{onde} ORDER BY a.ts_epoch IS NULL, a.ts_epoch {sentido}, a.id {sentido} LIMIT ? OFFSET ?",
            [*par, limite, pagina * limite],
        ).fetchall()
        ia, rev, marcas = marcas_por_id(conn, [r["id"] for r in linhas])
        for r in linhas:
            itens.append(
                {
                    "id": r["id"],
                    "nome": r["nome"],
                    "tipo": r["tipo"],
                    "origem": r["app"],
                    "conta": _conta(r),
                    "ts_utc": r["ts_utc"],
                    "mes": _mes(r["ts_epoch"], tz),
                    "anexo_id": r["anexo_id"],
                    "live": bool(r["live"]),
                    "gps": bool(r["gps"]),
                    "lugar_reconhecido": bool(r["lugar"]),
                    "apagado": bool(r["deleted"]),
                    "relevancia": rev.get(r["id"]),
                    "relevancia_ia": ia.get(r["id"]),
                    "marcadores": marcas.get(r["id"], []),
                    "conversa_id": r["conversa_id"],
                }
            )
    meses: list[dict] = []
    if pagina == 0:
        contagem = Counter(
            _mes(r[0], tz)
            for r in conn.execute(f"SELECT a.ts_epoch {_DE}{onde}", par)  # só números: dezenas de milhares cabem
        )
        chaves = sorted((m for m in contagem if m), reverse=sentido == "DESC")
        meses = [{"mes": m, "n": contagem[m]} for m in chaves] + (
            [{"mes": None, "n": contagem[None]}] if None in contagem else []
        )
    return {
        "itens": itens,
        "total": total,
        "pagina": pagina,
        "limite": limite,
        "meses": meses,
        "marcadores": [{"nome": m["nome"], "cor": m["cor"]} for m in listar_marcadores(conn)],
    }


def ids_validos(conn: sqlite3.Connection, ids: list[int]) -> list[int]:
    """Dos ``ids`` pedidos, os que são fotos visíveis do caso, na ordem pedida (o visualizador abre estes itens)."""
    achados = {
        r[0]
        for r in conn.execute(f"SELECT a.id {_DE} AND a.id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))
    }
    return [i for i in ids if i in achados]


def localizar(conn: sqlite3.Connection, *, item: int | None = None, conversa: int | None = None) -> dict | None:
    """Para onde vai um link de conversa (ou item) de acervo ``fotos``: a origem, a conta e o item."""
    if item is not None:
        r = conn.execute(
            "SELECT a.id AS item, a.app, c.conta_id FROM audios a JOIN conversas c ON c.id = a.conversa_id "
            "WHERE a.id = ? AND a.app IN ('fotos_icloud', 'google_fotos')",
            (item,),
        ).fetchone()
    elif conversa is not None:
        r = conn.execute(
            "SELECT NULL AS item, c.app, c.conta_id FROM conversas c "
            "WHERE c.id = ? AND c.app IN ('fotos_icloud', 'google_fotos')",
            (conversa,),
        ).fetchone()
    else:
        return None
    return None if r is None else {"item": r["item"], "origem": r["app"], "conta": r["conta_id"]}
