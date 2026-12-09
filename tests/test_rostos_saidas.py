"""Rostos, etapa 6: pessoas identificadas pelo rosto no relatório (Word e planilha), no leitor e no pacote do caso.
Só associações confirmadas pelo analista saem da página de rostos; as buscas vão à cadeia de custódia."""

from __future__ import annotations

import json
import zipfile

import numpy as np
import pytest
from openpyxl import load_workbook

from kinsight import entidades as ent
from kinsight.casos import abrir_caso
from kinsight.db import now_iso
from kinsight.export import leitor as lt
from kinsight.export import relatorio as rel
from kinsight.export.leitor import recorte as rc
from kinsight.export.relatorio.coleta import coletar
from kinsight.ingest import sha256_arquivo
from kinsight.midia import pasta_do_caso
from kinsight.rostos import caminho, saidas
from kinsight.rostos.motor import jpeg
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio import _texto_docx
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_rostos_grupos import Caso, _vetor
from tests.test_sintese import analisado  # noqa: F401 — fixture


def _grupo(conn, rotulo: str, membros: list[int], entidade: int | None = None, por: str = "ana") -> int:
    g = conn.execute(
        "INSERT INTO rosto_grupos(rotulo, n_rostos, entidade_id, estado, decidido_por, decidido_em, "
        "criado_em, atualizado_em) VALUES (?,?,?,?,?,?,?,?)",
        (
            rotulo,
            len(membros),
            entidade,
            "confirmada" if entidade else "sem_identidade",
            por if entidade else None,
            now_iso() if entidade else None,
            now_iso(),
            now_iso(),
        ),
    ).lastrowid
    conn.executemany(
        "INSERT INTO rosto_membros(rosto_id, grupo_id, similaridade) VALUES (?,?,0.8)", [(r, g) for r in membros]
    )
    conn.commit()
    return g


def _recorte(conn, rosto_id: int, cor: int) -> str:
    """Grava um recorte JPEG de verdade em midia/rostos e liga ao rosto."""
    rel_ = f"midia/rostos/aa/r{rosto_id}.jpg"
    p = pasta_do_caso(conn) / rel_
    p.parent.mkdir(parents=True, exist_ok=True)
    sha = jpeg(np.full((32, 32, 3), cor, np.uint8), p)
    conn.execute("UPDATE rostos SET recorte = ?, recorte_sha256 = ? WHERE id = ?", (rel_, sha, rosto_id))
    conn.commit()
    return sha


@pytest.fixture
def com_rostos(ufdr_sintetizado):  # noqa: F811
    """Fulano (alvo, confirmado) em dois itens citados, um rosto dele marcado "menor"; um grupo sem identidade; um
    rosto marcado "não é rosto" no grupo confirmado; uma busca por foto enviada."""
    conn, cc = ufdr_sintetizado
    citados = sorted(coletar(conn, cc, "x").audios)
    i1, i2, i3 = citados[0], citados[1], citados[2]
    k = Caso(conn)
    f1 = k.arquivo([(_vetor(0), "boa")], item=i1)
    f2 = k.arquivo([(_vetor(0, 0.05, 1), "media"), (_vetor(0, 0.05, 2), "boa")], tipo="video", item=i2)
    outro = k.arquivo([(_vetor(1), "boa")], item=i3)
    conn.execute("UPDATE rostos SET marca = 'menor' WHERE id = ?", (f2[0],))
    conn.execute("UPDATE rostos SET marca = 'nao_e_rosto' WHERE id = ?", (f2[1],))
    conn.execute("UPDATE rostos SET tempo = 3.5 WHERE id = ?", (f2[1],))
    for r, cor in ((f1[0], 90), (f2[0], 120), (f2[1], 150), (outro[0], 200)):
        _recorte(conn, r, cor)
    fulano = ent.criar(conn, "pessoa", "Fulano de Tal", usuario="ana", alvo=True)
    g = _grupo(conn, "Rosto 1", f1 + f2, fulano)
    conn.execute(
        "INSERT INTO rosto_sugestoes(grupo_id, tipo, nome, rosto_id, justificativa, estado, criado_em) "
        "VALUES (?, 'documento', 'FULANO DE TAL', ?, 'rosto no documento de identidade (anexo 9)', "
        "'aceita', ?)",
        (g, f1[0], now_iso()),
    )
    _grupo(conn, "Rosto 2", outro)
    conn.execute(
        "INSERT INTO rosto_buscas(origem, nome_arquivo, sha256, motor, parametros, resultados, "
        "n_resultados, motivo, usuario, criado_em) VALUES ('foto', 'suspeito.jpg', ?, 'falso:1', ?, '[]', 4, "
        "'foto recebida da vítima', 'ana', ?)",
        (
            "ab" * 32,
            json.dumps({"filtros": {"minimo": 0.35}, "rostos_na_foto": 2, "rosto_da_foto": {"seq": 2}}),
            now_iso(),
        ),
    )
    conn.commit()
    return conn, cc, {"i1": i1, "i2": i2, "i3": i3, "f1": f1, "f2": f2, "outro": outro, "fulano": fulano}


