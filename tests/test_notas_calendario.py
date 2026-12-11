# ruff: noqa: E501  (as linhas largas ficam no bloco "fmt: skip" dos dados sintéticos)
"""Páginas Notas e Calendário: lista, filtros, busca, fonte fora, dia inteiro sem andar de dia, localizar e a API."""

from __future__ import annotations

import json
from zoneinfo import ZoneInfo

import pytest

from kinsight import calendario, notas
from tests.google_sintetico import gerar_dados
from tests.test_apple_itens import importado  # noqa: F401 — fixture (retorno da Apple sintético)
from tests.test_google_dados import importar

SP, TOQUIO = ZoneInfo("America/Sao_Paulo"), ZoneInfo("Asia/Tokyo")


def _item(c, fonte, conversa, nome, *, app, texto=None, ts=None, detalhes=None, **extra):
    cols = {
        "fonte_id": fonte, "nome": nome, "conversa_id": conversa, "tipo": "texto", "app": app, "texto": texto,
        "ts_epoch": ts, "origem": "ufdr", "detalhes": json.dumps(detalhes or {}),
    } | extra  # fmt: skip
    return c.execute(
        f"INSERT INTO audios({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())
    ).lastrowid


@pytest.fixture
def acervo(banco):
    c = banco
    fonte = c.execute("SELECT id FROM fontes").fetchone()[0]
    conta = c.execute("INSERT INTO contas(numero, email, app) VALUES ('icloud:a', 'a@x.com', 'icloud')").lastrowid
    outra = c.execute("INSERT INTO contas(numero, email, app) VALUES ('icloud:b', 'b@x.com', 'icloud')").lastrowid
    nota_c = c.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app) VALUES (?, 'notas', 'arquivos', 'notas')", (conta,)
    ).lastrowid
    nota_o = c.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app) VALUES (?, 'notas', 'arquivos', 'notas')", (outra,)
    ).lastrowid
    cal = c.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app, nome) VALUES (?, 'calendario:Trabalho', 'arquivos', 'calendario', "
        "'Calendário — Trabalho')",
        (conta,),
    ).lastrowid
    ids = {
        "n_velha": _item(c, fonte, nota_c, "Velha", app="notas", texto="Velha\ncorpo antigo", ts=1_600_000_000),
        "n_nova": _item(c, fonte, nota_c, "Compras", app="notas", texto="Compras\nleite\n\npão", ts=1_700_000_000,
                        detalhes={"data_aproximada": "aprox"}, ts_fonte="data_no_zip"),
        "n_outra": _item(c, fonte, nota_o, "Outra conta", app="notas", texto="Outra conta\nsegredo", ts=1_650_000_000),
        # 23:30 em São Paulo de 20/04 = 02:30 UTC de 21/04: o dia é o local
        "e_noite": _item(c, fonte, cal, "Jantar", app="calendario", texto="Jantar\nLocal: Casa\nLevar vinho\nsegunda linha",
                         ts=1_618_972_200, detalhes={"calendario": "Trabalho", "local": "Casa", "participantes": ["Ana"],
                                                     "repete": "FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20250630T000000Z",
                                                     "fim": "2021-04-21T03:30:00Z"}),
        # dia inteiro de 21/04 importado com o caso em São Paulo: meia-noite local = 03:00 UTC; fim exclusivo = 22/04
        "e_dia": _item(c, fonte, cal, "Feriado", app="calendario", texto="Feriado", ts=1_618_974_000,
                       detalhes={"calendario": "Trabalho", "dia_inteiro": True, "fim": "2021-04-22T03:00:00Z"}),
        "e_sem": _item(c, fonte, cal, "Sem data", app="calendario", texto="Sem data", detalhes={"calendario": "Trabalho"}),
    }  # fmt: skip
    c.commit()
    return c, fonte, ids


# ── notas ──


def test_notas_lista_filtros_e_busca(acervo):
    c, _, ids = acervo
    p = notas.listar(c)
    assert [n["id"] for n in p["itens"]] == [ids["n_nova"], ids["n_outra"], ids["n_velha"]]  # mais recente primeiro
    assert p["total"] == 3 and p["itens"][0]["trecho"] == "leite pão" and p["itens"][0]["data_aproximada"] is True
    assert [x["rotulo"] for x in notas.contas(c)] == ["a@x.com", "b@x.com"]
    conta = c.execute("SELECT id FROM contas WHERE numero = 'icloud:b'").fetchone()[0]
    assert [n["id"] for n in notas.listar(c, conta=conta)["itens"]] == [ids["n_outra"]]
    assert [n["id"] for n in notas.listar(c, q="segredo")["itens"]] == [ids["n_outra"]]  # busca no texto
    assert [n["id"] for n in notas.listar(c, q="velha")["itens"]] == [ids["n_velha"]]  # e no título
    assert notas.listar(c, q="100%")["total"] == 0  # % não vira curinga
    assert len(notas.listar(c, limite=2)["itens"]) == 2 and len(notas.listar(c, limite=2, pagina=1)["itens"]) == 1


