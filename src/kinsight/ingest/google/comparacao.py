"""O que mudou entre duas entregas da mesma conta do Google. Calcula na hora, sem gravar.

Sem isto a mudança ficaria escondida: o e-mail que foi para a Lixeira entre uma entrega e outra conta uma vez, pelo
item da entrega mais antiga, que não sabe disso.

**Não constar numa entrega não prova que foi apagado**: pode ser outro período, serviço não pedido ou um grupo que
ficou para depois. Por isso o resumo diz quantos itens cada lado tem de cada serviço."""

from __future__ import annotations

import sqlite3
from collections import defaultdict

from kinsight.ingest.duplicatas import SQL_IDENTIDADE_GOOGLE, identidade_google
from kinsight.ingest.google import entregas

CATEGORIAS = ("estado", "conteudo", "so_nova", "so_antiga")
_GRUPOS = {
    "email": "E-mails",
    "atividade": "Minha Atividade",
    "calendario": "Agenda",
    "drive": "Drive",
    "fotos": "Google Fotos",
    "backup": "Backup",
}


def anterior_de(conn: sqlite3.Connection, fonte_id: int) -> sqlite3.Row | None:
    """A fonte da entrega anterior da mesma conta (None: não é Google, ou é a primeira)."""
    f = conn.execute(
        "SELECT json_extract(parametros, '$.chave') FROM fontes WHERE id = ? AND tipo = 'google_telematico'",
        (fonte_id,),
    ).fetchone()
    if not f or not f[0]:
        return None
    antes = [r for r in entregas.fontes_da_conta(conn, f[0]) if r["id"] < fonte_id]
    return antes[-1] if antes else None


def _itens(conn: sqlite3.Connection, fonte_id: int) -> dict[tuple, list[tuple[tuple, sqlite3.Row]]]:
    """quem é → [(conteúdo, linha)], na ordem de gravação."""
    saida: dict[tuple, list] = defaultdict(list)
    for r in conn.execute(SQL_IDENTIDADE_GOOGLE, (fonte_id,)):
        quem, conteudo = identidade_google(r)
        saida[quem].append((conteudo, r))
    return saida


def _estado(r: sqlite3.Row) -> str:
    return r["estado_origem"] or ("Apagado" if r["deleted"] else "Normal")


def _linha(categoria: str, grupo: str, antes: sqlite3.Row | None, depois: sqlite3.Row | None) -> dict:
    r = depois or antes
    titulo = (r["nome"] or " ".join((r["texto"] or "").split()))[:120]
    return {
        "categoria": categoria,
        "grupo": grupo,
        "titulo": titulo or f"Item #{r['id']}",
        "item_anterior": antes["id"] if antes else None,
        "item": depois["id"] if depois else None,
        "estado_antes": _estado(antes) if antes else None,
        "estado_depois": _estado(depois) if depois else None,
    }


def comparar(conn: sqlite3.Connection, antiga: int, nova: int) -> tuple[list[dict], list[dict]]:
    """(resumo por serviço, diferenças). Os itens de mesma identidade casam primeiro pelo conteúdo."""
    a, b = _itens(conn, antiga), _itens(conn, nova)
    linhas: list[dict] = []
    contagem: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys(("antes", "depois", "iguais"), 0))
    for quem in sorted(a.keys() | b.keys(), key=repr):
        grupo = _GRUPOS.get(quem[0], "Outros")
        velhos, novos = list(a.get(quem, [])), list(b.get(quem, []))
        contagem[grupo]["antes"] += len(velhos)
        contagem[grupo]["depois"] += len(novos)
        sobram = []
        for conteudo, r in novos:
            par = next((i for i, (c, _r) in enumerate(velhos) if c == conteudo), None)
            if par is None:
                sobram.append(r)
                continue
            _c, v = velhos.pop(par)
            if _estado(v) != _estado(r):
                linhas.append(_linha("estado", grupo, v, r))
            else:
                contagem[grupo]["iguais"] += 1
        for r in sobram:
            if velhos:
                linhas.append(_linha("conteudo", grupo, velhos.pop(0)[1], r))
            else:
                linhas.append(_linha("so_nova", grupo, None, r))
        linhas += [_linha("so_antiga", grupo, v, None) for _c, v in velhos]
    for x in linhas:
        contagem[x["grupo"]][x["categoria"]] = contagem[x["grupo"]].get(x["categoria"], 0) + 1
    resumo = [{"grupo": g, **dict.fromkeys(CATEGORIAS, 0), **n} for g, n in sorted(contagem.items())]
    linhas.sort(key=lambda x: (x["grupo"], x["item"] or x["item_anterior"]))
    return resumo, linhas
