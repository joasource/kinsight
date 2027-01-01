"""Selo da rede (``rede_revisao``) e a rede guardada em disco: o selo vigia tudo o que a montagem lê."""

from __future__ import annotations

import re
import sqlite3

import pytest

from kinsight.db import audit, now_iso
from kinsight.query import Filtros
from kinsight.rede import disco, montagem, saida
from tests.test_rede import TZ, dois  # noqa: F401
from tests.test_rede_google import carta_de_texto, cruzado  # noqa: F401

# Ligadas por junção à esquerda numa chave única, sem coluna usada: não mudam o resultado.
SEM_EFEITO = {"llm_itens": {"", "audio_id"}, "revisoes": {"", "audio_id"}}


def _vigiadas(conn) -> dict[str, set[str] | None]:
    """tabela → colunas cuja alteração muda o selo (None: todas)."""
    saida_: dict[str, set[str] | None] = {}
    for nome, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND name GLOB 'selo_*'"):
        if not nome.endswith("_au"):
            continue
        tabela = re.search(r"\bON (\w+)", sql).group(1)
        colunas = re.search(r"AFTER UPDATE OF (.+?) ON ", sql)
        saida_[tabela] = {c.strip() for c in colunas.group(1).split(",")} if colunas else None
        for sufixo in ("ai", "ad"):
            assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (f"selo_{tabela}_{sufixo}",)).fetchone()
    return saida_


def _lido(conn, filtros) -> dict[str, set[str]]:
    lido: dict[str, set[str]] = {}

    def ver(acao, tabela, coluna, banco, origem):
        if acao == sqlite3.SQLITE_READ and tabela and not tabela.startswith(("sqlite_", "json_")):
            lido.setdefault(tabela, set()).add(coluna or "")
        return sqlite3.SQLITE_OK

    conn.set_authorizer(ver)
    try:
        for f in filtros:
            montagem._construir(conn, TZ, f, 3, (), ())
    finally:
        conn.set_authorizer(None)
    return lido


TODOS_DO_SELO = Filtros(
    contas=[1], conversas=[1], fontes=[1], tipos_conversa=["grupo"], tipos_item=["texto"],
    de="2000-01-01", ate="2100-01-01", identificadores_so_texto=True,
)  # fmt: skip


@pytest.mark.parametrize("fixture", ["dois", "cruzado"])
def test_o_selo_vigia_tudo_o_que_a_montagem_le(request, fixture, conn):
    request.getfixturevalue(fixture)
    assert {
        "contas", "conversas", "fontes", "tipos_conversa", "tipos_item", "de", "ate", "identificadores_so_texto"
    } == montagem.FILTROS_DO_SELO  # fmt: skip
    vigiadas = _vigiadas(conn)
    for tabela, colunas in _lido(conn, [Filtros(), TODOS_DO_SELO]).items():
        if tabela == "rede_revisao" or colunas <= SEM_EFEITO.get(tabela, set()):
            continue
        assert tabela in vigiadas, f"a rede lê {tabela} e não há gatilho do selo"
        if vigiadas[tabela] is not None:
            assert colunas - {""} <= vigiadas[tabela], (tabela, colunas - vigiadas[tabela])


def _selo(conn):
    return conn.execute("SELECT selo FROM rede_revisao").fetchone()[0]


def test_o_selo_muda_com_o_conteudo_e_nao_com_o_que_a_rede_ignora(dois):  # noqa: F811
    conn = dois
    antes = _selo(conn)
    audit(conn, "x", "abrir_anexo")
    conn.execute("UPDATE audios SET transcricao = 'outra' WHERE id = 1")
    conn.execute(
        "INSERT INTO revisoes(audio_id, relevancia, usuario, atualizado_em) VALUES (1, 3, 'x', ?)", (now_iso(),)
    )
    conn.commit()
    assert _selo(conn) == antes
    for sql in (
        "UPDATE audios SET texto = 'mudou' WHERE id = 1",
        "UPDATE conversas SET nome = 'outro' WHERE id = 1",
        "DELETE FROM audios WHERE id = 1",
    ):
        antes = _selo(conn)
        conn.execute(sql)
        conn.commit()
        assert _selo(conn) != antes, sql


@pytest.fixture
def contadas(monkeypatch):
    chamadas = []
    original = montagem._construir
    monkeypatch.setattr(montagem, "_construir", lambda *a: chamadas.append(1) or original(*a))
    monkeypatch.setattr(montagem, "_cache", type(montagem._cache)())
    monkeypatch.setattr(disco, "_versao_do_codigo", lambda: "teste")
    return chamadas


def test_rede_guardada_volta_sem_montar_ate_o_selo_mudar(dois, contadas, cfg):  # noqa: F811
    conn = dois
    primeira = saida.rede_compactada(conn, TZ)
    (arquivo,) = (cfg.dir_dados / "cache_rede").glob("*/*.rede")
    assert arquivo.stat().st_mode & 0o077 == 0
    montagem._cache.clear()  # como depois de reiniciar o servidor
    audit(conn, "x", "abrir_anexo")
    assert saida.rede_compactada(conn, TZ) == primeira and len(contadas) == 1
    r = montagem._montar(conn, TZ, None, 3)
    assert r.ident.no("5511900000000@s.whatsapp.net", "whatsapp")  # a lida do disco continua usável
    conn.execute("UPDATE audios SET texto = 'mudou' WHERE tipo = 'texto'")
    conn.commit()
    saida.rede_compactada(conn, TZ)
    assert len(contadas) == 2
    assert list((cfg.dir_dados / "cache_rede").glob("*/*.rede")) != [arquivo] and not arquivo.exists()
    disco.apagar(conn.execute("PRAGMA database_list").fetchone()[2])
    assert not list((cfg.dir_dados / "cache_rede").glob("*/*.rede"))


def test_arquivo_estragado_monta_de_novo(dois, contadas, cfg):  # noqa: F811
    saida.rede_compactada(dois, TZ)
    (arquivo,) = (cfg.dir_dados / "cache_rede").glob("*/*.rede")
    arquivo.write_bytes(b"lixo")
    montagem._cache.clear()
    assert saida.rede_compactada(dois, TZ) and len(contadas) == 2


def test_filtro_que_le_outras_tabelas_nao_usa_o_selo(dois, contadas, cfg):  # noqa: F811
    saida.rede_compactada(dois, TZ, Filtros(relevancia_min=1))
    assert not list((cfg.dir_dados / "cache_rede").glob("*/*.rede"))
    dois.execute(
        "INSERT INTO revisoes(audio_id, relevancia, usuario, atualizado_em) VALUES (2, 3, 'x', ?)", (now_iso(),)
    )
    dois.commit()
    saida.rede_compactada(dois, TZ, Filtros(relevancia_min=1))
    assert len(contadas) == 2
