"""Fixtures com dados SINTÉTICOS (nenhum dado real de caso entra no repositório)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

# Modelos de resposta da API em modo estrito: campo fora do contrato vira erro (kinsight.api.respostas).
os.environ["KINSIGHT_CONTRATO_ESTRITO"] = "1"

from kinsight.db import now_iso
from tests.iped_sintetico import (  # noqa: F401 — CONTA_* são importados daqui pelos testes
    COMUM,
    CONTA_A,
    CONTA_B,
    CONTATO,
    gerar_csv,
    ingerir_csv,
    localizar_audios,
    nova_fonte,
)


@pytest.fixture(autouse=True, scope="session")
def _longe_dos_dados_reais(tmp_path_factory):
    """Teste que monta o app ou a CLI sem a fixture ``cfg`` lia o config.yaml da raiz do projeto e abria a
    instalação de verdade: uma mudança de versão do esquema migrava o banco em uso só por rodar os testes."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("KINSIGHT_CONFIG", str(tmp_path_factory.mktemp("sem_config") / "config.yaml"))
        yield


@pytest.fixture(autouse=True)
def _sem_liberar_ollama(monkeypatch):
    """Os testes não descarregam os modelos do Ollama real da máquina (o config de teste cai no padrão
    127.0.0.1:11434, e isso tirava da GPU o modelo de uma tarefa em execução)."""
    from kinsight.llm import provedores

    monkeypatch.setattr(provedores, "liberar_ollama", lambda cfg: 0)


@pytest.fixture
def dados(tmp_path: Path):
    return gerar_csv(tmp_path)


@pytest.fixture
def cfg(tmp_path: Path, monkeypatch):
    from kinsight import config

    (tmp_path / "config.yaml").write_text("caminhos:\n  dados: data\n", encoding="utf-8")
    monkeypatch.setenv("KINSIGHT_CONFIG", str(tmp_path / "config.yaml"))
    monkeypatch.delenv("KINSIGHT_CASO", raising=False)
    config.get_config.cache_clear()
    # já preenchido: a tarefa que o teste anterior deixou rodando não guarda aqui a configuração dela
    config.get_config()
    yield config.load_config(tmp_path / "config.yaml")
    config.get_config.cache_clear()


@pytest.fixture
def inst(cfg):
    from kinsight.casos import abrir_instancia

    c = abrir_instancia(cfg)
    yield c
    c.close()


@pytest.fixture
def caso(cfg, inst):
    from kinsight.casos import criar_caso

    return criar_caso(cfg, inst, "Caso Teste")


@pytest.fixture
def conn(caso):
    from kinsight.casos import abrir_caso

    c = abrir_caso(caso)
    yield c
    c.close()


@pytest.fixture
def banco(conn, dados):
    csv_path, audios = dados
    fid = nova_fonte(conn, csv_path)
    ingerir_csv(conn, csv_path, fonte_id=fid, timezone="America/Sao_Paulo", limiar_confianca=0.5, gap_sessao_min=60)
    localizar_audios(conn, audios, fonte_id=fid)
    return conn


# ─── Controle do admin: acervo com dependentes, helpers de comparação e cliente da API ──


def _foto(conn) -> dict:
    """Conteúdo de todas as tabelas do caso (exceto auditoria, que cresce a cada operação)."""
    from kinsight import controle as _controle

    out = {}
    for t in _controle._tabelas(conn):
        if t in ("auditoria",):
            continue
        cols = _controle._colunas(conn, t)
        if _controle._pk(conn, t) == ["rowid"]:
            cols = ["rowid", *cols]
        out[t] = sorted(
            tuple(r) for r in conn.execute(f'SELECT {", ".join(_controle._q(c) for c in cols)} FROM main."{t}"')
        )
    return out


def _fts(conn, termo: str) -> int:
    return conn.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH ?", (termo,)).fetchone()[0]


@pytest.fixture
def rico(banco):
    """Acervo sintético com dependentes em várias tabelas (cascata, SET NULL, BLOB)."""
    c = banco
    c.execute("INSERT INTO revisoes(audio_id, relevancia, usuario, atualizado_em) VALUES (1, 3, 'x', ?)", (now_iso(),))
    c.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (1, 'pix'), (2, 'pix')")
    c.execute(
        "INSERT INTO voz_vetores(audio_id, modelo, vetor, situacao, criado_em) VALUES (1, 'm', ?, 'ok', ?)",
        (bytes(range(16)), now_iso()),
    )
    c.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, herdado_de, criado_em) VALUES (2, 'w', 't', 1, ?)",
        (now_iso(),),
    )
    c.commit()
    return c


@pytest.fixture
def api(rico, cfg, inst, caso):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario
    from tests.usuarios import usuario

    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "analista", caso, "escrita")
    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, **{"X-Kinsight": "1"}})
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        yield c