def test_so_confirmados_e_sem_marcados(com_rostos):
    conn, _, x = com_rostos
    por = saidas.por_item(conn, [x["i1"], x["i2"], x["i3"]])
    assert por == {
        x["i1"]: [{"pessoa": "Fulano de Tal", "rostos": 1}],
        x["i2"]: [{"pessoa": "Fulano de Tal", "rostos": 1}],
    }  # o "não é rosto" não conta
    (p,) = saidas.confirmadas(conn)
    assert p["pessoa"] == "Fulano de Tal" and p["alvo"] and p["itens"] == [x["i1"], x["i2"]]
    assert p["n_rostos"] == 2 and p["n_arquivos"] == 2
    # o recorte do rosto marcado "menor" nunca vai como imagem
    assert [a["rosto_id"] for a in p["amostras"]] == x["f1"]
    assert p["grupos"][0]["decidido_por"] == "ana" and "documento" in p["grupos"][0]["apoios"][0]["tipo"]
    # escopo: só as conversas pedidas
    conv = conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (x["i1"],)).fetchone()[0]
    fora = [c for (c,) in conn.execute("SELECT id FROM conversas WHERE id != ?", (conv,))]
    assert all(x["i1"] not in q["itens"] for q in saidas.confirmadas(conn, fora))
    (b,) = saidas.buscas(conn)
    assert "suspeito.jpg" in b["descricao"] and "ab" * 32 in b["descricao"] and "rosto 2 de 2" in b["descricao"]


def test_relatorio_com_rostos(com_rostos, tmp_path):
    conn, cc, x = com_rostos
    r = rel.gerar(conn, cc, "Caso UFDR", tmp_path, usuario="ana")
    pasta = tmp_path / r["nome"]
    texto = _texto_docx(pasta / "relatorio.docx")
    for trecho in (
        "Pessoas reconhecidas pelo rosto",
        "Pessoa(s) pelo rosto",
        "Fulano de Tal",
        "Reconhecimento facial",
        "Rosto 1 — confirmado por ana",
        "rosto no documento de identidade",
        "não perícia de comparação facial",
        "Buscas por rosto",
        "suspeito.jpg",
        "foto recebida da vítima",
    ):
        assert trecho in texto, trecho
    assert "Rosto 2" not in texto  # grupo sem identidade não sai
    # o recorte vai como imagem no Word e como cópia conferida na pasta do relatório
    with zipfile.ZipFile(pasta / "anexo-tecnico.docx") as z:
        assert any(n.startswith("word/media/") for n in z.namelist())
    copias = sorted((pasta / "rostos").iterdir())
    assert [c.name.split("_")[0] for c in copias] == [str(x["f1"][0])]
    assert any(ln.endswith(f"rostos/{copias[0].name}") for ln in (pasta / "SHA256SUMS").read_text().splitlines())
    man = json.loads((pasta / "manifesto.json").read_text())
    (p,) = man["rostos"]["pessoas"]
    assert p["pessoa"] == "Fulano de Tal" and p["recortes"][0]["confere"] is True
    assert p["recortes"][0]["sha256"] == sha256_arquivo(copias[0]).lower()
    assert man["rostos"]["buscas"][0]["nome_arquivo"] == "suspeito.jpg"
    assert man["conteudo"]["pessoas_pelo_rosto"] == 1

    wb = load_workbook(pasta / "relatorio.xlsx")
    ws = wb["Rostos"]
    cab = [c.value for c in ws[1]]
    linhas = [dict(zip(cab, (c.value for c in row), strict=True)) for row in ws.iter_rows(min_row=2)]
    assert {ln["item"] for ln in linhas} == {x["i1"], x["i2"]} and len(linhas) == 2
    assert {ln["marcado_menor"] for ln in linhas} == {True, False}
    assert wb["Buscas por rosto"].max_row == 2


