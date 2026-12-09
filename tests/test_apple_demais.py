"""Demais dados da Apple: o terceiro grupo (só as fotos, completar depois, backup que depende dele)."""

from __future__ import annotations

import json
import shutil

import pytest

from kinsight.ingest.apple import grupos
from tests.apple_sintetico import gerar_fotos, gerar_retorno
from tests.test_apple_grupos import _n_fotos, _previa, _rodar


def _so_fotos(cfg, inst, caso, conn, pasta):
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta), demais="depois", backup="depois")
    assert t["estado"] == "concluida", t
    return conn.execute("SELECT id FROM fontes").fetchone()[0]


def _contagens(conn, fonte):
    sql = "SELECT app, tipo, count(*) FROM audios WHERE fonte_id = ? GROUP BY 1, 2 ORDER BY 1, 2"
    return [tuple(r) for r in conn.execute(sql, (fonte,))]


def _sha_por_categoria(conn):
    return {
        r[0]: r[1]
        for r in conn.execute("SELECT categoria, min(sha256 IS NOT NULL) FROM fonte_arquivos GROUP BY categoria")
    }


@pytest.fixture
def retorno(tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_fotos(pasta)
    return pasta


def test_so_fotos(cfg, inst, caso, conn, retorno):
    fonte = _so_fotos(cfg, inst, caso, conn, retorno)
    assert _n_fotos(conn) == 9
    assert conn.execute("SELECT count(*) FROM audios WHERE app <> 'fotos_icloud'").fetchone()[0] == 0
    assert _sha_por_categoria(conn) == {
        "ACCOUNT": 1,
        "BACKUP": 0,
        "CLOUDPHOTOLIBRARY": 1,
        "CONTACTS": 0,
        "FACETIME-LOG": 0,
        "ICLOUDDRIVE": 0,
    }
    assert conn.execute("SELECT sha256 FROM fontes").fetchone()[0]
    assert grupos.estado(conn, fonte, "demais") == "depois"
    r = {g["grupo"]: g for g in grupos.resumo(conn, fonte)}
    assert list(r) == ["fotos", "backup", "demais"] and r["demais"]["zips"] == 3 and r["demais"]["sem_sha256"] == 3
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")  # "depois" não é lido nem conta como recusado
    assert t["estado"] == "concluida" and not t["resultado"]["fontes"][0]["itens"]["recusados"]
    assert conn.execute("SELECT count(*) FROM audios WHERE app <> 'fotos_icloud'").fetchone()[0] == 0


def test_completar_pela_mesma_pasta_da_o_mesmo_que_importar_direto(cfg, inst, caso, conn, retorno):
    fonte = _so_fotos(cfg, inst, caso, conn, retorno)
    for _ in range(2):  # a segunda não duplica
        assert _rodar(cfg, inst, caso, conn, pasta=str(retorno))["estado"] == "concluida"
    assert grupos.estado(conn, fonte, "demais") == "importado"
    assert all(_sha_por_categoria(conn).values())
    direta = shutil.copytree(retorno, retorno.parent / "direta")  # outra pasta: outra fonte, importada de uma vez
    assert _rodar(cfg, inst, caso, conn, pasta=str(direta))["estado"] == "concluida"
    outra = conn.execute("SELECT max(id) FROM fontes").fetchone()[0]
    assert outra != fonte and len(_contagens(conn, fonte)) > 1
    assert _contagens(conn, fonte) == _contagens(conn, outra)


def test_backup_exige_demais(cfg, inst, caso, conn, retorno):
    with pytest.raises(ValueError, match="Demais dados"):
        _rodar(cfg, inst, caso, conn, pasta=str(retorno), demais="depois")
    r = _previa(conn, "importar_apple", pasta=str(retorno), demais="depois", backup="depois")
    g = {x["grupo"]: x for x in r["alvos"][0]["grupos"]}
    assert g["demais"]["pendente"] and g["demais"]["zips"] == 3 and not g["backup"]["pendente"]
    assert r["estimativa"]["bytes_a_ler"] == r["tamanho"] - g["demais"]["tamanho"] - g["backup"]["tamanho"]
    fonte = _so_fotos(cfg, inst, caso, conn, retorno)
    with pytest.raises(ValueError, match="Demais dados"):
        _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="backup")
    # já importados antes, o backup pode entrar sem eles marcados
    assert _rodar(cfg, inst, caso, conn, pasta=str(retorno), backup="depois")["estado"] == "concluida"
    assert _rodar(cfg, inst, caso, conn, pasta=str(retorno), demais="depois")["estado"] == "concluida"


def test_fonte_antiga_sem_estado_conta_como_importada(cfg, inst, caso, conn, retorno):
    assert _rodar(cfg, inst, caso, conn, pasta=str(retorno))["estado"] == "concluida"
    fonte, par = conn.execute("SELECT id, parametros FROM fontes").fetchone()
    par = json.loads(par)
    par.pop("grupos", None)
    conn.execute("UPDATE fontes SET parametros = ?", (json.dumps(par),))
    conn.commit()
    assert grupos.estado(conn, fonte, "demais") == "importado"


def test_sem_itens_continua_so_cadastrando(cfg, inst, caso, conn, retorno):
    t = _rodar(cfg, inst, caso, conn, pasta=str(retorno), itens=False)
    assert t["estado"] == "concluida", t
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == 0
    assert all(_sha_por_categoria(conn).values())


def test_importar_demais_depois_pela_fonte(cfg, inst, caso, conn, retorno):
    fonte = _so_fotos(cfg, inst, caso, conn, retorno)
    r = _previa(conn, "importar_grupo_apple", fonte_id=fonte, grupo="demais")
    assert r["valido"] and [z["situacao"] for z in r["zips"]] == ["cadastrado"] * 3
    for _ in range(2):  # a segunda não duplica
        t = _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="demais")
        assert t["estado"] == "concluida" and t["resultado"]["estado"] == "importado", t
    assert _sha_por_categoria(conn) | {"BACKUP": 0} == dict.fromkeys(_sha_por_categoria(conn), 1) | {"BACKUP": 0}
    assert _n_fotos(conn) == 9
    direta = shutil.copytree(retorno, retorno.parent / "direta")
    assert _rodar(cfg, inst, caso, conn, pasta=str(direta), backup="depois")["estado"] == "concluida"
    outra = conn.execute("SELECT max(id) FROM fontes").fetchone()[0]
    assert _contagens(conn, fonte) == _contagens(conn, outra)
    # com os demais importados, o backup pode vir
    t = _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="backup")
    assert t["estado"] == "concluida", t


def test_demais_cancelado_no_meio_nao_passa_por_importado(cfg, inst, caso, conn, retorno, monkeypatch):
    from kinsight.tarefas.base import Cancelada

    fonte = _so_fotos(cfg, inst, caso, conn, retorno)

    def cancela(*a, **k):
        raise Cancelada()

    monkeypatch.setattr("kinsight.tarefas.operacoes.grupos.ler_itens", cancela)
    t = _rodar(cfg, inst, caso, conn, "importar_grupo_apple", fonte_id=fonte, grupo="demais")
    assert t["estado"] == "cancelada" and grupos.estado(conn, fonte, "demais") == "parcial"


def test_demais_nao_se_move(conn, tmp_path):
    with pytest.raises(ValueError):
        _previa(conn, "mover_grupo", fonte_id=1, grupo="demais", destino=str(tmp_path))
