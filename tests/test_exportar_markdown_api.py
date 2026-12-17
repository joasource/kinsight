"""Pacote de markdown para IA pela API e pela fila de tarefas: opções, seleção, modelos salvos, prévia, recusa de IA
externa sem autorização e download conferido pelo manifesto."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from kinsight import tarefas
from kinsight.auth import criar_usuario
from kinsight.casos import abrir_caso, ler_config, salvar_config
from tests.usuarios import usuario

H = {"X-Kinsight": "1"}


@pytest.fixture
def client(rico, cfg, inst, caso):
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "leitor", caso, "leitura")
    usuario(inst, "analista", caso, "escrita")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        yield c


def _login(c, user="admin"):
    r = c.post("/api/auth/login", json={"login": user, "senha": "senha-forte-123"}, headers=H)
    assert r.status_code == 200, r.text


def test_opcoes_conversas_e_participantes(client):
    _login(client)
    o = client.get("/api/markdown/opcoes").json()
    assert {x["valor"] for x in o["acervos"]} == {"emails", "arquivos", "fotos", "notas", "calendario", "atividade"}
    assert {x["valor"] for x in o["conteudos"]} == {"texto", "transcricao", "ocr", "pdf", "fala", "descricao"}
    assert o["fuso"] == "America/Sao_Paulo" and o["max_tokens_padrao"] == 50_000
    assert o["autorizacao_registrada"] is False and o["fontes"] and any(m["nome"] == "pix" for m in o["marcadores"])
    conv = client.get("/api/markdown/conversas").json()["itens"]
    assert conv and all(c["categoria"] == "conversa" and c["itens"] > 0 for c in conv)
    assert all(0 <= c["relevantes"] <= c["itens"] for c in conv)
    assert "itens" in client.get("/api/markdown/participantes").json()


def test_modelos_salvos_exigem_escrita(client):
    _login(client, "leitor")
    assert client.get("/api/markdown/modelos").json() == {"itens": []}
    r = client.put("/api/markdown/modelos/Meu", json={"tipos_item": ["audio"]}, headers=H)
    assert r.status_code == 403
    _login(client, "analista")
    r = client.put("/api/markdown/modelos/Meu", json={"tipos_item": ["audio"], "destino": "ia_externa"}, headers=H)
    assert r.status_code == 200 and r.json()["parametros"]["tipos_item"] == ["audio"]
    assert "destino" not in r.json()["parametros"]
    assert client.put("/api/markdown/modelos/Ruim", json={"tipos_item": ["foguete"]}, headers=H).status_code == 422
    assert [m["nome"] for m in client.get("/api/markdown/modelos").json()["itens"]] == ["Meu"]
    assert client.delete("/api/markdown/modelos/Nao", headers=H).status_code == 404
    assert client.delete("/api/markdown/modelos/Meu", headers=H).json() == {"itens": []}


def test_previa_pela_rota_e_recusa_ia_externa_sem_autorizacao(client, cfg, inst, caso):
    _login(client, "analista")
    corpo = {"operacao": "exportar_markdown", "parametros": {"destino": "ia_externa"}}
    pv = client.post("/api/operacoes/previa", json=corpo, headers=H)
    assert pv.status_code == 200 and pv.json()["itens"] > 0 and "recusada" in pv.json()["avisos"][0]
    # criar a tarefa é recusado (a barreira vale igual à da triagem)
    conn = abrir_caso(caso)
    with pytest.raises(ValueError, match="autorização registrada"):
        tarefas.criar(inst, caso, conn, "exportar_markdown", {"destino": "ia_externa"}, usuario="admin", origem="cli")
    cc = ler_config(conn).model_copy(update={"autorizacao_llm_externo": "Ofício 12/2026"})
    salvar_config(conn, cc)
    t = tarefas.criar(inst, caso, conn, "exportar_markdown", {"destino": "ia_externa"}, usuario="admin", origem="cli")
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    conn.close()


def test_gera_pela_fila_e_baixa_o_zip_conferido(client, cfg, inst, caso):
    _login(client, "analista")
    conn = abrir_caso(caso)
    params = {"conteudo": ["transcricao"], "tipos_item": ["audio"]}
    t = tarefas.criar(inst, caso, conn, "exportar_markdown", params, usuario="a", origem="cli")
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    lista = client.get("/api/markdown/pacotes").json()["itens"]
    assert len(lista) == 1 and lista[0]["conteudo"]["itens"] > 0
    nome = lista[0]["nome"]
    r = client.get(f"/api/markdown/pacotes/{nome}.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        man = json.loads(z.read(f"{nome}/manifesto.json"))
        for a in man["arquivos"]:
            assert hashlib.sha256(z.read(f"{nome}/{a['caminho']}")).hexdigest().upper() == a["sha256"]
    assert client.get("/api/markdown/pacotes/markdown-naoexiste.zip").status_code == 404
    assert client.get("/api/markdown/pacotes/portatil-x.zip").status_code == 404
    acoes = [a[0] for a in conn.execute("SELECT acao FROM auditoria")]
    assert "exportar_markdown" in acoes and "baixar_markdown" in acoes
    conn.close()
