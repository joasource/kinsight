"""``01-resumo.md``: a síntese da IA (dossiês e fatos) das conversas do pacote, cada coisa rotulada pelo que é.

O que o analista confirmou sai como ``[confirmado]``; o resto, como ``[sugestão da IA]``. A outra IA lê a síntese
primeiro e só abre a conversa bruta quando precisa, citando sempre o ``#id`` do item.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight.export.markdown.formato import escapar
from kinsight.export.markdown.selecao import ParamsMarkdown, ids_da_conversa
from kinsight.query import ativa

_SECOES = (
    ("sintese", "Síntese"),
    ("pessoas", "Pessoas"),
    ("cronologia", "Cronologia"),
    ("pontos_atencao", "Pontos de atenção"),
)


# Todos os itens que uma conversa teria sem recorte nenhum (as cópias de outra fonte não contam).
_SEM_RECORTE = ParamsMarkdown(atividade_completa=True)


def _refs(ids: list | None) -> str:
    return (" " + " ".join(f"#{i}" for i in ids)) if ids else ""


def _dossie(row: sqlite3.Row) -> list[str]:
    conteudo = json.loads(row["conteudo"])
    selo = (
        f"[confirmado: revisado por {row['revisado_por']}]" if row["revisado_por"] else "[sugestão da IA, não revisada]"
    )
    linhas = [f"### Dossiê {selo}", ""]
    for chave, titulo in _SECOES:
        entradas = conteudo.get(chave) or []
        if not entradas:
            continue
        linhas.append(f"**{titulo}**")
        for e in entradas:
            if chave == "pessoas":
                linhas.append(f"- {escapar(e.get('nome', ''))}: {escapar(e.get('papel', ''))}{_refs(e.get('audios'))}")
            else:
                linhas.append(f"- {escapar(e.get('texto', ''))}{_refs(e.get('audios'))}")
        linhas.append("")
    if row["nota"]:
        linhas += [f"Nota do analista: {escapar(row['nota'])}", ""]
    return linhas


def _fato(f: sqlite3.Row) -> str:
    selo = "[confirmado]" if f["estado"] == "confirmado" else "[sugestão da IA]"
    extras = [x for x in (f["valor"], f["quando"]) if x]
    partes = json.loads(f["partes"] or "[]")
    trecho = f' Trecho literal: "{escapar(f["trecho"])}"' if f["trecho"] else ""
    return (
        f"- {selo} ({f['tipo']}, #{f['audio_id']}) {escapar(f['descricao'])}"
        + (f" · {' · '.join(extras)}" if extras else "")
        + (f" · partes: {', '.join(partes)}" if partes else "")
        + (f" · nota do analista: {escapar(f['nota'])}" if f["nota"] else "")
        + trecho
    )


def montar(conn: sqlite3.Connection, conversas: list[dict], p: ParamsMarkdown, tz: str) -> tuple[str, dict]:
    """O texto de ``01-resumo.md`` e as contagens (dossiês, fatos confirmados, fatos sugeridos).

    O resumo obedece ao mesmo recorte das conversas: fato só de item que entrou no pacote (o trecho literal é o próprio
    item), e o dossiê, que resume a conversa inteira, só quando a conversa inteira entrou."""
    n_dossies = n_confirmados = n_sugeridos = 0
    corpo: list[str] = []
    for c in conversas:
        parte: list[str] = []
        ids = set(ids_da_conversa(conn, p, tz, c["id"]))
        d = conn.execute("SELECT * FROM dossies WHERE conversa_id = ?", (c["id"],)).fetchone()
        if d is not None:
            if set(ids_da_conversa(conn, _SEM_RECORTE, tz, c["id"])) <= ids:
                parte += _dossie(d)
                n_dossies += 1
            else:
                parte += ["Dossiê não incluído: ele resume a conversa inteira, e o pacote leva só parte dela.", ""]
        fatos = conn.execute(
            f"""SELECT f.* FROM fatos f JOIN audios a ON a.id = f.audio_id
                WHERE f.conversa_id = ? AND f.estado != 'descartado' AND {ativa()}
                ORDER BY a.ts_epoch IS NULL, a.ts_epoch, f.id""",
            (c["id"],),
        ).fetchall()
        fatos = [f for f in fatos if f["audio_id"] in ids]
        if fatos:
            parte += ["### Fatos extraídos", *(_fato(f) for f in fatos), ""]
            n_confirmados += sum(f["estado"] == "confirmado" for f in fatos)
            n_sugeridos += sum(f["estado"] != "confirmado" for f in fatos)
        if parte:
            corpo += [f"## Conversa #{c['id']}: {escapar(c['nome'])}", "", *parte]
    if not corpo:
        corpo = ["Nenhuma conversa do pacote tem dossiê nem fato extraído pela IA.", ""]
    texto = "\n".join(
        [
            "# Resumo da análise (IA e analista)",
            "",
            "Esta síntese é **sugestão**: `[confirmado]` foi decidido por um analista; `[sugestão da IA]` não foi "
            "revisado. Os `#número` são itens do caso: confira sempre no texto bruto antes de afirmar.",
            "",
            *corpo,
        ]
    )
    return texto, {"dossies": n_dossies, "fatos_confirmados": n_confirmados, "fatos_sugeridos": n_sugeridos}
