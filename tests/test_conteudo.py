"""Filtro ``conteudo``: a natureza do item (conversa, e-mail, ligação, arquivos, fotos, atividade…) calculada do app."""

from kinsight.query import BASE_FROM, Filtros


def _item(conn, fonte, app, tipo="texto", conv_tipo="individual"):
    """Um item de ``app`` numa conversa nova do tipo ``conv_tipo`` (``app`` None = IPED, tratado como conversa)."""
    cv = conn.execute(
        "INSERT INTO conversas(jid, tipo, app) VALUES (?, ?, ?)", (f"x{app}{tipo}{conv_tipo}", conv_tipo, app)
    ).lastrowid
    return conn.execute(
        "INSERT INTO audios(fonte_id, nome, conversa_id, tipo, app) VALUES (?, 'n', ?, ?, ?)", (fonte, cv, tipo, app)
    ).lastrowid


def _ids(conn, **campos) -> set[int]:
    w, p = Filtros(**campos).sql("America/Sao_Paulo")
    return {r[0] for r in conn.execute(f"SELECT a.id {BASE_FROM} WHERE {w}", p)}


def test_conteudo_por_natureza(banco):
    c = banco
    f = c.execute("SELECT id FROM fontes").fetchone()[0]
    antes = _ids(c)
    esperado = {
        "email": _item(c, f, "email"),
        "ligacao": _item(c, f, "telefone", tipo="ligacao"),
        "fotos": _item(c, f, "google_fotos", tipo="imagem", conv_tipo="arquivos"),
        "atividade": _item(c, f, "google_atividade", conv_tipo="avulso"),
        "notas": _item(c, f, "notas", conv_tipo="avulso"),
        "calendario": _item(c, f, "calendario", conv_tipo="avulso"),
        "arquivos": _item(c, f, "icloud_drive", tipo="documento", conv_tipo="arquivos"),
    }
    zap = _item(c, f, "whatsapp")
    sms = _item(c, f, "sms")
    zap_em_arquivos = _item(c, f, "whatsapp", tipo="imagem", conv_tipo="arquivos")  # backup do Google One/Apple
    c.commit()

    for nome, i in esperado.items():
        if nome == "arquivos":
            continue  # conferido abaixo, junto com o WhatsApp em conversa de arquivos
        assert _ids(c, conteudo=[nome]) == {i}, nome
    # whatsapp em conversa de arquivos é "arquivos"; o resto (SMS, mensageiros, IPED sem app) é conversa
    assert _ids(c, conteudo=["arquivos"]) == {esperado["arquivos"], zap_em_arquivos}
    assert _ids(c, conteudo=["conversa"]) == antes | {zap, sms}
    assert _ids(c, conteudo=["email", "ligacao"]) == {esperado["email"], esperado["ligacao"]}


def test_conteudo_na_api_facetas_meta_e_combinado(api, conn):
    f = conn.execute("SELECT id FROM fontes").fetchone()[0]
    e = _item(conn, f, "email")
    _item(conn, f, "google_atividade", conv_tipo="avulso")
    conn.commit()

    meta = api.get("/api/meta").json()["conteudos"]
    assert meta["email"] == 1 and meta["atividade"] == 1 and meta["conversa"] >= 1
    campos = api.get("/api/audios/facetas", params={"campos": "conteudo"}).json()["campos"]["conteudo"]
    assert {c["valor"]: c["n"] for c in campos} == meta
    assert api.get("/api/audios/ids", params={"conteudo": "email"}).json()["ids"] == [e]
    # NÃO e-mail, dentro do filtro combinado
    nao = '{"o":"e","i":[{"f":{"conteudo":"email"},"n":1}]}'
    ids = api.get("/api/audios/ids", params={"combinado": nao}).json()["ids"]
    assert e not in ids and len(ids) == sum(meta.values()) - 1
