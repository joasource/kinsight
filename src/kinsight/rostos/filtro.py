"""Filtro por rosto da Análise (como o "rostos semelhantes" do IPED): o analista escolhe um ou mais rostos, de um item
do caso ou de uma foto externa, e a lista passa a mostrar só as mídias em que eles aparecem, das mais às menos
parecidas.

Cada rosto escolhido vira uma busca registrada (``rosto_buscas``, com auditoria), e o filtro aponta para os ids delas:
o resultado é o daquele momento, igual para todos que abrirem o mesmo endereço, e não precisa do motor de rostos para
ser aplicado. "Ao menos um" junta as buscas (vale o melhor par); "todos" exige cada uma (vale o pior dos melhores).

É pista para orientar a análise, não perícia de comparação facial.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight.config import Rostos
from kinsight.query import SQL_ITENS_DO_ROSTO
from kinsight.rostos import busca as bs

MAX_ROSTOS = 30  # rostos escolhidos num mesmo filtro
USO = "filtro"


def registrar(
    conn: sqlite3.Connection,
    cfg: Rostos,
    *,
    rostos: list[int] | None = None,
    sha: str | None = None,
    seqs: list[int] | None = None,
    motor=None,
    nome: str | None = None,
    minimo: float | None = None,
    usuario: str | None,
    motivo: str | None = None,
    ip: str | None = None,
) -> list[int]:
    """Uma busca para cada rosto escolhido (do caso, ``rostos``; ou da foto enviada, ``sha`` + ``seqs``). Devolve os
    ids, na ordem dos rostos. Confere todos antes de registrar o primeiro, para não sobrar registro pela metade."""
    escolhidos = sorted(set(seqs if sha else rostos or []))
    if not escolhidos:
        raise bs.ErroBusca("Selecione ao menos um rosto.")
    if len(escolhidos) > MAX_ROSTOS:
        raise bs.ErroBusca(f"Rostos demais num só filtro (máximo {MAX_ROSTOS}).")
    if sha:
        na_foto = {r.seq for r in bs.rostos_da_foto(conn, motor, sha)}
        if faltam := [s for s in escolhidos if s not in na_foto]:
            raise bs.ErroBusca(f"A foto não tem o rosto {faltam[0]}.")
    else:
        for rid in escolhidos:
            if not conn.execute("SELECT 1 FROM rostos WHERE id = ?", (rid,)).fetchone():
                raise KeyError("Rosto não encontrado.")
    # Só o que vira item na Análise (foto de perfil não é item); quem corta por data ou conversa são os outros filtros.
    f = bs.Filtros(minimo=minimo, limite=bs.LIMITE_FILTRO, tipos=["imagem", "video"])
    extra = {"uso": USO, "conjunto": escolhidos}
    kw = {"usuario": usuario, "motivo": motivo, "ip": ip, "extra": extra}
    if sha:
        return [bs.buscar_foto(conn, motor, cfg, sha, s, f, nome=nome, **kw) for s in escolhidos]
    # O próprio rosto entra: o item de origem aparece no topo, com semelhança 1.
    return [bs.buscar_rosto(conn, cfg, r, f, excluir_proprio=False, **kw) for r in escolhidos]


def referencias(conn: sqlite3.Connection, ids: list[int]) -> dict:
    """O que o chip do filtro mostra de cada busca: a referência, o mínimo, quantos rostos achou, quem e quando."""
    itens, faltam = [], []
    for bid in ids:
        b = conn.execute(bs.COM_GRUPO + "WHERE b.id = ?", (bid,)).fetchone()
        if b is None:
            faltam.append(bid)
            continue
        p = json.loads(b["parametros"] or "{}")
        filtros = p.get("filtros") or {}
        n = b["n_resultados"] or 0
        itens.append(
            {
                "id": bid,
                "origem": b["origem"],
                "rosto_id": b["rosto_id"],
                "tem_recorte": bool(b["arquivo"] and (p.get("rosto_da_foto") or {}).get("recorte")),
                "minimo": filtros.get("minimo") or 0.0,
                "n_resultados": n,
                "cortado": bool(filtros.get("limite") and n >= filtros["limite"]),
                "descricao": bs.descricao(dict(b)),
                "usuario": b["usuario"],
                "criado_em": b["criado_em"],
            }
        )
    return {"itens": itens, "faltam": faltam}


def notas(conn: sqlite3.Connection, ou: list[int], e: list[int], itens: list[int] | None = None) -> dict[int, float]:
    """{item: semelhança} das buscas do filtro: o melhor par entre as de "ao menos um" (``ou``) e, nas de "todos"
    (``e``), o pior dos melhores. ``itens`` restringe o cálculo (só os da página)."""
    buscas = sorted({*ou, *e})
    if not buscas:
        return {}
    onde, p = "", list(buscas)
    if itens is not None:
        onde = " AND x.audio_id IN (SELECT value FROM json_each(?))"
        p.append(json.dumps(itens))
    melhor: dict[int, dict[int, float]] = {}
    for bid, audio, sim in conn.execute(
        f"SELECT b.id, x.audio_id, max(json_extract(j.value, '$.similaridade')) {SQL_ITENS_DO_ROSTO} "
        f"AND b.id IN ({','.join('?' * len(buscas))}){onde} GROUP BY b.id, x.audio_id",
        p,
    ):
        melhor.setdefault(audio, {})[bid] = sim
    out: dict[int, float] = {}
    for audio, por_busca in melhor.items():
        if any(b not in por_busca for b in e):
            continue  # "todos": falta um dos rostos neste item
        partes = [por_busca[b] for b in e]
        if ou:
            do_ou = [por_busca[b] for b in ou if b in por_busca]
            if not do_ou:
                continue
            partes.append(max(do_ou))
        out[audio] = min(partes)
    return out
