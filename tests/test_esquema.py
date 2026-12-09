"""Esquema do banco do caso: chaves estrangeiras com índice."""

from __future__ import annotations

from kinsight.db import SCHEMA_VERSION, init_db

# Tabelas grandes ou apagadas em lote (remover fonte ou conversa, reimportar, refazer rostos). A cada linha apagada
# nelas o SQLite procura as dependentes em cada filha; sem índice na coluna da filha, varre a filha inteira.
GRANDES = {"audios", "anexos", "conversas", "contas", "analise_blocos", "rostos"}


def _sem_indice(conn) -> list[str]:
    """Chaves estrangeiras para as tabelas grandes cuja busca pelas dependentes não usa índice (plano do SQLite)."""
    tabelas = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    assert set(tabelas) >= GRANDES
    out = []
    for t in tabelas:
        for fk in conn.execute(f'PRAGMA foreign_key_list("{t}")').fetchall():
            if fk[2] not in GRANDES:
                continue
            plano = conn.execute(f'EXPLAIN QUERY PLAN SELECT 1 FROM "{t}" WHERE "{fk[3]}" = ?', (1,)).fetchall()
            if not any(r[3].startswith("SEARCH") for r in plano):
                out.append(f"{t}.{fk[3]} → {fk[2]}")
    return out


def test_chaves_estrangeiras_para_tabelas_grandes_tem_indice(conn):
    assert _sem_indice(conn) == []


def test_migracao_v29_cria_os_indices(banco):
    for (nome,) in banco.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL").fetchall():
        banco.execute(f'DROP INDEX "{nome}"')
    banco.execute("PRAGMA user_version = 28")
    banco.commit()
    assert _sem_indice(banco)
    init_db(banco)
    assert banco.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION >= 29
    assert _sem_indice(banco) == []
