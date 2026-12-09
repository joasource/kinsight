"""Ajustes do analista sobre o resultado da análise por IA: categoria, menção e resumo (tirar, pôr, trocar).

O resultado ajustado fica gravado onde sempre esteve (``llm_itens.categorias``, ``llm_item_categorias``, ``mencoes``,
``llm_itens.resumo``), então filtros, contagens, rede, relatório e leitor o leem sem mudar. A tabela ``llm_ajustes`` é a
fonte da verdade: a reanálise apaga e regrava o resultado da IA e ``aplicar`` reaplica os ajustes por cima, de modo que
o que o analista tirou não volta sozinho. ``original`` guarda o que a IA tinha dito, para ``desfazer``.

Descartar um item (falso positivo) esconde também as categorias e as menções dele (``origem='descarte'``); mudar a
decisão ou desfazer a triagem as devolve.
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata

from kinsight.db import now_iso

CAMPOS = ("categoria", "mencao", "resumo")


def _norm(texto: str) -> str:
    # mesma normalização de valor_norm gravada pela análise (pipeline.analise.normalizar); copiada para não criar
    # importação circular (a análise chama este módulo)
    t = unicodedata.normalize("NFKD", texto.casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\W+", " ", t).strip()


def _chave(campo: str, tipo: str, valor: str) -> tuple[str, str]:
    if campo == "resumo":
        return "", ""
    return (tipo if campo == "mencao" else ""), (_norm(valor) if campo == "mencao" else valor)


def _categorias(conn: sqlite3.Connection, audio_id: int) -> list[str]:
    r = conn.execute("SELECT categorias FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone()
    return json.loads(r["categorias"] or "[]") if r else []


def _gravar_categorias(conn: sqlite3.Connection, audio_id: int, cats: list[str]) -> None:
    conn.execute("UPDATE llm_itens SET categorias = ? WHERE audio_id = ?", (json.dumps(cats), audio_id))
    conn.execute("DELETE FROM llm_item_categorias WHERE audio_id = ?", (audio_id,))
    conn.executemany(
        "INSERT OR IGNORE INTO llm_item_categorias(audio_id, categoria) VALUES (?,?)", [(audio_id, c) for c in cats]
    )


def _tira(conn: sqlite3.Connection, audio_id: int, campo: str, tipo: str, valor: str, norm: str) -> str | None:
    """Tira o valor do resultado gravado. Devolve o JSON do que havia (para ``original``), ou None se não havia."""
    if campo == "categoria":
        cats = _categorias(conn, audio_id)
        if valor not in cats:
            return None
        _gravar_categorias(conn, audio_id, [c for c in cats if c != valor])
        return json.dumps({"valor": valor})
    linhas = conn.execute(
        "SELECT bloco_id, valor, confere FROM mencoes WHERE audio_id = ? AND tipo = ? AND valor_norm = ? ORDER BY id",
        (audio_id, tipo, norm),
    ).fetchall()
    if not linhas:
        return None
    conn.execute("DELETE FROM mencoes WHERE audio_id = ? AND tipo = ? AND valor_norm = ?", (audio_id, tipo, norm))
    p = linhas[0]
    return json.dumps({"valor": p["valor"], "bloco_id": p["bloco_id"], "confere": p["confere"]})


def _poe(
    conn: sqlite3.Connection, audio_id: int, campo: str, tipo: str, valor: str, norm: str, original: dict | None
) -> None:
    if campo == "categoria":
        cats = _categorias(conn, audio_id)
        if valor not in cats:
            _gravar_categorias(conn, audio_id, [*cats, valor])
        return
    if conn.execute(
        "SELECT 1 FROM mencoes WHERE audio_id = ? AND tipo = ? AND valor_norm = ?", (audio_id, tipo, norm)
    ).fetchone():
        return
    o = original or {}
    llm = conn.execute("SELECT bloco_id FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone()
    conn.execute(
        "INSERT INTO mencoes(audio_id, bloco_id, tipo, valor, valor_norm, confere) VALUES (?,?,?,?,?,?)",
        (
            audio_id,
            o.get("bloco_id", llm["bloco_id"] if llm else None),
            tipo,
            o.get("valor", valor),
            norm,
            o.get("confere", 1),  # o que o analista acrescenta não é "não confere" da IA
        ),
    )


def listar(conn: sqlite3.Connection, audio_id: int) -> list[dict]:
    """Os ajustes do item, para a interface mostrar o que foi tirado/posto/trocado e por quem."""
    return [
        {
            "campo": r["campo"],
            "acao": r["acao"],
            "tipo": r["tipo"],
            "valor": r["valor"],
            "original": (json.loads(r["original"]).get("valor") if r["original"] else None),
            "origem": r["origem"],
            "por": r["por"],
            "em": r["em"],
        }
        for r in conn.execute("SELECT * FROM llm_ajustes WHERE audio_id = ? ORDER BY id", (audio_id,))
    ]


def aplicar(conn: sqlite3.Connection, audio_id: int) -> None:
    """Reaplica os ajustes sobre o resultado que acabou de ser gravado (chamado pela análise depois de cada item)."""
    ajustes = conn.execute("SELECT * FROM llm_ajustes WHERE audio_id = ? ORDER BY id", (audio_id,)).fetchall()
    if not ajustes or conn.execute("SELECT 1 FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone() is None:
        return
    for a in ajustes:
        if a["campo"] == "resumo":
            # a IA pode ter dito outra coisa agora: o original acompanha, o ajuste do analista continua valendo
            atual = conn.execute("SELECT resumo FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone()["resumo"]
            conn.execute("UPDATE llm_ajustes SET original = ? WHERE id = ?", (json.dumps({"valor": atual}), a["id"]))
            conn.execute("UPDATE llm_itens SET resumo = ? WHERE audio_id = ?", (a["valor"] or None, audio_id))
        elif a["acao"] == "remover":
            _tira(conn, audio_id, a["campo"], a["tipo"], a["valor"], a["valor_norm"])
        else:
            _poe(conn, audio_id, a["campo"], a["tipo"], a["valor"], a["valor_norm"], None)


def ajustar(
    conn: sqlite3.Connection,
    audio_id: int,
    campo: str,
    acao: str,
    valor: str,
    login: str,
    tipo: str = "",
    origem: str = "analista",
) -> bool:
    """Registra e aplica um ajuste. ``remover``/``adicionar`` valem para categoria e menção; no resumo, ``substituir``
    (``valor`` vazio oculta). Devolve False se o item não tem resultado da análise."""
    if conn.execute("SELECT 1 FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone() is None:
        return False
    valor = valor.strip()
    tipo, norm = _chave(campo, tipo, valor)
    antes = conn.execute(
        "SELECT * FROM llm_ajustes WHERE audio_id = ? AND campo = ? AND tipo = ? AND valor_norm = ?",
        (audio_id, campo, tipo, norm),
    ).fetchone()
    if campo == "resumo":
        atual = conn.execute("SELECT resumo FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone()["resumo"]
        original = antes["original"] if antes else json.dumps({"valor": atual})
        conn.execute(
            """INSERT INTO llm_ajustes(audio_id, campo, acao, tipo, valor, valor_norm, original, origem, por, em)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(audio_id, campo, tipo, valor_norm) DO UPDATE SET valor=excluded.valor, por=excluded.por,
                   em=excluded.em, origem=excluded.origem""",
            (audio_id, "resumo", "substituir", "", valor, "", original, origem, login, now_iso()),
        )
        conn.execute("UPDATE llm_itens SET resumo = ? WHERE audio_id = ?", (valor or None, audio_id))
        return True
    if antes is not None:
        if antes["acao"] == acao:
            if origem == "analista" and antes["origem"] != "analista":
                # o analista confirma de propósito o que o descarte tinha escondido: passa a ser dele
                conn.execute(
                    "UPDATE llm_ajustes SET origem = 'analista', por = ?, em = ? WHERE id = ?",
                    (login, now_iso(), antes["id"]),
                )
            return True
        # o contrário de um ajuste anterior desfaz aquele ajuste, em vez de empilhar dois
        _desfaz_um(conn, audio_id, antes)
        return True
    original = None
    if acao == "remover":
        original = _tira(conn, audio_id, campo, tipo, valor, norm)
        if original is None:
            return True  # a IA não tinha isso (ou já foi tirado): nada a esconder
    else:
        _poe(conn, audio_id, campo, tipo, valor, norm, None)
    conn.execute(
        """INSERT INTO llm_ajustes(audio_id, campo, acao, tipo, valor, valor_norm, original, origem, por, em)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (audio_id, campo, acao, tipo, valor, norm, original, origem, login, now_iso()),
    )
    return True


