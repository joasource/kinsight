"""Entregas num disco que deixa gravar e nega o ``utime`` (drive do Windows no WSL montado com outro dono)."""

import os

import pytest

from kinsight import mover_caso
from kinsight.export.comum import copiar_arquivo, copiar_arvore


@pytest.fixture
def sem_utime(monkeypatch):
    def negar(*_a, **_k):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "utime", negar)


def test_copia_o_arquivo(tmp_path, sem_utime):
    origem = tmp_path / "a.jpg"
    origem.write_bytes(b"conteudo")
    copiar_arquivo(origem, tmp_path / "b.jpg")
    assert (tmp_path / "b.jpg").read_bytes() == b"conteudo"


def test_copia_a_arvore(tmp_path, sem_utime):
    (tmp_path / "de" / "sub").mkdir(parents=True)
    (tmp_path / "de" / "sub" / "x.js").write_bytes(b"x")
    copiar_arvore(tmp_path / "de", tmp_path / "para")
    assert (tmp_path / "para" / "sub" / "x.js").read_bytes() == b"x"


def test_mover_caso_copia_e_confere(tmp_path, sem_utime):
    origem = tmp_path / "a.bin"
    origem.write_bytes(b"conteudo")
    mover_caso._copiar_conferindo(origem, tmp_path / "b.bin", lambda _n: None)
    assert (tmp_path / "b.bin").read_bytes() == b"conteudo"


def test_erro_no_conteudo_continua_subindo(tmp_path):
    with pytest.raises(FileNotFoundError):
        copiar_arquivo(tmp_path / "nao-existe", tmp_path / "b")
