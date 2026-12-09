"""Etapa 4 do controle total: auditoria, tarefas e apagar caso (com desfazer), e marcação no relatório."""

import pytest

from kinsight import controle
from kinsight.controle import registros
from kinsight.db import audit, now_iso

CTX = {"usuario": "adm", "motivo": "teste"}


def _n(c, t, w="1=1", *p):
    return c.execute(f"SELECT count(*) FROM {t} WHERE {w}", p).fetchone()[0]


def test_auditoria_padrao_desfazer_e_sem_rastro(rico):
    c = rico
    for i in range(3):
        audit(c, "ana", "ouvir", f"áudio {i}")
    audit(c, "bia", "exportar", "x")
    n0 = _n(c, "auditoria")
    assert registros.apagar_auditoria(c, filtro_usuario="ana", simular=True, **CTX) == {"registros": 3}
    r = registros.apagar_auditoria(c, filtro_usuario="ana", acao="ouvir", **CTX)
    # Os 3 saem; fica a linha que registra a remoção, com motivo.
    assert _n(c, "auditoria", "usuario='ana'") == 0 and _n(c, "auditoria") == n0 - 3 + 1
    ultima = c.execute("SELECT * FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
    assert ultima["acao"] == "admin_apagar" and "3 registro(s)" in ultima["detalhes"] and "teste" in ultima["detalhes"]
    controle.desfazer(c, r["operacao"], usuario="adm", motivo="volta")
    assert _n(c, "auditoria", "usuario='ana'") == 3
    # Sem rastro: some tudo, sem linha nova nem operação registrada.
    ops = len(controle.listar(c))
    registros.apagar_auditoria(c, sem_rastro=True, **CTX)
    assert _n(c, "auditoria") == 0 and len(controle.listar(c)) == ops
    with pytest.raises(LookupError):
        registros.apagar_auditoria(c, filtro_usuario="ninguém", **CTX)


def _tarefa(inst, caso_id, estado):
    return inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, origem, criado_em) "
        "VALUES (lower(hex(randomblob(8))), ?, 'x', 'Tarefa', '{}', ?, 'cli', ?)",
        (caso_id, estado, now_iso()),
    ).lastrowid


def test_tarefas(inst, caso):
    presa = _tarefa(inst, caso.id, "executando")
    feita = _tarefa(inst, caso.id, "concluida")
    inst.execute(
        "INSERT INTO tarefa_eventos(tarefa_id, ts, nivel, mensagem) VALUES (?, ?, 'info', 'oi')", (feita, now_iso())
    )
    inst.commit()
    r = registros.apagar_tarefas(inst, caso_id=caso.id, **CTX)
    assert r["tarefas"] == 1 and _n(inst, "tarefas") == 1 and _n(inst, "tarefa_eventos") == 0
    controle.desfazer(inst, r["operacao"], usuario="adm", motivo="volta")
    assert _n(inst, "tarefas") == 2 and _n(inst, "tarefa_eventos") == 1
    registros.destravar_tarefa(inst, presa, **CTX)
    t = inst.execute("SELECT * FROM tarefas WHERE id=?", (presa,)).fetchone()
    assert t["estado"] == "interrompida" and t["cancelar"] == 1 and "teste" in t["erro"]
    with pytest.raises(ValueError):
        registros.destravar_tarefa(inst, presa, **CTX)
    # O registro da instância fica em data/admin.db, separado do dos casos.
    assert {o["descricao"][:8] for o in controle.listar(inst)} >= {"Destravo", "Apagou 1"}


def test_apagar_caso_lixeira_e_desfazer(cfg, inst, caso, conn):
    from kinsight.casos import definir_caso_padrao, obter_caso

    definir_caso_padrao(inst, caso.slug)
    _tarefa(inst, caso.id, "concluida")
    inst.commit()
    conn.close()
    pasta = caso.pasta
    r = registros.apagar_caso(inst, caso.slug, dir_dados=cfg.dir_dados, **CTX)
    assert not pasta.exists() and (cfg.dir_dados / "lixeira").is_dir()
    assert _n(inst, "casos") == 0 and _n(inst, "tarefas") == 0 and _n(inst, "meta", "chave='caso_padrao'") == 0
    assert controle.listar(inst, so_lixeira=True)[0]["id"] == r["operacao"]

    controle.desfazer(inst, r["operacao"], usuario="adm", motivo="volta")
    assert pasta.is_dir() and (pasta / "caso.db").is_file()
    assert obter_caso(inst, caso.slug).pasta == pasta and _n(inst, "tarefas") == 1
    assert _n(inst, "meta", "chave='caso_padrao'") == 1

    # Apagar de novo e esvaziar a lixeira: a pasta some de vez.
    r = registros.apagar_caso(inst, caso.slug, dir_dados=cfg.dir_dados, **CTX)
    destino = r["lixeira"]
    from pathlib import Path

    assert Path(destino).is_dir()
    controle.expurgar(inst, "id = ?", (r["operacao"],))
    assert not Path(destino).exists()
    with pytest.raises(ValueError):
        controle.desfazer(inst, r["operacao"], usuario="adm", motivo="tarde demais")


def test_apagar_caso_sem_rastro(cfg, inst, caso, conn):
    conn.close()
    registros.apagar_caso(inst, caso.slug, dir_dados=cfg.dir_dados, sem_rastro=True, **CTX)
    assert not caso.pasta.exists() and not (cfg.dir_dados / "lixeira").exists()
    assert controle.listar(inst) == [] and _n(inst, "auditoria", "acao LIKE 'admin_%'") == 0


