"""Linha de comando do pacote de markdown: prévia, geração, listagem e modelos salvos (dados sintéticos)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from kinsight.cli import app

run = CliRunner()


def _ok(*args: str):
    r = run.invoke(app, list(args), env={"COLUMNS": "250"})
    assert r.exit_code == 0, f"{args}: {r.output}\n{r.exception!r}"
    return r


def _falha(*args: str):
    r = run.invoke(app, list(args), env={"COLUMNS": "250"})
    assert r.exit_code != 0, f"{args}: {r.output}"
    return r


def test_previa_e_listas(banco):
    assert json.loads(_ok("markdown", "previa", "--json").stdout)["itens"] >= 1
    assert json.loads(_ok("markdown", "previa", "--tipo", "audio", "--sem-encaminhadas", "--json").stdout)["itens"] >= 0
    _ok("markdown", "previa")
    _ok("markdown", "listar")
    assert json.loads(_ok("markdown", "listar", "--json").stdout) == []
    assert "Nenhum modelo" in _ok("markdown", "modelos").output
    assert "autorização" in _falha("markdown", "gerar", "--destino", "ia_externa").output
    assert _falha("markdown", "previa", "--tipo", "foguete").exit_code != 0


def test_gerar_salva_modelo_e_reaproveita(banco, caso):
    r = _ok("markdown", "gerar", "--tipo", "audio", "--conteudo", "transcricao", "--salvar-modelo", "Só áudios")
    assert "Modelo salvo" in r.output and "SHA-256 do manifesto" in r.output
    lista = json.loads(_ok("markdown", "listar", "--json").stdout)
    assert len(lista) == 1 and Path(caso.dir_exports, lista[0]["nome"], "manifesto.json").is_file()
    modelos = json.loads(_ok("markdown", "modelos", "--json").stdout)
    assert modelos[0]["nome"] == "Só áudios" and modelos[0]["parametros"]["tipos_item"] == ["audio"]
    # o modelo vale na prévia e a opção da linha de comando vence
    assert json.loads(_ok("markdown", "previa", "--modelo", "Só áudios", "--json").stdout)["itens_por_tipo"]
    com_sem_limite = _ok("markdown", "previa", "--modelo", "Só áudios", "--max-tokens", "0", "--json")
    assert json.loads(com_sem_limite.stdout)["arquivos"] >= 3
    _falha("markdown", "previa", "--modelo", "Nao existe")
    assert "apagado" in _ok("markdown", "modelos", "--apagar", "Só áudios").output
    _falha("markdown", "modelos", "--apagar", "Só áudios")
