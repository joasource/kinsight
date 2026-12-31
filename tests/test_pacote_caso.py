"""Pacote do caso: exportar o caso inteiro em .zip e importar em outra pasta/instalação."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import zipfile
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.casos import (
    CasoErro,
    abrir_caso,
    anexar_caso,
    criar_caso_para_pacote,
    descartar_caso_novo,
    listar_casos,
    obter_caso,
)
from kinsight.db import now_iso
from kinsight.export import pacote_caso as pc
from kinsight.tarefas.base import ESTADOS_FINAIS


def _midia(conn, caso) -> Path:
    """Simula uma mídia copiada do UFDR para midia/f1/ e anexada ao áudio 1."""
    arq = caso.pasta / "midia" / "f1" / "files" / "Audio" / "PTT-1.opus"
    arq.parent.mkdir(parents=True)
    arq.write_bytes(b"midia-ufdr")
    conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, arquivo_local) VALUES (1, 0, 'audio', 'PTT-1.opus', ?)",
        (str(arq),),
    )
    conn.commit()
    return arq


def _rodar(cfg, inst, caso, conn, op, params) -> dict:
    t = tarefas.criar(inst, caso, conn, op, params, usuario="admin", origem="cli")
    return tarefas.executar(cfg, t["id"])


def _empacotar(cfg, inst, caso, conn, **params) -> dict:
    t = _rodar(cfg, inst, caso, conn, "empacotar_caso", {"motivo": "levar ao cartório", **params})
    assert t["estado"] == "concluida", t["erro"]
    return t["resultado"]


def _importar(cfg, inst, arquivo, pasta_mae=None) -> tuple:
    novo = criar_caso_para_pacote(cfg, inst, arquivo, pasta_mae=pasta_mae, usuario="admin")
    c = abrir_caso(novo)
    try:
        t = _rodar(cfg, inst, novo, c, "importar_pacote_caso", {"arquivo": arquivo, "motivo": "recebido da DP"})
    finally:
        c.close()
    return obter_caso(inst, novo.slug), t


def _locais(conn) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT arquivo_local FROM audios WHERE arquivo_local IS NOT NULL "
            "UNION ALL SELECT arquivo_local FROM anexos WHERE arquivo_local IS NOT NULL"
        )
    ]


def test_ciclo_completo(cfg, inst, caso, banco, tmp_path):
    _midia(banco, caso)
    (caso.dir_exports / "20240101-000000").mkdir(parents=True)
    (caso.dir_exports / "20240101-000000" / "audios.csv").write_text("x", encoding="utf-8")
    r = _empacotar(cfg, inst, caso, banco)

    zipf = Path(r["arquivo"])
    assert zipf.parent == caso.dir_exports / pc.PASTA and zipf.name.endswith(pc.SUFIXO)
    assert r["externos"] == 10 and r["ausentes"] == 0
    assert hashlib.sha256(zipf.read_bytes()).hexdigest() == r["sha256"]
    assert (zipf.parent / (zipf.name + ".sha256")).read_text().startswith(r["sha256"])
    with zipfile.ZipFile(zipf) as zf:
        nomes = set(zf.namelist())
    assert {
        "pacote.json",
        "SHA256SUMS",
        "caso/caso.db",
        "caso/midia/f1/files/Audio/PTT-1.opus",
        "caso/exports/20240101-000000/audios.csv",
    } <= nomes
    assert sum(n.startswith("externos/f1/") for n in nomes) == 10
    assert pc.listar(caso.dir_exports)[0]["nome"] == zipf.name
    assert banco.execute("SELECT count(*) FROM auditoria WHERE acao='caso_empacotar'").fetchone()[0] == 1

    # A origem some (outra máquina): o caso importado não depende dela.
    shutil.rmtree(tmp_path / "audios")
    novo, t = _importar(cfg, inst, str(zipf), pasta_mae=tmp_path)
    assert t["estado"] == "concluida", t["erro"]
    res = t["resultado"]
    assert res["nao_localizados"] == 0 and res["localizados"] == 11
    assert novo.nome == "Caso Teste" and novo.slug != caso.slug and novo.pasta.parent == tmp_path

    c = abrir_caso(novo)
    try:
        assert c.execute("SELECT count(*) FROM audios").fetchone()[0] == 10
        locais = _locais(c)
        assert locais and all(p.startswith(str(novo.pasta)) and Path(p).is_file() for p in locais)
        assert (novo.pasta / "midia" / "f1" / "files" / "Audio" / "PTT-1.opus").read_bytes() == b"midia-ufdr"
        externos = novo.pasta / "midia" / "externos" / "f1"
        assert c.execute("SELECT pasta_audios FROM fontes").fetchone()[0] == str(externos)
        assert (novo.pasta / "exports" / "20240101-000000" / "audios.csv").is_file()
        assert not (novo.pasta / pc.STAGING).exists()
        assert c.execute("SELECT count(*) FROM auditoria WHERE acao='caso_importar_pacote'").fetchone()[0] == 1
        assert c.execute("SELECT tipo FROM execucoes ORDER BY id DESC LIMIT 1").fetchone()[0] == "importar_pacote_caso"
    finally:
        c.close()


def test_pacote_nao_inclui_pacotes_anteriores_nem_backups(cfg, inst, caso, banco):
    _empacotar(cfg, inst, caso, banco)
    (caso.dir_backups).mkdir(exist_ok=True)
    (caso.dir_backups / "caso-x-manual.db").write_bytes(b"b")
    r = _empacotar(cfg, inst, caso, banco, externos=False)
    with zipfile.ZipFile(r["arquivo"]) as zf:
        nomes = zf.namelist()
    assert not any(pc.PASTA in n or "backups" in n or n.startswith("externos/") for n in nomes)
    r = _empacotar(cfg, inst, caso, banco, backups=True, externos=False)
    with zipfile.ZipFile(r["arquivo"]) as zf:
        assert "caso/backups/caso-x-manual.db" in zf.namelist()


def test_arquivo_ausente_vai_para_o_manifesto(cfg, inst, caso, banco, tmp_path):
    arq = _midia(banco, caso)
    arq.unlink()
    r = _empacotar(cfg, inst, caso, banco)
    assert r["ausentes"] == 1
    assert pc.ler_pacote(r["arquivo"])["ausentes"] == [str(arq)]


def _reescrever(origem: Path, destino: Path, troca) -> None:
    with zipfile.ZipFile(origem) as a, zipfile.ZipFile(destino, "w") as b:
        for i in a.infolist():
            nome, dados = troca(i.filename, a.read(i.filename))
            if nome:
                b.writestr(nome, dados)


def test_pacote_adulterado_e_recusado(cfg, inst, caso, banco, tmp_path):
    r = _empacotar(cfg, inst, caso, banco)
    ruim = tmp_path / "adulterado.zip"
    with zipfile.ZipFile(r["arquivo"]) as zf:
        alvo = next(n for n in zf.namelist() if n.startswith("externos/"))
    _reescrever(Path(r["arquivo"]), ruim, lambda n, d: (n, b"outro audio" if n == alvo else d))
    n_casos = len(listar_casos(inst))
    novo, t = _importar(cfg, inst, str(ruim))
    assert t["estado"] == "falhou" and "SHA-256 não confere" in t["erro"]
    c = abrir_caso(novo)
    try:
        assert c.execute("SELECT count(*) FROM audios").fetchone()[0] == 0  # nada foi importado
    finally:
        c.close()
    assert not (novo.pasta / pc.STAGING).exists() and not (novo.pasta / "midia").exists()
    assert len(listar_casos(inst)) == n_casos + 1


def test_caminho_malicioso_e_recusado(cfg, inst, caso, banco, tmp_path):
    r = _empacotar(cfg, inst, caso, banco, externos=False)
    ruim = tmp_path / "fuga.zip"

    def troca(n, d):
        if n == "SHA256SUMS":
            return n, d + f"{hashlib.sha256(b'x').hexdigest()}  caso/../../fora.txt\n".encode()
        return n, d

    _reescrever(Path(r["arquivo"]), ruim, troca)
    with zipfile.ZipFile(ruim, "a") as zf:
        zf.writestr("caso/../../fora.txt", b"x")
    with pytest.raises(ValueError, match="caminho inválido"):
        pc.ler_pacote(ruim)
    with pytest.raises(CasoErro, match="caminho inválido"):
        criar_caso_para_pacote(cfg, inst, ruim)
    assert not (tmp_path / "fora.txt").exists()


def test_nao_e_pacote(cfg, inst, tmp_path):
    z = tmp_path / "qualquer.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.txt", "a")
    with pytest.raises(CasoErro, match="Não é um pacote"):
        criar_caso_para_pacote(cfg, inst, z)
    (tmp_path / "texto.zip").write_text("nada")
    with pytest.raises(CasoErro, match="inválido"):
        criar_caso_para_pacote(cfg, inst, tmp_path / "texto.zip")


def test_importar_so_em_caso_vazio(cfg, inst, caso, banco):
    r = _empacotar(cfg, inst, caso, banco)
    with pytest.raises(ValueError, match="recém-criado e vazio"):
        tarefas.criar(
            inst,
            caso,
            banco,
            "importar_pacote_caso",
            {"arquivo": r["arquivo"], "motivo": "teste x"},
            usuario="admin",
            origem="cli",
        )


def test_descartar_caso_novo(cfg, inst, caso, banco):
    r = _empacotar(cfg, inst, caso, banco)
    novo = criar_caso_para_pacote(cfg, inst, r["arquivo"])
    descartar_caso_novo(inst, novo)
    assert not novo.pasta.exists()
    assert novo.slug not in {c.slug for c in listar_casos(inst)}


def test_anexar_pasta_movida_ajusta_caminhos(cfg, inst, caso, banco, tmp_path):
    _midia(banco, caso)
    banco.close()
    nova = tmp_path / "copiado"
    shutil.copytree(caso.pasta, nova)
    c2 = anexar_caso(inst, nova)
    conn = abrir_caso(c2)
    try:
        anexo = conn.execute("SELECT arquivo_local FROM anexos").fetchone()[0]
        assert anexo == str(nova / "midia" / "f1" / "files" / "Audio" / "PTT-1.opus") and Path(anexo).is_file()
        # Áudios do IPED de fora da pasta do caso continuam onde estavam.
        assert (
            conn.execute("SELECT arquivo_local FROM audios WHERE id=1")
            .fetchone()[0]
            .startswith(str(tmp_path / "audios"))
        )
    finally:
        conn.close()


def test_rebasear_prefixos_e_instantaneos(conn):
    for caminho, pasta in (("x", "/a/caso/midia/f1"), ("y", "/a/caso-2/m")):
        conn.execute(
            "INSERT INTO fontes(tipo, caminho, pasta_audios, importado_em) VALUES ('ufdr', ?, ?, ?)",
            (caminho, pasta, now_iso()),
        )
    from kinsight.controle import anexar

    anexar(conn)
    conn.execute(
        "INSERT INTO adm.operacoes(id, ts, usuario, motivo, tipo, descricao) VALUES (1, 'x', 'u', 'm', 't', 'd')"
    )
    conn.execute(
        "INSERT INTO adm.linhas(op_id, tabela, chave, acao, antes) "
        "VALUES (1, 'anexos', '{}', 'apagada', '{\"arquivo_local\":\"/a/caso/midia/f1/x\"}')"
    )
    pc.rebasear(conn, [("/a/caso", "/b/novo")])
    assert [r[0] for r in conn.execute("SELECT pasta_audios FROM fontes ORDER BY id")] == [
        "/b/novo/midia/f1",
        "/a/caso-2/m",
    ]
    assert "/b/novo/midia/f1/x" in conn.execute("SELECT antes FROM adm.linhas").fetchone()[0]


def test_operacoes_internas_fora_da_rota_generica(api):
    nomes = {o["nome"] for o in api.get("/api/operacoes").json()}
    assert "empacotar_caso" not in nomes and "importar_pacote_caso" not in nomes
    r = api.post("/api/tarefas", json={"operacao": "empacotar_caso", "parametros": {"motivo": "sem modo admin"}})
    assert r.status_code == 404


def _esperar(api, slug: str, tid: int) -> dict:
    import time

    for _ in range(300):
        t = api.get(f"/api/admin/instancia/casos/{slug}/tarefas/{tid}").json()
        if t["estado"] in ESTADOS_FINAIS:
            return t
        time.sleep(0.1)
    raise AssertionError(f"tarefa {tid} não terminou: {t}")


def test_api_exportar_baixar_importar(api, caso, tmp_path):
    base = f"/api/admin/instancia/casos/{caso.slug}"
    assert api.post(f"{base}/pacote/previa", json={}).json()["externos"] == 10
    # Sem o modo administrador: 423.
    assert api.post(f"{base}/pacote", json={}).status_code == 423
    api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "entrega do caso à DP"})
    t = api.post(f"{base}/pacote", json={"externos": True}).json()
    t = _esperar(api, caso.slug, t["id"])
    assert t["estado"] == "concluida", t["erro"]
    assert any("SHA-256 do pacote" in e["mensagem"] for e in t["eventos"])
    nome = api.get(f"{base}/pacotes").json()["itens"][0]["nome"]
    r = api.get(f"{base}/pacotes/{nome}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert hashlib.sha256(r.content).hexdigest() == t["resultado"]["sha256"]
    assert api.get(f"{base}/pacotes/..%2Fcaso.db").status_code == 404

    baixado = tmp_path / "recebido.zip"
    baixado.write_bytes(r.content)
    assert (
        api.post(
            "/api/admin/instancia/casos/importar-pacote", json={"arquivo": str(tmp_path / "nao-existe.zip")}
        ).status_code
        == 400
    )
    n = len(api.get("/api/casos").json())
    r = api.post("/api/admin/instancia/casos/importar-pacote", json={"arquivo": str(baixado)}).json()
    novo = r["caso"]["slug"]
    t = _esperar(api, novo, r["tarefa"]["id"])
    assert t["estado"] == "concluida", t["erro"]
    assert t["resultado"]["nao_localizados"] == 0
    casos = api.get("/api/casos").json()
    assert len(casos) == n + 1
    assert next(c for c in casos if c["slug"] == novo)["itens"] == 10


def test_cli_empacotar_e_importar(cfg, inst, caso, banco, tmp_path):
    from typer.testing import CliRunner

    from kinsight.cli import app

    run = CliRunner()
    banco.close()
    r = run.invoke(
        app, ["caso", "empacotar", "--caso", caso.slug, "-m", "entrega", "--destino", str(tmp_path / "saida")]
    )
    assert r.exit_code == 0, r.output
    zipf = next((tmp_path / "saida").glob(f"*{pc.SUFIXO}"))
    r = run.invoke(app, ["caso", "importar", str(zipf), "-m", "recebido", "--pasta-mae", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "Caso importado" in r.output and "0 não localizados" in r.output
    # Arquivo que não é pacote: recusado sem deixar caso vazio para trás.
    n = len(listar_casos(inst))
    ruim = tmp_path / "ruim.zip"
    ruim.write_bytes(b"x")
    r = run.invoke(app, ["caso", "importar", str(ruim), "-m", "recebido"])
    assert r.exit_code != 0 and len(listar_casos(inst)) == n


def test_api_destino_customizado(api, caso, tmp_path):
    base = f"/api/admin/instancia/casos/{caso.slug}"
    api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "backup externo"})

    # Caminho relativo deve ser recusado com 400.
    r = api.post(f"{base}/pacote", json={"destino": "relativa/backup"})
    assert r.status_code == 400

    # Pasta inexistente: criada automaticamente; .zip e .sha256 vão direto nela e não entram em GET /pacotes.
    destino = tmp_path / "novo" / "backup"
    assert not destino.exists()
    t = api.post(f"{base}/pacote", json={"destino": str(destino)}).json()
    t = _esperar(api, caso.slug, t["id"])
    assert t["estado"] == "concluida", t["erro"]
    zipf = Path(t["resultado"]["arquivo"])
    assert zipf.parent == destino and zipf.name.endswith(pc.SUFIXO)
    assert (destino / (zipf.name + ".sha256")).is_file()
    assert api.get(f"{base}/pacotes").json()["itens"] == []

    # Pasta dentro de exports/: não pode incluir .pacote-* nem pacotes anteriores ali gravados.
    sub = caso.dir_exports / "backups-manuais"
    t1 = _esperar(api, caso.slug, api.post(f"{base}/pacote", json={"destino": str(sub)}).json()["id"])
    assert t1["estado"] == "concluida", t1["erro"]
    zip1 = Path(t1["resultado"]["arquivo"])
    t2 = _esperar(api, caso.slug, api.post(f"{base}/pacote", json={"destino": str(sub)}).json()["id"])
    assert t2["estado"] == "concluida", t2["erro"]
    zip2 = Path(t2["resultado"]["arquivo"])
    with zipfile.ZipFile(zip2) as zf:
        nomes = zf.namelist()
    assert not any("backups-manuais" in n or ".pacote-" in n for n in nomes)
    assert zip1.is_file() and zip2.is_file()


def test_api_destino_sem_permissao(api, caso, tmp_path, monkeypatch):
    base = f"/api/admin/instancia/casos/{caso.slug}"
    api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "backup sem permissao"})
    destino = tmp_path / "bloqueada"
    destino.mkdir()
    monkeypatch.setattr("kinsight.casos.os.access", lambda path, mode: Path(path) != destino)
    r = api.post(f"{base}/pacote", json={"destino": str(destino)})
    assert r.status_code == 400


def test_caminho_de_fora_no_banco_do_pacote_e_anulado(cfg, inst, caso, banco, tmp_path):
    """Um pacote adulterado, com SHA256SUMS coerente, apontando um item para um arquivo qualquer desta máquina."""
    segredo = tmp_path / "segredo.txt"
    segredo.write_bytes(b"nao sai")
    item = banco.execute("SELECT min(id) FROM audios").fetchone()[0]
    r = _empacotar(cfg, inst, caso, banco, externos=False)
    ruim = tmp_path / "forjado.zip"
    db = tmp_path / "forjado.db"
    with zipfile.ZipFile(r["arquivo"]) as zf:
        db.write_bytes(zf.read("caso/caso.db"))
    c = sqlite3.connect(db)
    c.execute("UPDATE audios SET arquivo_local = ? WHERE id = ?", (str(segredo), item))
    c.commit()
    c.close()
    novo_sha = hashlib.sha256(db.read_bytes()).hexdigest()

    def troca(n, d):
        if n == "caso/caso.db":
            return n, db.read_bytes()
        if n == "SHA256SUMS":
            linhas = [
                f"{novo_sha}  caso/caso.db" if x.endswith("  caso/caso.db") else x for x in d.decode().splitlines()
            ]
            return n, ("\n".join(linhas) + "\n").encode()
        return n, d

    _reescrever(Path(r["arquivo"]), ruim, troca)
    novo, t = _importar(cfg, inst, str(ruim))
    assert t["estado"] == "concluida", t["erro"]
    assert t["resultado"]["caminhos_recusados"] == 1
    c = abrir_caso(novo)
    try:
        assert c.execute("SELECT arquivo_local FROM audios WHERE id = ?", (item,)).fetchone()[0] is None
    finally:
        c.close()
