"""API e CLI do cruzamento entre casos: papéis, contrato e respostas."""

from __future__ import annotations

import json

import pytest

from kinsight.entre_casos import consulta
from tests import entre_casos_sintetico as s

COMUM = "telefone:552781112222"


@pytest.fixture
def cena(cfg, inst):
    consulta._cache.clear()
    return s.cenario(cfg, inst)


@pytest.fixture
def api(cena):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight": "1"})
        yield c


def _entrar(api, login: str) -> None:
    api.post("/api/auth/logout")
    assert api.post("/api/auth/login", json={"login": login, "senha": s.SENHA}).status_code == 200


def test_sem_sessao(api):
    for rota in ("", "/casos", f"/chave?chave={COMUM}", "/ignorados"):
        assert api.get("/api/entre-casos" + rota).status_code == 401


def test_leitura(api, cena):
    _entrar(api, "leitora")
    casos = api.get("/api/entre-casos/casos").json()
    assert [(c["slug"], c["nivel"], c["participa"]) for c in casos] == [
        ("alfa", "leitura", True),
        ("beta", "leitura", True),
    ]
    r = api.get("/api/entre-casos", params={"limite": 2, "offset": 1, "tipos": "telefone,cpf,grupo"})
    assert r.status_code == 200, r.text
    assert len(r.json()["chaves"]) == 2 and r.json()["total"] >= 3
    r = api.get("/api/entre-casos/chave", params={"chave": "52998224725"})
    assert r.status_code == 200 and [k["tipo"] for k in r.json()["chaves"]] == ["cpf"]
    assert api.get("/api/entre-casos/chave", params={"chave": s.FOTO}).json()["chaves"][0]["casos"][0]["papeis"]

    assert api.get("/api/entre-casos/chave", params={"chave": "nada disso"}).status_code == 400
    assert api.get("/api/entre-casos", params={"tipos": "nome"}).status_code == 400
    sem_acesso = api.get("/api/entre-casos", params={"casos": "gama"})
    inexistente = api.get("/api/entre-casos", params={"casos": "zeta"})
    assert sem_acesso.status_code == inexistente.status_code == 404
    assert sem_acesso.json()["detail"].replace("gama", "zeta") == inexistente.json()["detail"]


def test_filtros_da_mesa(api, cena):
    _entrar(api, "analista")
    simples = api.get("/api/entre-casos").json()
    assert "facetas" not in simples or simples["facetas"] is None
    params = {
        "forcas": "forte,media",
        "papeis": "conversa,grupo",
        "decisao": "sem_decisao",
        "foco": "alfa",
        "ordenar": "dado",
        "direcao": "desc",
        "facetas": True,
    }
    r = api.get("/api/entre-casos", params=params)
    assert r.status_code == 200, r.text
    assert r.json()["total"] >= 1 and r.json()["facetas"]["tipos"]
    assert r.json()["matriz"][0]["casos"] == ["alfa", "beta"] and r.json()["periodo"]["inicio"]
    for errado in ("forcas", "papeis", "decisao", "ordenar", "direcao"):
        r = api.get("/api/entre-casos", params={errado: "outro"})
        assert r.status_code == 400 and "inválid" in r.json()["detail"], errado


def test_escrita(api, cena, inst):
    decisao = {"casos": ["alfa", "beta"], "chave": COMUM, "decisao": "descartado"}
    _entrar(api, "leitora")
    assert api.post("/api/entre-casos/decisao", json=decisao).status_code == 403
    assert api.post("/api/entre-casos/indexar", json={"casos": ["alfa"]}).status_code == 403
    assert not inst.execute("SELECT 1 FROM tarefas").fetchone()

    _entrar(api, "analista")
    assert api.post("/api/entre-casos/decisao", json=decisao, headers={"X-Kinsight": ""}).status_code == 403
    assert api.post("/api/entre-casos/decisao", json=decisao).json() == {"ok": True}
    [d] = api.get("/api/entre-casos/descartados").json()
    assert (f"{d['tipo']}:{d['chave']}", [c["slug"] for c in d["casos"]]) == (COMUM, ["alfa", "beta"])
    assert api.post("/api/entre-casos/decisao", json=decisao | {"decisao": None}).json() == {"ok": True}
    assert api.post("/api/entre-casos/decisao", json=decisao | {"decisao": None}).status_code == 404
    assert api.post("/api/entre-casos/decisao", json=decisao | {"casos": ["alfa", "gama"]}).status_code == 404
    assert api.post("/api/entre-casos/indexar", json={"casos": ["alfa", "gama"]}).status_code == 404
    r = api.post("/api/entre-casos/indexar", json={"casos": ["alfa", "beta"]})
    assert r.status_code == 200, r.text
    assert [t["operacao"] for t in r.json()["tarefas"]] == ["indexar_cruzamento"] * 2 and r.json()["erros"] == []


def test_ignorados_so_admin(api, cena):
    corpo = {"chave": COMUM, "motivo": "número do órgão"}
    _entrar(api, "analista")
    assert api.get("/api/entre-casos/ignorados").status_code == 403
    assert api.post("/api/entre-casos/ignorados", json=corpo).status_code == 403
    assert api.delete("/api/entre-casos/ignorados", params={"chave": COMUM}).status_code == 403
    _entrar(api, "admin")
    assert api.post("/api/entre-casos/ignorados", json=corpo).json() == {"ok": True}
    [i] = api.get("/api/entre-casos/ignorados").json()
    assert (i["tipo"], i["motivo"], i["criado_por"]) == ("telefone", "número do órgão", "admin")
    assert api.delete("/api/entre-casos/ignorados", params={"chave": COMUM}).json() == {"ok": True}
    assert api.delete("/api/entre-casos/ignorados", params={"chave": COMUM}).status_code == 404


def test_cli(cfg, inst, cena):
    from typer.testing import CliRunner

    from kinsight.cli import app

    cli = CliRunner()
    r = cli.invoke(app, ["entre-casos", "cruzar", "--json"])
    assert r.exit_code == 0, r.output
    assert [c["slug"] for c in json.loads(r.output)["casos"]] == ["alfa", "beta", "gama"]
    r = cli.invoke(app, ["entre-casos", "cruzar", "--caso", "alfa", "--caso", "beta"])
    assert r.exit_code == 0 and "chaves ·" in r.output, r.output
    r = cli.invoke(app, ["entre-casos", "onde", "cpf:529.982.247-25", "--json"])
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["chaves"][0]["chave"] == "52998224725"
    r = cli.invoke(app, ["entre-casos", "onde", COMUM])
    assert r.exit_code == 0 and "conversa" in r.output, r.output
    assert cli.invoke(app, ["entre-casos", "onde", "nada disso"]).exit_code == 1
