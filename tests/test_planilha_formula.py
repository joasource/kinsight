"""Texto apreendido que começa com "=" sai como texto nas planilhas, e não como fórmula."""

import io

import pytest
from openpyxl import Workbook, load_workbook

from kinsight.export import xlsx_bytes
from kinsight.export.relatorio.planilha import _aba

TEXTOS = [
    '=HYPERLINK("http://exemplo.invalid","clique")',
    "=1+1",
    "+55 27 90000-0001",
    "-10 graus",
    "@fulano",
    "#N/A",
    "#REF!",
    "texto comum",
]


def _pelo_relatorio(linhas):
    wb = Workbook()
    _aba(wb, "Itens", linhas, quebra=("transcricao",))
    buf = io.BytesIO()
    wb.save(buf)
    return load_workbook(io.BytesIO(buf.getvalue()))["Itens"]


def _pela_lista(linhas):
    return load_workbook(io.BytesIO(xlsx_bytes(iter(linhas)))).active


@pytest.mark.parametrize("gerar", [_pelo_relatorio, _pela_lista])
def test_texto_apreendido_nao_vira_formula(gerar):
    linhas = [{"id": n, "transcricao": t, "duracao": -1.5} for n, t in enumerate(TEXTOS, 1)]
    ws = gerar(linhas)
    assert ws.max_row == len(TEXTOS) + 1
    for n, texto in enumerate(TEXTOS, 1):
        numero, celula, duracao = ws[n + 1]
        assert (celula.value, celula.data_type) == (texto, "s")  # o texto como foi escrito, sem apóstrofo a mais
        assert celula.quotePrefix == texto.startswith(("=", "+", "-", "@"))
        assert celula.alignment.wrap_text  # a formatação da coluna continua valendo
        assert (numero.value, numero.data_type, duracao.value, duracao.data_type) == (n, "n", -1.5, "n")
