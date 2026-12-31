"""O que o analista decidiu: chaves ignoradas na instalação e, por par de casos, confirmadas ou descartadas."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping

from kinsight.casos import CasoErro
from kinsight.db import audit, now_iso
from kinsight.entre_casos import auditoria, elegiveis
from kinsight.entre_casos.chaves import exibir, uma_chave

DECISOES = ("confirmado", "descartado")


def ignorados(inst: sqlite3.Connection) -> list[dict]:
    linhas = inst.execute("SELECT tipo, chave, motivo, criado_por, criado_em FROM cruz_ignorados ORDER BY tipo, chave")
    return [dict(r) | {"exibir": exibir(r["tipo"], r["chave"])} for r in linhas]


def chaves_ignoradas(inst: sqlite3.Connection) -> set[tuple[str, str]]:
    return {(r[0], r[1]) for r in inst.execute("SELECT tipo, chave FROM cruz_ignorados")}


def ignorar(inst: sqlite3.Connection, texto: str, motivo: str, usuario: str, ip: str | None = None) -> dict:
    tipo, chave = uma_chave(texto)
    if not (motivo := (motivo or "").strip()):
        raise ValueError("Informe o motivo.")
    inst.execute(
        "INSERT INTO cruz_ignorados(tipo, chave, motivo, criado_por, criado_em) VALUES (?,?,?,?,?) "
        "ON CONFLICT(tipo, chave) DO UPDATE SET motivo = excluded.motivo, criado_por = excluded.criado_por, "
        "criado_em = excluded.criado_em",
        (tipo, chave, motivo, usuario, now_iso()),
    )
    audit(inst, usuario, "entre_casos_ignorar", f"{tipo}:{chave}", json.dumps({"motivo": motivo}), ip)
    return {"tipo": tipo, "chave": chave}


def deixar_de_ignorar(inst: sqlite3.Connection, texto: str, usuario: str, ip: str | None = None) -> None:
    tipo, chave = uma_chave(texto)
    if not inst.execute("DELETE FROM cruz_ignorados WHERE tipo = ? AND chave = ?", (tipo, chave)).rowcount:
        raise LookupError("A chave não está na lista de ignorados.")
    audit(inst, usuario, "entre_casos_deixar_de_ignorar", f"{tipo}:{chave}", None, ip)


def decisoes_entre(inst: sqlite3.Connection, ids: list[int]) -> dict[tuple[int, int, str, str], tuple]:
    """``(caso_a, caso_b, tipo, chave) → (decisão, nota)``, com ``caso_a < caso_b``, só dos casos dados."""
    marcas = ",".join("?" * len(ids))
    linhas = inst.execute(
        f"SELECT caso_a, caso_b, tipo, chave, decisao, nota FROM cruz_decisoes WHERE caso_a IN ({marcas}) "
        f"AND caso_b IN ({marcas}) ORDER BY caso_a, caso_b, tipo, chave",
        (*ids, *ids),
    )
    return {tuple(r)[:4]: tuple(r)[4:] for r in linhas}


def descartados(inst: sqlite3.Connection, usuario: Mapping) -> list[dict]:
    """O que foi descartado entre os casos que o usuário acessa, do mais recente para o mais antigo. Lê só a instância:
    aparece mesmo com o disco de um caso desligado. Par com um caso sem acesso fica de fora, sem aviso."""
    casos = {c.id: (c, nivel) for c, nivel in elegiveis.casos_visiveis(inst, usuario)}
    linhas = inst.execute(
        "SELECT caso_a, caso_b, tipo, chave, nota, decidido_por, decidido_em FROM cruz_decisoes "
        "WHERE decisao = 'descartado' ORDER BY decidido_em DESC, tipo, chave, caso_a, caso_b"
    )
    saida = []
    for r in linhas:
        if r["caso_a"] not in casos or r["caso_b"] not in casos:
            continue
        par = sorted((casos[r["caso_a"]], casos[r["caso_b"]]), key=lambda x: x[0].slug)
        saida.append(
            {k: r[k] for k in ("tipo", "chave", "nota", "decidido_por", "decidido_em")}
            | {
                "exibir": exibir(r["tipo"], r["chave"]),
                "casos": [{"slug": c.slug, "nome": c.nome} for c, _ in par],
                "pode_desfazer": all(nivel == "escrita" for _, nivel in par),
            }
        )
    return saida


def decidir(
    inst: sqlite3.Connection,
    usuario: Mapping,
    slugs: list[str],
    texto: str,
    decisao: str | None,
    nota: str | None = None,
    *,
    ip: str | None = None,
) -> None:
    """Confirma ou descarta a chave entre dois casos; ``decisao=None`` desfaz. Exige escrita nos dois."""
    if len(set(slugs)) != 2:
        raise ValueError("A decisão vale para dois casos diferentes.")
    if decisao is not None and decisao not in DECISOES:
        raise ValueError(f"Decisão inválida: {decisao}.")
    visiveis = elegiveis.casos_visiveis(inst, usuario, slugs)
    if any(nivel != "escrita" for _, nivel in visiveis):
        raise PermissionError("A decisão exige acesso de escrita nos dois casos.")
    tipo, chave = uma_chave(texto)
    casos = sorted((c for c, _ in visiveis), key=lambda c: c.id)
    par = (casos[0].id, casos[1].id, tipo, chave)
    onde = "caso_a = ? AND caso_b = ? AND tipo = ? AND chave = ?"
    if decisao is None:
        if not inst.execute(f"SELECT 1 FROM cruz_decisoes WHERE {onde}", par).fetchone():
            raise LookupError("Não há decisão registrada para esta chave entre os dois casos.")
    else:
        # sem isto, um valor digitado iria parar na auditoria de um caso em que ele não existe
        with elegiveis.participantes(inst, usuario, slugs) as (dentro, _):
            sql = "SELECT 1 FROM cruz_chaves WHERE tipo = ? AND chave = ?"
            if len(dentro) != 2 or not all(s.conn.execute(sql, (tipo, chave)).fetchone() for s in dentro):
                raise CasoErro("A chave não está no cruzamento destes dois casos.")
    detalhes = {"chave": f"{tipo}:{chave}", "decisao": decisao}
    # A auditoria dos casos vem antes de escrever na instância: caso ocupado não pode segurar a trava de escrita dela,
    # e sem registro nada muda. A nota fica só na instância: pode falar do outro caso.
    auditoria.registrar(
        inst,
        usuario["login"],
        "entre_casos_decisao",
        [(c, detalhes) for c in casos],
        detalhes | {"nota": nota},
        ip=ip,
    )
    if decisao is None:
        inst.execute(f"DELETE FROM cruz_decisoes WHERE {onde}", par)
    else:
        inst.execute(
            "INSERT INTO cruz_decisoes(caso_a, caso_b, tipo, chave, decisao, nota, decidido_por, decidido_em) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(caso_a, caso_b, tipo, chave) DO UPDATE SET "
            "decisao = excluded.decisao, nota = excluded.nota, decidido_por = excluded.decidido_por, "
            "decidido_em = excluded.decidido_em",
            (*par, decisao, nota, usuario["login"], now_iso()),
        )
    inst.commit()
