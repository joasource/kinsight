"""A planilha do cruzamento (``entre_casos.planilha``): o que entra, fórmulas, saída determinística, alcance e
auditoria, sobre os casos sintéticos de ``entre_casos_sintetico``."""

from __future__ import annotations

import io
import json
import time
import zipfile

import pytest
from openpyxl import load_workbook

from kinsight.casos import abrir_caso
from kinsight.db import connect
from kinsight.entre_casos import consulta, decisoes, planilha
from tests import entre_casos_sintetico as s

COMUM = "telefone:552781112222"
FORMULA = '=HYPERLINK("http://exemplo.invalid";"x")'


@pytest.fixture
def cena(cfg, inst):
    consulta._cache.clear()
    x = s.cenario(cfg, inst)
    for nome in s.TITULAR:
        conn = abrir_caso(x[nome][0])
        s.item(conn, x[nome][1]["fonte"], x[nome][1]["grupo"], msg_uid="3EB0" + "A" * 16, app="whatsapp", texto=FORMULA)
        conn.commit()
        conn.close()
    return x | {"inst": inst}


def _abrir(conteudo: bytes) -> dict[str, list[tuple]]:
    wb = load_workbook(io.BytesIO(conteudo))
    return {ws.title: [tuple(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}


def _confirmar(cena, decisao="confirmado", nota="+conferido"):
    decisoes.decidir(cena["inst"], cena["analista"], ["alfa", "beta"], COMUM, decisao, nota)


def test_so_confirmadas_por_padrao(cena):
    _confirmar(cena)
    decisoes.decidir(cena["inst"], cena["analista"], ["alfa", "beta"], f"cpf:{s.CPF}", "descartado")
    abas = _abrir(planilha.gerar(cena["inst"], cena["analista"]))
    assert list(abas) == ["Resumo", "Confirmadas", "Provas"]
    [linha] = abas["Confirmadas"][1:]
    assert linha[:2] == ("Alfa", "Beta") and linha[7] == "Confirmada pelo analista"
    assert linha[5].startswith("conversou com") and linha[8] == "+conferido" and linha[9] == "analista"
    provas = abas["Provas"][1:]
    assert {p[0] for p in provas} == {"Alfa", "Beta"} and all(p[4] and p[13] for p in provas)
    resumo = abas["Resumo"]
    assert ("Autorização registrada", s.AUTORIZACAO) in resumo
    assert any(c == "Versão do kinsight" for c, _ in resumo)
    assert not any("Gama" in str(v) for aba in abas.values() for r in aba for v in r)

    todas = _abrir(planilha.gerar(cena["inst"], cena["analista"], incluir_nao_decididas=True))["Confirmadas"][1:]
    assert {r[7] for r in todas} == {"Confirmada pelo analista", "Não conferida"}
    assert not any(s.CPF[:3] + "." in r[3] for r in todas), "descartada não volta como não conferida"


def test_formula_neutralizada_e_mensagens(cena):
    conteudo = planilha.gerar(cena["inst"], cena["analista"], com_mensagens=True)
    wb = load_workbook(io.BytesIO(conteudo))
    celulas = [c for ws in wb.worksheets for r in ws.iter_rows() for c in r]
    assert not [c for c in celulas if c.data_type == "f"]
    achadas = [c for c in celulas if c.value == FORMULA]
    assert achadas and all(c.quotePrefix for c in achadas)
    with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
        assert not any(b"<f>" in z.read(n) for n in z.namelist())
    linhas = [r for r in wb["Mensagens em comum"].iter_rows(values_only=True)]
    assert len(linhas) == 2 and linhas[1][0] == "Alfa" and linhas[1][10] == "Beta"


def test_corte_de_mensagens(cena, monkeypatch):
    monkeypatch.setattr(planilha, "MAX_MENSAGENS", 0)
    abas = _abrir(planilha.gerar(cena["inst"], cena["analista"], com_mensagens=True))
    assert abas["Mensagens em comum"][1][0] == "(sem itens)"
    assert any("cortadas" in str(v) for _, v in abas["Resumo"])


def test_deterministica(cena):
    _confirmar(cena)
    opcoes = {"incluir_nao_decididas": True, "com_mensagens": True}
    a = planilha.gerar(cena["inst"], cena["analista"], **opcoes)
    time.sleep(1.1)  # o openpyxl gravaria a hora em segundos
    assert planilha.gerar(cena["inst"], cena["analista"], **opcoes) == a


def test_auditoria(cena):
    _confirmar(cena, nota="vem do outro caso")
    planilha.gerar(cena["inst"], cena["analista"])
    for nome, outro in (("alfa", "beta"), ("beta", "alfa")):
        conn = connect(cena[nome][0].db_path)
        [linha] = [x[0] for x in conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'entre_casos_planilha'")]
        conn.close()
        d = json.loads(linha)
        assert d["saida"] == "planilha do cruzamento" and d["chaves"] == [COMUM] and d["itens"]
        assert outro not in linha.lower() and "vem do outro" not in linha


def test_api_e_cli(cena, tmp_path):
    from fastapi.testclient import TestClient
    from typer.testing import CliRunner

    from kinsight.api.app import create_app
    from kinsight.cli import app

    _confirmar(cena)
    with TestClient(create_app()) as api:
        api.headers.update({"X-Kinsight": "1"})
        assert api.get("/api/entre-casos/planilha").status_code == 401
        api.post("/api/auth/login", json={"login": "leitora", "senha": s.SENHA})
        r = api.get("/api/entre-casos/planilha", params={"incluir_mensagens": True})
        assert r.status_code == 200, r.text
        assert r.headers["content-disposition"] == 'attachment; filename="cruzamento-entre-casos.xlsx"'
        assert "Mensagens em comum" in _abrir(r.content)
        assert api.get("/api/entre-casos/planilha", params={"casos": "alfa,gama"}).status_code == 404
        assert api.get("/api/entre-casos/planilha", params={"casos": "alfa"}).status_code == 400
    destino = tmp_path / "c.xlsx"
    r = CliRunner().invoke(app, ["entre-casos", "planilha", "--saida", str(destino), "--caso", "alfa", "-C", "beta"])
    assert r.exit_code == 0 and _abrir(destino.read_bytes())["Confirmadas"][1][0] == "Alfa", r.output
