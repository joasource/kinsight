"""Navegador de dados do administrador: qualquer tabela do caso, linha a linha.

Lista, edita e apaga pelo motor de operações (instantâneo + desfazer). Onde há regra própria, a edição
passa pela ação específica: transcrição do áudio (versões), categorias do resultado da IA (índice).
"""

from __future__ import annotations

import sqlite3

from kinsight.controle import LIMIAR_BACKUP, _colunas, _cond_chave, _em, _filhos, _pk, _q, _tabelas, anexar
from kinsight.controle.acervo import _op, _resultado, editar_audio
from kinsight.controle.produtos import editar_item_llm

GRUPOS = {
    "Acervo": [
        "fontes",
        "evidencias",
        "contas",
        "conversas",
        "audios",
        "revisoes",
        "audio_tags",
        "marcadores",
        "emails",
        "emails_corpo",
    ],
    "Transcrições": ["transcricoes", "avaliacoes_transcricao"],
    "Análise por IA": [
        "analises",
        "analise_blocos",
        "llm_itens",
        "llm_item_categorias",
        "mencoes",
        "memorias_conversa",
    ],
    "Calibração da IA": ["ref_amostras", "ref_itens", "ref_experimentos", "ref_exp_itens", "glossario"],
    "Busca": ["emb_trechos"],
    "Pessoas": ["entidades", "entidade_ids", "resolucoes", "resolucoes_ia"],
    "Síntese": ["fatos", "dossies", "temas", "tema_audios", "fios", "sintese_ia"],
    "Vozes": ["vozes", "voz_audios", "voz_vetores", "voz_exclusoes", "voz_separacoes", "voz_sugestoes"],
    "Rostos": [
        "rosto_arquivos",
        "rosto_origens",
        "rostos",
        "rosto_grupos",
        "rosto_membros",
        "rosto_exclusoes",
        "rosto_separacoes",
        "rosto_sugestoes",
        "rosto_buscas",
    ],
    "Rede": ["rede_visoes", "rede_relacoes", "rede_papeis", "rede_intermediarios"],
    "PIX": ["pix_importacoes", "pix_chaves", "pix_sugestoes", "pix_titular_escolhido"],
    "Registro": ["auditoria", "execucoes", "uso_ia", "meta"],
}


def tabelas(conn: sqlite3.Connection) -> list[dict]:
    existentes = set(_tabelas(conn))
    grupo = {t: g for g, ts in GRUPOS.items() for t in ts}
    out = []
    for t in sorted(
        existentes,
        key=lambda t: (
            list(GRUPOS).index(grupo[t]) if t in grupo else 99,
            GRUPOS.get(grupo.get(t, ""), []).index(t) if t in grupo else 0,
            t,
        ),
    ):
        out.append(
            {
                "tabela": t,
                "grupo": grupo.get(t, "Outras"),
                "pk": _pk(conn, t),
                "colunas": _colunas(conn, t),
                "linhas": conn.execute(f'SELECT count(*) FROM main."{t}"').fetchone()[0],
            }
        )
    return out


def _validar(conn: sqlite3.Connection, tabela: str) -> None:
    if tabela not in set(_tabelas(conn)):
        raise LookupError(f"Tabela não encontrada: {tabela}")


def _filtro(
    conn: sqlite3.Connection, tabela: str, campo: str | None, valor: str | None, busca: str | None
) -> tuple[str, list]:
    cols = _colunas(conn, tabela)
    w, p = ["1=1"], []
    if campo:
        if campo not in cols and campo != "rowid":
            raise ValueError(f"Coluna inexistente: {campo}")
        if valor is None or valor == "":
            w.append(f"{_q(campo)} IS NULL")
        else:
            w.append(f"CAST({_q(campo)} AS TEXT) = ?")
            p.append(valor)
    if busca:
        tipos = {r[1]: (r[2] or "").upper() for r in conn.execute(f'PRAGMA main.table_info("{tabela}")')}
        texto = [c for c in cols if "BLOB" not in tipos[c]]
        w.append("(" + " OR ".join(f"CAST({_q(c)} AS TEXT) LIKE ?" for c in texto) + ")")
        p += [f"%{busca}%"] * len(texto)
    return " AND ".join(w), p


