"""Retorno do Google (etapa 2): cruzamentos, API dos acessos, planilha e "No mesmo momento"."""

from __future__ import annotations

import io
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from openpyxl import load_workbook

from kinsight import tarefas
from kinsight.ingest.google import acessos, cruzar, interpretar, inventario
from kinsight.ingest.google.acessos import resumir_agente
from tests.google_sintetico import ANDROID, EMAIL, IMEI, OUTRO, acessos_padrao, gerar_dados, internos_dados


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


@pytest.fixture
def fontes(cfg, inst, caso, conn, tmp_path):
    """As duas contas importadas; a segunda também acessou de um IP da primeira e de outro da mesma rede IPv6."""
    from tests.google_sintetico import GAIA_OUTRO, subscriber, zip_bytes

    acessos = [
        ("2025-08-27 08:00:00 Z", "203.0.113.9", "Login", "", "", ""),
        ("2025-08-27 09:00:00 Z", "2001:db8:1:2:bbbb::2", "Login", "", "", "=cmd"),
    ]
    nome = f"{OUTRO}.{GAIA_OUTRO}.GoogleAccount.SubscriberInfo_001.zip"
    membros = internos_dados() | {nome: zip_bytes({"G/s.html": subscriber(acessos=acessos)})}
    gerar_dados(tmp_path / "g", membros)
    t = tarefas.criar(inst, caso, conn, "importar_google", {"pasta": str(tmp_path / "g")}, usuario="t", origem="cli")
    r = tarefas.executar(cfg, t["id"])["resultado"]
    return {f["email"]: f["fonte_id"] for f in r["fontes"]}


def ufdr(conn, imei: str) -> int:
    fid = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr','Celular','/x','2026-01-01T00:00:00Z')"
    ).lastrowid
    conn.execute("INSERT INTO aparelhos(fonte_id, modelo, imei) VALUES (?, 'Galaxy', ?)", (fid, imei))
    conn.commit()
    return fid


def test_imei_pelos_14_digitos_e_contas_no_mesmo_aparelho(conn, fontes):
    assert cruzar.imei14("35-693803-564380-9") == IMEI[:14] and cruzar.imei14("123") is None
    fid = ufdr(conn, IMEI[:14] + "0")  # verificador diferente
    a = {x["android_id"]: x for x in cruzar.aparelhos_google(conn)}
    assert [x["fonte_id"] for x in a[ANDROID]["mesmo_aparelho"]] == [fid]
    tv = next(x for k, x in a.items() if k != ANDROID)
    assert not tv["mesmo_aparelho"] and tv["outras_contas"] == [{"email": OUTRO, "fonte_id": fontes[OUTRO]}]
    conn.execute("UPDATE fontes SET fora_em = '2026-01-02' WHERE id = ?", (fid,))
    assert not any(x["mesmo_aparelho"] for x in cruzar.aparelhos_google(conn))


def test_ips_em_comum_e_rede_ipv6(conn, fontes):
    r = cruzar.ips_comuns(conn)
    assert [(x["tipo"], x["ip"]) for x in r] == [("ip", "203.0.113.9"), ("rede", "2001:db8:1:2::/64")]
    assert [f["fonte_id"] for f in r[0]["fontes"]] == sorted(fontes.values())
    conn.execute("UPDATE fontes SET fora_em = '2026-01-02' WHERE id = ?", (fontes[OUTRO],))
    assert cruzar.ips_comuns(conn) == []


def test_resumir_agente():
    assert resumir_agente("Mozilla/5.0 (Windows NT 10.0) AppleWebKit Chrome/120 Safari/537") == "Chrome no Windows"
    assert resumir_agente("com.google.Drive/1 (Linux; Android 14)") == "app no Android"
    assert resumir_agente(None) is None


def test_api(api, conn, fontes):
    fid = ufdr(conn, IMEI)
    r = api.get("/api/google/acessos").json()
    assert r["total"] == len(acessos_padrao()) + 2 and len(r["fontes"]) == 2 and "porta" in r["aviso"]
    assert [x["android_id"] for x in r["aparelhos"]] == [ANDROID]
    primeiro = r["itens"][0]
    assert primeiro["aparelho"] == "SM-X000" and primeiro["ts_local"] == "2025-08-24 18:24:09"
    assert primeiro["android_hex"] == f"{int(ANDROID):016x}" and primeiro["conta"] == EMAIL

    def total(**q):
        return api.get("/api/google/acessos", params=q).json()["total"]

    assert total(tipo="falha") == 1 and total(ip="203.0.113.9") == 3 and total(ip="2001:db8:1:2:*") == 2
    assert total(aparelho=ANDROID) == 2 and total(de="2025-08-25", ate="2025-08-25") == 1
    assert total(fonte=fontes[OUTRO]) == 2 and total(ip="%") == 0

    assert len(api.get("/api/google/acessos/ips-comuns").json()["itens"]) == 2
    x = api.get("/api/google/acessos.xlsx", params={"fonte": fontes[OUTRO]})
    assert x.status_code == 200
    wb = load_workbook(io.BytesIO(x.content))
    linhas = list(wb["Acessos"].values)
    assert len(linhas) == 3 and "'=cmd" in linhas[2] and "porta" in wb["Leia-me"]["A1"].value

    f = {x["id"]: x for x in api.get("/api/fontes").json()}
    assert f[fontes[EMAIL]]["google"]["acessos"] == 4
    assert [a["mesmo_aparelho"][0]["fonte_id"] for a in f[fontes[EMAIL]]["google"]["aparelhos"] if a["mesmo_aparelho"]]
    assert f[fid]["no_google"] == [{"fonte_id": fontes[EMAIL], "email": EMAIL, "modelo": "SM-X000"}]
    assert api.get("/api/cruzamento").json()["aparelhos_google"]

    item = conn.execute("SELECT id, ts_epoch FROM audios ORDER BY ts_epoch").fetchone()
    m = api.get("/api/momento", params={"item": item["id"]}).json()
    assert m["acessos"] == [] and m["total_acessos"] == 0
    ts = conn.execute("SELECT min(ts_epoch) FROM acessos_conta").fetchone()[0]
    m = api.get("/api/momento", params={"ts": ts}).json()
    assert m["total_acessos"] == 2 and m["acessos"][0]["ip"] == "203.0.113.9"


def test_acao_no_gmail_fica_fora_dos_totais(api, conn, fontes):
    fid = fontes[EMAIL]
    item_id = ufdr(conn, IMEI) and conn.execute("SELECT min(id) FROM audios").fetchone()[0]
    conn.execute(
        "INSERT INTO acessos_conta (fonte_id, ts_epoch, ts_utc, tipo, tipo_original, ip, item_id) "
        "SELECT fonte_id, ts_epoch, ts_utc, 'email', 'Gmail: aberto', '203.0.113.77', ? "
        "FROM acessos_conta WHERE fonte_id = ? ORDER BY id LIMIT 1",
        (item_id, fid),
    )
    conn.commit()
    r = api.get("/api/google/acessos", params={"tipo": "email"}).json()
    assert r["total"] == 1 and r["itens"][0]["item_id"] == item_id
    f = next(x for x in api.get("/api/fontes").json() if x["id"] == fid)["google"]
    assert f["acessos"] == 4 and f["acoes_email"] == 1 and f["gmail"] is None
    res = acessos.resumo(conn, ZoneInfo("America/Sao_Paulo"), fid)
    assert res["total"] == 4 and res["acoes_email"] == 1 and "email" not in res["por_tipo"]