def test_notas_abrir_preserva_quebras_e_fonte_fora(acervo):
    c, fonte, ids = acervo
    n = notas.abrir(c, ids["n_nova"])
    assert n["texto"] == "Compras\nleite\n\npão" and n["anexos"] == [] and n["aviso_data"] == "aprox"
    assert notas.abrir(c, ids["e_dia"]) is None  # evento não é nota
    c.execute("UPDATE fontes SET fora_em = '2025-01-01T00:00:00Z' WHERE id = ?", (fonte,))
    c.commit()
    assert notas.listar(c)["total"] == 0 and notas.contas(c) == [] and notas.abrir(c, ids["n_nova"]) is None


def test_notas_localizar(acervo):
    c, _, ids = acervo
    r = notas.localizar(c, item=ids["n_outra"])
    assert r["item"] == ids["n_outra"] and r["conta"] is not None
    conv = c.execute("SELECT conversa_id FROM audios WHERE id = ?", (ids["n_nova"],)).fetchone()[0]
    assert notas.localizar(c, conversa=conv)["item"] is None
    assert notas.localizar(c, item=ids["e_dia"]) is None and notas.localizar(c) is None


# ── calendário ──


def _por_titulo(p):
    return {e["titulo"]: e for e in p["itens"]}


def test_calendario_dias_e_ordem(acervo):
    c, _, _ids = acervo
    p = calendario.eventos(c, SP)
    assert [e["titulo"] for e in p["itens"]] == ["Jantar", "Feriado", "Sem data"]  # sem data no fim
    e = _por_titulo(p)
    assert (e["Jantar"]["dia"], e["Jantar"]["hora"]) == ("2021-04-20", "23:30")  # o dia local, não o do UTC
    assert e["Jantar"]["descricao"] == "Levar vinho\nsegunda linha" and e["Jantar"]["local"] == "Casa"
    assert e["Jantar"]["repete_texto"] == "toda semana (seg, qua), até 2025-06-30"
    assert (e["Feriado"]["dia"], e["Feriado"]["hora"], e["Feriado"]["dia_inteiro"]) == ("2021-04-21", None, True)
    assert e["Feriado"]["fim_dia"] is None  # o fim exclusivo (22/04) não vira um 2º dia
    assert e["Sem data"]["dia"] is None and e["Feriado"]["descricao"] == ""


def test_calendario_dia_inteiro_nao_anda_com_o_fuso(acervo):
    c, _, _ = acervo
    # o mesmo item lido com o fuso do caso trocado depois da importação: o dia inteiro continua em 21/04
    assert _por_titulo(calendario.eventos(c, TOQUIO))["Feriado"]["dia"] == "2021-04-21"
    assert _por_titulo(calendario.eventos(c, TOQUIO))["Jantar"]["dia"] == "2021-04-21"  # com hora, vale o fuso (11:30)
    # dia inteiro de vários dias: 21 e 22 e 23 (fim exclusivo 24)
    c.execute("UPDATE audios SET detalhes = json_set(detalhes, '$.fim', '2021-04-24T03:00:00Z') WHERE nome = 'Feriado'")
    e = _por_titulo(calendario.eventos(c, SP))["Feriado"]
    assert (e["dia"], e["fim_dia"]) == ("2021-04-21", "2021-04-23")


def test_calendario_intervalo_na_borda_e_filtros(acervo):
    c, _, ids = acervo
    ate = lambda **k: [e["titulo"] for e in calendario.eventos(c, SP, **k)["itens"]]  # noqa: E731
    assert ate(de="2021-04-20", ate="2021-04-20") == ["Jantar"]  # 23:30 local ainda é dia 20
    assert ate(de="2021-04-21", ate="2021-04-21") == ["Feriado"]
    assert ate(de="2021-04-22") == []  # com intervalo, o sem data sai
    assert ate(q="vinho") == ["Jantar"] and ate(q="ana") == ["Jantar"]  # descrição e participantes
    assert ate(q="casa") == ["Jantar"]
    cal = c.execute("SELECT id FROM conversas WHERE app = 'calendario'").fetchone()[0]
    assert len(ate(calendario=cal)) == 3 and ate(calendario=cal + 99) == []
    # o link direto a um evento sem data não passa por intervalo nenhum
    sem = c.execute("SELECT id FROM audios WHERE nome = 'Sem data'").fetchone()[0]
    assert [e["titulo"] for e in calendario.eventos(c, SP, item=sem, de="2021-04-20")["itens"]] == ["Sem data"]
    assert calendario.eventos(c, SP, item=ids["n_nova"])["total"] == 0  # nota não é evento
    cs = calendario.calendarios(c, SP)
    assert cs["calendarios"][0]["nome"] == "Trabalho" and cs["calendarios"][0]["n"] == 3
    assert (cs["primeiro_dia"], cs["ultimo_dia"]) == ("2021-04-20", "2021-04-21")


