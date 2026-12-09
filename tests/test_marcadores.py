"""Marcadores (etiquetas com cor, comentário e tecla) e filtros prontos da página Análise."""

import pytest

from kinsight import marcadores as mk


def test_cor_inicial_estavel_e_pula_as_usadas():
    a = mk.cor_inicial("pix")
    assert a in mk.PALETA and mk.cor_inicial("pix") == a
    b = mk.cor_inicial("pix", {a})
    assert b in mk.PALETA and b != a
    assert mk.cor_inicial("pix", set(mk.PALETA)) == a  # todas usadas: a do nome


def test_normalizar():
    assert mk.normalizar("  Lavagem   de  Dinheiro ") == "lavagem de dinheiro"
    with pytest.raises(mk.MarcadorInvalido):
        mk.normalizar("   ")
    with pytest.raises(mk.MarcadorInvalido):
        mk.normalizar("x" * 61)


def test_migracao_v26_cria_marcador_para_cada_etiqueta(rico):
    from kinsight.db import SCHEMA_VERSION, init_db

    rico.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (3, 'obra')")
    rico.execute("DROP TABLE marcadores")
    rico.execute("PRAGMA user_version = 25")
    rico.commit()
    init_db(rico)
    assert rico.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION >= 26
    cores = dict(rico.execute("SELECT nome, cor FROM marcadores").fetchall())
    assert set(cores) == {"obra", "pix"} and len(set(cores.values())) == 2


def test_etiqueta_solta_aparece_com_cor_e_ganha_linha_ao_usar(rico):
    ms = {m["nome"]: m for m in mk.listar(rico)}
    assert ms["pix"]["n"] == 2 and ms["pix"]["cor"] in mk.PALETA and ms["pix"]["tecla"] is None
    assert not rico.execute("SELECT 1 FROM marcadores").fetchone()
    mk.aplicar(rico, [3], ["Pix"], False, "x")
    assert rico.execute("SELECT cor FROM marcadores WHERE nome = 'pix'").fetchone()[0] == ms["pix"]["cor"]


def test_api_criar_editar_renomear_apagar(api, rico):
    r = api.post("/api/marcadores", json={"nome": "Suspeito", "tecla": "5", "comentario": "ver depois"})
    assert r.status_code == 200, r.text
    assert (r.json()["nome"], r.json()["tecla"], r.json()["n"]) == ("suspeito", "5", 0)
    assert api.post("/api/marcadores", json={"nome": "pix"}).status_code == 400  # já existe como etiqueta
    assert api.post("/api/marcadores", json={"nome": "x", "tecla": "a"}).status_code == 422

    # A tecla passa para quem a pediu.
    r = api.patch("/api/marcadores/pix", json={"tecla": "5", "cor": "#123abc"})
    assert r.json()["tecla_de"] == "suspeito" and r.json()["cor"] == "#123ABC"
    ms = {m["nome"]: m for m in api.get("/api/marcadores").json()["marcadores"]}
    assert ms["suspeito"]["tecla"] is None and ms["pix"]["tecla"] == "5"

    # Renomear leva os itens junto.
    r = api.patch("/api/marcadores/pix", json={"nome": "Pagamento"})
    assert r.json()["nome"] == "pagamento" and r.json()["n"] == 2
    assert api.get("/api/audios", params={"tag": "pagamento"}).json()["total"] == 2
    assert api.patch("/api/marcadores/pagamento", json={"nome": "suspeito"}).status_code == 400
    assert api.patch("/api/marcadores/nada", json={"cor": "#000000"}).status_code == 404

    assert api.delete("/api/marcadores/pagamento").json() == {"ok": True, "n": 2}
    assert not rico.execute("SELECT 1 FROM audio_tags WHERE tag = 'pagamento'").fetchone()
    acoes = [r[0] for r in rico.execute("SELECT acao FROM auditoria WHERE acao LIKE 'marcador_%' ORDER BY id")]
    assert acoes == ["marcador_criar", "marcador_editar", "marcador_renomear", "marcador_apagar"]


