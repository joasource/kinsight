"""Versão com commit (kinsight.versao) e lançamento de versões (scripts/lancar.py)."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from datetime import date
from pathlib import Path

import pytest

from kinsight import __version__, versao

_spec = importlib.util.spec_from_file_location("lancar", Path(__file__).resolve().parents[1] / "scripts" / "lancar.py")
lancar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lancar)

CHANGELOG = """# Histórico de versões

## Não lançado

### Novidades

- Coisa nova.

## 0.2.0 — 2026-10-03

- Primeira.
"""


def _git(raiz: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", "-c", "user.name=Teste", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null", *args],
        cwd=raiz,
        capture_output=True,
        text=True,
        check=True,
    )
    return r.stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Repositório mínimo com a estrutura do kinsight, na main, com um commit."""
    raiz = tmp_path / "repo"
    (raiz / "src" / "kinsight").mkdir(parents=True)
    (raiz / "web").mkdir()
    (raiz / "src" / "kinsight" / "__init__.py").write_text('__version__ = "0.2.0"  # semver\n', encoding="utf-8")
    (raiz / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    (raiz / "web" / "package.json").write_text('{\n  "name": "w",\n  "version": "0.2.0",\n  "deps": {}\n}\n')
    (raiz / "web" / "package-lock.json").write_text(
        '{\n  "version": "0.2.0",\n  "packages": {\n    "": {\n      "version": "0.2.0"\n    },\n'
        '    "node_modules/x": {\n      "version": "9.9.9"\n    }\n  }\n}\n'
    )
    _git(raiz, "init", "-q", "-b", "main")
    _git(raiz, "add", "-A")
    _git(raiz, "commit", "-q", "-m", "inicial")
    # O commit do lançamento usa o git do usuário: identidade só deste repositório de teste.
    _git(raiz, "config", "user.name", "Teste")
    _git(raiz, "config", "user.email", "t@t")
    _git(raiz, "config", "core.hooksPath", "/dev/null")
    return raiz


# ─── kinsight.versao ─────────────────────────────────────────────────────────


def test_versao_completa_tem_numero_e_commit():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    assert versao.COMMIT is None or re.fullmatch(r"[0-9a-f]{7}(\+modificado)?", versao.COMMIT)
    completa = versao.VERSAO_COMPLETA
    assert completa == (f"{__version__} ({versao.COMMIT})" if versao.COMMIT else __version__)
    assert versao.CREDITO.startswith(f"kinsight {versao.VERSAO_COMPLETA} · desenvolvido por")


def test_commit_marca_modificado_so_com_mudanca_em_src(repo, monkeypatch):
    monkeypatch.setattr(versao, "_PACOTE", (repo / "src" / "kinsight").resolve())
    sha = _git(repo, "rev-parse", "--short=7", "HEAD")
    assert versao.commit() == sha
    (repo / "CHANGELOG.md").write_text("mudou fora de src\n")
    assert versao.commit() == sha
    (repo / "src" / "kinsight" / "novo.py").write_text("x = 1\n")
    assert versao.commit() == f"{sha}+modificado"


def test_sem_repositorio_fica_so_o_numero(tmp_path, monkeypatch):
    pacote = tmp_path / "site-packages" / "kinsight"
    pacote.mkdir(parents=True)
    monkeypatch.setattr(versao, "_PACOTE", pacote)
    assert versao.commit() is None


# ─── scripts/lancar.py ───────────────────────────────────────────────────────


def test_mover_nao_lancado():
    novo = lancar.mover_nao_lancado(CHANGELOG, "0.3.0", date(2026, 10, 4))
    assert "## Não lançado\n\n## 0.3.0 — 2026-10-04\n\n### Novidades\n\n- Coisa nova.\n\n## 0.2.0" in novo
    with pytest.raises(lancar.Recusa, match="Nada em"):
        lancar.mover_nao_lancado(novo, "0.4.0", date(2026, 10, 5))


def test_lancar_atualiza_tudo_e_cria_a_tag(repo):
    lancar.lancar(repo, "0.3.0", testes=False, push=False, hoje=date(2026, 10, 4))
    assert lancar.versao_atual(repo) == "0.3.0"
    assert "# semver" in (repo / "src" / "kinsight" / "__init__.py").read_text()  # comentário preservado
    assert json.loads((repo / "web" / "package.json").read_text())["version"] == "0.3.0"
    lock = json.loads((repo / "web" / "package-lock.json").read_text())
    assert lock["version"] == lock["packages"][""]["version"] == "0.3.0"
    assert lock["packages"]["node_modules/x"]["version"] == "9.9.9"  # dependências intactas
    assert "## 0.3.0 — 2026-10-04" in (repo / "CHANGELOG.md").read_text()
    assert _git(repo, "log", "-1", "--format=%s") == "Versão 0.3.0"
    assert _git(repo, "describe", "--tags", "--exact-match") == "v0.3.0"
    assert _git(repo, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    ("preparo", "versao_nova", "motivo"),
    [
        (None, "0.2.0", "maior que a atual"),
        (None, "0.1.9", "maior que a atual"),
        (None, "1.0", "inválida"),
        ("sujo", "0.3.0", "não commitadas"),
        ("branch", "0.3.0", "branch main"),
    ],
)
def test_lancar_recusa(repo, preparo, versao_nova, motivo):
    if preparo == "sujo":
        (repo / "src" / "kinsight" / "x.py").write_text("")
    elif preparo == "branch":
        _git(repo, "checkout", "-q", "-b", "outra")
    antes = _git(repo, "rev-parse", "HEAD")
    with pytest.raises(lancar.Recusa, match=motivo):
        lancar.lancar(repo, versao_nova, testes=False, push=False)
    assert _git(repo, "rev-parse", "HEAD") == antes and lancar.versao_atual(repo) == "0.2.0"
