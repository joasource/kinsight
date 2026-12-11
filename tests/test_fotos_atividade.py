# ruff: noqa: E501  (as linhas largas ficam nos blocos "fmt: skip" dos dados sintéticos)
"""Páginas Fotos e Atividade: lista, filtros, GPS × lugar reconhecido, corte padrão da atividade, fonte fora, localizar e API."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from kinsight import atividade, fotos_acervo, tarefas
from kinsight.ingest.google import inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from tests import google_sintetico as s
from tests.apple_sintetico import gerar_fotos, gerar_retorno
from tests.test_google_dados import importar

SP, TOQUIO = ZoneInfo("America/Sao_Paulo"), ZoneInfo("Asia/Tokyo")
T0 = 1_700_000_000  # 2023-11-14 22:13:20 UTC = 19:13:20 em São Paulo


def _item(c, fonte, conversa, nome, *, app, tipo="imagem", ts=T0, detalhes=None, **extra):
    cols = {
        "fonte_id": fonte, "nome": nome, "conversa_id": conversa, "tipo": tipo, "app": app, "ts_epoch": ts,
        "ts_utc": "2023-11-14T22:13:20Z" if ts else None, "origem": "ufdr", "ts_fonte": "data_original", "sessao": 0, "detalhes": json.dumps(detalhes or {}),
    } | extra  # fmt: skip
    return c.execute(
        f"INSERT INTO audios({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())
    ).lastrowid


def _anexo(c, item, seq, *, vinculo=None, tipo="imagem", arquivo="x.jpg"):
    return c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, arquivo_local, vinculo) VALUES (?, ?, ?, 'a', ?, ?)",
        (item, seq, tipo, arquivo, vinculo),
    ).lastrowid


@pytest.fixture
def acervo(banco):
    c = banco
    fonte = c.execute("SELECT id FROM fontes").fetchone()[0]
    apple = c.execute("INSERT INTO contas(numero, email, app) VALUES ('icloud:a', 'a@x.com', 'icloud')").lastrowid
    goog = c.execute("INSERT INTO contas(numero, email, app) VALUES ('google:1', 'g@x.com', 'google')").lastrowid
    cv_i = c.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app) VALUES (?, 'fotos_icloud', 'arquivos', 'fotos_icloud')",
        (apple,),
    ).lastrowid
    cv_g = c.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app) VALUES (?, 'google_fotos', 'arquivos', 'google_fotos')",
        (goog,),
    ).lastrowid
    ids, anexos = {}, {}
    ids["i_foto"] = _item(
        c,
        fonte,
        cv_i,
        "IMG_1.HEIC",
        app="fotos_icloud",
        ts=T0,
        detalhes={"pasta": "PersonalLibrary", "par_live": ["IMG_1.MOV"]},
    )
    ids["i_mov"] = _item(
        c, fonte, cv_i, "IMG_1.MOV", app="fotos_icloud", tipo="video", ts=T0 + 1, detalhes={"par_live": ["IMG_1.HEIC"]}
    )
    ids["i_apagada"] = _item(c, fonte, cv_i, "IMG_2.JPG", app="fotos_icloud", ts=T0 - 86400 * 40, deleted=1)
    ids["g_gps"] = _item(
        c,
        fonte,
        cv_g,
        "gps.jpg",
        app="google_fotos",
        ts=T0 + 100,
        detalhes={"google_fotos": {"local": {"lat": -20.3, "lon": -40.29}, "albuns": ["Viagem"]}},
    )
    # palpite do Google: lugar reconhecido, nunca GPS
    ids["g_palpite"] = _item(
        c,
        fonte,
        cv_g,
        "ponte.heic",
        app="google_fotos",
        ts=T0 + 200,
        detalhes={
            "google_fotos": {"ponto_sugerido": [{"nome": "Ponte", "pontuacao": 0.3}], "albuns": ["Viagem", "Obra"]}
        },
    )
    ids["g_live"] = _item(c, fonte, cv_g, "live.heic", app="google_fotos", ts=T0 + 300, detalhes={"google_fotos": {}})
    ids["g_video"] = _item(c, fonte, cv_g, "filme.mp4", app="google_fotos", tipo="video", ts=T0 + 400)
    ids["g_sem_data"] = _item(c, fonte, cv_g, "semdata.png", app="google_fotos", ts=None)
    anexos["g_live_foto"] = _anexo(c, ids["g_live"], 1)
    anexos["g_live_video"] = _anexo(c, ids["g_live"], 2, vinculo="live", tipo="video", arquivo="v.mov")
    anexos["g_gps"] = _anexo(c, ids["g_gps"], 1)
    c.commit()
    return c, fonte, ids, anexos


def _nomes(c, **f):
    return [x["nome"] for x in fotos_acervo.listar(c, SP, **f)["itens"]]


def test_filtros_contagens(acervo):
    c, _, _, _ = acervo
    f = fotos_acervo.filtros(c)
    assert f["total"] == 8 and f["com_gps"] == 1 and f["com_lugar"] == 1 and f["videos"] == 2 and f["apagadas"] == 1
    assert f["live"] == 3  # o par do iCloud (as duas metades) e a Live Photo do Google
    assert [x["rotulo"] for x in f["contas"]] == ["Fotos do iCloud — a@x.com", "Google Fotos — g@x.com"]
    assert f["albuns"] == [{"nome": "Obra", "n": 1}, {"nome": "Viagem", "n": 2}]


def test_ordem_meses_e_sem_data(acervo):
    c, _, ids, _ = acervo
    p = fotos_acervo.listar(c, SP)
    assert p["total"] == 8 and p["itens"][-1]["id"] == ids["g_sem_data"]  # sem data no fim
    assert [x["id"] for x in p["itens"][:2]] == [ids["g_video"], ids["g_live"]]  # a mais recente primeiro
    assert p["meses"] == [{"mes": "2023-11", "n": 6}, {"mes": "2023-10", "n": 1}, {"mes": None, "n": 1}]
    antigas = fotos_acervo.listar(c, SP, ordem="antigas")
    assert antigas["itens"][0]["id"] == ids["i_apagada"] and antigas["itens"][-1]["id"] == ids["g_sem_data"]
    assert [m["mes"] for m in antigas["meses"]] == ["2023-10", "2023-11", None]
    # o mês é o do fuso do caso: 22:13 UTC de 14/11 é 07:13 de 15/11 em Tóquio, mas não muda de mês; 30/11 23:30 sim
    c.execute("UPDATE audios SET ts_epoch = 1701387000 WHERE id = ?", (ids["g_video"],))  # 2023-11-30 23:30 UTC
    assert next(x for x in fotos_acervo.listar(c, SP)["itens"] if x["id"] == ids["g_video"])["mes"] == "2023-11"
    assert next(x for x in fotos_acervo.listar(c, TOQUIO)["itens"] if x["id"] == ids["g_video"])["mes"] == "2023-12"


def test_paginacao_estavel(acervo):
    c, _, _, _ = acervo
    todas = [x["id"] for x in fotos_acervo.listar(c, SP, limite=100)["itens"]]
    p0, p1 = fotos_acervo.listar(c, SP, limite=5), fotos_acervo.listar(c, SP, limite=5, pagina=1)
    assert [x["id"] for x in p0["itens"] + p1["itens"]] == todas and p1["meses"] == [] and p0["meses"]


def test_gps_nao_se_confunde_com_lugar_reconhecido(acervo):
    c, _, ids, _ = acervo
    por = {x["id"]: x for x in fotos_acervo.listar(c, SP)["itens"]}
    assert por[ids["g_gps"]]["gps"] and not por[ids["g_gps"]]["lugar_reconhecido"]
    assert por[ids["g_palpite"]]["lugar_reconhecido"] and not por[ids["g_palpite"]]["gps"]
    assert not any(
        x["gps"] or x["lugar_reconhecido"] for k, x in por.items() if k not in (ids["g_gps"], ids["g_palpite"])
    )
    assert _nomes(c, com_gps=True) == ["gps.jpg"] and _nomes(c, com_lugar=True) == ["ponte.heic"]


def test_filtros_de_tipo_origem_conta_album_datas(acervo):
    c, *_ = acervo
    assert set(_nomes(c, tipo="live")) == {"IMG_1.HEIC", "IMG_1.MOV", "live.heic"}
    assert set(_nomes(c, tipo="video")) == {"IMG_1.MOV", "filme.mp4"}
    assert "filme.mp4" not in _nomes(c, tipo="foto") and len(_nomes(c, tipo="foto")) == 6
    assert len(_nomes(c, origem="fotos_icloud")) == 3 and len(_nomes(c, origem="google_fotos")) == 5
    conta = c.execute("SELECT id FROM contas WHERE numero = 'icloud:a'").fetchone()[0]
    assert len(_nomes(c, conta=conta)) == 3
    assert set(_nomes(c, album="Viagem")) == {"gps.jpg", "ponte.heic"} and _nomes(c, album="Inexistente") == []
    assert _nomes(c, apagadas=True) == ["IMG_2.JPG"]
    assert len(_nomes(c, de="2023-11-14", ate="2023-11-14")) == 6  # as sem data e a de outubro ficam de fora
    assert _nomes(c, ate="2023-10-31") == ["IMG_2.JPG"]
    assert _nomes(c, q="ponte") == ["ponte.heic"] and _nomes(c, q="100%") == []


def test_miniatura_e_live(acervo):
    c, _, ids, anexos = acervo
    por = {x["id"]: x for x in fotos_acervo.listar(c, SP)["itens"]}
    assert por[ids["g_live"]]["anexo_id"] == anexos["g_live_foto"] and por[ids["g_live"]]["live"]  # não o vídeo
    assert por[ids["g_gps"]]["anexo_id"] == anexos["g_gps"] and por[ids["g_video"]]["anexo_id"] is None  # sem arquivo
    assert por[ids["i_foto"]]["live"] and por[ids["i_mov"]]["live"] and not por[ids["g_palpite"]]["live"]
    assert por[ids["g_gps"]]["origem"] == "google_fotos" and por[ids["g_gps"]]["conta"] == "g@x.com"


def test_fonte_fora_duplicata_e_marcadores(acervo):
    c, fonte, ids, _ = acervo
    assert fotos_acervo.ids_validos(c, [ids["g_gps"], 1, ids["i_foto"]]) == [ids["g_gps"], ids["i_foto"]]
    from kinsight import marcadores

    marcadores.aplicar(c, [ids["g_gps"]], ["prova"], False, "teste")
    assert next(x for x in fotos_acervo.listar(c, SP)["itens"] if x["id"] == ids["g_gps"])["marcadores"] == ["prova"]
    c.execute("UPDATE audios SET duplicata_de = ? WHERE id = ?", (ids["g_gps"], ids["g_palpite"]))
    assert fotos_acervo.listar(c, SP)["total"] == 7  # a cópia de outra fonte conta uma vez
    c.execute("UPDATE fontes SET fora_em = '2025-01-01T00:00:00Z' WHERE id = ?", (fonte,))
    c.commit()
    p = fotos_acervo.listar(c, SP)
    assert p["total"] == 0 and p["meses"] == [] and fotos_acervo.filtros(c)["contas"] == []
    assert fotos_acervo.ids_validos(c, [ids["g_gps"]]) == []


def test_fotos_localizar(acervo):
    c, _, ids, _ = acervo
    r = fotos_acervo.localizar(c, item=ids["g_gps"])
    assert r["item"] == ids["g_gps"] and r["origem"] == "google_fotos" and r["conta"] is not None
    cv = c.execute("SELECT conversa_id FROM audios WHERE id = ?", (ids["i_foto"],)).fetchone()[0]
    assert (
        fotos_acervo.localizar(c, conversa=cv)["item"] is None
        and fotos_acervo.localizar(c, conversa=cv)["origem"] == "fotos_icloud"
    )
    assert fotos_acervo.localizar(c) is None and fotos_acervo.localizar(c, item=1) is None


# ── atividade ──


@pytest.fixture
def linha(banco):
    c = banco
    fonte = c.execute("SELECT id FROM fontes").fetchone()[0]
    conta = c.execute("INSERT INTO contas(numero, email, app) VALUES ('google:1', 'g@x.com', 'google')").lastrowid

    def conv(jid, nome):
        return c.execute(
            "INSERT INTO conversas(conta_id, jid, tipo, app, nome) VALUES (?, ?, 'arquivos', 'google_atividade', ?)",
            (conta, jid, nome),
        ).lastrowid

    pesquisa, chrome, maps, apps = (
        conv("atividade:Search", "Pesquisa"),
        conv("atividade:Chrome", "Chrome"),
        conv("atividade:Maps", "Maps"),
        conv("atividade:apps", "Apps"),
    )

    def reg(cv, produto, grupo, nome, ts, **extra):
        det = {"atividade": {"produto": produto, "grupo": grupo} | extra.pop("atividade", {})}
        return _item(
            c,
            fonte,
            cv,
            nome,
            app="google_atividade",
            tipo="texto",
            ts=ts,
            texto=nome + "\nresto do registro",
            detalhes=det,
            **extra,
        )

    ids = {
        "busca": reg(pesquisa, "Pesquisa", "pesquisa", "Pesquisou placa ABC1D23", T0),
        "visita": reg(
            chrome,
            "Chrome",
            "navegacao",
            "Visitou tribunal",
            T0 + 60,
            atividade={"url": "https://tribunal.exemplo/x", "dominio": "tribunal.exemplo"},
        ),
        "app": reg(apps, "Play Store", "app", "Usou Zap", T0 + 120, atividade={"vezes": 3}),
        "lugar": reg(
            maps,
            "Maps",
            "maps",
            "Viu área perto da Rua A",
            T0 + 180,
            atividade={"local": {"lat": -20.2254, "lon": -40.2703}},
        ),
        # 23:30 em São Paulo de 14/11 = 02:30 UTC de 15/11
        "noite": reg(pesquisa, "Pesquisa", "pesquisa", "Pesquisou de noite", 1_700_015_400),
        "sem_data": reg(pesquisa, "Pesquisa", "pesquisa", "Sem data", None),
    }
    c.commit()
    return c, fonte, ids


def _titulos(c, tz=SP, **f):
    return [x["titulo"] for x in atividade.listar(c, tz, **f)["itens"]]


def test_atividade_corte_padrao_e_mostrar_tudo(linha):
    c, _, ids = linha
    p = atividade.listar(c, SP)
    assert [x["id"] for x in p["itens"]] == [
        ids["noite"],
        ids["lugar"],
        ids["busca"],
        ids["sem_data"],
    ]  # sem data no fim
    assert p["total"] == 4 and p["escondidos"] == 2  # navegação e uso de app
    assert atividade.listar(c, SP, todos=True)["total"] == 6 and atividade.listar(c, SP, todos=True)["escondidos"] == 0
    assert {x["produto"]: x["n"] for x in p["produtos"]} == {"Pesquisa": 3, "Maps": 1}
    assert {x["produto"] for x in atividade.listar(c, SP, todos=True)["produtos"]} == {
        "Pesquisa",
        "Maps",
        "Chrome",
        "Play Store",
    }
    assert [x["grupo"] for x in p["grupos"]] == ["pesquisa", "maps"]


def test_atividade_dia_no_fuso_do_caso_e_intervalo(linha):
    c, _, ids = linha
    por = {x["id"]: x for x in atividade.listar(c, SP, todos=True)["itens"]}
    assert (por[ids["noite"]]["dia"], por[ids["noite"]]["hora"]) == (
        "2023-11-14",
        "23:30:00",
    )  # o dia local, não o do UTC
    assert por[ids["sem_data"]]["dia"] is None and por[ids["busca"]]["dia"] == "2023-11-14"
    assert atividade.listar(c, TOQUIO, todos=True)["itens"][0]["dia"] == "2023-11-15"
    assert _titulos(c, de="2023-11-15", todos=True) == [] and len(_titulos(c, de="2023-11-14", ate="2023-11-14")) == 3


def test_atividade_filtros_busca_e_lugar(linha):
    c, _, ids = linha
    assert _titulos(c, produto="Maps") == ["Viu área perto da Rua A"]
    assert _titulos(c, produto="Chrome") == [] and _titulos(c, produto="Chrome", todos=True) == ["Visitou tribunal"]
    assert len(_titulos(c, grupo="pesquisa")) == 3 and _titulos(c, grupo="app", todos=True) == ["Usou Zap"]
    assert _titulos(c, q="tribunal", todos=True) == ["Visitou tribunal"] and _titulos(c, q="tribunal") == []
    lugar = atividade.listar(c, SP, so_lugares=True)["itens"]
    assert [x["id"] for x in lugar] == [ids["lugar"]] and lugar[0]["lugar"] == {"lat": -20.2254, "lon": -40.2703}
    assert all(x["lugar"] is None for x in atividade.listar(c, SP, todos=True)["itens"] if x["id"] != ids["lugar"])
    um = next(x for x in atividade.listar(c, SP, todos=True)["itens"] if x["id"] == ids["visita"])
    assert (
        um["url"] == "https://tribunal.exemplo/x"
        and um["dominio"] == "tribunal.exemplo"
        and um["trecho"] == "resto do registro"
    )
    assert next(x for x in atividade.listar(c, SP, todos=True)["itens"] if x["id"] == ids["app"])["vezes"] == 3


def test_atividade_paginacao_fonte_fora_e_localizar(linha):
    c, fonte, ids = linha
    a, b = atividade.listar(c, SP, limite=3), atividade.listar(c, SP, limite=3, pagina=1)
    assert [x["id"] for x in a["itens"] + b["itens"]] == [x["id"] for x in atividade.listar(c, SP)["itens"]] and b[
        "produtos"
    ] == []
    r = atividade.localizar(c, SP, item=ids["visita"])
    assert r == {"item": ids["visita"], "produto": "Chrome", "dia": "2023-11-14", "todos": True}  # o corte o esconderia
    assert atividade.localizar(c, SP, item=ids["busca"])["todos"] is False
    assert atividade.localizar(c, SP, item=ids["sem_data"])["dia"] is None
    cv = c.execute("SELECT conversa_id FROM audios WHERE id = ?", (ids["lugar"],)).fetchone()[0]
    assert atividade.localizar(c, SP, conversa=cv) == {"item": None, "produto": "Maps", "dia": None, "todos": False}
    assert atividade.localizar(c, SP) is None and atividade.localizar(c, SP, item=1) is None
    c.execute("UPDATE fontes SET fora_em = '2025-01-01T00:00:00Z' WHERE id = ?", (fonte,))
    c.commit()
    assert atividade.listar(c, SP, todos=True)["total"] == 0 and atividade.listar(c, SP, todos=True)["produtos"] == []


# ── API ──


def test_api_fotos(acervo, api):
    _c, _f, ids, anexos = acervo
    p = api.get("/api/fotos-acervo", params={"tipo": "live", "origem": "google_fotos"}).json()
    assert [x["id"] for x in p["itens"]] == [ids["g_live"]] and p["itens"][0]["anexo_id"] == anexos["g_live_foto"]
    assert api.get("/api/fotos-acervo", params={"tipo": "x"}).status_code == 422
    assert api.get("/api/fotos-acervo", params={"de": "ontem"}).status_code == 422
    f = api.get("/api/fotos-acervo/filtros").json()
    assert f["total"] == 8 and f["albuns"][0]["nome"] == "Obra"
    r = api.get("/api/fotos-acervo/itens", params={"ids": f"{ids['g_gps']},1,{ids['i_foto']}"}).json()
    assert [x["id"] for x in r["itens"]] == [ids["g_gps"], ids["i_foto"]] and r["itens"][0]["anexos"][0][
        "id"
    ] == anexos["g_gps"]
    assert api.post("/api/marcadores/aplicar", json={"ids": [ids["g_gps"]], "marcadores": ["prova"]}).status_code == 200
    assert api.get("/api/fotos-acervo", params={"com_gps": True}).json()["itens"][0]["marcadores"] == ["prova"]
    assert api.get("/api/fotos-acervo/localizar", params={"item": ids["g_gps"]}).json()["origem"] == "google_fotos"
    assert api.get("/api/fotos-acervo/localizar", params={"item": 1}).status_code == 404


def test_api_atividade(linha, api):
    _c, _f, ids = linha
    p = api.get("/api/atividade").json()
    assert p["total"] == 4 and p["escondidos"] == 2
    p = api.get("/api/atividade", params={"todos": True, "produto": "Chrome"}).json()
    assert [x["id"] for x in p["itens"]] == [ids["visita"]]
    assert api.get("/api/atividade", params={"ate": "x"}).status_code == 422
    assert api.get("/api/atividade/localizar", params={"item": ids["visita"]}).json()["todos"] is True
    assert api.get("/api/atividade/localizar", params={"item": 1}).status_code == 404


def test_caso_sem_acervos(api):
    assert api.get("/api/fotos-acervo").json()["total"] == 0 and api.get("/api/atividade").json()["total"] == 0
    assert api.get("/api/fotos-acervo/filtros").json()["contas"] == []


# ── pelos importadores de verdade ──


@pytest.fixture
def google(cfg, inst, caso, conn, tmp_path, monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda p: interpretar(Path(p).read_text(encoding="utf-8")))
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_fotos() | s.internos_atividade())
    importar(cfg, inst, caso, conn, tmp_path / "g")
    return conn


def test_google_fotos_importado(google):
    c = google
    p = fotos_acervo.listar(c, SP)
    por = {x["nome"]: x for x in p["itens"]}
    assert por["IMG_0001.jpg"]["gps"] and not por["IMG_0001.jpg"]["lugar_reconhecido"]
    assert (
        por["IMG_0003.heic"]["lugar_reconhecido"] and not por["IMG_0003.heic"]["gps"] and por["IMG_0003.heic"]["live"]
    )
    assert por["IMG_0005.jpg"]["apagado"] and por["IMG_0003.heic"]["anexo_id"] is not None
    assert por["IMG_0002.jpg"]["mes"] == "2024-03" and p["meses"][0]["mes"] == "2024-03"
    assert {a["nome"] for a in fotos_acervo.filtros(c)["albuns"]} == {"Viagem (111)"} or fotos_acervo.filtros(c)[
        "albuns"
    ]
    assert fotos_acervo.filtros(c)["com_gps"] >= 1 and json.dumps(p)


def test_google_atividade_importada(google):
    c = google
    todos = atividade.listar(c, SP, todos=True)
    padrao = atividade.listar(c, SP)
    assert padrao["total"] < todos["total"] and padrao["escondidos"] == todos["total"] - padrao["total"]
    assert {"Pesquisa", "Maps", "YouTube", "Chrome"} <= {x["produto"] for x in todos["produtos"]}
    assert not any(x["grupo"] in ("navegacao", "app", "video") for x in padrao["itens"])
    lugares = atividade.listar(c, SP, so_lugares=True)["itens"]
    assert lugares and all(x["lugar"] for x in lugares)
    assert any(x["url"] and x["dominio"] for x in todos["itens"]) and json.dumps(todos)


def _importar_icloud(cfg, inst, caso, conn, tmp_path, *, com_heic):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_fotos(pasta, com_heic=com_heic)
    t = tarefas.criar(inst, caso, conn, "importar_apple", {"pasta": str(pasta)}, usuario="teste", origem="cli")
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"


def test_icloud_importado(cfg, inst, caso, conn, tmp_path):
    _importar_icloud(cfg, inst, caso, conn, tmp_path, com_heic=False)  # sem HEIC de verdade: não depende do pillow-heif
    p = fotos_acervo.listar(conn, SP, limite=100)
    por = {x["nome"]: x for x in p["itens"]}
    assert {x["origem"] for x in p["itens"]} == {"fotos_icloud"} and p["total"] >= 6
    assert por["IMG_0001.HEIC"]["live"] and por["IMG_0001.MOV"]["live"] and not por["foto.jpg"]["live"]
    assert not any(x["gps"] or x["lugar_reconhecido"] for x in p["itens"])  # a Apple não traz GPS nem lugar
    assert any(x["apagado"] for x in p["itens"]) and all(x["anexo_id"] for x in p["itens"])
    assert (
        por["foto.jpg"]["mes"] == "2021-01" and fotos_acervo.filtros(conn)["albuns"] == []
    )  # álbum por foto: só no Google
    assert [x["nome"] for x in fotos_acervo.listar(conn, SP, tipo="video")["itens"]] == ["IMG_0001.MOV"]


def test_icloud_heic_tem_miniatura_e_imagem_para_o_navegador(api, cfg, inst, caso, conn, tmp_path):
    pytest.importorskip("pillow_heif")
    if shutil.which("ffmpeg") is None:
        pytest.skip("sem ffmpeg")
    _importar_icloud(cfg, inst, caso, conn, tmp_path, com_heic=True)
    heic = next(
        x for x in api.get("/api/fotos-acervo", params={"limite": 100}).json()["itens"] if x["nome"] == "IMG_0001.HEIC"
    )
    # a galeria mostra a miniatura (JPEG gerado do HEIC) e o visualizador a cópia JPEG; o original segue em /arquivo
    r = api.get(f"/api/anexos/{heic['anexo_id']}/miniatura")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    r = api.get(f"/api/anexos/{heic['anexo_id']}/imagem")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    assert api.get(f"/api/anexos/{heic['anexo_id']}/arquivo").content[4:8] == b"ftyp"
