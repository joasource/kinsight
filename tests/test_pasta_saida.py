"""Pasta de saída do caso: relatórios, pacotes do leitor, exportações e pacotes do caso onde o usuário escolher."""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from kinsight.auth import criar_usuario
from kinsight.casos import ConfigCaso, abrir_caso, conferir_pasta_saida, ler_config, pasta_saida, salvar_config
from kinsight.export import achar_em, listar_em
from tests.test_pacote_caso import _empacotar, _importar, _rodar
from tests.test_portatil import visualizador  # noqa: F401  (o visualizador compilado não existe no job Python)
from tests.usuarios import usuario

H = {"X-Kinsight": "1"}


def _relatorio_falso(base: Path, nome: str) -> None:
    p = base / nome
    p.mkdir(parents=True)
    (p / "manifesto.json").write_text(json.dumps({"gerado_em": "2026-10-01T10:00:00Z", "arquivos": []}))
    (p / "relatorio.docx").write_bytes(b"docx")


def _definir(conn, pasta: Path | None) -> None:
    salvar_config(conn, ler_config(conn).model_copy(update={"pasta_saida": str(pasta) if pasta else None}))


def test_validacao():
    assert ConfigCaso(nome="x", pasta_saida="  ").pasta_saida is None
    assert ConfigCaso(nome="x", pasta_saida="/a/b/../c/").pasta_saida == "/a/c"
    with pytest.raises(ValueError, match="absoluto"):
        ConfigCaso(nome="x", pasta_saida="saidas/caso")


def test_conferir_cria_e_recusa_sem_permissao(tmp_path):
    conferir_pasta_saida(str(tmp_path / "nova" / "funda"))
    assert (tmp_path / "nova" / "funda").is_dir()
    trancada = tmp_path / "trancada"
    trancada.mkdir()
    trancada.chmod(0o500)
    try:
        if os.access(trancada, os.W_OK):
            pytest.skip("rodando como root")
        with pytest.raises(ValueError, match="permissão"):
            conferir_pasta_saida(str(trancada))
    finally:
        trancada.chmod(0o700)


def test_listar_e_achar_nas_duas_pastas(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _relatorio_falso(a, "relatorio-20261001-100000")
    _relatorio_falso(b, "relatorio-20260930-100000")
    _relatorio_falso(b, "relatorio-20261001-100000")  # mesmo nome: vale o da pasta atual
    from kinsight.export import relatorio as rel

    itens = listar_em([a, b], rel.listar)
    assert [i["nome"] for i in itens] == ["relatorio-20261001-100000", "relatorio-20260930-100000"]
    assert achar_em([a, b], lambda x: rel.arquivo(x, "relatorio-20260930-100000", "relatorio.docx")).parent.parent == b
    with pytest.raises(KeyError):
        achar_em([a, b], lambda x: rel.arquivo(x, "relatorio-20200101-000000", "relatorio.docx"))


def test_exportacao_vai_para_a_pasta_escolhida(cfg, inst, caso, banco, tmp_path):
    saida = tmp_path / "saidas" / "caso"
    _definir(banco, saida)
    assert pasta_saida(caso, ler_config(banco)) == saida
    t = _rodar(cfg, inst, caso, banco, "exportar", {})
    assert t["estado"] == "concluida", t["erro"]
    assert Path(t["resultado"]["destino"]).parent == saida
    assert not (caso.pasta / "exports").exists()


def test_pasta_destino_da_geracao_vale_so_para_ela(cfg, inst, caso, rico, visualizador, tmp_path):  # noqa: F811
    escolhida = tmp_path / "pendrive" / "entrega"
    conversa = rico.execute("SELECT id FROM conversas ORDER BY id LIMIT 1").fetchone()[0]
    for operacao in ("portatil", "leitor"):
        t = _rodar(cfg, inst, caso, rico, operacao, {"pasta_destino": str(escolhida), "conversas": [conversa]})
        assert t["estado"] == "concluida", t["erro"]
        assert Path(t["resultado"]["pasta"]).parent == escolhida
    assert escolhida.is_dir()
    # sem escolha: a pasta de saída do caso (aqui, exports/)
    t = _rodar(cfg, inst, caso, rico, "portatil", {})
    assert Path(t["resultado"]["pasta"]).parent == caso.dir_exports
    # caminho relativo é recusado antes de começar
    with pytest.raises(ValueError, match="absoluto"):
        _rodar(cfg, inst, caso, rico, "portatil", {"pasta_destino": "relativa/x"})


@pytest.fixture
def client(banco, cfg, inst, caso):
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "analista", caso, "escrita")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        yield c


def test_api_configura_e_lista_pasta_nova_e_antiga(client, caso, tmp_path):
    assert (
        client.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers=H).status_code
        == 200
    )
    r = client.put("/api/caso/config", json={"pasta_saida": "relativa/x"}, headers=H)
    assert r.status_code == 400 and "absoluto" in r.text
    _relatorio_falso(caso.dir_exports, "relatorio-20260930-090000")  # gerado antes, na pasta padrão
    saida = tmp_path / "saida-escolhida"
    r = client.put("/api/caso/config", json={"pasta_saida": str(saida)}, headers=H)
    assert r.status_code == 200, r.text
    assert saida.is_dir() and client.get("/api/caso").json()["config"]["pasta_saida"] == str(saida)
    _relatorio_falso(saida, "relatorio-20261001-090000")
    nomes = [i["nome"] for i in client.get("/api/sintese/relatorios").json()["itens"]]
    assert nomes == ["relatorio-20261001-090000", "relatorio-20260930-090000"]
    for nome in nomes:
        assert client.get(f"/api/sintese/relatorios/{nome}/relatorio.docx").content == b"docx"
    # analista (escrita) não muda a configuração do caso
    client.post("/api/auth/logout", headers=H)
    client.post("/api/auth/login", json={"login": "analista", "senha": "senha-forte-123"}, headers=H)
    assert client.put("/api/caso/config", json={"pasta_saida": None}, headers=H).status_code == 403


def test_pacote_do_caso_leva_a_pasta_escolhida_e_destino_limpa(cfg, inst, caso, banco, tmp_path):
    saida = tmp_path / "saida-do-caso"
    _relatorio_falso(saida, "relatorio-20261001-120000")
    _definir(banco, saida)
    r = _empacotar(cfg, inst, caso, banco)
    assert Path(r["arquivo"]).parent == saida / "pacotes-caso"
    with zipfile.ZipFile(r["arquivo"]) as z:
        nomes = z.namelist()
    assert "caso/exports/relatorio-20261001-120000/relatorio.docx" in nomes
    assert not any("pacotes-caso" in n for n in nomes)
    (tmp_path / "outra").mkdir()
    novo, t = _importar(cfg, inst, r["arquivo"], pasta_mae=tmp_path / "outra")
    assert t["estado"] == "concluida", t["erro"]
    c = abrir_caso(novo)
    try:
        assert ler_config(c).pasta_saida is None
        assert (novo.dir_exports / "relatorio-20261001-120000" / "relatorio.docx").is_file()
    finally:
        c.close()
