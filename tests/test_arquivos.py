"""Página Arquivos: raízes, pastas, busca, paginação e o que fica de fora (fonte fora, duplicata, WhatsApp)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kinsight import arquivos
from kinsight.ingest.google import inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from tests import google_sintetico as s
from tests.test_google_dados import importar

# (app, jid, pasta esperada): o que cada ingestor grava, em dados sintéticos
ORIGENS = [
    ("icloud_drive", "drive:", ""),
    ("icloud_drive", "drive:Obra/Plantas", "Obra/Plantas"),
    ("google_drive", "drive:Obra", "Obra"),
    ("google_one", "google_one:g1_pixel", ""),
    ("icloud_backup", "backup:Documents/Contratos", "Documents/Contratos"),
    ("aparelho", "arquivos:dcim/camera", "dcim/camera"),
]


def _item(c, fonte, conversa, nome, *, app, tipo="documento", tamanho=10, ts=1_700_000_000, **extra):
    cols = {
        "fonte_id": fonte, "nome": nome, "conversa_id": conversa, "tipo": tipo, "app": app, "tamanho": tamanho,
        "ts_epoch": ts, "ts_utc": "2023-11-14T22:13:20Z", "sha256": nome.upper().ljust(64, "0"), "origem": "ufdr",
        "detalhes": "{}", "ts_local": "2023-11-14 19:13:20", "ts_fonte": "x", "sessao": 1,
    } | extra  # fmt: skip
    return c.execute(
        f"INSERT INTO audios({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())
    ).lastrowid


@pytest.fixture
def acervo(banco):
    c = banco
    fonte = c.execute("SELECT id FROM fontes").fetchone()[0]
    conta = c.execute(
        "INSERT INTO contas(numero, email, app) VALUES ('apple-1', 'alvo@exemplo.com', 'icloud')"
    ).lastrowid
    ids: dict[str, int] = {}
    for app, jid, _ in ORIGENS:
        cv = c.execute(
            "INSERT INTO conversas(conta_id, jid, tipo, app) VALUES (?, ?, 'arquivos', ?)", (conta, jid, app)
        ).lastrowid
        ids[jid] = cv
        for k in range(3):
            _item(c, fonte, cv, f"{app}-{k}.pdf", app=app, ts=1_700_000_000 + k, tamanho=100 * (k + 1))
    # diálogo e WhatsApp do backup: conversa tipo "arquivos", mas app whatsapp -> nunca em Arquivos
    wa = c.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app) VALUES (?, 'backup_google:Voice', 'arquivos', 'whatsapp')",
        (conta,),
    ).lastrowid
    _item(c, fonte, wa, "audio-do-backup.opus", app="whatsapp", tipo="audio")
    c.commit()
    return c, fonte, conta, ids


def test_raizes_so_dos_apps_de_arquivos(acervo):
    c, fonte, _conta, _ = acervo
    r = arquivos.raizes(c)
    assert [x["app"] for x in r] == ["icloud_drive", "google_drive", "google_one", "icloud_backup", "aparelho"]
    por_app = {x["app"]: x for x in r}
    assert por_app["icloud_drive"]["n"] == 6 and por_app["icloud_drive"]["tamanho"] == 1200
    assert por_app["icloud_drive"]["rotulo"] == "iCloud Drive — alvo@exemplo.com"
    assert por_app["google_one"]["rotulo"] == "Backup do Google One — pixel"
    assert por_app["aparelho"]["rotulo"].startswith("Arquivos do aparelho — ")
    assert all("whatsapp" not in x["id"] for x in r) and sum(x["n"] for x in r) == 18
    assert por_app["aparelho"]["id"] == f"aparelho:{fonte}"


def test_pasta_raiz_subpastas_e_arquivos(acervo):
    c, *_ = acervo
    raiz = next(x["id"] for x in arquivos.raizes(c) if x["app"] == "icloud_drive")
    p = arquivos.pasta(c, raiz)
    assert [(x["nome"], x["caminho"], x["n"]) for x in p["pastas"]] == [("Obra", "Obra", 3)]
    assert [x["nome"] for x in p["itens"]] == [f"icloud_drive-{k}.pdf" for k in range(3)] and p["total"] == 3
    assert all(x["caminho"] == "" and x["compartilhado"] is False and x["apagado"] is False for x in p["itens"])
    fundo = arquivos.pasta(c, raiz, "Obra")
    assert [x["nome"] for x in fundo["pastas"]] == ["Plantas"] and fundo["itens"] == []
    assert arquivos.pasta(c, raiz, "Obra/Plantas")["total"] == 3
    assert arquivos.pasta(c, raiz, "nao/existe") is None and arquivos.pasta(c, "google_drive:999") is None
    assert arquivos.pasta(c, "lixo") is None and arquivos.pasta(c, "whatsapp:1") is None


def test_pasta_so_com_subpasta_intermediaria_sem_conversa(acervo):
    c, *_ = acervo
    raiz = next(x["id"] for x in arquivos.raizes(c) if x["app"] == "icloud_backup")
    p = arquivos.pasta(c, raiz)
    assert [(x["nome"], x["n"]) for x in p["pastas"]] == [("Documents", 3)]  # "Documents" não tem conversa própria
    assert [x["nome"] for x in arquivos.pasta(c, raiz, "Documents")["pastas"]] == ["Contratos"]


def test_ordem_paginacao_e_desempate(acervo):
    c, fonte, _, ids = acervo
    cv = ids["drive:Obra"]
    for _k in range(5):  # mesmo nome e mesmo tamanho: só o id desempata
        _item(c, fonte, cv, "igual.pdf", app="google_drive", tamanho=50)
    c.commit()
    raiz = next(x["id"] for x in arquivos.raizes(c) if x["app"] == "google_drive")
    todos = []
    for pg in range(3):
        todos += [x["id"] for x in arquivos.pasta(c, raiz, "Obra", ordem="tamanho", pagina=pg, limite=3)["itens"]]
    assert len(todos) == len(set(todos)) == 8
    p = arquivos.pasta(c, raiz, "Obra", ordem="tamanho")
    assert [x["tamanho"] for x in p["itens"]] == [50] * 5 + [100, 200, 300]
    assert [x["id"] for x in p["itens"][:5]] == sorted(x["id"] for x in p["itens"][:5])
    assert arquivos.pasta(c, raiz, "Obra", ordem="-tamanho")["itens"][0]["tamanho"] == 300
    assert arquivos.pasta(c, raiz, "Obra", ordem="-data", limite=0)["itens"] == []  # só a árvore
    assert arquivos.pasta(c, raiz, "Obra", ordem="sql; drop")["total"] == 8  # fora da lista: cai no padrão


def test_busca_na_raiz_inteira_com_caminho(acervo):
    c, fonte, _, ids = acervo
    _item(c, fonte, ids["drive:Obra/Plantas"], "planta_50%_final.pdf", app="icloud_drive")
    c.commit()
    raiz = next(x["id"] for x in arquivos.raizes(c) if x["app"] == "icloud_drive")
    p = arquivos.pasta(c, raiz, "Obra", q="PLANTA_50%")  # o caminho é ignorado; % e _ valem como texto
    assert (
        p["busca"]
        and p["pastas"] == []
        and [(x["nome"], x["caminho"]) for x in p["itens"]] == [("planta_50%_final.pdf", "Obra/Plantas")]
    )
    assert arquivos.pasta(c, raiz, q="icloud_drive-1")["total"] == 2  # a raiz toda, não só uma pasta
    assert arquivos.pasta(c, raiz, q="planta5")["total"] == 0  # "_" e "%" não são curinga
    assert (
        arquivos.pasta(c, raiz, tipo="imagem")["total"] == 0 and arquivos.pasta(c, raiz, tipo="documento")["total"] == 3
    )


def test_fonte_inativa_duplicata_e_marcadores(acervo):
    c, fonte, _conta, ids = acervo
    raiz = next(x["id"] for x in arquivos.raizes(c) if x["app"] == "icloud_drive")
    principal = c.execute("SELECT id FROM audios WHERE nome = 'icloud_drive-0.pdf'").fetchone()[0]
    outra = c.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', 'outra', 'x', 'agora')"
    ).lastrowid
    copia = _item(c, outra, ids["drive:"], "copia.pdf", app="icloud_drive", duplicata_de=principal)
    c.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (?, 'prova')", (principal,))
    c.execute(
        "INSERT INTO revisoes(audio_id, relevancia, usuario, atualizado_em) VALUES (?, 3, 'x', 'agora')", (principal,)
    )
    c.commit()
    p = arquivos.pasta(c, raiz)
    assert copia not in [x["id"] for x in p["itens"]]  # cópia de outra fonte não conta
    a = next(x for x in p["itens"] if x["id"] == principal)
    assert (a["marcadores"], a["relevancia"], a["relevancia_ia"]) == (["prova"], 3, None)
    c.execute("UPDATE fontes SET fora_em = '2025-01-01T00:00:00Z' WHERE id = ?", (fonte,))
    c.commit()
    assert [x["app"] for x in arquivos.raizes(c)] == ["icloud_drive"]  # só a cópia sobra (a principal saiu): promovida
    assert arquivos.pasta(c, f"aparelho:{fonte}") is None


def test_localizar(acervo):
    c, fonte, _, ids = acervo
    item = c.execute("SELECT id FROM audios WHERE nome = 'aparelho-1.pdf'").fetchone()[0]
    assert arquivos.localizar(c, item=item) == {"raiz": f"aparelho:{fonte}", "caminho": "dcim/camera", "item": item}
    r = arquivos.localizar(c, conversa=ids["drive:Obra/Plantas"])
    assert r["caminho"] == "Obra/Plantas" and r["raiz"].startswith("icloud_drive:") and r["item"] is None
    assert (
        arquivos.localizar(c, conversa=ids["google_one:g1_pixel"])["raiz"] == f"google_one:{ids['google_one:g1_pixel']}"
    )
    zap = c.execute("SELECT id FROM audios WHERE nome = 'audio-do-backup.opus'").fetchone()[0]
    assert arquivos.localizar(c, item=zap) is None and arquivos.localizar(c) is None


def test_api(acervo, api):
    _c, fonte, *_ = acervo
    raizes = api.get("/api/arquivos/raizes").json()["raizes"]
    assert len(raizes) == 5
    r = api.get("/api/arquivos/pasta", params={"raiz": f"aparelho:{fonte}", "caminho": "dcim/camera", "ordem": "-nome"})
    assert r.status_code == 200 and r.json()["itens"][0]["nome"] == "aparelho-2.pdf"
    item = r.json()["itens"][0]["id"]
    assert api.post("/api/marcadores/aplicar", json={"ids": [item], "marcadores": ["prova"]}).status_code == 200
    assert api.get("/api/arquivos/pasta", params={"raiz": f"aparelho:{fonte}", "caminho": "dcim/camera"}).json()[
        "itens"
    ][-1]["marcadores"] == ["prova"]
    assert api.get("/api/arquivos/pasta", params={"raiz": "x:1"}).status_code == 404
    assert api.get("/api/arquivos/localizar", params={"item": item}).json()["caminho"] == "dcim/camera"
    assert api.get("/api/arquivos/localizar", params={"item": 1}).status_code == 404


def test_api_itens_do_visualizador(acervo, api):
    """/arquivos/itens devolve, na ordem pedida, só arquivos visíveis (nunca a mídia do backup do WhatsApp)."""
    c, *_ = acervo
    ids = [
        c.execute("SELECT id FROM audios WHERE nome = ?", (n,)).fetchone()[0]
        for n in ("aparelho-1.pdf", "aparelho-0.pdf")
    ]
    zap = c.execute("SELECT id FROM audios WHERE nome = 'audio-do-backup.opus'").fetchone()[0]
    r = api.get("/api/arquivos/itens", params={"ids": ",".join(map(str, [ids[0], zap, 999999, ids[1]]))}).json()
    assert [x["id"] for x in r["itens"]] == ids and r["total"] == 2


def test_caso_sem_arquivos(api):
    assert api.get("/api/arquivos/raizes").json() == {"raizes": []}


# ── pelo importador de verdade: o caminho derivado confere com o que o ingestor grava ──


@pytest.fixture
def google(cfg, inst, caso, conn, tmp_path, monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda p: interpretar(Path(p).read_text(encoding="utf-8")))
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_drive() | s.internos_backup())
    importar(cfg, inst, caso, conn, tmp_path / "g")
    return conn


def test_google_importado(google):
    c = google
    r = {x["app"]: x for x in arquivos.raizes(c)}
    assert set(r) == {"google_drive", "google_one"}  # o backup do WhatsApp (app whatsapp) não é raiz
    drive = r["google_drive"]["id"]
    p = arquivos.pasta(c, drive)
    assert [x["nome"] for x in p["pastas"]] == ["Obra"] and p["pastas"][0]["n"] >= 2
    assert {x["nome"] for x in p["itens"]} >= {"contrato.pdf"}
    contrato = [x for x in p["itens"] if x["nome"] == "contrato.pdf"]
    assert any(x["compartilhado"] for x in contrato) and any(x["apagado"] for x in contrato)
    assert arquivos.pasta(c, drive, "Obra/Fotos")["total"] >= 2
    um = arquivos.pasta(c, r["google_one"]["id"])
    assert um["pastas"] == [] and um["total"] > 0 and r["google_one"]["rotulo"].startswith("Backup do Google One — ")
    zap = c.execute(
        "SELECT id FROM audios WHERE app = 'whatsapp' AND json_extract(detalhes, '$.backup_google') IS NOT NULL"
    ).fetchone()[0]
    assert arquivos.localizar(c, item=zap) is None
    assert zap not in [x["id"] for x in arquivos.pasta(c, r["google_one"]["id"], limite=500)["itens"]]
    assert json.dumps(r)  # serializável