def test_api_aplicar_e_desfazer(api, rico):
    r = api.post("/api/marcadores/aplicar", json={"ids": [1, 2, 3], "marcadores": ["pix"]})
    assert r.json()["ids"] == [3]  # 1 e 2 já tinham
    r = api.post("/api/marcadores/aplicar", json={"ids": r.json()["ids"], "marcadores": ["pix"], "remover": True})
    assert r.json()["ids"] == [3]
    assert rico.execute("SELECT count(*) FROM audio_tags WHERE tag = 'pix'").fetchone()[0] == 2
    # Lote do Explorador: tirar também.
    assert api.post("/api/audios/lote", json={"ids": [1], "remover_tag": "pix"}).status_code == 200
    assert rico.execute("SELECT count(*) FROM audio_tags WHERE tag = 'pix'").fetchone()[0] == 1


def test_faceta_sem_marcador(api):
    total = api.get("/api/audios").json()["total"]
    c = api.get("/api/audios/facetas", params={"campos": "com_tag", "com_tag": "false"}).json()["campos"]["com_tag"]
    n = {x["valor"]: x["n"] for x in c}
    assert n["true"] == 2 and n["true"] + n["false"] == total
    assert api.get("/api/audios", params={"com_tag": "false"}).json()["total"] == n["false"]


def test_filtros_prontos_contam_como_a_listagem(api):
    fs = api.get("/api/audios/filtros-prontos").json()["filtros"]
    ids = {f["id"] for f in fs}
    assert {"sem-marcador", "madrugada", "apagados"} <= ids
    assert "fora-da-triagem" not in ids  # nada analisado pela IA no caso de teste
    for f in fs:
        assert api.get("/api/audios", params=f["filtros"]).json()["total"] == f["n"], f["id"]


def test_marcas_por_item_so_das_fontes_ativas(rico):
    assert mk.marcas_por_item(rico) == {1: ["pix"], 2: ["pix"]}
    mk.aplicar(rico, [1], ["obra"], False, "x")
    assert mk.marcas_por_item(rico)[1] == ["obra", "pix"]  # em ordem alfabética
    rico.execute("UPDATE fontes SET fora_em = '2026-01-01T00:00:00Z'")
    rico.commit()
    assert mk.marcas_por_item(rico) == {}  # fonte fora do caso: nada conta


def test_api_marcas_do_caso_acompanha_o_que_muda_em_outra_tela(api):
    r = api.get("/api/marcadores/marcas").json()
    assert r["marcas"] == {"1": ["pix"], "2": ["pix"]}
    assert {m["nome"]: m["n"] for m in r["marcadores"]} == {"pix": 2}
    api.post("/api/marcadores/aplicar", json={"ids": [3], "marcadores": ["Revisar"]})
    api.post("/api/marcadores/aplicar", json={"ids": [1], "marcadores": ["pix"], "remover": True})
    r = api.get("/api/marcadores/marcas").json()
    assert r["marcas"] == {"2": ["pix"], "3": ["revisar"]}
    assert {m["nome"] for m in r["marcadores"]} == {"pix", "revisar"}


def test_leitor_ao_vivo_marcadores_com_itens_e_tecla(api, rico):
    api.patch("/api/marcadores/pix", json={"tecla": "4"})
    info = api.get("/api/leitor/info").json()
    assert {m["nome"]: m["tecla"] for m in info["marcadores"]} == {"pix": "4"}

    r = api.get("/api/leitor/marcadores").json()["marcadores"]
    assert [m["nome"] for m in r] == ["pix"] and r[0]["n"] == 2
    itens = r[0]["itens"]
    assert sorted(i["id"] for i in itens) == [1, 2]
    esperado = {i: rico.execute("SELECT conversa_id FROM audios WHERE id = ?", (i,)).fetchone()[0] for i in (1, 2)}
    assert {i["id"]: i["conversa_id"] for i in itens} == esperado
    assert all(i["conversa"] and i["previa"] is not None for i in itens)

    # Marcador sem nenhum item não entra no painel.
    api.post("/api/marcadores", json={"nome": "vazio"})
    assert [m["nome"] for m in api.get("/api/leitor/marcadores").json()["marcadores"]] == ["pix"]
