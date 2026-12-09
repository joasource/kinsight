"""Fontes ativas no caso: o analista escolhe quais fontes (aparelhos, extrações) o caso considera.

Deixar uma fonte **fora do caso** não apaga nada — os itens, as mídias, as análises e as decisões continuam no
banco, e trazê-la de volta deixa tudo como era. Enquanto ela está fora:

- telas, contagens, filtros, painel, coleções, rede, cruzamento e relatórios só consideram as fontes ativas
  (``kinsight.query.ativa`` e ``Filtros``; escolher a fonte pelo filtro ``fontes`` ainda mostra os itens dela);
- as duplicatas são remarcadas: a mensagem que a fonte fora registrava primeiro passa a ter como principal a
  cópia de uma fonte ativa (``kinsight.ingest.duplicatas``), e as conversas ligadas só ligam fontes ativas;
- os nomes do aparelho (``nomes_fonte``) e as ocorrências repetidas são recalculados sem ela;
- o que a IA já gerou não é refeito: o dossiê cujo material mudou aparece desatualizado (refazer pela central
  de processamento), e fatos, fios e temas de itens dela deixam de aparecer;
- o relatório sai só com as fontes ativas, sem mencionar a que ficou de fora.

É uma escolha de análise: não pede motivo nem vai para a auditoria.
"""

from __future__ import annotations

import sqlite3

from kinsight.db import now_iso, transaction


class ErroFontes(ValueError):
    pass


def fora(conn: sqlite3.Connection) -> list[int]:
    """Ids das fontes deixadas fora do caso."""
    return [r[0] for r in conn.execute("SELECT id FROM fontes WHERE fora_em IS NOT NULL ORDER BY id")]


def situacao(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT id, tipo, rotulo, fora_em FROM fontes ORDER BY id")]


def recalcular(conn: sqlite3.Connection) -> dict:
    """Refaz o que depende das fontes ativas (sem IA). Não abre transação."""
    from kinsight.ingest.duplicatas import marcar_duplicatas
    from kinsight.nomes import atualizar_nomes

    r = marcar_duplicatas(conn)  # também recalcula as ocorrências repetidas
    nomes = atualizar_nomes(conn)
    return {
        "conversas_ligadas": r.conversas_ligadas,
        "duplicatas": r.por_uid + r.por_sha + r.por_horario,
        "do_analista": r.do_analista,
        "nomes": nomes,
    }


def _dossies_afetados(conn: sqlite3.Connection, fonte_id: int) -> int:
    """Dossiês gerados com itens desta fonte (ficam desatualizados quando ela sai ou volta)."""
    return conn.execute(
        """
        SELECT count(DISTINCT d.conversa_id) FROM dossies d JOIN audios a ON a.conversa_id = d.conversa_id
        JOIN llm_itens l ON l.audio_id = a.id WHERE a.fonte_id = ?""",
        (fonte_id,),
    ).fetchone()[0]


def definir(conn: sqlite3.Connection, fonte_id: int, ativa: bool, *, usuario: str | None = None) -> dict:
    """Põe a fonte fora do caso (``ativa=False``) ou de volta. Devolve o que foi recalculado."""
    f = conn.execute("SELECT id, fora_em FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
    if f is None:
        raise KeyError("Fonte não encontrada.")
    if ativa == (f["fora_em"] is None):
        raise ErroFontes("A fonte já está " + ("no caso." if ativa else "fora do caso."))
    if not ativa and conn.execute("SELECT count(*) FROM fontes WHERE fora_em IS NULL").fetchone()[0] <= 1:
        raise ErroFontes("O caso precisa de pelo menos uma fonte ativa.")
    with transaction(conn):
        if ativa:
            conn.execute(
                "UPDATE fontes SET fora_em = NULL, fora_por = NULL, fora_motivo = NULL WHERE id = ?", (fonte_id,)
            )
        else:
            conn.execute(
                "UPDATE fontes SET fora_em = ?, fora_por = ?, fora_motivo = NULL WHERE id = ?",
                (now_iso(), usuario, fonte_id),
            )
        res = recalcular(conn)
    res |= {
        "fonte_id": fonte_id,
        "ativa": ativa,
        "dossies_afetados": _dossies_afetados(conn, fonte_id),
        "itens": conn.execute("SELECT count(*) FROM audios WHERE fonte_id = ?", (fonte_id,)).fetchone()[0],
    }
    return res
