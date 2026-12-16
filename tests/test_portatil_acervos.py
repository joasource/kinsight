"""Caso portátil: os dados das páginas de acervo (Notas, Calendário, Arquivos, Atividade, Fotos) saem só dos itens do
pacote e respeitam as camadas do recorte."""

from __future__ import annotations

import json

import pytest

from kinsight.db import now_iso
from kinsight.export.leitor.recorte import Recorte
from kinsight.export.portatil import acervos

TZ = "America/Sao_Paulo"


@pytest.fixture
def acervo(conn):
    agora = now_iso()
    fonte = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('apple', 'sintetica', ?)", (agora,)
    ).lastrowid

    def conversa(app, jid):
        return conn.execute(
            "INSERT INTO conversas(app, jid, tipo, nome) VALUES (?, ?, 'individual', ?)", (app, jid, jid)
        ).lastrowid

    def item(cid, app, nome, texto="", tipo="texto", detalhes=None):
        return conn.execute(
            """INSERT INTO audios(fonte_id, conversa_id, app, tipo, nome, texto, ts_epoch, ts_utc, detalhes, sha256)
               VALUES (?, ?, ?, ?, ?, ?, 1700000000, '2023-11-14T22:13:20Z', ?, ?)""",
            (fonte, cid, app, tipo, nome, texto, json.dumps(detalhes or {}), nome.encode().hex()),
        ).lastrowid

    ids = {}
    n = conversa("notas", "notas")
    ids["nota"] = item(n, "notas", "Nota dentro", "Nota dentro\ncorpo")
    ids["nota_fora"] = item(n, "notas", "SEGREDO nota fora", "SEGREDO corpo")
    c = conversa("calendario", "agenda")
    ids["evento"] = item(c, "calendario", "Reunião")
    ids["evento_fora"] = item(c, "calendario", "SEGREDO evento fora")
    d = conversa("icloud_drive", "drive:docs/contratos")
    ids["arquivo"] = item(d, "icloud_drive", "contrato.pdf", tipo="documento")
    df = conversa("icloud_drive", "drive:SEGREDO-pasta")
    ids["arquivo_fora"] = item(df, "icloud_drive", "SEGREDO arquivo.pdf", tipo="documento")
    a = conversa("google_atividade", "atividade")
    ids["busca"] = item(
        a, "google_atividade", "Pesquisou algo", detalhes={"atividade": {"grupo": "pesquisa", "produto": "Busca"}}
    )
    ids["navegou"] = item(
        a, "google_atividade", "Visitou", detalhes={"atividade": {"grupo": "navegacao", "produto": "Chrome"}}
    )
    ids["atividade_fora"] = item(
        a, "google_atividade", "SEGREDO atividade", detalhes={"atividade": {"produto": "SEGREDO"}}
    )
    f = conversa("google_fotos", "fotos")
    gps = {"google_fotos": {"local": {"lat": -20.0, "lon": -40.0}, "albuns": ["Viagem"]}}
    ids["foto"] = item(f, "google_fotos", "IMG_1.jpg", tipo="imagem", detalhes=gps)
    ids["foto_fora"] = item(
        f, "google_fotos", "SEGREDO.jpg", tipo="imagem", detalhes={"google_fotos": {"albuns": ["SEGREDO album"]}}
    )
    conn.commit()
    dentro = sorted(v for k, v in ids.items() if not k.endswith("_fora"))
    return conn, ids, dentro


def test_so_o_que_esta_no_pacote(acervo):
    conn, ids, dentro = acervo
    d = acervos.gerar(conn, TZ, dentro, Recorte())
    assert set(d) == set(acervos.PAGINAS)
    assert "SEGREDO" not in json.dumps(d, ensure_ascii=False)
    assert [x["id"] for x in d["notas"]["itens"]] == [ids["nota"]]
    assert d["notas"]["contas"][0]["n"] == 1
    assert d["calendario"]["calendarios"][0]["n"] == 1
    assert d["arquivos"]["raizes"][0]["n"] == 1
    assert [(x["id"], x["caminho"]) for x in d["arquivos"]["itens"]] == [(ids["arquivo"], "docs/contratos")]
    assert {x["id"]: x["fora"] for x in d["atividade"]["itens"]} == {ids["busca"]: False, ids["navegou"]: True}
    assert d["fotos"]["filtros"]["total"] == 1


def test_a_view_temporaria_nao_fica(acervo):
    conn, _, dentro = acervo
    total = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    acervos.gerar(conn, TZ, dentro, Recorte())
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == total
    assert not conn.execute("SELECT 1 FROM sqlite_temp_master WHERE name IN ('audios', 'portatil_acervo')").fetchall()


def test_pagina_sem_item_nao_existe(acervo):
    conn, ids, _ = acervo
    assert set(acervos.gerar(conn, TZ, [ids["nota"]], Recorte())) == {"notas"}
    assert acervos.gerar(conn, TZ, [], Recorte()) == {}


def test_camadas(acervo):
    conn, ids, dentro = acervo
    conn.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (?, 'Alvo')", (ids["nota"],))
    sem = acervos.gerar(conn, TZ, dentro, Recorte(camadas=frozenset()))
    assert sem["notas"]["itens"][0]["marcadores"] == [] and sem["notas"]["marcadores"] == []
    assert sem["notas"]["itens"][0]["sha256"] is None
    assert sem["arquivos"]["itens"][0]["sha256"] is None
    foto = sem["fotos"]
    assert not foto["itens"][0]["gps"] and foto["itens"][0]["albuns"] == [] and foto["filtros"]["albuns"] == []
    com = acervos.gerar(conn, TZ, dentro, Recorte(camadas=frozenset({"origem", "hashes"})))
    assert com["fotos"]["itens"][0]["gps"] and com["fotos"]["itens"][0]["albuns"] == ["Viagem"]
