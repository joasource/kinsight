"""Ações do admin sobre o acervo: cada uma altera o que deve e é desfeita sem deixar diferença."""

import pytest

from kinsight import controle
from kinsight.controle import acervo
from tests.conftest import _foto, _fts

CTX = {"usuario": "adm", "motivo": "teste"}


def _ida_e_volta(c, antes, r):
    controle.desfazer(c, r["operacao"], usuario="adm", motivo="volta")
    assert _foto(c) == antes


def _id(c, sql, *p):
    return c.execute(sql, p).fetchone()[0]


def test_apagar_audios_por_consulta(rico):
    c = rico
    antes = _foto(c)
    conta_b = _id(c, "SELECT id FROM contas WHERE numero='5527900000002'")
    c.execute("INSERT INTO vozes(id, rotulo, criado_em, atualizado_em) VALUES (1, 'Voz 1', 'x', 'x')")
    c.execute("INSERT INTO voz_audios(audio_id, voz_id) VALUES (7, 1)")
    c.commit()
    antes = _foto(c)
    r = acervo.apagar_audios(c, sql="SELECT id FROM audios WHERE conta_id=?", params=(conta_b,), **CTX)
    assert r["audios"] == 4 and r["orfas_removidas"]["conversas"] >= 3
    assert _id(c, "SELECT count(*) FROM audios WHERE conta_id=?", conta_b) == 0
    # O espelho (mesmo arquivo na conta A) deixou de ter duas ocorrências.
    assert _id(c, "SELECT n_ocorrencias FROM audios WHERE id=4") == 1
    assert {p["tipo"] for p in c.execute("SELECT * FROM adm.pendencias")} >= {"vozes"}
    _ida_e_volta(c, antes, r)
    assert _id(c, "SELECT n_ocorrencias FROM audios WHERE id=4") == 2


def test_editar_transcricao_e_hora(rico):
    c = rico
    antes = _foto(c)
    r = acervo.editar_audio(
        c, 4, {"transcricao": "Falou com o parceiro sobre o dinheiro"}, tz="America/Sao_Paulo", **CTX
    )
    # Vale para o espelho (id 6, mesmo conteúdo) e guarda o original do IPED.
    for i in (4, 6):
        a = c.execute("SELECT transcricao, transcricao_versao FROM audios WHERE id=?", (i,)).fetchone()
        assert a["transcricao"].startswith("Falou") and a["transcricao_versao"] == "manual:adm"
        assert _id(c, "SELECT texto FROM transcricoes WHERE audio_id=? AND versao='iped'", i) == "Fala, parceiro"
    assert _fts(c, "dinheiro") == 2
    assert {p["tipo"] for p in c.execute("SELECT * FROM adm.pendencias")} >= {"busca", "analise"}
    _ida_e_volta(c, antes, r)

    antes = _foto(c)
    r = acervo.editar_audio(c, 1, {"ts_local": "2024-03-19 23:30"}, tz="America/Sao_Paulo", **CTX)
    a = c.execute("SELECT ts_utc, ts_fonte FROM audios WHERE id=1").fetchone()
    assert a["ts_utc"] == "2024-03-20T02:30:00Z" and a["ts_fonte"] == "manual"
    _ida_e_volta(c, antes, r)
    with pytest.raises(ValueError):
        acervo.editar_audio(c, 1, {"ts_local": "ontem"}, tz="America/Sao_Paulo", **CTX)
    with pytest.raises(ValueError):
        acervo.editar_audio(c, 1, {"n_ocorrencias": 9}, tz="America/Sao_Paulo", **CTX)


def test_mover_e_fundir(rico):
    c = rico
    antes = _foto(c)
    destino = _id(c, "SELECT conversa_id FROM audios WHERE id=5")
    r = acervo.mover_audios(c, ids=[1, 2], conversa_id=destino, **CTX)
    assert r["movidos"] == 2 and _id(c, "SELECT count(*) FROM audios WHERE conversa_id=?", destino) == 3
    _ida_e_volta(c, antes, r)

    origem = _id(c, "SELECT conversa_id FROM audios WHERE id=1")
    r = acervo.fundir_conversas(c, origem, destino, **CTX)
    assert r["movidos"] == 3 and _id(c, "SELECT count(*) FROM conversas WHERE id=?", origem) == 0
    _ida_e_volta(c, antes, r)


