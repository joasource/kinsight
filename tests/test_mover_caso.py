"""Mover o caso para outra pasta (ex.: do HD externo para o SSD), conferindo cada arquivo."""

from __future__ import annotations

from pathlib import Path

import pytest

from kinsight import mover_caso as mc
from kinsight import tarefas
from kinsight.casos import CasoErro, abrir_caso, caso_bloqueado, obter_caso


def _midia(conn, caso) -> Path:
    arq = caso.pasta / "midia" / "f1" / "files" / "Audio" / "PTT-1.opus"
    arq.parent.mkdir(parents=True)
    arq.write_bytes(b"midia-ufdr")
    conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, arquivo_local) VALUES (1, 0, 'audio', 'PTT-1.opus', ?)",
        (str(arq),),
    )
    conn.commit()
    return arq


def _mover(cfg, inst, caso, conn, mae: Path, **kw) -> dict:
    params = {"pasta_mae": str(mae), "motivo": "levar para o SSD", **kw}
    t = tarefas.criar(inst, caso, conn, "mover_caso", params, usuario="admin", origem="cli")
    return tarefas.executar(cfg, t["id"])


def test_move_confere_e_ajusta_caminhos(cfg, inst, caso, banco, tmp_path):
    _midia(banco, caso)
    antiga = caso.pasta
    mae = tmp_path / "ssd"
    mae.mkdir()
    banco.close()

    c = abrir_caso(caso)
    try:
        t = _mover(cfg, inst, caso, c, mae)
    finally:
        c.close()
    assert t["estado"] == "concluida", t["erro"]
    novo = obter_caso(inst, caso.slug)
    assert novo.pasta == mae / antiga.name and novo.id == caso.id
    assert antiga.is_dir()  # sem "apagar a pasta antiga", fica como cópia de segurança

    c = abrir_caso(novo)
    try:
        locais = [r[0] for r in c.execute("SELECT arquivo_local FROM anexos WHERE arquivo_local IS NOT NULL")]
        assert locais and all(p.startswith(str(novo.pasta)) and Path(p).is_file() for p in locais)
        assert (novo.pasta / "midia" / "f1" / "files" / "Audio" / "PTT-1.opus").read_bytes() == b"midia-ufdr"
        assert c.execute("SELECT count(*) FROM audios").fetchone()[0] == 10
        assert c.execute("SELECT count(*) FROM auditoria WHERE acao='caso_mover'").fetchone()[0] == 1
        # A execução da tarefa fica registrada no banco da pasta nova.
        assert c.execute("SELECT tipo FROM execucoes ORDER BY id DESC LIMIT 1").fetchone()[0] == "mover_caso"
    finally:
        c.close()


def test_move_acompanha_zips_da_apple_dentro_da_pasta(cfg, inst, caso, banco, tmp_path):
    """Retorno da Apple guardado dentro da pasta do caso: o caminho do zip tem de ir junto (os de fora ficam)."""
    dentro = caso.pasta / "retorno" / "1234567-MAIL-1.zip"
    dentro.parent.mkdir(parents=True)
    dentro.write_bytes(b"zip")
    fora = "/mnt/d/APPLE/1234567-NOTES-2.zip"
    banco.execute(
        "INSERT INTO fontes(id, tipo, rotulo, caminho, importado_em) "
        "VALUES (9, 'apple_telematico', 'Apple', ?, '2026-11-08T00:00:00Z')",
        (str(caso.pasta / "retorno"),),
    )
    for nome, cam in (("1234567-MAIL-1.zip", str(dentro)), ("1234567-NOTES-2.zip", fora)):
        banco.execute("INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho) VALUES (9, ?, ?)", (nome, cam))
    banco.commit()
    antiga = caso.pasta
    banco.close()
    c = abrir_caso(caso)
    try:
        t = _mover(cfg, inst, caso, c, tmp_path)
    finally:
        c.close()
    assert t["estado"] == "concluida", t["erro"]
    novo = obter_caso(inst, caso.slug)
    c = abrir_caso(novo)
    try:
        zips = dict(c.execute("SELECT zip_nome, zip_caminho FROM fonte_arquivos"))
        assert zips["1234567-MAIL-1.zip"] == str(novo.pasta / "retorno" / "1234567-MAIL-1.zip")
        assert Path(zips["1234567-MAIL-1.zip"]).is_file() and zips["1234567-NOTES-2.zip"] == fora
        assert c.execute("SELECT caminho FROM fontes WHERE id = 9").fetchone()[0] == str(novo.pasta / "retorno")
    finally:
        c.close()
    assert antiga.is_dir()


def test_apagar_antiga(cfg, inst, caso, banco, tmp_path):
    antiga = caso.pasta
    banco.close()
    c = abrir_caso(caso)
    try:
        t = _mover(cfg, inst, caso, c, tmp_path, apagar_antiga=True)
    finally:
        c.close()
    assert t["estado"] == "concluida", t["erro"]
    assert t["resultado"]["antiga_apagada"] and not antiga.exists()
    assert obter_caso(inst, caso.slug).db_path.is_file()


def test_destino_invalido(inst, caso, tmp_path):
    assert mc.conferir(inst, caso, caso.pasta) == ["O caso já está nesta pasta."]
    assert "dentro da atual" in mc.conferir(inst, caso, caso.pasta / "sub" / caso.pasta.name)[0]
    ocupada = tmp_path / "ocupada" / caso.pasta.name
    ocupada.mkdir(parents=True)
    (ocupada / "x").write_text("x")
    assert "não está vazia" in mc.conferir(inst, caso, ocupada)[0]
    with pytest.raises(CasoErro):
        mc.destino_de(caso, "relativa/pasta")


def test_falha_limpa_destino_e_mantem_caso(cfg, inst, caso, banco, tmp_path, monkeypatch):
    _midia(banco, caso)
    antiga = caso.pasta

    def quebra(de, para, progresso):
        raise OSError("disco cheio")

    monkeypatch.setattr(mc, "_copiar_conferindo", quebra)
    destino = tmp_path / "ssd" / antiga.name
    destino.parent.mkdir()
    with pytest.raises(OSError):
        mc.mover(inst, banco, caso, destino, etapa=lambda *a: None, progresso=lambda *a: None, cancelado=lambda: None)
    assert not destino.exists()
    assert obter_caso(inst, caso.slug).pasta == antiga


def test_caso_bloqueado_durante_a_mudanca(caso):
    with caso_bloqueado(caso.id), pytest.raises(CasoErro, match="sendo movido"):
        abrir_caso(caso)
    abrir_caso(caso).close()