def test_api_registros(api, inst, caso, rico):
    m = {"senha": "senha-forte-123", "motivo": "limpeza de teste"}
    assert api.post("/api/admin/auditoria/contar", json={"acao": "login"}).status_code == 200
    assert api.post("/api/admin/instancia/auditoria/apagar", json={"acao": "login"}).status_code == 423
    api.post("/api/admin/modo", json=m)
    n = api.post("/api/admin/instancia/auditoria/contar", json={"acao": "login"}).json()["registros"]
    assert n >= 1
    r = api.post("/api/admin/instancia/auditoria/apagar", json={"acao": "login"})
    assert r.status_code == 200 and r.json()["registros"] == n
    ops = api.get("/api/admin/instancia/operacoes").json()
    assert ops[0]["id"] == r.json()["operacao"] and "auditoria" in ops[0]["descricao"]
    assert api.post(f"/api/admin/instancia/operacoes/{ops[0]['id']}/desfazer", json={}).status_code == 200
    assert _n(inst, "auditoria", "acao='login'") == n

    tid = _tarefa(inst, caso.id, "executando")
    inst.commit()
    r = api.post(f"/api/admin/instancia/casos/{caso.slug}/apagar", json={"confirmacao": "outro"})
    assert r.status_code == 400
    r = api.post(f"/api/admin/instancia/casos/{caso.slug}/apagar", json={"confirmacao": caso.slug})
    assert r.status_code == 409 and r.json()["detail"]["tipo"] == "tarefas"
    assert api.post(f"/api/admin/instancia/tarefas/{tid}/destravar", json={}).status_code == 200
    r = api.post("/api/admin/instancia/tarefas/apagar", json={"caso": caso.slug})
    assert r.status_code == 200 and r.json()["tarefas"] == 1
    rico.close()
    r = api.post(f"/api/admin/instancia/casos/{caso.slug}/apagar", json={"confirmacao": caso.slug})
    assert r.status_code == 200 and not caso.pasta.exists()
    assert api.get("/api/casos").json() == [] or all(c["slug"] != caso.slug for c in api.get("/api/casos").json())
    op = r.json()["operacao"]
    assert api.post(f"/api/admin/instancia/operacoes/{op}/desfazer", json={}).status_code == 200
    assert caso.pasta.is_dir() and any(c["slug"] == caso.slug for c in api.get("/api/casos").json())


def test_cli_registros(cfg, inst, caso, conn):
    from typer.testing import CliRunner

    from kinsight.cli import app

    run = CliRunner()
    audit(conn, "ana", "ouvir", "x")
    r = run.invoke(app, ["admin", "apagar-auditoria", "-m", "m", "--usuario", "ana", "--simular", "-C", caso.slug])
    assert r.exit_code == 0 and "1 registro(s)" in r.stdout
    r = run.invoke(app, ["admin", "apagar-auditoria", "-m", "limpeza", "--usuario", "ana", "-C", caso.slug])
    assert r.exit_code == 0, r.stdout
    assert _n(conn, "auditoria", "usuario='ana'") == 0
    tid = _tarefa(inst, caso.id, "fila")
    inst.commit()
    assert run.invoke(app, ["admin", "destravar", str(tid), "-m", "presa"]).exit_code == 0
    r = run.invoke(app, ["admin", "apagar-tarefas", "-m", "limpa", "-C", caso.slug])
    assert r.exit_code == 0 and "--instancia" in r.stdout
    conn.close()
    r = run.invoke(app, ["admin", "apagar-caso", caso.slug, "-m", "fim"], input="errado\n")
    assert r.exit_code == 1 and caso.pasta.exists()
    r = run.invoke(app, ["admin", "apagar-caso", caso.slug, "-m", "fim"], input=f"{caso.slug}\n")
    assert r.exit_code == 0 and not caso.pasta.exists()
    r = run.invoke(app, ["admin", "operacoes", "--instancia", "--json"])
    import json

    op = json.loads(r.stdout)[0]
    assert op["descricao"].startswith("Apagou o caso")
    r = run.invoke(app, ["admin", "desfazer", str(op["id"]), "-m", "volta", "--instancia"])
    assert r.exit_code == 0, r.stdout
    assert caso.pasta.is_dir()


def test_apagar_toda_a_auditoria_e_desfazer(rico):
    """A linha que registra a remoção não pode reaproveitar o id de um registro apagado."""
    c = rico
    for i in range(3):
        audit(c, "ana", "ouvir", f"áudio {i}")
    antes = [tuple(r) for r in c.execute("SELECT * FROM auditoria ORDER BY id")]
    r = registros.apagar_auditoria(c, **CTX)
    marca = c.execute("SELECT id FROM auditoria").fetchone()[0]
    assert _n(c, "auditoria") == 1 and marca > max(x[0] for x in antes)
    controle.desfazer(c, r["operacao"], usuario="adm", motivo="volta")  # sem conflito
    depois = [tuple(x) for x in c.execute("SELECT * FROM auditoria WHERE id <= ? ORDER BY id", (antes[-1][0],))]
    assert depois == antes and _n(c, "auditoria", "id = ?", marca) == 1  # a marca da remoção fica
