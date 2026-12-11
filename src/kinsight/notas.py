"""Página Notas: lista de notas à esquerda e a nota aberta à direita (``audios.app = 'notas'``, as Notas do iCloud).

É uma forma de ver: o item continua na tabela ``audios`` e nada é copiado nem muda no esquema.

O que o ingestor (``ingest/apple/itens/categorias.py``, ``ler_notas``) guarda, e portanto o que dá para mostrar:

* **Uma conversa só** por conta (``jid = 'notas'``, ``app = 'notas'``); a conta é a do Apple ID
  (``icloud:<Apple ID>``).
* ``audios.nome``: o título, a primeira linha não vazia do texto (até 80 caracteres); ``audios.texto``: o corpo inteiro,
  com as quebras de linha; ``tipo = 'texto'``; ``de_titular = 1``.
* **Data**: a nota do retorno da Apple não traz data própria. Vale a data do arquivo dentro do zip (``ts_fonte =
  'data_no_zip'``, sem fuso, lida como UTC; ``detalhes.data_aproximada`` explica). Não há par criação/modificação:
  é uma data só, mostrada como aproximada.
* **Pasta da nota: não existe.** A pasta do arquivo no zip é o identificador da nota, não o nome de uma pasta do app
  Notas; por isso a página não tem filtro por pasta (inventar uma a partir do identificador enganaria o analista).
* **Anexos**: linhas de ``anexos`` (``vinculo = 'pasta'``) lidas de dentro do zip por deslocamento; ``detalhes.origem``
  diz de qual arquivo do zip a nota veio ("Lido de").
* ``deleted``: se a fonte marcou a nota como apagada (o retorno da Apple não marca; fica pronto para outras origens).

Só itens ``principal()`` de fontes ``ativa()``, como o resto do caso. Ordem: a mais recente primeiro, ``id`` desempata.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.arquivos import marcas_por_id
from kinsight.marcadores import listar as listar_marcadores
from kinsight.query import ativa, principal

MAX_LIMITE = 200
_DE = (
    "FROM audios a JOIN conversas c ON c.id = a.conversa_id LEFT JOIN contas ct ON ct.id = c.conta_id "
    f"WHERE a.app = 'notas' AND c.app = 'notas' AND {ativa()} AND {principal()}"
)


def _conta(r: sqlite3.Row) -> str:
    return r["conta_rotulo"] or r["conta_email"] or r["conta_numero"] or "conta sem nome"


def _like(texto: str) -> str:
    return "%" + texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def contas(conn: sqlite3.Connection) -> list[dict]:
    """As contas com notas e quantas notas cada uma tem (ordem estável pelo nome)."""
    linhas = conn.execute(
        "SELECT ct.id AS id, ct.rotulo AS conta_rotulo, ct.email AS conta_email, ct.numero AS conta_numero, "
        f"count(*) AS n {_DE} GROUP BY ct.id"
    ).fetchall()
    return sorted(
        ({"id": r["id"], "rotulo": _conta(r), "n": r["n"]} for r in linhas),
        key=lambda x: (x["rotulo"].casefold(), x["id"] or 0),
    )


def _trecho(texto: str | None) -> str:
    """O começo do corpo sem a primeira linha (que é o título), numa linha só, para a lista."""
    linhas = (texto or "").strip().splitlines()
    resto = " ".join(" ".join(linhas[1:]).split())
    return resto[:160] + ("…" if len(resto) > 160 else "")


def _anexos(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {i: [] for i in ids}
    for r in conn.execute(
        f"SELECT x.id, x.audio_id, x.seq, x.nome, x.tipo, x.mime, x.tamanho, x.sha256, {tem_arquivo_sql('x')} AS tem "
        "FROM anexos x WHERE x.audio_id IN (SELECT value FROM json_each(?)) ORDER BY x.audio_id, x.seq, x.id",
        (json.dumps(ids),),
    ):
        out[r["audio_id"]].append(
            {
                "id": r["id"],
                "nome": r["nome"],
                "tipo": r["tipo"],
                "mime": r["mime"],
                "tamanho": r["tamanho"],
                "sha256": r["sha256"],
                "tem_arquivo": bool(r["tem"]),
            }
        )
    return out


def _nota(r: sqlite3.Row, ia, rev, marcas, anexos, *, completa: bool) -> dict:
    det = json.loads(r["detalhes"] or "{}")
    nota = {
        "id": r["id"],
        "titulo": r["nome"],
        "trecho": _trecho(r["texto"]),
        "ts_utc": r["ts_utc"],
        "data_aproximada": r["ts_fonte"] == "data_no_zip" or bool(det.get("data_aproximada")),
        "apagada": bool(r["deleted"]),
        "conta_id": r["conta_id"],
        "conta": _conta(r),
        "n_anexos": len(anexos.get(r["id"], [])),
        "relevancia": rev.get(r["id"]),
        "relevancia_ia": ia.get(r["id"]),
        "marcadores": marcas.get(r["id"], []),
    }
    if completa:
        nota |= {
            "texto": r["texto"] or "",
            "anexos": anexos.get(r["id"], []),
            "origem": [o.get("arquivo") for o in det.get("origem") or [] if o.get("arquivo")],
            "sha256": r["sha256"],
            "aviso_data": det.get("data_aproximada"),
        }
    return nota


_COLUNAS = (
    "SELECT a.id, a.nome, a.texto, a.ts_utc, a.ts_fonte, a.deleted, a.detalhes, a.sha256, c.conta_id, "
    "ct.rotulo AS conta_rotulo, ct.email AS conta_email, ct.numero AS conta_numero"
)


def listar(
    conn: sqlite3.Connection,
    *,
    conta: int | None = None,
    q: str | None = None,
    pagina: int = 0,
    limite: int = 100,
) -> dict:
    where, par = "", []
    if conta is not None:
        where += " AND c.conta_id = ?"
        par.append(conta)
    if q and q.strip():
        where += " AND (a.nome LIKE ? ESCAPE '\\' OR a.texto LIKE ? ESCAPE '\\')"
        par += [_like(q.strip())] * 2
    total = conn.execute(f"SELECT count(*) {_DE}{where}", par).fetchone()[0]
    limite = max(1, min(limite, MAX_LIMITE))
    pagina = max(0, pagina)
    linhas = conn.execute(
        f"{_COLUNAS} {_DE}{where} ORDER BY a.ts_epoch IS NULL, a.ts_epoch DESC, a.id DESC LIMIT ? OFFSET ?",
        [*par, limite, pagina * limite],
    ).fetchall()
    ids = [r["id"] for r in linhas]
    ia, rev, marcas = marcas_por_id(conn, ids)
    anexos = _anexos(conn, ids)
    return {
        "itens": [_nota(r, ia, rev, marcas, anexos, completa=False) for r in linhas],
        "total": total,
        "pagina": pagina,
        "limite": limite,
        "marcadores": [{"nome": m["nome"], "cor": m["cor"]} for m in listar_marcadores(conn)],
    }


def abrir(conn: sqlite3.Connection, item: int) -> dict | None:
    """A nota inteira (texto, anexos, origem); ``None`` se não é uma nota visível (fonte fora, duplicata, outro app)."""
    r = conn.execute(f"{_COLUNAS} {_DE} AND a.id = ?", (item,)).fetchone()
    if r is None:
        return None
    ia, rev, marcas = marcas_por_id(conn, [item])
    return _nota(r, ia, rev, marcas, _anexos(conn, [item]), completa=True)


def localizar(conn: sqlite3.Connection, *, item: int | None = None, conversa: int | None = None) -> dict | None:
    """Para onde vai um link de nota: o item (ou, de uma conversa de notas, a conta; o item vem ``None``)."""
    if item is not None:
        r = conn.execute(
            "SELECT a.id AS item, c.conta_id FROM audios a JOIN conversas c ON c.id = a.conversa_id "
            "WHERE a.id = ? AND a.app = 'notas' AND c.app = 'notas'",
            (item,),
        ).fetchone()
    elif conversa is not None:
        r = conn.execute(
            "SELECT NULL AS item, c.conta_id FROM conversas c WHERE c.id = ? AND c.app = 'notas'", (conversa,)
        ).fetchone()
    else:
        return None
    return None if r is None else {"item": r["item"], "conta": r["conta_id"]}
