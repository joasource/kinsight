"""Senha de fatura: regra lida do texto do e-mail, candidatos feitos dos documentos do caso (dados sintéticos)."""

from kinsight.midia import senha_fatura
from kinsight.midia.senha_fatura import Regra

CPF = "52998224725"  # sintético, com dígitos verificadores válidos


def test_regras_em_varias_redacoes():
    casos = {
        "A senha são os 4 primeiros dígitos do seu CPF.": [Regra("cpf", "inicio", 4)],
        "Para abrir, use como senha os cinco primeiros números do CPF do titular": [Regra("cpf", "inicio", 5)],
        "Senha: primeiros 3 (três) dígitos do CPF": [Regra("cpf", "inicio", 3)],
        "a senha são os 4 dígitos finais do CPF": [Regra("cpf", "fim", 4)],
        "A senha do arquivo é o seu CPF, sem pontos e traço": [Regra("cpf")],
        "Senha: 5 primeiros dígitos do CPF/CNPJ": [Regra("cpf", "inicio", 5), Regra("cnpj", "inicio", 5)],
        "A senha é a sua data de nascimento (ddmmaaaa)": [Regra("nascimento")],
    }
    for texto, esperado in casos.items():
        assert senha_fatura.regras(texto) == esperado, texto


def test_sem_a_palavra_senha_nao_ha_regra():
    assert senha_fatura.regras("Cliente CPF ***.982.247-**. Os 4 primeiros dígitos.") == []
    assert senha_fatura.regras(None) == []


def test_candidatos_seguem_a_regra_primeiro_sem_repetir():
    docs = {"cpf": [CPF], "cnpj": []}
    c = list(senha_fatura.candidatos([Regra("cpf", "inicio", 4)], docs, []))
    assert c[0] == "5299"
    assert {CPF, "529.982.247-25", "529", "529982", "4725"} <= set(c)
    assert len(c) == len(set(c))
    assert next(iter(senha_fatura.candidatos([], docs, []))) == CPF


def test_formas_de_data():
    assert senha_fatura.formas_de_data(["1/2/1980", "ontem", "31/02/1980"]) == [
        "01021980",
        "010280",
        "19800201",
        "0102",
        "1980",
    ]