def listar(
    conn: sqlite3.Connection,
    tabela: str,
    *,
    campo: str | None = None,
    valor: str | None = None,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> dict:
    _validar(conn, tabela)
    w, p = _filtro(conn, tabela, campo, valor, busca)
    pk = _pk(conn, tabela)
    sel = ", ".join(["rowid AS rowid"] * (pk == ["rowid"]) + [_q(c) for c in _colunas(conn, tabela)])
    total = conn.execute(f'SELECT count(*) FROM main."{tabela}" WHERE {w}', p).fetchone()[0]
    rows = conn.execute(
        f'SELECT {sel} FROM main."{tabela}" WHERE {w} ORDER BY {", ".join(_q(c) for c in pk)} LIMIT ? OFFSET ?',
        [*p, limit, offset],
    ).fetchall()

    def val(v):
        if isinstance(v, bytes):
            return {"blob": len(v)}
        if isinstance(v, str) and len(v) > 4000:
            return v[:4000] + f"… (+{len(v) - 4000} caracteres)"
        return v

    return {"total": total, "pk": pk, "linhas": [{k: val(r[k]) for k in r.keys()} for r in rows]}  # noqa: SIM118


def editar(conn: sqlite3.Connection, tabela: str, chave: dict, campos: dict, *, tz: str, **ctx) -> dict:
    _validar(conn, tabela)
    if set(chave) != set(_pk(conn, tabela)):
        raise ValueError(f"Chave incompleta: informe {', '.join(_pk(conn, tabela))}.")
    if tabela == "audios":
        return editar_audio(conn, chave["id"], campos, tz=tz, **ctx)
    if tabela == "llm_itens":
        return editar_item_llm(conn, chave["audio_id"], campos, **ctx)
    invalidas = set(campos) - (set(_colunas(conn, tabela)) - set(_pk(conn, tabela)))
    if invalidas or not campos:
        raise ValueError(f"Campos inválidos: {', '.join(sorted(invalidas)) or '(nenhum)'}.")
    anexar(conn)
    cond, p = _cond_chave(chave)
    if conn.execute(f'SELECT 1 FROM main."{tabela}" WHERE {cond}', p).fetchone() is None:
        raise LookupError("Linha não encontrada.")
    with _op(conn, "editar", f"Editou {tabela} {chave} ({', '.join(sorted(campos))})", alvo=tabela, **ctx) as op:
        op.alterar(tabela, cond, p, campos)
    return _resultado(op)


def estimar_cascata(
    conn: sqlite3.Connection, tabela: str, cond: str, params: tuple, nivel: int = 0, teto: int = LIMIAR_BACKUP + 1
) -> int:
    """Quantas linhas uma exclusão atinge, contando a cascata (para decidir o backup automático).

    Para de somar ao passar do ``teto``: só importa saber se a operação é grande.
    """
    n = conn.execute(f'SELECT count(*) FROM main."{tabela}" WHERE {cond}', params).fetchone()[0]
    if not n or nivel > 12:
        return n
    for filha, cols, pai, acao in _filhos(conn, tabela):
        if n >= teto:
            break
        sub = f'{_em(cols)} IN (SELECT {", ".join(_q(c) for c in pai)} FROM main."{tabela}" WHERE {cond})'
        if filha == tabela or acao in ("SET NULL", "SET DEFAULT"):
            n += conn.execute(f'SELECT count(*) FROM main."{filha}" WHERE {sub}', params).fetchone()[0]
        else:
            n += estimar_cascata(conn, filha, sub, params, nivel + 1, teto - n)
    return n


def apagar(
    conn: sqlite3.Connection,
    tabela: str,
    *,
    chaves: list[dict] | None = None,
    campo: str | None = None,
    valor: str | None = None,
    busca: str | None = None,
    todas_do_filtro: bool = False,
    **ctx,
) -> dict:
    """Apaga as linhas indicadas (``chaves``) ou todas as do filtro, com tudo o que depende delas."""
    _validar(conn, tabela)
    anexar(conn)
    if todas_do_filtro:
        w, p = _filtro(conn, tabela, campo, valor, busca)
        p = tuple(p)
    elif chaves:
        pk = _pk(conn, tabela)
        if any(set(c) != set(pk) for c in chaves):
            raise ValueError(f"Chave incompleta: informe {', '.join(pk)}.")
        partes = [_cond_chave(c) for c in chaves]
        w = " OR ".join(f"({c})" for c, _ in partes)
        p = tuple(v for _, vs in partes for v in vs)
    else:
        raise ValueError("Nenhuma linha selecionada.")
    n = conn.execute(f'SELECT count(*) FROM main."{tabela}" WHERE {w}', p).fetchone()[0]
    if not n:
        raise LookupError("Nenhuma linha corresponde à seleção.")
    estimativa = estimar_cascata(conn, tabela, w, p)
    with _op(conn, "apagar", f"Apagou {n} linha(s) de {tabela}", alvo=tabela, estimativa=estimativa, **ctx) as op:
        op.apagar(tabela, w, p)
    return _resultado(op, linhas=n)
