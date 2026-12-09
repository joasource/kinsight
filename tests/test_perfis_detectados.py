"""Modelos detectados no Ollama: aparecem como perfis ``ollama/<modelo>`` com os ajustes do perfil Ollama base e
podem virar perfil do config.yaml. Ollama simulado."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import yaml

from kinsight.config import load_config
from kinsight.llm import calibracao as cal
from kinsight.llm import provedores as prov

_Client = httpx.Client

TAGS = [
    {"name": "gemma4:12b", "digest": "aaa"},
    {"name": "gemma4:latest", "digest": "bbb"},
    {"name": "gemma4:e4b", "digest": "bbb"},
    {"name": "bge-m3:latest", "digest": "ccc"},
    {"name": "qwen2.5vl:7b", "digest": "ddd"},
]
CAPS = {"bge-m3:latest": ["embedding"], "qwen2.5vl:7b": ["completion", "vision"]}

CONFIG = """\
caminhos:
  dados: data
llm:
  perfil_ativo: "local-gemma"
  perfis:
    local-gemma:
      tipo: "ollama"
      modelo: "gemma4:12b"
      context_window: 16384      # cabe na RTX 3060
      temperature: 0.2
      max_tokens_saida: 6000
      think: null
    externo:
      tipo: "openai_compat"
      base_url: "https://api.openai.com/v1"
      modelo: "gpt"

  embeddings:
    modelo: "bge-m3"
