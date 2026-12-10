"""Importar no caso as marcações próprias de um pacote portátil: mesmo caso, prévia, decisões, Desfazer."""

from __future__ import annotations

import pytest

from kinsight import marcadores as mk
from kinsight import marcadores_importar as imp
from kinsight.db import caso_uid


def _arquivo(conn, **extra) -> dict:
    base = {
        "tipo": imp.TIPO_ARQUIVO,
        "versao": 2,
        "caso": caso_uid(conn),
        "pacote": "pacote-x",
        "gerado_em": "2026-11-25T10:00:00Z",
        "marcadores": [{"nome": "Pix", "cor": "#2F7DF6"}, {"nome": "Novo Tema", "cor": "#E5484D"}],
        "itens": {"1": ["Pix", "Novo Tema"], "3": ["Pix"], "999999": ["Novo Tema"]},
    }
    return {**base, **extra}


def test_arquivo_de_outro_caso_ou_forma_errada_e_recusado(rico):
    with pytest.raises(imp.ArquivoInvalido, match="outro caso"):
        imp.previa(rico, _arquivo(rico, caso="outro"))
    with pytest.raises(imp.ArquivoInvalido, match="não é de marcações"):
        imp.previa(rico, _arquivo(rico, tipo="x"))
    with pytest.raises(imp.ArquivoInvalido, match="item inválido"):
        imp.previa(rico, _arquivo(rico, itens={"1": ["Inexistente"]}))
    with pytest.raises(imp.ArquivoInvalido, match="marcador inválido"):
        imp.previa(rico, _arquivo(rico, marcadores=[{"nome": "a", "cor": "azul"}], itens={}))


def test_previa_sugere_juntar_o_que_existe_e_criar_o_novo_e_conta_o_que_nao_esta_no_caso(rico):
    p = imp.previa(rico, _arquivo(rico))
    por = {m["nome"]: m for m in p["marcadores"]}
    assert por["Pix"]["acao_sugerida"] == "juntar" and por["Pix"]["existe"] and por["Pix"]["nome_no_caso"] == "pix"
    assert por["Pix"]["itens"] == 2 and por["Pix"]["ja_marcados"] == 1  # o item 1 já tem pix (e o 3 não)
    assert por["Novo Tema"]["acao_sugerida"] == "criar" and not por["Novo Tema"]["existe"]
    assert p["itens_fora_do_caso"] == 1


def test_aplicar_cria_com_origem_junta_e_devolve_o_que_mudou(rico):
    r = imp.aplicar(rico, _arquivo(rico), {"Pix": {"acao": "juntar"}, "Novo Tema": {"acao": "criar"}}, "ana")
    por = {m["nome"]: m for m in r["marcadores"]}
    assert por["Pix"]["ids"] == [3] and not por["Pix"]["criado"]
    assert por["Novo Tema"]["ids"] == [1] and por["Novo Tema"]["criado"] and por["Novo Tema"]["marcador"] == "novo tema"
    novo = mk.obter(rico, "novo tema")
    assert novo["cor"] == "#E5484D" and "pacote-x" in novo["comentario"] and novo["n"] == 1
    assert rico.execute("SELECT tag FROM audio_tags WHERE audio_id = 3").fetchone()[0] == "pix"


def test_renomear_pular_e_decisao_invalida_nao_gravam_nada(rico):
    r = imp.aplicar(
        rico,
        _arquivo(rico),
        {"Pix": {"acao": "pular"}, "Novo Tema": {"acao": "renomear", "novo_nome": "Tema B"}},
        "ana",
    )
    assert [m["marcador"] for m in r["marcadores"]] == [None, "tema b"]
    antes = rico.execute("SELECT count(*) FROM audio_tags").fetchone()[0]
    for decisoes in (
        {"Pix": {"acao": "criar"}},  # já existe
        {"Novo Tema": {"acao": "juntar"}},  # não existe
        {"Pix": {"acao": "juntar"}, "Novo Tema": {"acao": "renomear", "novo_nome": "pix"}},
    ):
        with pytest.raises(imp.ArquivoInvalido):
            imp.aplicar(rico, _arquivo(rico), decisoes, "ana")
    assert rico.execute("SELECT count(*) FROM audio_tags").fetchone()[0] == antes


def test_api_previa_importar_audita_e_desfaz(api, rico):
    arquivo = _arquivo(rico)
    p = api.post("/api/marcadores/importar/previa", json={"arquivo": arquivo})
    assert p.status_code == 200 and p.json()["itens_fora_do_caso"] == 1
    r = api.post(
        "/api/marcadores/importar",
        json={"arquivo": arquivo, "decisoes": {"Pix": {"acao": "juntar"}, "Novo Tema": {"acao": "criar"}}},
    )
    assert r.status_code == 200
    por = {m["nome"]: m for m in r.json()["marcadores"]}
    assert por["Novo Tema"]["ids"] == [1]
    acoes = [x[0] for x in rico.execute("SELECT acao FROM auditoria WHERE acao = 'marcador_importar'")]
    assert len(acoes) == 2
    # Desfazer: tira os itens que mudaram e apaga o marcador criado, pelas rotas de sempre
    assert (
        api.post(
            "/api/marcadores/aplicar", json={"ids": por["Pix"]["ids"], "marcadores": ["pix"], "remover": True}
        ).status_code
        == 200
    )
    assert api.delete("/api/marcadores/novo tema").status_code == 200
    assert {m["nome"] for m in mk.listar(rico)} == {"pix"}
    assert api.post("/api/marcadores/importar/previa", json={"arquivo": _arquivo(rico, caso="x")}).status_code == 400


def test_levar_do_caso_volta_pela_importacao_e_fica_na_auditoria(api, rico):
    r = api.get("/api/marcadores/exportar")
    assert r.status_code == 200 and r.headers["content-disposition"].startswith('attachment; filename="marcacoes-')
    arquivo = r.json()
    assert arquivo["pacote"] == "ao-vivo" and arquivo["caso"] == caso_uid(rico)
    assert [m["nome"] for m in arquivo["marcadores"]] == ["pix"] and arquivo["itens"]["1"] == ["pix"]
    assert rico.execute("SELECT count(*) FROM auditoria WHERE acao = 'marcador_exportar'").fetchone()[0] == 1
    marcados = len(arquivo["itens"])
    assert api.delete("/api/marcadores/pix").status_code == 200
    r = imp.aplicar(rico, arquivo, {"pix": {"acao": "criar"}}, "ana")
    assert len(r["marcadores"][0]["ids"]) == marcados
    assert "levadas do kinsight" in mk.obter(rico, "pix")["comentario"]


def test_arquivo_v2_com_adotados_e_origem_e_aceito_e_os_campos_sao_ignorados(rico):
    """O destinatário que adota um marcador do analista grava `adotados` e `origem` no mesmo arquivo v2: o caso só
    acrescenta, então os dois campos não entram na prévia nem mudam o que seria aplicado."""
    base = imp.previa(rico, _arquivo(rico))
    arq = _arquivo(
        rico,
        adotados=["pix"],
        marcadores=[{"nome": "Pix", "cor": "#2F7DF6", "origem": "pix"}, {"nome": "Novo Tema", "cor": "#E5484D"}],
    )
    assert imp.previa(rico, arq) == base