def test_conta_numero_e_participante(rico):
    c = rico
    antes = _foto(c)
    conta_a = _id(c, "SELECT id FROM contas WHERE numero='5527900000001'")
    r = acervo.apagar_conta(c, conta_a, **CTX)
    assert _id(c, "SELECT count(*) FROM contas WHERE id=?", conta_a) == 0
    assert _id(c, "SELECT count(*) FROM audios WHERE conta_id=?", conta_a) == 0
    _ida_e_volta(c, antes, r)

    r = acervo.alterar_numero(c, "5532922222222", "+55 32 93333-3333", **CTX)
    assert _id(c, "SELECT count(*) FROM conversas WHERE numero='553293333333'") == 0
    assert _id(c, "SELECT count(*) FROM conversas WHERE numero='5532933333333'") == 2
    _ida_e_volta(c, antes, r)

    r = acervo.apagar_participante(c, "5532922222222", **CTX)
    assert r["audios"] == 2
    _ida_e_volta(c, antes, r)

    r = acervo.editar_linha(
        c,
        "conversas",
        _id(c, "SELECT conversa_id FROM audios WHERE id=5"),
        {"rotulo": "Doleiro", "tipo": "individual"},
        **CTX,
    )
    _ida_e_volta(c, antes, r)
    with pytest.raises(ValueError):
        acervo.editar_linha(c, "revisoes", 1, {"nota": "x"}, **CTX)


def test_fonte_marcacoes_e_versoes(rico):
    c = rico
    antes = _foto(c)
    r = acervo.limpar_marcacoes(c, sql="SELECT id FROM audios", revisoes=True, etiquetas=True, etiqueta="pix", **CTX)
    assert r["removidos"] == {"revisoes": 1, "etiquetas": 2}
    _ida_e_volta(c, antes, r)

    acervo.editar_audio(c, 2, {"transcricao": "texto do analista"}, tz="America/Sao_Paulo", **CTX)
    r = acervo.apagar_versao(c, "manual:adm", **CTX)
    assert r["voltaram_ao_iped"] == 1
    assert _id(c, "SELECT transcricao FROM audios WHERE id=2") == "Beleza, chegou?"
    assert _id(c, "SELECT transcricao_versao FROM audios WHERE id=2") is None

    antes = _foto(c)
    r = acervo.apagar_fonte(c, 1, **CTX)
    assert _id(c, "SELECT count(*) FROM audios") == 0 and _id(c, "SELECT count(*) FROM contas") == 0
    _ida_e_volta(c, antes, r)


def test_backup_automatico(rico, monkeypatch):
    monkeypatch.setattr(acervo, "LIMIAR_BACKUP", 3)
    r = acervo.apagar_audios(rico, ids=[1, 2], **CTX)
    assert r["backup"] and controle.detalhe(rico, r["operacao"])["backup"] == r["backup"]
    from kinsight.controle.backups import listar_backups

    b = next(x for x in listar_backups(rico) if x["arquivo"] == r["backup"])
    assert b["tipo"] == "auto" and b["op_id"] == r["operacao"]
    # Sem rastro: nem backup, nem registro, nem pendência.
    r = acervo.apagar_audios(rico, ids=[3], sem_rastro=True, **CTX)
    assert r["operacao"] is None and r["backup"] is None


def test_api_acervo(api, rico):
    base = "/api/admin/acervo"
    assert api.post(f"{base}/audios/apagar?q=pix", json={"usar_filtro": True}).status_code == 423
    api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "limpeza de teste"})
    antes = _foto(rico)

    # Todos os áudios do filtro atual (busca exata "pix": 2 áudios).
    r = api.post(f"{base}/audios/apagar?q=pix", json={"usar_filtro": True})
    assert r.status_code == 200, r.text
    assert r.json()["audios"] == 2 and _fts(rico, "pix") == 0
    op = api.get(f"/api/admin/operacoes/{r.json()['operacao']}").json()
    assert op["motivo"] == "limpeza de teste" and op["tipo"] == "apagar"
    assert api.post(f"/api/admin/operacoes/{op['id']}/desfazer", json={}).status_code == 200
    assert _foto(rico) == antes

    assert api.post(f"{base}/audios/apagar", json={}).status_code == 400
    r = api.patch(f"{base}/audios/1", json={"campos": {"transcricao": "novo texto"}, "motivo": "correção"})
    assert r.status_code == 200 and _fts(rico, "novo") == 1
    assert api.get(f"/api/admin/operacoes/{r.json()['operacao']}").json()["motivo"] == "correção"
    conv = api.get(f"{base}/audios/1").json()["conversa_id"]
    assert api.patch(f"{base}/conversas/{conv}", json={"campos": {"rotulo": "Fornecedor"}}).status_code == 200
    assert api.get(f"{base}/conversas/{conv}").json()["rotulo"] == "Fornecedor"
    assert api.patch(f"{base}/conversas/{conv}", json={"campos": {"nao_existe": 1}}).status_code == 400
    assert api.patch(f"{base}/revisoes/1", json={"campos": {"nota": "x"}}).status_code == 422
    assert api.post(f"{base}/fontes/99/apagar", json={}).status_code == 404
    assert {p["tipo"] for p in api.get("/api/admin/pendencias").json()} >= {"busca", "analise"}