def test_relatorio_sem_rostos_nao_muda(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    r = rel.gerar(conn, cc, "Caso UFDR", tmp_path, usuario="ana")
    pasta = tmp_path / r["nome"]
    texto = _texto_docx(pasta / "relatorio.docx")
    for fora in (
        "Pessoas reconhecidas pelo rosto",
        "Pessoa(s) pelo rosto",
        "Reconhecimento facial",
        "Buscas por rosto",
    ):
        assert fora not in texto, fora
    assert not (pasta / "rostos").exists()
    assert "Rostos" not in load_workbook(pasta / "relatorio.xlsx").sheetnames
    assert "rostos" not in json.loads((pasta / "manifesto.json").read_text())


def test_detectado_sem_confirmar_so_metodologia(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    citado = sorted(coletar(conn, cc, "x").audios)[0]
    k = Caso(conn)
    _grupo(conn, "Rosto 1", k.arquivo([(_vetor(0), "boa")], item=citado))
    r = rel.gerar(conn, cc, "Caso UFDR", tmp_path, usuario="ana")
    texto = _texto_docx(tmp_path / r["nome"] / "relatorio.docx")
    assert "Pessoas reconhecidas pelo rosto" in texto and "Nenhuma associação confirmada" in texto
    assert "Pessoa(s) pelo rosto" not in texto and "Reconhecimento facial" not in texto


def test_leitor_mostra_so_confirmados(com_rostos):
    conn, _, x = com_rostos
    conv = conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (x["i1"],)).fetchone()[0]
    itens = {it["id"]: it for it in lt.conversa(conn, conv)["itens"]}
    assert itens[x["i1"]]["rostos"] == [{"pessoa": "Fulano de Tal", "rostos": 1}]
    assert all(it.get("rostos") is None for i, it in itens.items() if i not in (x["i1"], x["i2"]))
    sem_ia = rc._limpar_item(itens[x["i1"]], rc.Recorte(camadas=[c for c in rc.TODAS if c != "ia"]))
    assert "rostos" not in sem_ia
    assert rc._limpar_item(itens[x["i1"]], rc.Recorte())["rostos"]


def test_pacote_do_caso_leva_os_recortes(cfg, inst, caso, banco, tmp_path):
    from tests.test_pacote_caso import _empacotar, _importar

    k = Caso(banco)
    (r1,) = k.arquivo([(_vetor(0), "boa")])
    sha = _recorte(banco, r1, 100)
    r = _empacotar(cfg, inst, caso, banco)
    with zipfile.ZipFile(r["arquivo"]) as zf:
        assert f"caso/midia/rostos/aa/r{r1}.jpg" in zf.namelist()
    (tmp_path / "outra").mkdir()
    novo, t = _importar(cfg, inst, r["arquivo"], pasta_mae=tmp_path / "outra")
    assert t["estado"] == "concluida", t["erro"]
    c = abrir_caso(novo)
    try:
        p = caminho(c, r1)
        assert p is not None and p.is_relative_to(novo.pasta) and sha256_arquivo(p).lower() == sha
    finally:
        c.close()
