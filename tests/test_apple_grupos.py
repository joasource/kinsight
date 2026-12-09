"""Fotos e backup: importar depois, de outra pasta, e mover os zips."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections import namedtuple

import pytest

from kinsight import tarefas
from kinsight.anexos_io import abrir_anexo
from kinsight.casos import ler_config
from kinsight.tarefas.base import operacao
from tests.apple_sintetico import ALVO, gerar_fotos, gerar_retorno


def _rodar(cfg, inst, caso, conn, nome="importar_apple", **params):
    t = tarefas.criar(inst, caso, conn, nome, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


def _previa(conn, nome, **params):
    op = operacao(nome)
    return op.prever(op.Params(**params), conn, ler_config(conn, "x"))


def _zips(conn):
    return conn.execute(
        "SELECT * FROM fonte_arquivos WHERE categoria = 'CLOUDPHOTOLIBRARY' ORDER BY zip_nome"
    ).fetchall()


def _grupo(conn, g="fotos"):
    return json.loads(conn.execute("SELECT parametros FROM fontes").fetchone()[0])["grupos"][g]


def _n_fotos(conn):
    return conn.execute("SELECT count(*) FROM audios WHERE app = 'fotos_icloud'").fetchone()[0]


def _bytes_dos_anexos(conn):
    ids = [r[0] for r in conn.execute("SELECT id FROM anexos WHERE contentor_id IS NOT NULL ORDER BY id")]
    saida = []
    for i in ids:
        with abrir_anexo(conn, i) as f:
            saida.append(hashlib.sha256(f.read()).hexdigest())
    return saida


@pytest.fixture
def depois(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_fotos(pasta)
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta), fotos="depois")
    assert t["estado"] == "concluida", t
    return pasta


def test_depois_cadastra_sem_hash_e_sem_itens(cfg, inst, caso, conn, depois):
    zips = _zips(conn)
    assert len(zips) == 2 and all(z["sha256"] is None and z["tamanho"] for z in zips)
    assert _n_fotos(conn) == 0 and _grupo(conn)["estado"] == "depois" and _grupo(conn)["zips"] == 2
    assert conn.execute("SELECT sha256 FROM fontes").fetchone()[0]  # manifesto dos conferidos
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")  # "depois" não é lido nem por quem lê tudo
    assert t["estado"] == "concluida" and _n_fotos(conn) == 0 and not t["resultado"]["fontes"][0]["itens"]["recusados"]


def test_previa_nao_conta_o_adiado(conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_fotos(pasta)
    r = _previa(conn, "importar_apple", pasta=str(pasta), fotos="depois")
    g = {x["grupo"]: x for x in r["alvos"][0]["grupos"]}
    assert g["fotos"]["zips"] == 2 and g["fotos"]["escolha"] == "depois"
    assert r["estimativa"]["bytes_a_ler"] == r["tamanho"] - g["fotos"]["tamanho"]


def test_importar_depois_de_outra_pasta(cfg, inst, caso, conn, depois, tmp_path):
    outra = tmp_path / "hd"
    outra.mkdir()
    for z in list(depois.glob("*CLOUDPHOTOLIBRARY*")):
        shutil.move(z, outra / z.name)
    fonte = conn.execute("SELECT id FROM fontes").fetchone()[0]
    vazia = _previa(conn, "importar_grupo_apple", fonte_id=fonte, grupo="fotos")
    assert not vazia["valido"] and any("nenhum zip" in a for a in vazia["avisos"])
    t = _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="fotos")
    assert t["estado"] == "concluida" and _n_fotos(conn) == 0
    r = _previa(conn, "importar_grupo_apple", fonte_id=fonte, grupo="fotos", pasta=str(outra))
    assert r["valido"] and [z["situacao"] for z in r["zips"]] == ["cadastrado"] * 2
    t = _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="fotos", pasta=str(outra))
    assert t["estado"] == "concluida", t
    assert t["resultado"]["estado"] == "importado" and _n_fotos(conn) == 9
    for z in _zips(conn):
        assert z["zip_caminho"] == str(outra / z["zip_nome"])
        assert z["sha256"] == hashlib.sha256((outra / z["zip_nome"]).read_bytes()).hexdigest()
    assert _grupo(conn) | {"estado": "importado", "pasta": str(outra)} == _grupo(conn)
    assert _bytes_dos_anexos(conn)
    _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="fotos")
    assert _n_fotos(conn) == 9  # não duplica


def test_importar_depois_recusa_tamanho_diferente(cfg, inst, caso, conn, depois):
    fonte = conn.execute("SELECT id FROM fontes").fetchone()[0]
    z = depois / f"{ALVO}-CLOUDPHOTOLIBRARY-301.zip"
    z.write_bytes(z.read_bytes() + b"\0")
    t = _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="fotos")
    assert t["estado"] == "concluida", t
    assert t["resultado"]["divergentes"] == [z.name] and t["resultado"]["estado"] == "parcial"
    assert conn.execute("SELECT sha256 FROM fonte_arquivos WHERE zip_nome = ?", (z.name,)).fetchone()[0] is None


@pytest.fixture
def importado(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_fotos(pasta)
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta))["estado"] == "concluida"
    destino = tmp_path / "ssd"
    destino.mkdir()
    return pasta, destino, conn.execute("SELECT id FROM fontes").fetchone()[0]


@pytest.mark.parametrize("apagar", [False, True])
def test_mover(cfg, inst, caso, conn, importado, apagar):
    pasta, destino, fonte = importado
    antes = _bytes_dos_anexos(conn)
    t = _rodar(cfg, inst, caso, conn, "mover_grupo", fonte_id=fonte, grupo="fotos", destino=str(destino),
               apagar_origem=apagar)  # fmt: skip
    assert t["estado"] == "concluida", t
    assert t["resultado"]["zips"] == 2 and t["resultado"]["apagados"] == (2 if apagar else 0)
    assert all(z["zip_caminho"] == str(destino / z["zip_nome"]) for z in _zips(conn))
    assert _bytes_dos_anexos(conn) == antes
    assert len(list(pasta.glob("*CLOUDPHOTOLIBRARY*"))) == (0 if apagar else 2)
    if not apagar:  # reimportar a pasta de origem não puxa o cadastro de volta
        _rodar(cfg, inst, caso, conn, pasta=str(pasta))
        assert all(z["zip_caminho"] == str(destino / z["zip_nome"]) for z in _zips(conn))


def _intacto(conn, pasta, destino):
    assert all(z["zip_caminho"] == str(pasta / z["zip_nome"]) for z in _zips(conn))
    assert not list(destino.iterdir()) and len(list(pasta.glob("*CLOUDPHOTOLIBRARY*"))) == 2


def test_mover_sem_espaco(conn, importado, monkeypatch):
    pasta, destino, fonte = importado
    uso = namedtuple("uso", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: uso(1, 1, 10))
    r = _previa(conn, "mover_grupo", fonte_id=fonte, grupo="fotos", destino=str(destino))
    assert not r["valido"] and any("Espaço insuficiente" in x for x in r["problemas"])
    _intacto(conn, pasta, destino)


def test_mover_com_zip_alterado_nao_muda_nada(cfg, inst, caso, conn, importado):
    pasta, destino, fonte = importado
    z = pasta / f"{ALVO}-CLOUDPHOTOLIBRARY-301.zip"
    b = bytearray(z.read_bytes())
    b[50] ^= 1
    z.write_bytes(bytes(b))
    t = _rodar(cfg, inst, caso, conn, "mover_grupo", fonte_id=fonte, grupo="fotos", destino=str(destino),
               apagar_origem=True)  # fmt: skip
    assert t["estado"] == "falhou"
    _intacto(conn, pasta, destino)


@pytest.mark.parametrize("erro", ["copia", "cancelar"])
def test_mover_interrompido_apaga_as_copias(cfg, inst, caso, conn, importado, monkeypatch, erro):
    from kinsight import mover_caso
    from kinsight.tarefas.base import Cancelada

    pasta, destino, fonte = importado
    original, n = mover_caso._copiar_conferindo, []

    def falha_no_segundo(de, para, progresso):
        n.append(1)
        if len(n) == 2:
            para.write_bytes(b"pela metade")
            raise Cancelada() if erro == "cancelar" else OSError("A cópia não confere com o original")
        return original(de, para, progresso)

    monkeypatch.setattr(mover_caso, "_copiar_conferindo", falha_no_segundo)
    t = _rodar(cfg, inst, caso, conn, "mover_grupo", fonte_id=fonte, grupo="fotos", destino=str(destino),
               apagar_origem=True)  # fmt: skip
    assert t["estado"] == ("cancelada" if erro == "cancelar" else "falhou")
    _intacto(conn, pasta, destino)


def test_backup_depois_e_importar(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta), backup=False)["estado"] == "concluida"  # bool antigo
    assert _grupo(conn, "backup")["estado"] == "depois"
    fonte = conn.execute("SELECT id FROM fontes").fetchone()[0]
    t = _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="backup")
    assert t["estado"] == "concluida", t
    zips = conn.execute("SELECT * FROM fonte_arquivos WHERE categoria = 'BACKUP'").fetchall()
    assert all(z["sha256"] for z in zips)
    assert t["resultado"]["estado"] == "parcial"  # o retorno sintético não tem o manifesto


def test_mover_de_volta_para_a_origem(cfg, inst, caso, conn, importado):
    pasta, destino, fonte = importado
    base = {"fonte_id": fonte, "grupo": "fotos"}
    assert _rodar(cfg, inst, caso, conn, "mover_grupo", destino=str(destino), **base)["estado"] == "concluida"
    r = _previa(conn, "mover_grupo", destino=str(pasta), **base)
    assert r["valido"] and [z["ja_no_destino"] for z in r["zips"]] == [True, True]
    t = _rodar(cfg, inst, caso, conn, "mover_grupo", destino=str(pasta), apagar_origem=True, **base)
    assert t["estado"] == "concluida", t
    assert all(z["zip_caminho"] == str(pasta / z["zip_nome"]) for z in _zips(conn))
    assert not list(destino.iterdir()) and len(list(pasta.glob("*CLOUDPHOTOLIBRARY*"))) == 2


def test_mover_nao_aceita_nem_apaga_outro_arquivo_no_destino(cfg, inst, caso, conn, importado):
    pasta, destino, fonte = importado
    nome = f"{ALVO}-CLOUDPHOTOLIBRARY-301.zip"
    outro = bytes(len((pasta / nome).read_bytes()))  # mesmo tamanho, outro conteúdo
    (destino / nome).write_bytes(outro)
    t = _rodar(cfg, inst, caso, conn, "mover_grupo", fonte_id=fonte, grupo="fotos", destino=str(destino),
               apagar_origem=True)  # fmt: skip
    assert t["estado"] == "falhou"
    assert [p.name for p in destino.iterdir()] == [nome] and (destino / nome).read_bytes() == outro
    assert all(z["zip_caminho"] == str(pasta / z["zip_nome"]) for z in _zips(conn))
