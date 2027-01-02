"""Controle total do admin: instantâneo com cascata, desfazer, conflitos, lixeira e backups."""

import json
import sqlite3

import pytest

from kinsight import controle
from kinsight.controle import Conflito, Operacao
from kinsight.controle.backups import (
    apagar_backup,
    criar_backup,
    importar_backup,
    inspecionar_banco,
    listar_backups,
    restaurar_backup,
)
from kinsight.db import SCHEMA_VERSION, caminho_do_banco, now_iso
from tests.conftest import _foto, _fts


def test_apagar_e_desfazer_fonte(rico):
    c = rico
    antes = _foto(c)
    assert _fts(c, "encomenda") == 1
    with Operacao(c, usuario="adm", motivo="teste", tipo="apagar", descricao="Apagou a fonte 1") as op:
        assert op.apagar("fontes", "id = ?", (1,)) == 1
    assert c.execute("SELECT count(*) FROM audios").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM voz_vetores").fetchone()[0] == 0
    assert _fts(c, "encomenda") == 0
    assert op.resumo["audios"]["apagada"] == 10 and op.resumo["revisoes"]["apagada"] == 1
    lix = controle.listar(c, so_lixeira=True)
    assert lix[0]["id"] == op.id and lix[0]["pode_desfazer"]
    aud = c.execute("SELECT * FROM auditoria WHERE acao='admin_apagar'").fetchone()
    assert json.loads(aud["detalhes"])["motivo"] == "teste"

    r = controle.desfazer(c, op.id, usuario="adm", motivo="volta")
    assert _foto(c) == antes
    assert _fts(c, "encomenda") == 1  # índice de busca refeito pelos gatilhos
    assert c.execute("SELECT vetor FROM voz_vetores").fetchone()[0] == bytes(range(16))
    assert controle.detalhe(c, op.id)["desfeita_op"] == r["operacao"]

    # Desfazer o desfazer: apaga de novo; a original volta a valer.
    controle.desfazer(c, r["operacao"], usuario="adm", motivo="de novo")
    assert c.execute("SELECT count(*) FROM audios").fetchone()[0] == 0
    assert controle.detalhe(c, op.id)["desfeita_em"] is None


def test_set_null_e_conflito(rico):
    c = rico
    with Operacao(c, usuario="adm", motivo="m", tipo="apagar", descricao="Apagou o áudio 1") as op:
        op.apagar("audios", "id = ?", (1,))
    # SET NULL: a transcrição do áudio 2 ficou, sem a herança.
    assert c.execute("SELECT herdado_de FROM transcricoes WHERE audio_id=2").fetchone()[0] is None
    assert op.resumo["transcricoes"] == {"alterada": 1}

    with Operacao(c, usuario="adm", motivo="m", tipo="editar", descricao="Nota") as op2:
        assert op2.alterar("audios", "id = ?", (2,), {"transcricao": "novo texto"}) == 1
    assert _fts(c, "novo") == 1
    # Alguém mexe de novo na linha: desfazer a edição vira conflito, a menos que seja forçado.
    c.execute("UPDATE audios SET transcricao='outro' WHERE id=2")
    c.commit()
    with pytest.raises(Conflito) as e:
        controle.desfazer(c, op2.id, usuario="adm", motivo="m")
    assert e.value.total == 1 and e.value.conflitos[0]["motivo"] == "a linha foi alterada depois"
    controle.desfazer(c, op2.id, usuario="adm", motivo="m", forcar=True)
    assert c.execute("SELECT transcricao FROM audios WHERE id=2").fetchone()[0] == "Beleza, chegou?"

    controle.desfazer(c, op.id, usuario="adm", motivo="m")
    assert c.execute("SELECT herdado_de FROM transcricoes WHERE audio_id=2").fetchone()[0] == 1


def test_sem_rastro_e_lixeira(rico):
    c = rico
    with Operacao(c, usuario="adm", motivo="m", tipo="apagar", descricao="x", sem_rastro=True) as op:
        op.apagar("audio_tags", "tag = ?", ("pix",))
    assert op.id is None and controle.listar(c) == []
    assert c.execute("SELECT count(*) FROM auditoria WHERE acao LIKE 'admin_%'").fetchone()[0] == 0

    with Operacao(c, usuario="adm", motivo="m", tipo="apagar", descricao="y") as op:
        op.apagar("revisoes", "1=1")
    assert controle.expurgar(c, "id = ?", (op.id,)) == 1
    d = controle.detalhe(c, op.id)
    assert d["expurgada_em"] and not d["pode_desfazer"] and d["linhas"] == []
    with pytest.raises(ValueError):
        controle.desfazer(c, op.id, usuario="adm", motivo="m")

    controle.apagar_registro(c, op.id, usuario="adm", motivo="limpeza", sem_rastro=True)
    assert controle.listar(c) == []
    assert c.execute("SELECT count(*) FROM auditoria WHERE acao='admin_apagar_registro'").fetchone()[0] == 0


