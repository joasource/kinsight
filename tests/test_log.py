"""Log técnico da instância: arquivo com rotação, falhas de tarefa e erros 500, sem conteúdo do caso."""

from __future__ import annotations

import io
import logging
import zipfile

from kinsight import log as logs
from kinsight.api.deps import User
from tests.test_tarefas import _importar
from tests.ufdr_sintetico import gerar_ufdr

SEGREDO = "transferência para o alvo combinada"


def _texto(cfg) -> str:
    for h in logging.getLogger("kinsight").handlers:
        h.flush()
    return logs.caminho(cfg).read_text(encoding="utf-8")


def test_tarefa_que_falha_vai_ao_log_sem_a_mensagem(cfg, inst, caso, tmp_path, monkeypatch):
    logs.configurar(cfg)

    def quebra(*a, **kw):
        raise ValueError(SEGREDO)

    monkeypatch.setattr("kinsight.ingest.ufdr_ingestao.ingerir_ufdr", quebra)
    t = _importar(cfg, inst, caso, gerar_ufdr(tmp_path / "u"))
    assert t["estado"] == "falhou" and SEGREDO in t["erro"]  # o banco continua com a mensagem
    texto = _texto(cfg)
    assert f"Tarefa #{t['id']} (importar_ufdr) iniciada no caso {caso.slug}" in texto
    assert f"Tarefa #{t['id']} (importar_ufdr) falhou" in texto
    assert "Traceback (most recent call last)" in texto and "ValueError" in texto
    assert SEGREDO not in texto


def test_rotacao_e_troca_de_instancia(cfg, monkeypatch, tmp_path):
    monkeypatch.setattr(logs, "TAMANHO_MAX", 300)
    outra = cfg.model_copy(update={"base_dir": tmp_path / "outra"})
    assert logs.configurar(outra) == logs.caminho(outra)
    lg = logs.logger("kinsight.teste")
    for i in range(20):
        lg.info("linha %s com algum texto para encher o arquivo", i)
    assert (logs.pasta(outra) / "kinsight.log.1").exists()
    # Configurar de novo a mesma instância não duplica o handler.
    logs.configurar(outra)
    assert sum(getattr(h, logs._MARCA, False) for h in logging.getLogger("kinsight").handlers) == 1


def test_erro_500_registrado_e_tela_do_admin(api, cfg):
    def quebra(u: User):
        raise RuntimeError(SEGREDO)

    api.app.add_api_route("/api/teste-erro", quebra, methods=["POST"])
    r = api.post("/api/teste-erro")
    assert r.status_code == 500 and SEGREDO not in r.text
    assert "log" in r.json()["detail"]

    d = api.get("/api/admin/log", params={"nivel": "ERROR"}).json()
    assert d["arquivo"].endswith("kinsight.log") and d["tamanho"] > 0
    erro = d["entradas"][-1]
    assert erro["nivel"] == "ERROR" and erro["origem"] == "kinsight.api.app"
    assert erro["mensagem"].startswith("Erro interno em POST /api/teste-erro (usuário admin")
    assert "RuntimeError" in erro["mensagem"] and "Traceback" in erro["mensagem"]
    assert SEGREDO not in _texto(cfg)
    # INFO inclui o início do servidor; ERROR não.
    assert any("Servidor iniciado" in e["mensagem"] for e in api.get("/api/admin/log").json()["entradas"])
    assert all(e["nivel"] == "ERROR" for e in d["entradas"])

    z = api.get("/api/admin/log/arquivo.zip")
    assert z.status_code == 200
    assert "kinsight.log" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()

    assert api.post("/api/auth/login", json={"login": "analista", "senha": "senha-forte-123"}).status_code == 200
    assert api.get("/api/admin/log").status_code == 403
    assert api.get("/api/admin/log/arquivo.zip").status_code == 403
