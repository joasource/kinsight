"""Andamento das etapas da Central: etapa de cada tarefa, última execução e ritmo (``kinsight.andamento``)."""

from __future__ import annotations

import json

import pytest

from kinsight.andamento import andamento, etapas_da_tarefa


@pytest.fixture
def itens(conn):
    conn.execute("PRAGMA foreign_keys = OFF")
    for i, tipo in enumerate(["audio", "audio", "imagem", "documento", "video"], start=1):
        conn.execute("INSERT INTO audios(id, fonte_id, nome, tipo) VALUES (?, 1, ?, ?)", (i, f"item{i}", tipo))
    conn.commit()
    return conn


def _execucao(conn, tipo, params, ini, fim, estado="concluida", resultado=None, uid=None):
    conn.execute(
        "INSERT INTO execucoes(tipo, iniciado_em, finalizado_em, parametros, resultado, estado, usuario, origem, "
        "tarefa_uid) VALUES (?,?,?,?,?,?,?,?,?)",
        (tipo, ini, fim, json.dumps(params), json.dumps(resultado or {}), estado, "ana", "web", uid),
    )
    conn.commit()


def test_texto_dos_itens_vira_a_etapa_pelo_tipo(itens):
    p = lambda ids, passos, **kw: json.dumps({"itens": ids, "passos": passos} | kw)  # noqa: E731
    assert etapas_da_tarefa(itens, "processar_itens", p([1, 2], ["texto"])) == ["transcricao"]
    assert etapas_da_tarefa(itens, "processar_itens", p([3], ["texto"])) == ["texto_imagens"]
    assert etapas_da_tarefa(itens, "processar_itens", p([4], ["texto"])) == ["texto_documentos"]
    assert etapas_da_tarefa(itens, "processar_itens", p([5], ["texto"])) == ["fala_videos"]
    # Execução antiga (sem ``tipos``): valem os tipos dos itens, na ordem da Central.
    assert etapas_da_tarefa(itens, "processar_itens", p([1, 3, 4, 5], ["texto", "descricao", "classificar"])) == [
        "transcricao",
        "texto_imagens",
        "texto_documentos",
        "fala_videos",
        "descricao",
        "classificacao",
    ]
    # ``tipos`` restringe: itens de vários tipos, só o OCR das imagens.
    assert etapas_da_tarefa(itens, "processar_itens", p([1, 3, 4, 5], ["texto"], tipos=["imagem"])) == ["texto_imagens"]
    assert etapas_da_tarefa(itens, "processar_itens", p([1, 3], ["texto"], tipos=["audio", "imagem"])) == [
        "transcricao",
        "texto_imagens",
    ]
    # extrair_midia: as marcas dos parâmetros (sem elas, o padrão da operação) e a visão como etapa 3.
    assert etapas_da_tarefa(
        itens, "extrair_midia", json.dumps({"imagens": True, "documentos": False, "videos": False})
    ) == ["texto_imagens"]
    assert etapas_da_tarefa(itens, "extrair_midia", json.dumps({"visao": True, "videos": False})) == [
        "texto_imagens",
        "texto_documentos",
        "descricao",
    ]
    assert etapas_da_tarefa(itens, "extrair_midia", "{}") == ["texto_imagens", "texto_documentos", "fala_videos"]
    assert etapas_da_tarefa(itens, "detectar_rostos", "{}") == ["rostos"]
    assert etapas_da_tarefa(itens, "exportar", "{}") == []


def test_ultima_execucao_e_ritmo_das_execucoes_sozinhas(itens, inst, caso, cfg):
    # Dois áudios em 100 s: 50 s por item.
    _execucao(
        itens,
        "processar_itens",
        {"itens": [1, 2], "passos": ["texto"], "fontes": [1]},
        "2026-01-01T10:00:00Z",
        "2026-01-01T10:01:40Z",
    )
    # Sequência com tudo junto: conta como a última da classificação, mas não entra no ritmo de ninguém.
    _execucao(
        itens,
        "processar_itens",
        {"itens": [1, 3], "passos": ["texto", "classificar"]},
        "2026-01-02T10:00:00Z",
        "2026-01-02T12:00:00Z",
    )
    a = andamento(itens, inst, caso.id, cfg, [])["etapas"]
    assert a["transcricao"]["ritmo"] == {"segundos_por_item": 50.0, "base": "historico"}
    assert a["transcricao"]["ultima"]["iniciado_em"] == "2026-01-02T10:00:00Z"
    assert a["classificacao"]["ritmo"] is None
    assert a["classificacao"]["ultima"]["tarefa_id"] is None
    # Sem execução: a conta fixa da prévia, quando a operação tem uma.
    assert a["rostos"]["ultima"] is None and a["rostos"]["ritmo"]["base"] == "previa"
    assert a["sintese"] == {"ultima": None, "ritmo": None}

    _execucao(
        itens, "processar_itens", {"itens": [1], "passos": ["texto"]}, "2026-01-03T00:00:00Z", None, estado="falhou"
    )
    a = andamento(itens, inst, caso.id, cfg, [])["etapas"]["transcricao"]
    assert a["ultima"]["estado"] == "falhou"
    assert a["ritmo"]["segundos_por_item"] == 50.0  # a que falhou fica fora do ritmo

    assert a["ultima"]["fontes"] == []
    # Uma execução antiga que serve: o ritmo junta as duas (110 s para 4 itens).
    _execucao(
        itens,
        "processar_itens",
        {"itens": [1, 2], "passos": ["texto"]},
        "2025-01-01T00:00:00Z",
        "2025-01-01T00:00:10Z",
    )
    assert andamento(itens, inst, caso.id, cfg, [])["etapas"]["transcricao"]["ritmo"]["segundos_por_item"] == 27.5


