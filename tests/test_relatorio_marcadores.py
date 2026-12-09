"""Relatório com os itens marcados pelo analista (marcadores da página Análise): seção por marcador, Anexo I,
aba "Marcadores" no XLSX, manifesto e a opção "só os marcadores" (sem a síntese da IA)."""

from __future__ import annotations

import io
import json

import pytest
from docx import Document
from openpyxl import load_workbook
from PIL import Image

from kinsight import marcadores as mk
from kinsight.export import relatorio as rel
from kinsight.export.relatorio.coleta import coletar
from kinsight.export.relatorio.documento.principal import _para_word
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio import _texto_docx, sintetizado  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture


def _marcar(conn, ids: list[int], nome: str, comentario: str | None = None) -> None:
    mk.aplicar(conn, ids, [nome], False, "ana")
    if comentario:
        mk.editar(conn, nome, {"comentario": comentario}, "ana")
    conn.commit()


def _fora_da_sintese(conn, cc) -> int:
    """Um item com conversa que a síntese não cita."""
    citados = set(coletar(conn, cc, "x").audios)
    return next(
        r[0]
        for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL AND tipo = 'texto' ORDER BY id")
        if r[0] not in citados
    )


def test_marcados_entram_no_anexo_i_sem_repetir(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    antes = len(coletar(conn, cc, "x").audios)
    novo = _fora_da_sintese(conn, cc)
    citado = next(iter(coletar(conn, cc, "x").audios))
    _marcar(conn, [novo, citado], "pix", "pagamentos combinados")
    _marcar(conn, [citado], "obra")

    r = rel.gerar(conn, cc, "Caso", tmp_path, usuario="ana", copiar=False, marcadores=["pix", "obra"])
    assert r["audios_citados"] == antes + 1 and r["itens_marcados"] == 2 and r["dossies"] >= 1
    pasta = tmp_path / r["nome"]
    texto = _texto_docx(pasta / "relatorio.docx")
    for trecho in (
        "pix, obra",
        "Itens marcados pelo analista",
        ".1 pix",
        ".2 obra",
        "pagamentos combinados",
        "Anexo I — Itens citados e marcados",
        "Marcadores do analista",
        "pix — pagamentos combinados; obra",
        f"#{novo}",
        "3. Dossiês por conversa",
    ):
        assert trecho in texto, trecho
    assert texto.count("Marcadores do analista") == 2

    wb = load_workbook(pasta / "relatorio.xlsx")
    assert "Itens citados e marcados" in wb.sheetnames and "Fatos" in wb.sheetnames
    ws = wb["Marcadores"]
    cab = [c.value for c in ws[1]]
    linhas = [dict(zip(cab, (c.value for c in row), strict=True)) for row in ws.iter_rows(min_row=2)]
    assert sorted((x["marcador"], x["item"]) for x in linhas) == sorted(
        [("pix", novo), ("pix", citado), ("obra", citado)]
    )
    assert {x["comentario_do_marcador"] for x in linhas if x["marcador"] == "pix"} == {"pagamentos combinados"}
    itens = wb["Itens citados e marcados"]
    cab = [c.value for c in itens[1]]
    assert "marcadores" in cab and itens.max_row == r["audios_citados"] + 1

    man = json.loads((pasta / "manifesto.json").read_text())
    assert man["parametros"]["marcadores"] == ["pix", "obra"] and man["parametros"]["so_marcadores"] is False
    assert {m["nome"]: sorted(m["itens"]) for m in man["marcadores"]} == {
        "pix": sorted([novo, citado]),
        "obra": [citado],
    }
    assert man["conteudo"]["itens_marcados"] == 2


def test_so_marcadores_sem_a_sintese(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    novo = _fora_da_sintese(conn, cc)
    _marcar(conn, [novo], "pix")
    r = rel.gerar(conn, cc, "Caso", tmp_path, usuario="ana", copiar=False, marcadores=["pix"], so_marcadores=True)
    assert (r["dossies"], r["fatos"], r["fios"], r["temas"], r["audios_citados"]) == (0, 0, 0, 0, 1)
    pasta = tmp_path / r["nome"]
    texto = _texto_docx(pasta / "relatorio.docx")
    for trecho in (
        "itens marcados pelo analista, sem a síntese da IA",
        "selecionados pelo analista com marcadores",
        "Achados",
        ".1 pix",
        "Anexo I — Itens marcados",
        "não traz a síntese da IA",
        "2. Pessoas e entidades",
    ):
        assert trecho in texto, trecho
    for fora in ("Dossiês por conversa", "4. Fatos", "Linha do tempo", "1.3 Síntese", "Itens citados"):
        assert fora not in texto, fora
    wb = load_workbook(pasta / "relatorio.xlsx")
    assert {"Itens marcados", "Marcadores", "Pessoas", "Custódia"} <= set(wb.sheetnames)
    assert not {"Fatos", "Linha do tempo", "Dossiês", "Fios abertos"} & set(wb.sheetnames)


def test_marcados_valem_com_so_revisado_e_respeitam_o_escopo(ufdr_sintetizado):  # noqa: F811
    conn, cc = ufdr_sintetizado
    novo = _fora_da_sintese(conn, cc)
    cid = conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (novo,)).fetchone()[0]
    outro = conn.execute(
        "SELECT id FROM audios WHERE conversa_id IS NOT NULL AND conversa_id != ? LIMIT 1", (cid,)
    ).fetchone()[0]
    _marcar(conn, [novo, outro], "pix")
    d = coletar(conn, cc, "x", so_revisado=True, marcadores=["pix"])
    assert novo in d.audios and outro in d.audios and d.fatos == []
    d = coletar(conn, cc, "x", conversas=[cid], marcadores=["pix"])
    assert d.marcadores[0]["itens"] == [novo] and outro not in d.audios


def test_validacoes(ufdr_sintetizado, tmp_path):  # noqa: F811
    from pydantic import ValidationError

    from kinsight.tarefas.operacoes.entregas import GerarRelatorio, ParamsRelatorio

    conn, cc = ufdr_sintetizado
    with pytest.raises(ValueError, match="ao menos um marcador"):
        coletar(conn, cc, "x", so_marcadores=True)
    with pytest.raises(ValueError, match="não encontrado: nada"):
        coletar(conn, cc, "x", marcadores=["nada"])
    with pytest.raises(ValidationError):
        ParamsRelatorio(so_marcadores=True)
    with pytest.raises(ValueError, match="não encontrado"):
        GerarRelatorio().validar(ParamsRelatorio(marcadores=["nada"]), conn)

    # Marcador sem item no escopo entra vazio; a prévia conta os marcados.
    mk.criar(conn, "vazio", "ana")
    _marcar(conn, [_fora_da_sintese(conn, cc)], "pix")
    pv = GerarRelatorio().prever(ParamsRelatorio(marcadores=["pix", "vazio"]), conn, cc)
    assert pv["itens_marcados"] == 1 and [(m["nome"], m["itens"]) for m in pv["marcadores"]] == [
        ("pix", 1),
        ("vazio", 0),
    ]
    r = rel.gerar(conn, cc, "Caso", tmp_path, usuario="ana", copiar=False, marcadores=["vazio"])
    assert "Nenhum item com este marcador." in _texto_docx(tmp_path / r["nome"] / "relatorio.docx")


def test_caso_do_iped(sintetizado, tmp_path):  # noqa: F811
    conn, cc = sintetizado
    aid = conn.execute("SELECT id FROM audios ORDER BY id DESC LIMIT 1").fetchone()[0]
    _marcar(conn, [aid], "obra", "conferir")
    r = rel.gerar(conn, cc, "Caso", tmp_path, usuario="ana", copiar=False, marcadores=["obra"])
    texto = _texto_docx(tmp_path / r["nome"] / "relatorio.docx")
    for trecho in ("Anexo I — Áudios citados e marcados", ".1 obra", "Transcrição", "obra — conferir"):
        assert trecho in texto, trecho
    assert "Áudios citados e marcados" in load_workbook(tmp_path / r["nome"] / "relatorio.xlsx").sheetnames


@pytest.mark.parametrize("formato", ["WEBP", "PNG", "HEIF"])
def test_figura_converte_o_que_o_word_nao_abre_e_endireita(formato):
    if formato == "HEIF":
        pytest.importorskip("pillow_heif").register_heif_opener()
    exif = Image.Exif()
    exif[0x0112] = 6  # girar 90°: a foto em pé que o celular grava deitada
    entrada, extra = io.BytesIO(), {} if formato == "HEIF" else {"exif": exif}
    Image.new("RGB", (3200, 1600), "blue").save(entrada, formato, **extra)
    saida = Image.open(io.BytesIO(_para_word(entrada.getvalue())))
    assert saida.format == "JPEG"
    assert saida.size == ((1600, 800) if formato == "HEIF" else (800, 1600))
    doc = Document()
    doc.add_picture(io.BytesIO(_para_word(entrada.getvalue())))  # o python-docx aceita
