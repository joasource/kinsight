"""Relatório com os identificadores citados confirmados pelo analista (seção no Word, aba no XLSX, Anexo I)."""

from __future__ import annotations

from openpyxl import load_workbook

from kinsight import identificadores as idf
from kinsight.export import relatorio as rel
from kinsight.export.relatorio.coleta import coletar
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio import _texto_docx
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture


def _com_cpf(conn) -> int:
    """Põe um CPF no texto de um item fora da síntese e lê os identificadores."""
    item = conn.execute(
        "SELECT id FROM audios WHERE conversa_id IS NOT NULL AND tipo = 'texto' ORDER BY id DESC"
    ).fetchone()[0]
    conn.execute("UPDATE audios SET texto = texto || ' CPF 529.982.247-25' WHERE id = ?", (item,))
    conn.commit()
    idf.atualizar(conn)
    return item


def test_so_os_confirmados_vao_ao_relatorio(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    item = _com_cpf(conn)
    assert coletar(conn, cc, "x").identificadores == []  # a decidir: fora
    idf.decidir(conn, "cpf", "52998224725", "confirmado", "CPF do alvo", "ana")
    d = coletar(conn, cc, "x")
    assert [x["exibir"] for x in d.identificadores] == ["529.982.247-25"] and item in d.audios

    r = rel.gerar(conn, cc, "Caso", tmp_path, usuario="ana", copiar=False)
    pasta = tmp_path / r["nome"]
    texto = _texto_docx(pasta / "relatorio.docx")
    for trecho in ("Identificadores citados", "529.982.247-25", "CPF do alvo", f"#{item}"):
        assert trecho in texto, trecho
    ws = load_workbook(pasta / "relatorio.xlsx")["Identificadores"]
    cab = [c.value for c in ws[1]]
    linha = dict(zip(cab, (c.value for c in ws[2]), strict=True))
    assert linha["identificador"] == "529.982.247-25" and linha["nota"] == "CPF do alvo"

    # só os itens marcados: sem identificadores; descartado: fora
    idf.decidir(conn, "cpf", "52998224725", "descartado", None, "ana")
    assert coletar(conn, cc, "x").identificadores == []
