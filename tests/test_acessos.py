"""Autorização por caso: cada usuário comum lê ou escreve só nos casos liberados; admin acessa todos."""

import pytest
from fastapi.testclient import TestClient

from kinsight.auth import criar_usuario, definir_acesso, editar_usuario, nivel_acesso
from tests.usuarios import usuario

H = {"X-Kinsight": "1"}


@pytest.fixture
def client(banco, cfg, inst, caso):
    from kinsight.casos import criar_caso

    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "leitor", caso, "leitura")
    usuario(inst, "analista", caso, "escrita")
    usuario(inst, "fora", caso, None)
    criar_caso(cfg, inst, "Outro Caso")  # caso novo: só admins enxergam
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        yield c


def _login(c, user):
    assert c.post("/api/auth/login", json={"login": user, "senha": "senha-forte-123"}, headers=H).status_code == 200


def _audio(c) -> int:
    return c.get("/api/audios").json()["itens"][0]["id"]


def test_sem_acesso_nao_enxerga(client):
    _login(client, "fora")
    assert client.get("/api/casos").json() == []
    assert client.get("/api/audios").status_code == 404
    assert client.get("/api/caso").status_code == 404
    assert client.get("/api/audios", params={"caso": "outro-caso"}, headers={"X-Kinsight-Caso": ""}).status_code == 404
    assert client.get("/api/fs").status_code == 403


def test_leitura_le_mas_nao_grava(client, caso):
    _login(client, "leitor")
    casos = client.get("/api/casos").json()
    assert [(c["slug"], c["acesso"]) for c in casos] == [(caso.slug, "leitura")]
    assert client.get("/api/caso").json()["acesso"] == "leitura"
    aid = _audio(client)
    r = client.put(f"/api/audios/{aid}/revisao", json={"relevancia": 2}, headers=H)
    assert r.status_code == 403 and "leitura" in r.json()["detail"]
    assert client.post("/api/tarefas", json={"operacao": "transcrever"}, headers=H).status_code == 403
    assert client.get("/api/fs").status_code == 403
    # Caso não liberado continua invisível.
    assert client.get("/api/audios", headers={"X-Kinsight-Caso": "outro-caso"}).status_code == 404


def test_escrita_grava(client, caso):
    _login(client, "analista")
    assert client.get("/api/caso").json()["acesso"] == "escrita"
    aid = _audio(client)
    assert client.put(f"/api/audios/{aid}/revisao", json={"relevancia": 2}, headers=H).status_code == 200
    assert client.get("/api/fs").status_code == 200
    assert client.get("/api/usuarios").status_code == 403


def test_admin_enxerga_todos(client):
    _login(client, "admin")
    casos = client.get("/api/casos").json()
    assert {c["slug"] for c in casos} == {"caso-teste", "outro-caso"}
    assert all(c["acesso"] == "escrita" for c in casos)


def test_gestao_de_acessos(client, caso):
    _login(client, "admin")
    uid = next(u["id"] for u in client.get("/api/usuarios").json() if u["login"] == "fora")
    por_caso = {a["slug"]: a["nivel"] for a in client.get(f"/api/usuarios/{uid}/acessos").json()}
    assert por_caso == {"caso-teste": None, "outro-caso": None}

    def mudar(slug, nivel, quem=uid):
        return client.put(f"/api/usuarios/{quem}/acessos/{slug}", json={"nivel": nivel}, headers=H)

    assert mudar("outro-caso", "leitura").json()["antes"] is None
    assert mudar("outro-caso", "escrita").json()["antes"] == "leitura"
    quem = {u["login"]: u["nivel"] for u in client.get("/api/casos/outro-caso/acessos").json()}
    assert quem == {"admin": "admin", "analista": None, "fora": "escrita", "leitor": None}
    acoes = [a["acao"] for a in client.get("/api/auditoria/instancia").json() if a["alvo"] == "fora @ outro-caso"]
    assert acoes == ["acesso_alterar", "acesso_conceder"]

    c2 = TestClient(client.app)
    c2.headers.update(client.headers)
    _login(c2, "fora")
    assert [c["slug"] for c in c2.get("/api/casos").json()] == ["outro-caso"]
    assert mudar("outro-caso", None).status_code == 200
    assert c2.get("/api/casos").json() == []  # vale na hora, sem novo login

    admin = next(u["id"] for u in client.get("/api/usuarios").json() if u["login"] == "admin")
    assert mudar("outro-caso", "leitura", admin).status_code == 422
    assert mudar("nao-existe", "leitura").status_code == 404


def test_promover_a_admin_limpa_acessos(inst, caso):
    criar_usuario(inst, "chefe", "senha-forte-123", "admin")
    uid = usuario(inst, "ana", caso, "leitura")
    editar_usuario(inst, uid, papel="admin")
    editar_usuario(inst, uid, papel="usuario")
    u = inst.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
    assert nivel_acesso(inst, u, caso.id) is None
    with pytest.raises(ValueError):
        definir_acesso(inst, uid, caso.id, "total", "t")


def test_migracao_papeis_globais(cfg, inst, caso):
    """Instância v1: analista → escrita e leitor → leitura em todos os casos; ambos viram "usuario"."""
    from kinsight.casos import criar_caso
    from kinsight.db import INSTANCIA_VERSION, init_instancia

    outro = criar_caso(cfg, inst, "Outro Caso")
    inst.execute("DROP TABLE acessos_caso")
    for login, papel in (("chefe", "admin"), ("ana", "analista"), ("leo", "leitor")):
        inst.execute(
            "INSERT INTO usuarios(login, senha_hash, papel, criado_em) VALUES (?, 'x', ?, 'agora')", (login, papel)
        )
    inst.execute("PRAGMA user_version = 1")
    inst.commit()

    init_instancia(inst)
    assert inst.execute("PRAGMA user_version").fetchone()[0] == INSTANCIA_VERSION
    papeis = dict(inst.execute("SELECT login, papel FROM usuarios").fetchall())
    assert papeis == {"chefe": "admin", "ana": "usuario", "leo": "usuario"}
    niveis = {
        (r[0], r[1]): r[2]
        for r in inst.execute(
            "SELECT u.login, c.slug, a.nivel FROM acessos_caso a JOIN usuarios u ON u.id = a.usuario_id "
            "JOIN casos c ON c.id = a.caso_id"
        )
    }
    assert niveis == {
        ("ana", caso.slug): "escrita",
        ("ana", outro.slug): "escrita",
        ("leo", caso.slug): "leitura",
        ("leo", outro.slug): "leitura",
    }
