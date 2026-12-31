"""Filtro por hash (MD5 ou SHA-256): item, anexo, backup do Google e cópias entre fontes."""

import json

SHA = "AB" * 32
MD5 = "CD" * 16


def _anexo(c, item: int, seq: int = 9, sha: str | None = None, md5: str | None = None) -> None:
    c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, sha256, md5) VALUES (?, ?, 'documento', ?, ?)", (item, seq, sha, md5)
    )


def _ids(api, **params) -> list[int]:
    r = api.get("/api/audios/ids", params=params)
    assert r.status_code == 200, r.text
    return sorted(r.json()["ids"])


def test_hash_do_item_e_do_anexo_em_qualquer_caixa(api, rico):
    rico.execute("UPDATE audios SET sha256 = ?, md5 = ? WHERE id = 1", (SHA, MD5.lower()))
    _anexo(rico, 2, sha=SHA.lower(), md5=MD5)
    rico.commit()
    for h in (SHA, SHA.lower(), MD5, MD5.lower()):
        assert _ids(api, sha256=h) == [1, 2], h
    assert _ids(api, sha256="0" * 32) == []
    assert api.get("/api/audios", params={"sha256": "a" * 40}).status_code == 422
    combinado = json.dumps({"f": {"sha256": MD5}})
    assert _ids(api, combinado=combinado) == [1, 2]


def test_md5_das_midias_do_backup_do_google(api, rico):
    conversa = rico.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]
    rico.execute("UPDATE conversas SET jid = 'backup_google:imagens' WHERE id = ?", (conversa,))
    detalhes = json.dumps({"backup_google": {"md5": MD5.lower()}})
    rico.execute("UPDATE audios SET detalhes = ? WHERE id = 1", (detalhes,))
    rico.commit()
    assert _ids(api, sha256=MD5) == [1]


def _copia(c, copia: int, principal: int) -> None:
    """``copia`` vira a mesma mensagem de ``principal``, vinda de outra fonte."""
    cur = c.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', 'outra', '/x', '2026-01-01T00:00:00Z')"
    )
    c.execute("UPDATE audios SET fonte_id = ?, duplicata_de = ? WHERE id = ?", (cur.lastrowid, principal, copia))


def _totais(api, h: str) -> tuple:
    p = {"sha256": h}
    lista = api.get("/api/audios", params=p).json()["total"]
    facetas = api.get("/api/audios/facetas", params={**p, "campos": "conversas"}).json()["campos"]
    conversas = sum(x["n"] for x in facetas["conversas"])
    pastas = sum(f["n"] for f in api.get("/api/audios/pastas", params=p).json()["fontes"])
    return lista, len(_ids(api, **p)), conversas, pastas


def test_copia_aparece_quando_so_ela_tem_o_hash(api, rico):
    _copia(rico, 2, 1)
    rico.execute("UPDATE audios SET sha256 = ? WHERE id = 2", (SHA,))
    rico.commit()
    assert _ids(api, sha256=SHA) == [2]
    assert _totais(api, SHA) == (1, 1, 1, 1)


def test_copia_fica_escondida_quando_a_principal_tambem_tem(api, rico):
    _copia(rico, 2, 1)
    rico.execute("UPDATE audios SET sha256 = ? WHERE id IN (1, 2)", (SHA,))
    rico.commit()
    assert _ids(api, sha256=SHA) == [1]
    assert _totais(api, SHA)[:2] == (1, 1)


def test_copia_com_o_hash_no_filtro_combinado(api, rico):
    _copia(rico, 2, 1)
    rico.execute("UPDATE audios SET sha256 = ? WHERE id = 2", (SHA,))
    rico.commit()
    hash_ = json.dumps({"f": {"sha256": SHA}})
    assert _ids(api, combinado=hash_) == [2]
    lista = api.get("/api/audios", params={"combinado": hash_}).json()["total"]
    facetas = api.get("/api/audios/facetas", params={"combinado": hash_, "campos": "conversas"}).json()["campos"]
    pastas = api.get("/api/audios/pastas", params={"combinado": hash_}).json()["fontes"]
    assert (lista, sum(x["n"] for x in facetas["conversas"]), sum(f["n"] for f in pastas)) == (1, 1, 1)


def test_principal_que_passa_no_combinado_por_outro_bloco_esconde_a_copia(api, rico):
    _copia(rico, 2, 1)
    rico.execute("UPDATE audios SET sha256 = ? WHERE id = 2", (SHA,))
    conversa = rico.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]
    rico.commit()
    ou = json.dumps({"o": "ou", "i": [{"f": {"sha256": SHA}}, {"f": {"conversas": str(conversa)}}]})
    ids = _ids(api, combinado=ou)
    assert 1 in ids and 2 not in ids
