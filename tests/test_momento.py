"""O que aconteceu no mesmo momento, em todos os aparelhos (dados sintéticos montados à mão)."""

from __future__ import annotations

import pytest

from kinsight import momento
from kinsight.db import now_iso

T0 = 1_710_262_920  # 2024-03-12 17:02:00 UTC = 14:02 em São Paulo


def _fonte(conn, rotulo: str) -> int:
    return conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', ?, ?, ?)",
        (rotulo, f"/x/{rotulo}.ufdr", now_iso()),
    ).lastrowid


def _conversa(conn, numero: str, jid: str) -> tuple[int, int]:
    conta = conn.execute("INSERT INTO contas(numero) VALUES (?)", (numero,)).lastrowid
    conv = conn.execute(
        "INSERT INTO conversas(conta_id, jid, tipo) VALUES (?, ?, 'individual')", (conta, jid)
    ).lastrowid
    return conta, conv


_N = [0]


def _item(conn, fonte, conta, conv, ts, tipo="texto", ts_fonte="mensagem", deleted=0, duplicata_de=None):
    _N[0] += 1
    n = _N
    return conn.execute(
        "INSERT INTO audios(fonte_id, iped_id, nome, conta_id, conversa_id, ts_epoch, ts_fonte, tipo, texto, "
        "deleted, duplicata_de, origem) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'midia')",
        (fonte, n[0], f"item{n[0]}", conta, conv, ts, ts_fonte, tipo, f"texto {n[0]}", deleted, duplicata_de),
    ).lastrowid


@pytest.fixture
def cena(conn):
    f1, f2, f3 = _fonte(conn, "Celular A"), _fonte(conn, "Celular B"), _fonte(conn, "Celular C")
    ka, ca = _conversa(conn, "5527990000001", "x@s.whatsapp.net")
    kb, cb = _conversa(conn, "5527990000002", "y@s.whatsapp.net")
    kc, cc = _conversa(conn, "5527990000003", "z@s.whatsapp.net")
    i = {
        "aviso": _item(conn, f1, ka, ca, T0),  # "a polícia tá na rua"
        "ligacao": _item(conn, f2, kb, cb, T0 + 180, tipo="ligacao"),
        "apagado": _item(conn, f2, kb, cb, T0 + 300, deleted=1),
        "antes": _item(conn, f1, ka, ca, T0 - 600),
        "longe": _item(conn, f1, ka, ca, T0 + 3600),  # fora de ±15 min
        "backup": _item(conn, f1, ka, ca, T0 + 60, ts_fonte="mtime_backup"),
        "fora": _item(conn, f3, kc, cc, T0 + 30),  # fonte deixada fora do caso
    }
    i["copia"] = _item(conn, f2, kb, cb, T0, duplicata_de=i["aviso"])  # a mesma mensagem vista do aparelho B
    conn.execute("UPDATE fontes SET fora_em = ? WHERE id = ?", (now_iso(), f3))
    conn.commit()
    return conn, i


def test_em_volta_atravessa_fontes(cena):
    conn, i = cena
    m = momento.em_volta(conn, audio_id=i["aviso"])
    assert m.ids == [i["antes"], i["aviso"], i["ligacao"], i["apagado"]]
    assert m.deltas[i["antes"]] == -600 and m.deltas[i["ligacao"]] == 180
    assert m.resumo == {"itens": 4, "fontes": 2, "conversas": 2, "ligacoes": 1, "apagados": 1}
    assert not m.cortado and not m.centro_aproximado


def test_horario_aproximado_so_quando_pedido(cena):
    conn, i = cena
    m = momento.em_volta(conn, audio_id=i["aviso"], aproximados=True)
    assert i["backup"] in m.ids and m.aproximados == {i["backup"]}
    # Partindo do item de horário aproximado: ele entra (com o selo), os outros de horário aproximado não.
    m = momento.em_volta(conn, audio_id=i["backup"])
    assert m.centro_aproximado and i["backup"] in m.ids and m.aproximados == {i["backup"]}


def test_intervalo_assimetrico_e_teto(cena):
    conn, i = cena
    assert momento.em_volta(conn, audio_id=i["aviso"], antes_min=0, depois_min=4).ids == [i["aviso"], i["ligacao"]]
    m = momento.em_volta(conn, audio_id=i["apagado"], limite=2)
    # Ficam os mais próximos do centro, sempre com ele; o total diz quantos havia.
    assert m.ids == [i["ligacao"], i["apagado"]] and m.total == 4 and m.cortado


def test_por_horario_e_item_sem_horario(cena):
    conn, i = cena
    assert momento.em_volta(conn, ts=T0 + 3600, antes_min=1, depois_min=1).ids == [i["longe"]]
    conn.execute("UPDATE audios SET ts_epoch = NULL WHERE id = ?", (i["longe"],))
    m = momento.em_volta(conn, audio_id=i["longe"])
    assert m.centro_ts is None and m.ids == []
    with pytest.raises(KeyError):
        momento.em_volta(conn, audio_id=999_999)