"""


@pytest.fixture
def ollama(monkeypatch):
    """Ollama simulado; ``estado['fora']`` derruba o servidor."""
    estado = {"fora": False, "tags": list(TAGS)}

    def responder(req: httpx.Request) -> httpx.Response:
        if estado["fora"]:
            raise httpx.ConnectError("recusado", request=req)
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": estado["tags"]})
        if req.url.path == "/api/show":
            nome = json.loads(req.content)["model"]
            return httpx.Response(200, json={"capabilities": CAPS.get(nome, ["completion", "vision", "thinking"])})
        return httpx.Response(404)

    monkeypatch.setattr(prov.httpx, "Client", lambda **kw: _Client(transport=httpx.MockTransport(responder), **kw))
    prov._CACHE_DETECTADOS.clear()
    yield estado
    prov._CACHE_DETECTADOS.clear()


@pytest.fixture
def config(tmp_path: Path):
    arq = tmp_path / "config.yaml"
    arq.write_text(CONFIG, encoding="utf-8")
    return load_config(arq)


def test_lista_so_modelos_de_texto_sem_perfil_e_junta_apelidos(ollama, config):
    lista = prov.listar_perfis(config)
    assert [(d["nome"], d["detectado"]) for d in lista] == [
        ("local-gemma", False),
        ("externo", False),
        ("ollama/gemma4:e4b", True),  # gemma4:latest é o mesmo arquivo; bge-m3 só faz embeddings
        ("ollama/qwen2.5vl:7b", True),
    ]
    e4b = lista[2]
    assert e4b["apelidos"] == ["gemma4:latest"] and e4b["herda_de"] == "local-gemma"
    assert e4b["modelo"] == "gemma4:e4b" and e4b["context_window"] == 16384 and not e4b["remoto"]
    assert lista[0]["herda_de"] is None and lista[0]["apelidos"] == []


def test_perfil_por_nome_resolve_detectado_e_recusa_o_que_saiu_do_ollama(ollama, config):
    nome, p = prov.perfil_por_nome(config, "ollama/gemma4:e4b")
    base = config.llm.perfis["local-gemma"]
    assert nome == "ollama/gemma4:e4b" and p.modelo == "gemma4:e4b"
    assert (p.context_window, p.max_tokens_saida, p.temperature) == (16384, 6000, 0.2)
    assert base.modelo == "gemma4:12b"  # o base não muda
    assert prov.perfil_por_nome(config, "ollama/gemma4")[1].modelo == "gemma4"  # gemma4 = gemma4:latest
    with pytest.raises(ValueError, match="não está mais instalado"):
        prov.perfil_por_nome(config, "ollama/llama3:8b")
    with pytest.raises(ValueError, match="desconhecido"):
        prov.perfil_por_nome(config, "nao-existe")
    # Ollama fora do ar: lista só o config.yaml; o nome detectado ainda resolve (a tarefa falha depois)
    ollama["fora"] = True
    prov._CACHE_DETECTADOS.clear()
    assert [d["nome"] for d in prov.listar_perfis(config)] == ["local-gemma", "externo"]
    assert prov.perfil_por_nome(config, "ollama/llama3:8b")[1].modelo == "llama3:8b"


def test_sem_perfil_ollama_local_nao_detecta(ollama, tmp_path):
    arq = tmp_path / "config.yaml"
    arq.write_text(
        'llm:\n  perfil_ativo: "x"\n  perfis:\n    x:\n      tipo: "openai_compat"\n      modelo: "m"\n',
        encoding="utf-8",
    )
    cfg = load_config(arq)
    assert prov.modelos_detectados(cfg) == []
    with pytest.raises(ValueError, match="desconhecido"):
        prov.perfil_por_nome(cfg, "ollama/gemma4:e4b")


def test_criar_perfil_no_config_acrescenta_no_fim_dos_perfis(ollama, config, tmp_path):
    arq = tmp_path / "config.yaml"
    _, p = prov.perfil_por_nome(config, "ollama/gemma4:e4b")
    assert cal.nome_para_perfil("gemma4:e4b", config.llm.perfis) == "local-gemma4-e4b"
    assert cal.nome_para_perfil("gemma4:latest", {"local-gemma4"}) == "local-gemma4-2"
    r = cal.criar_perfil_no_config("local-gemma4-e4b", p, arq)
    novo = arq.read_text(encoding="utf-8")
    assert novo.startswith(CONFIG.split("\n  embeddings:")[0].rstrip("\n") + "\n    local-gemma4-e4b:\n")
    assert novo.endswith('\n\n  embeddings:\n    modelo: "bge-m3"\n')
    d = yaml.safe_load(novo)["llm"]["perfis"]
    assert d["local-gemma4-e4b"] == {
        "tipo": "ollama",
        "base_url": "http://127.0.0.1:11434",
        "modelo": "gemma4:e4b",
        "context_window": 16384,
        "temperature": 0.2,
        "max_tokens_saida": 6000,
        "max_concorrencia": 1,
        "think": None,  # difere do padrão (False): herdado do base
    }
    assert Path(r["copia"]).read_text(encoding="utf-8") == CONFIG
    with pytest.raises(ValueError, match="Já existe"):
        cal.criar_perfil_no_config("local-gemma4-e4b", p, arq)
    with pytest.raises(ValueError, match="inválido"):
        cal.criar_perfil_no_config("com espaço", p, arq)
    # o modelo agora tem perfil: sai dos detectados
    assert [d["modelo"] for d in prov.modelos_detectados(load_config(arq))] == ["qwen2.5vl:7b"]


def test_api_lista_salva_no_caso_cria_perfil_e_audita(ollama, cfg, inst, caso):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario
    from kinsight.config import get_config

    arq = cfg.base_dir / "config.yaml"
    arq.write_text(CONFIG, encoding="utf-8")
    get_config.cache_clear()
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"})
        c.headers.update({"X-Kinsight": "1"})
        nomes = [p["nome"] for p in c.get("/api/llm/perfis").json()["perfis"]]
        assert "ollama/gemma4:e4b" in nomes and "ollama/bge-m3:latest" not in nomes
        assert c.put("/api/caso/config", json={"llm_perfil": "ollama/gemma4:e4b"}).status_code == 200
        r = c.put("/api/caso/config", json={"llm_perfil": "ollama/llama3:8b"})
        assert r.status_code == 400 and "não está mais instalado" in r.json()["detail"]

        assert c.post("/api/llm/perfis/local-gemma/criar", json={}).status_code == 400
        r = c.post("/api/llm/perfis/ollama/gemma4:e4b/criar", json={})
        assert r.status_code == 200 and r.json()["perfil"] == "local-gemma4-e4b"
        assert get_config().llm.perfis["local-gemma4-e4b"].modelo == "gemma4:e4b"  # vale sem reiniciar
        pf = c.get("/api/llm/perfis").json()
        por_nome = {p["nome"]: p for p in pf["perfis"]}
        # o caso continua com o nome detectado, que segue na lista para o seletor não ficar vazio
        assert pf["padrao"] == "ollama/gemma4:e4b" and por_nome["ollama/gemma4:e4b"]["detectado"]
        assert not por_nome["local-gemma4-e4b"]["detectado"]
        r = c.post("/api/llm/perfis/ollama/qwen2.5vl:7b/criar", json={"nome": "visao"})
        assert r.status_code == 200 and get_config().llm.perfis["visao"].modelo == "qwen2.5vl:7b"
    acoes = inst.execute("SELECT acao, alvo FROM auditoria WHERE acao = 'llm_perfil_criar' ORDER BY id").fetchall()
    assert [tuple(a) for a in acoes] == [("llm_perfil_criar", "local-gemma4-e4b"), ("llm_perfil_criar", "visao")]
