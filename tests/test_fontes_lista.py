"""Lista de conversas e do leitor com uma ou várias fontes escolhidas; coleções dizem de qual fonte são."""

# ruff: noqa: F811 (as fixtures do cenário de duas fontes vêm de test_multifonte)

from __future__ import annotations

from kinsight import colecoes as col
from kinsight.export import leitor as lt
from tests.test_multifonte import _importar, api_dois, caso_um, dois_aparelhos  # noqa: F401 (fixtures)


def test_api_varias_fontes(api_dois):
    c, conn = api_dois
    todas = {x["id"]: x["n"] for x in c.get("/api/conversas").json()}
    so1 = {x["id"]: x["n"] for x in c.get("/api/conversas", params={"fonte": "1"}).json()}
    so2 = {x["id"]: x["n"] for x in c.get("/api/conversas", params={"fonte": "2"}).json()}
    as_duas = {x["id"]: x["n"] for x in c.get("/api/conversas", params={"fonte": "2,1"}).json()}
    assert so1 and so2 and set(so1) != set(as_duas)
    # as duas juntas: as conversas de cada uma, contando os itens das duas
    assert set(as_duas) == set(so1) | set(so2)
    for cid, n in as_duas.items():
        assert n == so1.get(cid, 0) + so2.get(cid, 0) == todas[cid]
    n1 = conn.execute("SELECT count(*) FROM audios WHERE fonte_id = 1").fetchone()[0]
    assert sum(so1.values()) == n1
    # lixo no parâmetro é ignorado (sem fonte válida = todas)
    assert {x["id"] for x in c.get("/api/conversas", params={"fonte": "x,"}).json()} == set(todas)


def test_leitor_contagens_por_fonte(dois_aparelhos):
    conn = dois_aparelhos[0]
    lista = lt.lista(conn)
    assert lista
    for c in lista:
        pf = c["por_fonte"]
        assert pf and sum(x["n"] for x in pf.values()) == c["n"]
        assert sum(x["altas"] for x in pf.values()) == c["altas"]
        for fid, x in pf.items():
            n = conn.execute(
                "SELECT count(*) FROM audios WHERE conversa_id = ? AND fonte_id = ?", (c["id"], int(fid))
            ).fetchone()[0]
            assert x["n"] == n
    # cabeçalho de uma conversa também traz as contagens; itens dizem a fonte
    d = lt.conversa(conn, lista[0]["id"])
    assert d["por_fonte"] == lista[0]["por_fonte"]
    assert {str(it["fonte"]) for it in d["itens"]} <= set(d["por_fonte"])


def test_colecao_diz_a_fonte(dois_aparelhos):
    conn = dois_aparelhos[0]
    cols = col.listar(conn)
    assert cols  # o cenário tem fotos/vídeos
    for c in cols:
        assert c["fonte"] is not None and c["aparelho"]
        if c["fonte_id"] is not None:
            assert c["fonte"] == c["fonte_id"]
    for c in lt.lista_colecoes(conn):
        assert c["fonte"] is not None