def test_api(cena, api):
    _, i = cena
    r = api.get("/api/momento", params={"item": i["aviso"], "antes": 15, "depois": 15})
    assert r.status_code == 200, r.text
    d = r.json()
    assert [x["id"] for x in d["itens"]] == [i["antes"], i["aviso"], i["ligacao"], i["apagado"]]
    assert d["centro_local"] == "2024-03-12 14:02:00" and d["de_local"] == "2024-03-12 13:47:00"
    assert d["itens"][2]["delta"] == 180 and d["itens"][3]["deleted"] is True
    assert api.get("/api/momento").status_code == 422
    assert api.get("/api/momento", params={"item": 999_999}).status_code == 404
    d = api.get("/api/momento", params={"ts": T0, "antes": 0, "depois": 0}).json()
    assert [x["id"] for x in d["itens"]] == [i["aviso"]] and d["centro_id"] is None


# ─── Momentos fora do padrão ──────────────────────────────────────────────────

DIA = 86400


@pytest.fixture
def rotina(conn):
    """Dois aparelhos com rotina de 3 semanas (uma mensagem por hora, das 8h às 20h UTC), pico no mesmo bloco de
    10 min no dia 15, os dois param juntos no dia 18 por 3 dias e uma hora com 12 apagadas no aparelho A."""
    f1, f2 = _fonte(conn, "Celular A"), _fonte(conn, "Celular B")
    ka, ca = _conversa(conn, "5527990000011", "a@s.whatsapp.net")
    kb, cb = _conversa(conn, "5527990000012", "b@s.whatsapp.net")
    t0 = 1_704_067_200  # 2024-01-01 00:00 UTC
    ids = {}
    for d in range(24):
        if 18 <= d < 21:
            continue  # silêncio dos dois
        for h in range(8, 21):
            for f, k, c, desloc in ((f1, ka, ca, 0), (f2, kb, cb, 120)):
                _item(conn, f, k, c, t0 + d * DIA + h * 3600 + desloc)
    pico = t0 + 15 * DIA + 14 * 3600 + 1200  # 14h20
    for n in range(20):
        ids.setdefault("pico", _item(conn, f1, ka, ca, pico + n * 10))
        _item(conn, f2, kb, cb, pico + 300 + n * 10)
    for n in range(12):
        _item(conn, f1, ka, ca, t0 + 5 * DIA + 22 * 3600 + n * 60, deleted=1)
    conn.commit()
    return conn, t0, pico, ids


def test_pico_coordenado(rotina):
    conn, _, pico, ids = rotina
    m = momento.momentos(conn, "UTC")
    assert m["unidade"] == "fonte" and m["unidades"] == 2
    assert len(m["pico"]) == 1
    p = m["pico"][0]
    assert p["inicio_ts"] == pico // 600 * 600 and p["item_id"] == ids["pico"]
    assert [u["rotulo"] for u in p["unidades"]] == ["Celular A", "Celular B"]
    assert all(u["itens"] >= 20 and u["normal"] < 0.3 for u in p["unidades"])
    # cada aparelho traz o próprio ponto de entrada na conversa, dentro do bloco do pico
    a, b = p["unidades"]
    assert a["item_id"] == ids["pico"] and a["conversa_id"] is not None
    assert b["item_id"] != a["item_id"] and b["conversa_id"] != a["conversa_id"]
    for u in p["unidades"]:
        r = conn.execute("SELECT ts_epoch, conversa_id FROM audios WHERE id = ?", (u["item_id"],)).fetchone()
        assert p["inicio_ts"] <= r["ts_epoch"] < p["inicio_ts"] + 1200 and r["conversa_id"] == u["conversa_id"]


def test_silencio_coordenado_e_apagadas(rotina):
    conn, t0, _, _ = rotina
    m = momento.momentos(conn, "UTC")
    assert len(m["silencio"]) == 1
    s = m["silencio"][0]
    assert s["inicio_local"].startswith("2024-01-18 20:")  # última mensagem do dia 17 (índice 17 → 18/01)
    assert [u["horas"] for u in s["unidades"]] == [84.0, 84.0]
    # o último item de cada aparelho antes da pausa (dia 17, 20h)
    for u in s["unidades"]:
        r = conn.execute("SELECT ts_epoch, conversa_id FROM audios WHERE id = ?", (u["item_id"],)).fetchone()
        assert r["ts_epoch"] // 3600 == (t0 + 17 * DIA + 20 * 3600) // 3600 and r["conversa_id"] == u["conversa_id"]
    assert len(m["apagadas"]) == 1 and m["apagadas"][0]["unidades"][0]["itens"] == 12
    ap = m["apagadas"][0]["unidades"][0]
    assert conn.execute("SELECT deleted FROM audios WHERE id = ?", (ap["item_id"],)).fetchone()[0] == 1
    assert m["apagadas"][0]["inicio_ts"] == t0 + 5 * DIA + 22 * 3600


def test_uma_fonte_usa_as_conversas(conn):
    f = _fonte(conn, "Celular")
    ka, ca = _conversa(conn, "5527990000021", "c@s.whatsapp.net")
    for n in range(150):
        _item(conn, f, ka, ca, 1_704_067_200 + n * 3600)
    conn.commit()
    m = momento.momentos(conn, "America/Sao_Paulo")
    assert m["unidade"] == "conversa" and m["unidades"] == 1 and m["pico"] == []


def test_api_fora_do_padrao(rotina, api):
    d = api.get("/api/momento/fora-do-padrao")
    assert d.status_code == 200, d.text
    assert len(d.json()["pico"]) == 1