def test_erro_desfaz_tudo(rico):
    c = rico
    with pytest.raises(RuntimeError), Operacao(c, usuario="adm", motivo="m", tipo="apagar", descricao="x") as op:
        op.apagar("revisoes", "1=1")
        raise RuntimeError("falhou no meio")
    assert c.execute("SELECT count(*) FROM revisoes").fetchone()[0] == 1
    assert controle.listar(c) == []


def test_backups(rico):
    c = rico
    b = criar_backup(c, "manual", usuario="adm", motivo="antes")
    c.execute("DELETE FROM audio_tags")
    c.commit()
    r = restaurar_backup(c, b["arquivo"], usuario="adm", motivo="volta")
    assert c.execute("SELECT count(*) FROM audio_tags").fetchone()[0] == 2
    assert {x["tipo"] for x in listar_backups(c)} == {"manual", "pre_restauracao"}
    # Desfazer a restauração = restaurar o estado de antes dela.
    controle.desfazer(c, r["operacao"], usuario="adm", motivo="desfaz")
    assert c.execute("SELECT count(*) FROM audio_tags").fetchone()[0] == 0
    assert controle.detalhe(c, r["operacao"])["desfeita_em"]

    for _ in range(12):
        criar_backup(c, "auto", usuario="adm", motivo="rodízio")
    assert sum(x["tipo"] == "auto" for x in listar_backups(c)) == 10
    apagar_backup(c, b["arquivo"], usuario="adm", motivo="espaço")
    assert b["arquivo"] not in {x["arquivo"] for x in listar_backups(c)}
    with pytest.raises(LookupError):
        restaurar_backup(c, "../caso.db", usuario="adm", motivo="x")


def test_apagar_backup_com_arquivo_sumido(rico):
    c = rico
    b = criar_backup(c, "manual", usuario="adm", motivo="antes")
    (caminho_do_banco(c).parent / "backups" / b["arquivo"]).unlink()
    assert [x["existe"] for x in listar_backups(c)] == [False]
    apagar_backup(c, b["arquivo"], usuario="adm", motivo="limpeza")
    assert listar_backups(c) == []
    with pytest.raises(LookupError):
        apagar_backup(c, b["arquivo"], usuario="adm", motivo="limpeza")