def test_ultima_execucao_aponta_a_tarefa(itens, inst, caso, cfg):
    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, origem, criado_em) "
        "VALUES ('u-1', ?, 'indexar_busca', 't', '{}', 'concluida', 'web', '2026-01-01T00:00:00Z')",
        (caso.id,),
    )
    inst.commit()
    tid = inst.execute("SELECT id FROM tarefas WHERE uid = 'u-1'").fetchone()[0]
    _execucao(itens, "indexar_busca", {"fontes": [1]}, "2026-01-01T10:00:00Z", "2026-01-01T10:00:05Z", uid="u-1")
    u = andamento(itens, inst, caso.id, cfg, [])["etapas"]["busca"]["ultima"]
    assert u["tarefa_id"] == tid and u["fontes"] == [1] and u["estado"] == "concluida"


def test_ritmo_dos_rostos_pelo_resultado(itens, inst, caso, cfg):
    _execucao(
        itens,
        "detectar_rostos",
        {"fontes": [2]},
        "2026-01-01T00:00:00Z",
        "2026-01-01T00:00:30Z",
        resultado={"examinados": 50, "herdados": 10, "sem_arquivo": 0},
    )
    a = andamento(itens, inst, caso.id, cfg, [])["etapas"]["rostos"]
    assert a["ritmo"] == {"segundos_por_item": 0.5, "base": "historico"}
    assert a["ultima"]["fontes"] == [2] and a["ultima"]["usuario"] == "ana"


def test_tarefas_ativas_com_as_etapas(itens, inst, caso, cfg):
    ativas = [
        {"id": 7, "operacao": "processar_itens", "parametros": json.dumps({"itens": [3], "passos": ["descricao"]})},
        {"id": 8, "operacao": "agrupar_vozes", "parametros": "{}"},
    ]
    assert andamento(itens, inst, caso.id, cfg, ativas)["ativas"] == [
        {"tarefa_id": 7, "etapas": ["descricao"]},
        {"tarefa_id": 8, "etapas": ["vozes"]},
    ]


def test_api_responde_com_o_caso_sem_execucao(api, inst, caso):
    r = api.get("/api/processamento/andamento")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ativas"] == [] and d["etapas"]["sintese"] == {"ultima": None, "ritmo": None}
    assert set(d["etapas"]) >= {
        "transcricao",
        "texto_imagens",
        "texto_documentos",
        "fala_videos",
        "descricao",
        "classificacao",
        "rostos",
        "vozes",
        "busca",
    }


def test_ritmo_do_ocr_so_conta_a_execucao_so_de_imagens(itens, inst, caso, cfg):
    # Um item de imagem em 8 s com ``tipos``: 8 s por item só no OCR; sem execução, a conta da prévia.
    a = andamento(itens, inst, caso.id, cfg, [])["etapas"]
    assert a["texto_imagens"]["ritmo"]["base"] == "previa"
    assert a["texto_documentos"]["ritmo"]["segundos_por_item"] > 0 and a["fala_videos"]["ritmo"]["base"] == "previa"
    _execucao(
        itens,
        "processar_itens",
        {"itens": [3], "passos": ["texto"], "tipos": ["imagem"]},
        "2026-01-01T00:00:00Z",
        "2026-01-01T00:00:08Z",
    )
    a = andamento(itens, inst, caso.id, cfg, [])["etapas"]
    assert a["texto_imagens"]["ritmo"] == {"segundos_por_item": 8.0, "base": "historico"}
    assert a["texto_documentos"]["ultima"] is None
