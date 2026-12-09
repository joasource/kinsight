"""Texto extraído enorme: as telas ao vivo recebem o começo; busca, texto completo e pacote seguem inteiros."""

from __future__ import annotations

from kinsight.db import now_iso
from kinsight.export import leitor as lt
from kinsight.midia.corte import LIMITE_TEXTO_TELA, cortar

LONGO = "linha dos autos\n" * 2000 + "palavrafinal"


def _documento(conn) -> tuple[int, int, int]:
    """Põe um PDF com texto enorme no item 1: (item, conversa, anexo)."""
    aid = conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome) VALUES (1, 1, 'documento', 'autos.pdf')"
    ).lastrowid
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, em_uso, criado_em) "
        "VALUES (?, 'documento', 'pdftotext:1', 'ok', ?, 1, ?)",
        (aid, LONGO, now_iso()),
    )
    conn.execute("UPDATE audios SET midia = ? WHERE id = 1", (LONGO,))
    conn.commit()
    return 1, conn.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0], aid


def test_cortar():
    assert cortar("curto") == ("curto", None) and cortar(None) == (None, None)
    inicio, total = cortar(LONGO)
    assert total == len(LONGO) and len(inicio) <= LIMITE_TEXTO_TELA and inicio.endswith("autos")


def test_telas_ao_vivo_recebem_o_comeco(api, rico):
    item, conversa, anexo = _documento(rico)
    for url, itens in (
        (f"/api/conversas/{conversa}", lambda d: d["audios"]),
        (f"/api/audios/{item}", lambda d: [d]),
    ):
        it = next(i for i in itens(api.get(url).json()) if i["id"] == item)
        e = it["anexos"][0]["extracoes"][0]
        assert e["texto_total"] == len(LONGO) and "palavrafinal" not in e["texto"]
    d = api.get(f"/api/leitor/conversas/{conversa}").json()
    e = next(i for i in d["itens"] if i["id"] == item)["anexos"][0]["extr"][0]
    assert e["total"] == len(LONGO) and "palavrafinal" not in e["texto"]

    assert api.get("/api/audios/acertos-cortados", params={"q": "palavrafinal"}).json() == {"itens": [item]}
    for q in ("inexistente", "", "-", '"'):
        assert api.get("/api/audios/acertos-cortados", params={"q": q}).json() == {"itens": []}

    r = api.get(f"/api/anexos/{anexo}/texto", params={"tipo": "documento"})
    assert r.text == LONGO and r.headers["content-type"].startswith("text/plain")
    assert api.get(f"/api/anexos/{anexo}/texto", params={"tipo": "ocr"}).status_code == 404


def test_pacote_leva_o_texto_inteiro(rico):
    item, conversa, _ = _documento(rico)
    e = next(i for i in lt.conversa(rico, conversa)["itens"] if i["id"] == item)["anexos"][0]["extr"][0]
    assert e["texto"] == LONGO.strip() and "total" not in e