def _copia_fora(c, destino):
    """Backup feito por fora (como o do analista): um caso.db qualquer, em outra pasta."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    c.commit()
    out = sqlite3.connect(destino)
    try:
        c.backup(out)
    finally:
        out.close()
    return destino


def test_importar_backup_de_fora(rico, tmp_path):
    c = rico
    fora = _copia_fora(c, tmp_path / "pendrive" / "meu-caso.db")
    info = inspecionar_banco(fora)
    assert info["compativel"] and info["versao"] == SCHEMA_VERSION and info["itens"] == 10 and info["fontes"] >= 1

    reg = importar_backup(c, fora, usuario="adm", motivo="veio do outro PC")
    assert reg["tipo"] == "importado" and "veio do outro PC" in reg["motivo"]
    assert fora.is_file()  # o original não é tocado
    lista = {x["arquivo"]: x for x in listar_backups(c)}
    assert lista[reg["arquivo"]]["existe"]

    c.execute("DELETE FROM audio_tags")
    c.commit()
    restaurar_backup(c, reg["arquivo"], usuario="adm", motivo="volta")
    assert c.execute("SELECT count(*) FROM audio_tags").fetchone()[0] == 2


def test_backup_solto_na_pasta_aparece_sem_registro(rico, tmp_path):
    from kinsight.controle.backups import PASTA, _pasta_caso

    c = rico
    solto = _copia_fora(c, _pasta_caso(c) / PASTA / "colado-a-mao.db")
    c.execute("DELETE FROM audio_tags")
    c.commit()
    item = next(x for x in listar_backups(c) if x["arquivo"] == solto.name)
    assert item["tipo"] == "importado" and item["existe"]
    with pytest.raises(ValueError, match="já está na pasta"):
        importar_backup(c, solto, usuario="adm", motivo="x")
    restaurar_backup(c, solto.name, usuario="adm", motivo="volta")
    assert c.execute("SELECT count(*) FROM audio_tags").fetchone()[0] == 2


def test_importar_recusa_arquivo_invalido_e_versao_nova(rico, tmp_path):
    c = rico
    lixo = tmp_path / "lixo.db"
    lixo.write_bytes(b"isto nao e sqlite" * 100)
    with pytest.raises(ValueError):
        inspecionar_banco(lixo)
    outro = tmp_path / "outro.db"
    o = sqlite3.connect(outro)
    o.execute("CREATE TABLE t(x)")
    o.commit()
    o.close()
    with pytest.raises(ValueError, match="não é o banco de um caso"):
        inspecionar_banco(outro)
    with pytest.raises(LookupError):
        inspecionar_banco(tmp_path / "nao-existe.db")
    with pytest.raises(ValueError, match="absoluto"):
        inspecionar_banco("relativo.db")

    futuro = _copia_fora(c, tmp_path / "futuro.db")
    f = sqlite3.connect(futuro)
    f.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    f.close()
    assert inspecionar_banco(futuro)["compativel"] is False
    with pytest.raises(ValueError, match="mais nova"):
        importar_backup(c, futuro, usuario="adm", motivo="x")


# ─── API ─────────────────────────────────────────────────────────────────────

H = {"X-Kinsight": "1"}


def test_api_modo_admin(api, rico, inst, caso):
    with Operacao(rico, usuario="admin", motivo="m", tipo="apagar", descricao="Apagou etiquetas") as op:
        op.apagar("audio_tags", "1=1")

    assert api.get("/api/admin/modo").json()["ativo"] is False
    assert api.get("/api/admin/operacoes").json()[0]["id"] == op.id  # consultar não exige o modo
    assert api.post(f"/api/admin/operacoes/{op.id}/desfazer", json={}).status_code == 423
    assert api.post("/api/admin/modo", json={"senha": "errada", "motivo": "limpeza"}).status_code == 400
    r = api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "limpeza do teste"})
    assert r.status_code == 200 and r.json()["ativo"] and r.json()["motivo"] == "limpeza do teste"

    # Tarefa em andamento: aviso (409) que pode ser forçado.
    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, origem, criado_em) "
        "VALUES ('u1', ?, 'analise_llm', 'Análise', '{}', 'executando', 'cli', ?)",
        (caso.id, now_iso()),
    )
    inst.commit()
    r = api.post(f"/api/admin/operacoes/{op.id}/desfazer", json={})
    assert r.status_code == 409 and r.json()["detail"]["tipo"] == "tarefas"
    r = api.post(f"/api/admin/operacoes/{op.id}/desfazer", json={"forcar": True})
    assert r.status_code == 200, r.text
    assert rico.execute("SELECT count(*) FROM audio_tags").fetchone()[0] == 2
    desfez = api.get(f"/api/admin/operacoes/{r.json()['operacao']}").json()
    assert desfez["motivo"] == "limpeza do teste" and desfez["tipo"] == "desfazer"

    b = api.post("/api/admin/backups", json={"motivo": "manual"}).json()
    assert any(x["arquivo"] == b["arquivo"] for x in api.get("/api/admin/backups").json())
    assert api.post("/api/admin/backups/nao-existe.db/restaurar", json={"forcar": True}).status_code == 404

    fora = _copia_fora(rico, caso.pasta.parent / "backup-de-fora" / "caso.db")
    previa = api.post("/api/admin/backups/inspecionar", json={"caminho": str(fora)})
    assert previa.status_code == 200 and previa.json()["compativel"], previa.text
    assert api.post("/api/admin/backups/inspecionar", json={"caminho": str(fora) + "x"}).status_code == 404
    imp = api.post("/api/admin/backups/importar", json={"caminho": str(fora)})
    assert imp.status_code == 200 and imp.json()["tipo"] == "importado", imp.text
    assert any(x["arquivo"] == imp.json()["arquivo"] for x in api.get("/api/admin/backups").json())

    assert api.post("/api/admin/modo/sair").json() == {"ativo": False}
    assert api.post("/api/admin/backups", json={}).status_code == 423
    acoes = {a["acao"] for a in api.get("/api/auditoria/instancia").json()}
    assert {"modo_admin_falhou", "modo_admin_entrar", "modo_admin_sair"} <= acoes


def test_api_so_admin(api):
    api.post("/api/auth/logout")
    assert api.post("/api/auth/login", json={"login": "analista", "senha": "senha-forte-123"}).status_code == 200
    assert api.get("/api/admin/operacoes").status_code == 403
    assert api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "tentativa"}).status_code == 403


def test_cli_admin(rico, caso):
    from typer.testing import CliRunner

    from kinsight.cli import app

    with Operacao(rico, usuario="adm", motivo="m", tipo="apagar", descricao="Apagou revisões") as op:
        op.apagar("revisoes", "1=1")
    run = CliRunner()
    r = run.invoke(app, ["admin", "operacoes", "-C", caso.slug, "--json"])
    assert r.exit_code == 0 and json.loads(r.stdout)[0]["id"] == op.id
    r = run.invoke(app, ["admin", "desfazer", str(op.id), "-m", "volta", "-C", caso.slug])
    assert r.exit_code == 0, r.stdout
    assert rico.execute("SELECT count(*) FROM revisoes").fetchone()[0] == 1
    r = run.invoke(app, ["admin", "desfazer", str(op.id), "-m", "de novo", "-C", caso.slug])
    assert r.exit_code == 1 and "já foi desfeita" in r.stdout
    assert run.invoke(app, ["admin", "backup", "-m", "manual", "-C", caso.slug]).exit_code == 0
    r = run.invoke(app, ["admin", "backups", "-C", caso.slug, "--json"])
    assert [b["tipo"] for b in json.loads(r.stdout)] == ["manual"]
