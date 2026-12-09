"""Nomes informados pelas fontes (agenda, contatos, perfis) — kinsight.nomes."""

from __future__ import annotations

from collections import Counter

import pytest
from fastapi.testclient import TestClient

from kinsight import tarefas
from kinsight.auth import criar_usuario
from kinsight.casos import abrir_caso
from kinsight.db import now_iso
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr
from kinsight.nomes import _escolher, atualizar_nomes, nome_de, usar_em_lote, variantes
from tests.ufdr_sintetico import CONTATO, gerar_ufdr

H = {"X-Kinsight": "1"}


def test_variantes_de_celular_brasileiro():
    assert variantes("5527991111111") == ["5527991111111", "552791111111"]
    assert variantes("552791111111") == ["552791111111", "5527991111111"]
    assert variantes("27991111111") == ["27991111111", "5527991111111", "552791111111"]
    assert variantes("100000000000099") == ["100000000000099"]  # id do Messenger: sem variantes


def test_escolha_prioridade_e_ordem_da_agenda():
    # Agenda vence o perfil; a grafia do contato do aplicativo vence a agenda reordenada pelo Cellebrite.
    nome, origem, alt = _escolher(
        {
            "agenda": Counter({"Souza Ana de": 1}),
            "contato_app": Counter({"Ana de Souza": 1}),
            "perfil": Counter({"Aninha": 3}),
        }
    )
    assert (nome, origem) == ("Ana de Souza", "contato_app")
    assert [a["nome"] for a in alt] == ["Souza Ana de", "Aninha"]
    nome, origem, _ = _escolher({"agenda": Counter({"Pedreiro": 1}), "contato_app": Counter({"Pedreiro": 1})})
    assert (nome, origem) == ("Pedreiro", "agenda")
    nome, origem, _ = _escolher({"perfil": Counter({"Zé": 1, "José": 5})})
    assert nome == "José"


@pytest.fixture
def importado(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "ufdr")
    fid = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (str(ufdr), now_iso())
    ).lastrowid
    ingerir_ufdr(
        conn, ufdr, fonte_id=fid, pasta_midia=tmp_path / "midia", timezone="America/Sao_Paulo", gap_sessao_min=60
    )
    return conn


def test_nomes_na_importacao(importado):
    conn = importado
    n = nome_de(conn, CONTATO)
    assert n == {"nome": "Contato Um", "origem": "agenda", "alternativas": n["alternativas"]}
    assert nome_de(conn, "5527944444444")["nome"] == "Banco"  # remetente do SMS
    # Remetente bruto (JID) também é chave, para o SQL ligar direto a audios.remetente.
    jid = conn.execute("SELECT remetente FROM audios WHERE remetente LIKE ? LIMIT 1", (f"{CONTATO}%",)).fetchone()
    if jid:
        assert nome_de(conn, jid[0])["nome"] == "Contato Um"
    assert atualizar_nomes(conn) == conn.execute("SELECT count(*) FROM nomes_fonte").fetchone()[0]


def test_usar_em_lote(importado):
    conn = importado
    r = usar_em_lote(conn, [CONTATO, "999"], usuario="ana")
    assert r == {"rotulados": 1, "pessoas_sugeridas": 1, "ignorados": ["999"]}
    assert {x[0] for x in conn.execute("SELECT rotulo FROM conversas WHERE numero = ?", (CONTATO,))} == {"Contato Um"}
    e = conn.execute("SELECT * FROM entidades WHERE nome = 'Contato Um'").fetchone()
    assert e["estado"] == "sugerida" and e["origem"] == "fonte"
    # De novo: a pessoa já existe; não duplica.
    assert usar_em_lote(conn, [CONTATO], usuario="ana")["pessoas_sugeridas"] == 0


def test_api_mostra_nomes(cfg, inst, caso, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u")
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr)}, usuario="teste", origem="cli")
    finally:
        conn.close()
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        r = c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers=H)
        assert r.status_code == 200
        convs = {x["numero"]: x for x in c.get("/api/conversas").json() if x["app"] == "whatsapp"}
        assert convs[CONTATO]["nome_fonte"] == "Contato Um" and convs[CONTATO]["nome_origem"] in ("conversa", "agenda")
        assert c.get("/api/conversas", params={"q": "Contato Um"}).json()
        d = c.get(f"/api/conversas/{convs[CONTATO]['id']}").json()
        assert d["nome_fonte"] == "Contato Um" and d["conta_nome"] == "Titular"
        assert any(a["remetente_nome"] for a in d["audios"])
        ps = {p["numero"]: p for p in c.get("/api/participantes").json()}
        assert ps[CONTATO]["nome_fonte"] == "Contato Um"
        r = c.post("/api/participantes/usar-nomes", json={"numeros": [CONTATO]}, headers=H)
        assert r.status_code == 200 and r.json()["rotulados"] == 1
        assert c.get(f"/api/conversas/{convs[CONTATO]['id']}").json()["rotulo"] == "Contato Um"
        # agenda grande (milhares de números) vai num lote só; os sem nome na fonte voltam como ignorados
        muitos = [CONTATO] + [f"5511{i:09d}" for i in range(6400)]
        r = c.post("/api/participantes/usar-nomes", json={"numeros": muitos, "pessoas": False}, headers=H)
        assert r.status_code == 200 and r.json()["rotulados"] == 1 and len(r.json()["ignorados"]) == 6400