def _desfaz_um(conn: sqlite3.Connection, audio_id: int, a: sqlite3.Row) -> None:
    original = json.loads(a["original"]) if a["original"] else None
    if a["campo"] == "resumo":
        conn.execute("UPDATE llm_itens SET resumo = ? WHERE audio_id = ?", ((original or {}).get("valor"), audio_id))
    elif a["acao"] == "remover":
        _poe(conn, audio_id, a["campo"], a["tipo"], a["valor"], a["valor_norm"], original)
    else:
        _tira(conn, audio_id, a["campo"], a["tipo"], a["valor"], a["valor_norm"])
    conn.execute("DELETE FROM llm_ajustes WHERE id = ?", (a["id"],))


def desfazer(conn: sqlite3.Connection, audio_id: int, origem: str | None = None) -> int:
    """Devolve o que o analista tirou/pôs/trocou (só os de ``origem``, se dada). Devolve quantos desfez."""
    sql, args = "SELECT * FROM llm_ajustes WHERE audio_id = ?", [audio_id]
    if origem:
        sql += " AND origem = ?"
        args.append(origem)
    linhas = conn.execute(sql, args).fetchall()
    for a in linhas:
        _desfaz_um(conn, audio_id, a)
    return len(linhas)


def esconder_do_descarte(conn: sqlite3.Connection, audio_id: int, login: str) -> None:
    """Item descartado (falso positivo): categorias e menções saem junto, até a decisão mudar."""
    for c in _categorias(conn, audio_id):
        ajustar(conn, audio_id, "categoria", "remover", c, login, origem="descarte")
    for m in conn.execute("SELECT DISTINCT tipo, valor FROM mencoes WHERE audio_id = ?", (audio_id,)).fetchall():
        ajustar(conn, audio_id, "mencao", "remover", m["valor"], login, tipo=m["tipo"], origem="descarte")