def test_calendario_fonte_fora_e_localizar(acervo):
    c, fonte, ids = acervo
    r = calendario.localizar(c, SP, item=ids["e_noite"])
    assert (r["dia"], r["item"]) == ("2021-04-20", ids["e_noite"])
    assert calendario.localizar(c, SP, item=ids["n_nova"]) is None
    assert calendario.localizar(c, SP, conversa=r["calendario"])["item"] is None and calendario.localizar(c, SP) is None
    c.execute("UPDATE fontes SET fora_em = '2025-01-01T00:00:00Z' WHERE id = ?", (fonte,))
    c.commit()
    assert calendario.eventos(c, SP)["total"] == 0 and calendario.calendarios(c, SP)["calendarios"] == []


def test_repete_texto():
    assert calendario.repete_texto(None) is None
    assert calendario.repete_texto("FREQ=DAILY;COUNT=5") == "todo dia, 5 vezes"
    assert calendario.repete_texto("FREQ=MONTHLY;INTERVAL=2") == "a cada 2 meses"
    assert calendario.repete_texto("coisa estranha") == "coisa estranha"


# ── API ──


def test_api(acervo, api):
    _c, _, ids = acervo
    lista = api.get("/api/notas").json()
    assert lista["total"] == 3 and lista["itens"][0]["titulo"] == "Compras"
    assert api.get("/api/notas/contas").json()["contas"][0]["n"] == 2
    assert api.get(f"/api/notas/{ids['n_nova']}").json()["texto"] == "Compras\nleite\n\npão"
    assert api.get(f"/api/notas/{ids['e_dia']}").status_code == 404
    assert api.get("/api/notas/localizar", params={"item": ids["n_nova"]}).json()["item"] == ids["n_nova"]
    assert api.get("/api/notas/localizar", params={"item": 1}).status_code == 404
    assert (
        api.post("/api/marcadores/aplicar", json={"ids": [ids["n_nova"]], "marcadores": ["prova"]}).status_code == 200
    )
    assert api.get("/api/notas", params={"q": "leite"}).json()["itens"][0]["marcadores"] == ["prova"]

    ev = api.get("/api/calendario/eventos", params={"de": "2021-04-20", "ate": "2021-04-21"}).json()
    assert [e["titulo"] for e in ev["itens"]] == ["Jantar", "Feriado"]
    assert api.get("/api/calendario/eventos", params={"de": "20/04/2021"}).status_code == 422
    assert api.get("/api/calendario/calendarios").json()["calendarios"][0]["n"] == 3
    loc = api.get("/api/calendario/localizar", params={"item": ids["e_noite"]}).json()
    assert loc["dia"] == "2021-04-20" and loc["item"] == ids["e_noite"]
    assert api.get("/api/calendario/localizar", params={"item": ids["n_nova"]}).status_code == 404


def test_casos_sem_acervo(api):
    assert api.get("/api/notas").json()["total"] == 0 and api.get("/api/notas/contas").json() == {"contas": []}
    assert api.get("/api/calendario/calendarios").json() == {
        "calendarios": [],
        "primeiro_dia": None,
        "ultimo_dia": None,
    }
    assert api.get("/api/calendario/eventos").json()["total"] == 0


# ── pelos importadores de verdade ──


def test_apple_importada(importado, conn):  # noqa: F811
    p = notas.listar(conn)
    assert p["total"] == 2
    com_anexo = next(n for n in p["itens"] if n["titulo"] == "Lista de compras")
    n = notas.abrir(conn, com_anexo["id"])
    assert n["texto"].startswith("Lista de compras") and n["data_aproximada"] and n["aviso_data"]
    assert [a["nome"] for a in n["anexos"]] == ["foto.jpg"] and n["anexos"][0]["tem_arquivo"] and n["origem"]
    e = {x["titulo"]: x for x in calendario.eventos(conn, SP)["itens"]}
    assert e["Reunião com o cliente"]["dia"] == "2021-04-19" and e["Reunião com o cliente"]["hora"] == "20:00"
    assert (
        e["Reunião com o cliente"]["participantes"] == ["Ana"]
        and e["Reunião com o cliente"]["calendario"] == "Trabalho"
    )
    assert e["Feriado"]["dia_inteiro"] and e["Feriado"]["dia"] == "2021-04-21"
    assert calendario.eventos(conn, TOQUIO)["itens"][2]["dia"] == "2021-04-21"  # o dia inteiro não anda


def test_google_importado(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g")
    importar(cfg, inst, caso, conn, tmp_path / "g")
    p = calendario.eventos(conn, SP)
    assert p["total"] == 2 and all(e["repete_texto"] is not None or e["excecao"] for e in p["itens"])
    assert any(e["meet"] for e in p["itens"]) and calendario.calendarios(conn, SP)["calendarios"][0]["nota"]
