"""Importar as transcrições escritas à mão no leitor/portátil: prévia com conflito, SHA-256 da mídia e recusas."""

from __future__ import annotations

import pytest

from kinsight import transcricao as tc
from kinsight import transcricoes_importar as ti
from kinsight.db import caso_uid
from tests.test_transcricao import _id


def _arquivo(conn, itens, **extra):
    return {"tipo": ti.TIPO_ARQUIVO, "versao": 1, "caso": caso_uid(conn), "pacote": "pct-1", "itens": itens, **extra}


def _sha(conn, aid):
    return conn.execute("SELECT sha256 FROM audios WHERE id = ?", (aid,)).fetchone()[0]


def _a(conn, aid):
    return conn.execute("SELECT transcricao, transcricao_versao FROM audios WHERE id = ?", (aid,)).fetchone()


def test_arquivo_de_outro_caso_ou_formato_e_recusado(banco):
    ok = {"1": {"texto": "x"}}
    with pytest.raises(ti.ArquivoInvalido, match="outro caso"):
        ti.previa(banco, {**_arquivo(banco, ok), "caso": "outro"})
    with pytest.raises(ti.ArquivoInvalido, match="versão 1"):
        ti.previa(banco, {**_arquivo(banco, ok), "versao": 2})
    with pytest.raises(ti.ArquivoInvalido, match="inválida"):
        ti.previa(banco, _arquivo(banco, {"1": {"texto": "  "}}))
    with pytest.raises(ti.ArquivoInvalido, match="SHA-256"):
        ti.previa(banco, _arquivo(banco, {"1": {"texto": "a", "sha": "xyz"}}))


def test_previa_classifica_cada_item(banco):
    aid = _id(banco, "Pix feito")
    texto_id = banco.execute("SELECT id FROM audios WHERE tipo != 'audio' LIMIT 1").fetchone()
    itens = {
        str(aid): {"texto": "Pix feito de verdade", "sha": _sha(banco, aid)},
        "999999": {"texto": "item que o caso não tem"},
    }
    if texto_id:
        itens[str(texto_id[0])] = {"texto": "isto não é áudio"}
    p = ti.previa(banco, _arquivo(banco, itens))
    por_id = {i["id"]: i for i in p["itens"]}
    assert (
        por_id[aid]["situacao"] == "novo" and por_id[aid]["sha_conferido"] and por_id[aid]["acao_sugerida"] == "aplicar"
    )
    assert por_id[aid]["automatica_no_caso"] == "Pix feito"
    assert por_id[999999]["situacao"] == "fora_do_caso"
    if texto_id:
        assert por_id[texto_id[0]]["situacao"] == "nao_e_audio"
    assert p["sem_sha"] == 0


def test_sha_diferente_nunca_entra_nem_com_decisao_explicita(banco):
    aid = _id(banco, "Pix feito")
    arq = _arquivo(banco, {str(aid): {"texto": "outra mídia", "sha": "0" * 64}})
    p = ti.previa(banco, arq)
    assert p["itens"][0]["situacao"] == "outra_midia"
    r = ti.aplicar(banco, arq, {aid: "aplicar"}, "ana")
    assert r["aplicadas"] == 0 and r["itens"][0]["motivo"] == "outra_midia"
    assert tuple(_a(banco, aid)) == ("Pix feito", None)


def test_aplicar_novo_conflito_e_igual(banco):
    aid = _id(banco, "Pix feito")
    arq = _arquivo(
        banco,
        {str(aid): {"texto": "Fecha em dez mil. Sem falta.", "sha": _sha(banco, aid)}},
        gerado_em="2026-11-30T10:00:00Z",
    )
    p = ti.previa(banco, arq)
    r = ti.aplicar(banco, arq, ti.decisoes_padrao(p), "ana")
    assert r["aplicadas"] == 1 and r["itens"][0]["antes_versao"] == "iped"
    assert tuple(_a(banco, aid)) == ("Fecha em dez mil. Sem falta.", "manual")
    assert tc.texto_versao(banco, aid, "iped") == "Pix feito"  # a automática ficou guardada
    assert banco.execute("SELECT 1 FROM auditoria WHERE acao = 'transcricoes_importar'").fetchone()

    # de novo, com o mesmo texto: já igual, nada a fazer
    assert ti.previa(banco, arq)["itens"][0]["situacao"] == "igual"

    # texto diferente do arquivo: conflito; por padrão o caso fica como está
    arq2 = _arquivo(banco, {str(aid): {"texto": "Outra versão do analista."}})
    p2 = ti.previa(banco, arq2)
    it = p2["itens"][0]
    assert (
        it["situacao"] == "conflito"
        and it["texto_no_caso"] == "Fecha em dez mil. Sem falta."
        and it["autor_no_caso"] == "ana"
    )
    assert p2["sem_sha"] == 1
    assert ti.aplicar(banco, arq2, ti.decisoes_padrao(p2), "ana")["aplicadas"] == 0
    assert _a(banco, aid)["transcricao"] == "Fecha em dez mil. Sem falta."
    # substituir é decisão explícita; --exigir-sha recusa o que veio sem hash
    r = ti.aplicar(banco, arq2, ti.decisoes_padrao(p2, "substituir"), "ana", exigir_sha=True)
    assert r["itens"][0]["motivo"] == "sem_sha" and _a(banco, aid)["transcricao"] == "Fecha em dez mil. Sem falta."
    assert ti.aplicar(banco, arq2, ti.decisoes_padrao(p2, "substituir"), "ana")["aplicadas"] == 1
    assert _a(banco, aid)["transcricao"] == "Outra versão do analista."


def test_acao_invalida_nao_grava_nada(banco):
    aid = _id(banco, "Pix feito")
    with pytest.raises(ti.ArquivoInvalido, match="Ação inválida"):
        ti.aplicar(banco, _arquivo(banco, {str(aid): {"texto": "x"}}), {aid: "talvez"}, "ana")
    assert tuple(_a(banco, aid)) == ("Pix feito", None)


def test_api_importar_previa_e_aplicar(api, rico):
    aid = _id(rico, "Pix feito")
    arq = _arquivo(rico, {str(aid): {"texto": "Pix de dez mil.", "sha": _sha(rico, aid)}, "999999": {"texto": "x"}})
    p = api.post("/api/transcricao/importar/previa", json={"arquivo": arq})
    assert p.status_code == 200, p.text
    assert p.json()["contagem"] == {"novo": 1, "fora_do_caso": 1}
    assert tuple(_a(rico, aid)) == ("Pix feito", None)  # a prévia não grava
    r = api.post(
        "/api/transcricao/importar", json={"arquivo": arq, "decisoes": {str(aid): "aplicar", "999999": "aplicar"}}
    )
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["aplicadas"] == 1 and {i["id"]: i["motivo"] for i in j["itens"]}[999999] == "fora_do_caso"
    assert tuple(_a(rico, aid)) == ("Pix de dez mil.", "manual")
    # o Desfazer da interface: descartar a manual volta à automática
    assert api.delete(f"/api/transcricao/audios/{aid}/manual").status_code == 200
    assert _a(rico, aid)["transcricao"] == "Pix feito"
    assert api.post("/api/transcricao/importar/previa", json={"arquivo": {**arq, "caso": "outro"}}).status_code == 400
    assert (
        api.post("/api/transcricao/importar", json={"arquivo": arq, "decisoes": {str(aid): "talvez"}}).status_code
        == 422
    )
