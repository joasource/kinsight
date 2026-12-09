"""Ajustes do analista sobre a análise por IA: categoria, menção, resumo; reanálise e descarte (dados sintéticos)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from kinsight import llm_ajustes
from kinsight.auth import criar_usuario
from kinsight.casos import ler_config
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import planejar
from tests.test_llm import Falso
from tests.usuarios import usuario

H = {"X-Kinsight": "1"}


@pytest.fixture
def analisado(banco):
    cc = ler_config(banco)
    Analisador(banco, Falso(), cc).executar(planejar(banco))
    banco.commit()
    return banco


def _item(c) -> int:
    return c.execute(
        "SELECT audio_id FROM llm_itens WHERE relevancia = 3 AND herdado_de IS NULL ORDER BY 1"
    ).fetchone()[0]


def _estado(c, i):
    cats = json.loads(c.execute("SELECT categorias FROM llm_itens WHERE audio_id = ?", (i,)).fetchone()[0])
    tabela = sorted(r[0] for r in c.execute("SELECT categoria FROM llm_item_categorias WHERE audio_id = ?", (i,)))
    mencoes = sorted((r[0], r[1]) for r in c.execute("SELECT tipo, valor FROM mencoes WHERE audio_id = ?", (i,)))
    return cats, tabela, mencoes


def test_tirar_categoria_e_mencao_e_desfazer(analisado):
    c, i = analisado, _item(analisado)
    antes = _estado(c, i)
    assert antes[0] == ["movimentacao_financeira"] and antes[2] == [("valor", "pix")]

    assert llm_ajustes.ajustar(c, i, "categoria", "remover", "movimentacao_financeira", "ana")
    assert llm_ajustes.ajustar(c, i, "mencao", "remover", "pix", "ana", tipo="valor")
    # o resultado lido por filtros e contagens já vem ajustado (llm_item_categorias incluída)
    assert _estado(c, i) == ([], [], [])

    assert llm_ajustes.desfazer(c, i) == 2
    assert _estado(c, i) == antes
    assert c.execute("SELECT count(*) FROM llm_ajustes").fetchone()[0] == 0


def test_por_categoria_e_mencao_e_contrario_desfaz(analisado):
    c, i = analisado, _item(analisado)
    llm_ajustes.ajustar(c, i, "categoria", "adicionar", "drogas", "ana")
    llm_ajustes.ajustar(c, i, "mencao", "adicionar", "Fulano", "ana", tipo="pessoa")
    cats, tab, mencoes = _estado(c, i)
    assert "drogas" in cats and "drogas" in tab and ("pessoa", "Fulano") in mencoes
    # tirar o que o próprio analista pôs apaga o ajuste (nada empilhado)
    llm_ajustes.ajustar(c, i, "categoria", "remover", "drogas", "ana")
    assert "drogas" not in _estado(c, i)[0]
    assert c.execute("SELECT count(*) FROM llm_ajustes WHERE campo = 'categoria'").fetchone()[0] == 0


def test_resumo_trocado_e_oculto(analisado):
    c, i = analisado, _item(analisado)
    original = c.execute("SELECT resumo FROM llm_itens WHERE audio_id = ?", (i,)).fetchone()[0]
    llm_ajustes.ajustar(c, i, "resumo", "substituir", "Anotação sem relação com droga.", "ana")
    assert c.execute("SELECT resumo FROM llm_itens WHERE audio_id = ?", (i,)).fetchone()[0].startswith("Anotação")
    llm_ajustes.ajustar(c, i, "resumo", "substituir", "", "ana")  # vazio oculta
    assert c.execute("SELECT resumo FROM llm_itens WHERE audio_id = ?", (i,)).fetchone()[0] is None
    llm_ajustes.desfazer(c, i)
    assert c.execute("SELECT resumo FROM llm_itens WHERE audio_id = ?", (i,)).fetchone()[0] == original


def test_ajuste_sobrevive_a_reanalise(analisado):
    c, i = analisado, _item(analisado)
    llm_ajustes.ajustar(c, i, "categoria", "remover", "movimentacao_financeira", "ana")
    llm_ajustes.ajustar(c, i, "mencao", "remover", "pix", "ana", tipo="valor")
    llm_ajustes.ajustar(c, i, "resumo", "substituir", "", "ana")
    c.commit()
    # a IA repete a mesma sugestão (apaga e regrava o resultado): o que o analista tirou continua fora
    Analisador(c, Falso(), ler_config(c), reanalisar=True).executar(planejar(c))
    assert _estado(c, i) == ([], [], [])
    assert c.execute("SELECT resumo FROM llm_itens WHERE audio_id = ?", (i,)).fetchone()[0] is None
    # e "desfazer" devolve o que a IA disse agora
    llm_ajustes.desfazer(c, i)
    assert _estado(c, i)[0] == ["movimentacao_financeira"]


def test_ajuste_so_vale_para_o_item(analisado):
    c = analisado
    i = _item(c)
    outro = c.execute(
        "SELECT audio_id FROM llm_itens WHERE relevancia = 3 AND audio_id != ? AND herdado_de IS NULL", (i,)
    ).fetchone()[0]
    llm_ajustes.ajustar(c, i, "categoria", "remover", "movimentacao_financeira", "ana")
    assert _estado(c, outro)[0] == ["movimentacao_financeira"]


def test_item_sem_analise_nao_ajusta(analisado):
    sem = analisado.execute("SELECT id FROM audios WHERE id NOT IN (SELECT audio_id FROM llm_itens)").fetchone()[0]
    assert llm_ajustes.ajustar(analisado, sem, "categoria", "adicionar", "x", "ana") is False


@pytest.fixture
def client(analisado, cfg, inst, caso):
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "leitor", caso, "leitura")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        assert (
            c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers=H).status_code == 200
        )
        yield c


def test_api_ajustes(client, analisado):
    i = _item(analisado)
    url = f"/api/audios/{i}/llm/ajustes"
    r = client.put(url, json={"campo": "categoria", "acao": "remover", "valor": "movimentacao_financeira"}, headers=H)
    assert r.status_code == 200 and r.json()["llm"]["categorias"] == []
    assert [a["campo"] for a in r.json()["llm"]["ajustes"]] == ["categoria"]
    r = client.put(url, json={"campo": "mencao", "acao": "remover", "tipo": "valor", "valor": "pix"}, headers=H)
    assert r.json()["llm"]["mencoes"] == []
    # o detalhe do item e o filtro por categoria já enxergam o ajuste
    assert client.get("/api/audios", params={"categoria": "movimentacao_financeira"}).json()["total"] == 2
    d = client.get(f"/api/audios/{i}").json()
    assert d["llm"]["categorias"] == [] and len(d["llm"]["ajustes"]) == 2
    assert analisado.execute("SELECT count(*) FROM auditoria WHERE acao = 'llm_ajuste'").fetchone()[0] == 2

    r = client.put(url, json={"campo": "categoria", "acao": "desfazer"}, headers=H)
    assert r.status_code == 200 and r.json()["llm"]["categorias"] == ["movimentacao_financeira"]
    assert r.json()["llm"]["ajustes"] == []


def test_api_ajustes_validacao_e_permissao(client, analisado, inst):
    i = _item(analisado)
    url = f"/api/audios/{i}/llm/ajustes"
    assert client.put(url, json={"campo": "categoria", "acao": "remover"}, headers=H).status_code == 400
    assert client.put(url, json={"campo": "mencao", "acao": "remover", "valor": "x"}, headers=H).status_code == 400
    assert (
        client.put(url, json={"campo": "categoria", "acao": "substituir", "valor": "x"}, headers=H).status_code == 400
    )
    assert client.put(url, json={"campo": "resumo", "acao": "remover"}, headers=H).status_code == 400
    sem = analisado.execute("SELECT id FROM audios WHERE id NOT IN (SELECT audio_id FROM llm_itens)").fetchone()[0]
    r = client.put(
        f"/api/audios/{sem}/llm/ajustes", json={"campo": "categoria", "acao": "adicionar", "valor": "x"}, headers=H
    )
    assert r.status_code == 404
    client.post("/api/auth/logout", headers=H)
    assert client.post(
        "/api/auth/login", json={"login": "leitor", "senha": "senha-forte-123"}, headers=H
    ).status_code in (200, 401)
    r = client.put(url, json={"campo": "categoria", "acao": "remover", "valor": "movimentacao_financeira"}, headers=H)
    assert r.status_code in (401, 403)


def test_descartar_esconde_categorias_e_mencoes_e_mudar_devolve(client, analisado):
    i = _item(analisado)
    antes = _estado(analisado, i)
    r = client.post(f"/api/audios/{i}/triagem", json={"acao": "descartar"}, headers=H)
    assert r.status_code == 200 and r.json()["llm"]["relevancia"] == 3  # a sugestão da IA fica; a decisão é do analista
    assert _estado(analisado, i) == ([], [], [])
    assert client.get("/api/audios", params={"categoria": "movimentacao_financeira"}).json()["total"] == 2
    r = client.post(f"/api/audios/{i}/triagem", json={"acao": "confirmar"}, headers=H)
    assert _estado(analisado, i) == antes
    client.post(f"/api/audios/{i}/triagem", json={"acao": "descartar"}, headers=H)
    client.post(f"/api/audios/{i}/triagem", json={"acao": "desfazer"}, headers=H)
    assert _estado(analisado, i) == antes


def test_descartar_nao_devolve_o_que_o_analista_tirou_de_proposito(client, analisado):
    i = _item(analisado)
    c = analisado
    llm_ajustes.ajustar(c, i, "mencao", "remover", "pix", "ana", tipo="valor")
    c.commit()
    client.post(f"/api/audios/{i}/triagem", json={"acao": "descartar"}, headers=H)
    client.post(f"/api/audios/{i}/triagem", json={"acao": "confirmar"}, headers=H)
    cats, _, mencoes = _estado(c, i)
    assert cats == ["movimentacao_financeira"] and mencoes == []  # a menção continua fora: foi decisão sua
