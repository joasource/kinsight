"""Personalização da interface: cada usuário lê e grava só as próprias preferências, por escopo."""

import json

import pytest
from fastapi.testclient import TestClient

from kinsight.auth import criar_usuario
from kinsight.db import set_meta

H = {"X-Kinsight": "1"}


@pytest.fixture
def client(banco, cfg, inst, caso):
    criar_usuario(inst, "ana", "senha-forte-123", "admin")
    criar_usuario(inst, "leo", "senha-forte-123", "usuario")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        yield c


def _login(c, user):
    assert c.post("/api/auth/login", json={"login": user, "senha": "senha-forte-123"}, headers=H).status_code == 200


def test_sem_login(client):
    assert client.get("/api/preferencias").status_code == 401
    assert client.put("/api/preferencias/usuario", json={"dados": {}}, headers=H).status_code == 401


def test_vazio_e_gravacao_por_escopo(client):
    _login(client, "ana")
    vazio = {"instalacao": {}, "travas": [], "usuario": {}, "pc": {}, "celular": {}}
    assert client.get("/api/preferencias").json() == vazio
    r = client.put("/api/preferencias/usuario", json={"dados": {"aparencia.tema": "claro"}}, headers=H)
    assert r.status_code == 200 and r.json() == {"dados": {"aparencia.tema": "claro"}}
    celular = {"navegacao.layout": "abas", "aparencia.texto": 110}
    client.put("/api/preferencias/celular", json={"dados": celular}, headers=H)
    p = client.get("/api/preferencias").json()
    assert p["usuario"] == {"aparencia.tema": "claro"}
    assert p["celular"] == celular
    assert p["pc"] == {}
    # Substitui a camada inteira; vazia apaga.
    client.put("/api/preferencias/usuario", json={"dados": {}}, headers=H)
    assert client.get("/api/preferencias").json()["usuario"] == {}


def test_cada_um_ve_so_as_suas(client):
    _login(client, "ana")
    client.put("/api/preferencias/usuario", json={"dados": {"aparencia.destaque": "ambar"}}, headers=H)
    _login(client, "leo")
    assert client.get("/api/preferencias").json()["usuario"] == {}


@pytest.mark.parametrize(
    "invalido",
    [
        {"Tema": "claro"},  # sem área
        {"aparencia.tema": {"x": 1}},  # objeto aninhado
        {"aparencia.tema": "x" * 3000},
        {f"area.k{i}": 1 for i in range(501)},
    ],
)
def test_recusa_forma_invalida(client, invalido):
    _login(client, "ana")
    r = client.put("/api/preferencias/usuario", json={"dados": invalido}, headers=H)
    assert r.status_code == 422


def test_escopo_invalido(client):
    _login(client, "ana")
    assert client.put("/api/preferencias/caso", json={"dados": {}}, headers=H).status_code == 422


def test_padrao_da_instalacao_e_travas(client, inst):
    set_meta(inst, "preferencias_instalacao", json.dumps({"aparencia.tema": "claro"}))
    set_meta(inst, "preferencias_travas", json.dumps(["aparencia.tema"]))
    inst.commit()
    _login(client, "leo")
    dados = {"aparencia.tema": "escuro", "aparencia.cantos": "retos"}
    r = client.put("/api/preferencias/usuario", json={"dados": dados}, headers=H)
    assert r.json() == {"dados": {"aparencia.cantos": "retos"}}  # a chave travada não é gravada
    p = client.get("/api/preferencias").json()
    assert p["instalacao"] == {"aparencia.tema": "claro"} and p["travas"] == ["aparencia.tema"]


def test_admin_define_padrao_e_travas(client):
    _login(client, "leo")
    corpo = {"dados": {"aparencia.tema": "claro"}, "travas": ["aparencia.tema"]}
    assert client.put("/api/admin/preferencias", json=corpo, headers=H).status_code == 403
    zerar = {"chaves": ["aparencia.tema"]}
    assert client.post("/api/admin/preferencias/zerar", json=zerar, headers=H).status_code == 403
    _login(client, "ana")
    r = client.put("/api/admin/preferencias", json=corpo, headers=H)
    assert r.status_code == 200
    assert r.json() == {"instalacao": {"aparencia.tema": "claro"}, "travas": ["aparencia.tema"]}
    _login(client, "leo")
    p = client.get("/api/preferencias").json()
    assert p["instalacao"] == {"aparencia.tema": "claro"} and p["travas"] == ["aparencia.tema"]
    # Trava sem valor na instalação vale o padrão do código; limpar tira tudo.
    _login(client, "ana")
    client.put("/api/admin/preferencias", json={"dados": {}, "travas": []}, headers=H)
    assert client.get("/api/preferencias").json()["travas"] == []


@pytest.mark.parametrize("corpo", [{"dados": {"Tema": 1}, "travas": []}, {"dados": {}, "travas": ["sem_ponto"]}])
def test_admin_recusa_padrao_invalido(client, corpo):
    _login(client, "ana")
    assert client.put("/api/admin/preferencias", json=corpo, headers=H).status_code == 422


def test_zerar_escolhas_dos_usuarios(client):
    _login(client, "leo")
    dados = {"aparencia.tema": "claro", "navegacao.inicio": "explorador"}
    client.put("/api/preferencias/usuario", json={"dados": dados}, headers=H)
    client.put("/api/preferencias/celular", json={"dados": {"aparencia.texto": 110}}, headers=H)
    _login(client, "ana")
    client.put("/api/preferencias/pc", json={"dados": {"aparencia.texto": 125}}, headers=H)
    r = client.post("/api/admin/preferencias/zerar", json={"chaves": ["aparencia.tema", "aparencia.texto"]}, headers=H)
    assert r.json() == {"usuarios": 2}
    assert client.get("/api/preferencias").json()["pc"] == {}
    _login(client, "leo")
    p = client.get("/api/preferencias").json()
    assert p["usuario"] == {"navegacao.inicio": "explorador"} and p["celular"] == {}
    _login(client, "ana")
    assert client.post("/api/admin/preferencias/zerar", json={"chaves": []}, headers=H).status_code == 422


def test_trava_guarda_a_escolha_antiga(client, inst):
    _login(client, "leo")
    client.put("/api/preferencias/usuario", json={"dados": {"aparencia.tema": "claro"}}, headers=H)
    set_meta(inst, "preferencias_travas", json.dumps(["aparencia.tema"]))
    inst.commit()
    r = client.put("/api/preferencias/usuario", json={"dados": {"aparencia.cantos": "retos"}}, headers=H)
    assert r.json() == {"dados": {"aparencia.cantos": "retos", "aparencia.tema": "claro"}}
