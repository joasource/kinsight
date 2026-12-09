"""Saídas da rede de vínculos (kinsight.rede.saidas): recorte igual ao da página, exportações, figura e anexo."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from kinsight import rede as rd
from kinsight.query import Filtros, filtros_de_parametros
from kinsight.rede import i2 as ri2
from kinsight.rede import saidas as rs
from tests.test_rede import TZ, C, T, _importar
from tests.ufdr_sintetico import gerar_ufdr, gerar_ufdr_contato

FIXTURE = Path(__file__).parents[1] / "web/src/lib/rede_recorte.fixture.json"


@pytest.fixture
def dois(conn, tmp_path):
    _importar(conn, gerar_ufdr(tmp_path / "u1"), tmp_path / "m1", "Celular do titular")
    _importar(conn, gerar_ufdr_contato(tmp_path / "u2"), tmp_path / "m2", "Celular do contato")
    return conn


@pytest.mark.parametrize("caso", json.loads(FIXTURE.read_text(encoding="utf-8"))["casos"], ids=lambda c: c["nome"])
def test_recorte_igual_ao_da_pagina(caso):
    """O mesmo caso de teste roda na página (web/src/lib/rede.test.ts)."""
    g = json.loads(FIXTURE.read_text(encoding="utf-8"))["grafo"]
    r = rs.recortar(g, caso["camadas"], caso["minimo"], caso["foco"], caso["comunidade"])
    assert sorted(n["id"] for n in r["nos"]) == caso["esperado"]["nos"]
    assert sorted(f"{e['source']}|{e['target']}|{e['camada']}" for e in r["arestas"]) == caso["esperado"]["arestas"]


def test_filtros_de_parametros():
    f = filtros_de_parametros(
        {"de": "2024-01-01", "fontes": "1,2", "itens": "audio,texto", "apagado": "true", "hora_de": "8", "x": "1"}
    )
    assert f == Filtros(de="2024-01-01", fontes=[1, 2], tipos_item=["audio", "texto"], apagado=True, hora_de=8)
    assert filtros_de_parametros({"duplicatas": "todas", "hora_de": "abc"}) == Filtros(duplicatas=None)


def test_exportar_csv_e_graphml(dois):
    dados, nome, mime = rs.exportar(dois, TZ, "csv", rs.estado_padrao(), caso="Caso")
    assert nome.endswith(".zip") and mime == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(dados))
    assert sorted(z.namelist()) == ["LEIAME.txt", "arestas.csv", "i2.csv", "kinsight.cfs", "kinsight.ximp", "nos.csv"]
    nos = z.read("nos.csv").decode("utf-8").splitlines()
    arestas = z.read("arestas.csv").decode("utf-8").splitlines()
    assert nos[0].startswith("Id,Label,Tipo") and arestas[0].startswith("Source,Target,Type,Weight,Label")
    g = rs.recortar(rd.rede(dois, TZ), rs.CAMADAS_PADRAO)
    assert len(nos) - 1 == len(g["nos"]) and len(arestas) - 1 == len(g["arestas"])
    assert re.search(r"^  Caso: +Caso$", z.read("LEIAME.txt").decode("utf-8"), re.M)
    # i2: uma linha por ligação (as duas pontas na linha), BOM para os acentos, mais os nós sem ligação.
    bruto = z.read("i2.csv")
    assert bruto.startswith(b"\xef\xbb\xbf") and not bruto.endswith(b"\n")  # o i2 avisa a quebra final como linha vazia
    i2 = list(csv.DictReader(io.StringIO(bruto.decode("utf-8-sig")), fieldnames=ri2.COLUNAS_I2))
    assert i2[0]["E1_Id"] != "E1_Id"  # sem linha de títulos
    # O mesmo .ximp que o usuário salvou no i2 (com outro, o i2 recusou).
    assert b'E\x00n\x00a\x00b\x00l\x00e\x00d\x00=\x00"\x00f\x00a\x00l\x00s\x00e\x00' in z.read("kinsight.ximp")
    # A formatação condicional vai como o i2 grava (UTF-8 com BOM) e usa os atributos Betweenness (do i2) e Itens
    # (da especificação).
    cfs = z.read("kinsight.cfs")
    assert cfs.startswith(b"\xef\xbb\xbf") and b"\r\n" in cfs
    classes = {p.get("ClassName") for p in ElementTree.fromstring(cfs).iter("AttributeParameter")}
    assert classes == {"Betweenness", "Itens"}
    assert '<Text Value="Itens" />'.encode("utf-16-le") in z.read("kinsight.ximp")
    # A especificação do i2 (UTF-16, como o i2 grava) aponta as colunas pelo número, na ordem de COLUNAS_I2.
    ximp = z.read("kinsight.ximp")
    assert ximp.startswith(b"\xff\xfe")
    raiz = ElementTree.fromstring(ximp)
    num = {int(c.get("ColumnId")) for c in raiz.iter("{urn:import-specification}Column")}
    num |= {int(c.text.strip("[]")) for c in raiz.iter("{urn:import-specification}ColumnExpression")}
    assert {ri2.COLUNAS_I2[k - 1] for k in num} == {
        "E1_Id",
        "E1_Nome",
        "E1_Tipo",
        "E2_Id",
        "E2_Nome",
        "E2_Tipo",
        "Ligacao_Tipo",
        "Itens",
        "Primeiro_Data",
        "Primeiro_Hora",
    }
    ligados = {x for e in g["arestas"] for x in (e["source"], e["target"])}
    assert len(i2) == len(g["arestas"]) + sum(n["id"] not in ligados for n in g["nos"])
    for e, ln in zip(g["arestas"], i2[: len(g["arestas"])], strict=True):
        assert {ln["E1_Id"], ln["E2_Id"]} == {e["source"], e["target"]} and int(ln["Itens"]) == e["n"]
        mandou = {e["source"]: e.get("ab", 0), e["target"]: e.get("ba", 0)}
        assert mandou[ln["E1_Id"]] >= mandou[ln["E2_Id"]]
        if e.get("primeiro"):
            assert ln["Primeiro_Data"].count("/") == 2 and len(ln["Primeiro_Hora"]) == 5
    # Rede de uma pessoa (1 passo): só o titular e quem fala direto com ele.
    estado = rs.estado_padrao() | {"camadas": ["direta"], "foco": {"no": C, "saltos": 1}}
    dados, nome, _ = rs.exportar(dois, TZ, "graphml", estado)
    assert nome.endswith(".graphml") and f'<node id="{C}"'.encode() in dados and f'<node id="{T}"'.encode() in dados


def test_exportar_api(conn, cfg, inst, caso, tmp_path):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario

    _importar(conn, gerar_ufdr(tmp_path / "u1"), tmp_path / "m1", "Celular")
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    estado = rs.estado_padrao() | {"camadas": ["direta"]}
    vid = conn.execute(
        "INSERT INTO rede_visoes(nome, estado, criada_em, alterada_em) VALUES ('V', ?, 'x', 'x')", (json.dumps(estado),)
    ).lastrowid
    conn.commit()
    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        r = c.get("/api/rede/exportar", params={"formato": "csv", "camadas": "direta,grupo", "minimo": 2})
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        assert "attachment" in r.headers["content-disposition"]
        r = c.get("/api/rede/exportar", params={"formato": "csv", "visao": vid})
        leiame = zipfile.ZipFile(io.BytesIO(r.content)).read("LEIAME.txt").decode("utf-8")
        assert (
            re.search(rf"^  Visão salva: +V \(#{vid}\)$", leiame, re.M)
            and "Conversa direta" in leiame
            and "Escreveu" not in leiame
        )
        assert c.get("/api/rede/exportar", params={"formato": "csv", "visao": 999}).status_code == 404
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'exportar'").fetchone()[0] == 2


def test_figura_nas_posicoes_da_visao(dois):
    g = rs.recortar(rd.rede(dois, TZ), rs.CAMADAS_PADRAO)
    ids = [n["id"] for n in g["nos"]]
    salvas = {no: [i * 100.0, i * 50.0] for i, no in enumerate(ids[:-1])}
    pos, sem = rs.posicionar(g, salvas)
    assert sem == 1 and set(pos) == set(ids)
    assert all(pos[no] == (x, -y) for no, (x, y) in salvas.items())  # o y da tela cresce para baixo
    png, info = rs.figura_png(g, salvas, cor="comunidade")
    assert png.startswith(b"\x89PNG") and info["sem_posicao"] == 1 and info["rotulados"] >= 1
    # Sem posições salvas: arranjo automático, determinístico.
    assert rs.figura_png(g)[0] == rs.figura_png(g)[0]
    assert rs._sem_emoji("TH🌐 Grupo 👨‍👩‍👧") == "TH Grupo"


def test_anexo_do_relatorio(dois, tmp_path):
    from docx import Document

    from kinsight.casos import ler_config
    from kinsight.export import relatorio as rel
    from kinsight.rede import visoes as rv
    from tests.test_relatorio import _texto_docx

    g = rd.rede(dois, TZ)
    estado = rs.estado_padrao() | {"cor": "comunidade"}
    no = rs.recortar(g, rs.CAMADAS_PADRAO)["nos"][0]["id"]  # um nó que a visão mostra
    v = rv.criar(dois, "Núcleo", estado, {no: [0, 0]}, "Quem fala com quem", "ana")
    # Intermediário confirmado pelo analista entra no anexo.
    dois.execute(
        "INSERT INTO rede_intermediarios(no, rotulo, estado, nota, revisado_por, revisado_em) "
        "VALUES (?, 'X', 'confirmado', 'liga os dois aparelhos', 'ana', '2026-11-04T10:00:00Z')",
        (no,),
    )
    dois.commit()
    r = rel.gerar(dois, ler_config(dois), "Caso", tmp_path / "s", usuario="ana", copiar=False, rede_visoes=[v["id"]])
    pasta = tmp_path / "s" / r["nome"]
    assert (pasta / f"rede/visao-{v['id']}.png").read_bytes().startswith(b"\x89PNG")
    linhas = (pasta / f"rede/visao-{v['id']}-ligacoes.csv").read_text(encoding="utf-8-sig").splitlines()
    assert linhas[0].startswith("pessoa_a;pessoa_b;camada") and len(linhas) - 1 == len(rs.recortar(g)["arestas"])
    assert f"rede/visao-{v['id']}.png" in (pasta / "SHA256SUMS").read_text()
    man = json.loads((pasta / "manifesto.json").read_text())
    assert man["parametros"]["rede_visoes"] == [v["id"]] and man["conteudo"]["visoes_da_rede"] == 1
    assert man["rede"][0]["nome"] == "Núcleo" and man["rede"][0]["nos_sem_posicao_salva"] >= 1
    texto = _texto_docx(pasta / "relatorio.docx")
    for trecho in (
        "— Rede de vínculos",
        "Visão: Núcleo",
        "Quem fala com quem",
        "Ligações mais fortes",
        "UFDR ",
        "Intermediários confirmados pelo analista",
        "liga os dois aparelhos",
    ):
        assert trecho in texto, trecho
    assert any(s.target_ref.endswith(".png") for s in Document(pasta / "anexo-tecnico.docx").part.rels.values())
    # Visão apagada depois de escolhida: erro claro, sem relatório pela metade.
    rv.apagar(dois, v["id"])
    with pytest.raises(ValueError, match="não existe mais"):
        rel.gerar(dois, ler_config(dois), "Caso", tmp_path / "s2", usuario="ana", rede_visoes=[v["id"]])
    assert not (tmp_path / "s2").exists()


def test_descrever_foco_sem_saltos_e_1_passo():
    """O recorte usa 1 passo quando ``saltos`` falta; a descrição diz o mesmo."""
    sem = rs.descrever({"foco": {"no": "x"}}, {"x": "Fulano"})
    assert "rede de Fulano (1 passo)" in sem
    assert "rede de Fulano (2 passos)" in rs.descrever({"foco": {"no": "x", "saltos": 2}}, {"x": "Fulano"})


def test_visao_com_contas_juntadas(dois):
    dois.execute("UPDATE contas SET numero = 'tel:5527922222222' WHERE id = 3")
    estado = rs.estado_padrao() | {"juntar": [1]}
    g = rs.rede_do_estado(dois, TZ, estado)
    ids = {n["id"] for n in g["nos"]}
    assert "a:1" in ids and T not in ids
    dados, _, _ = rs.exportar(dois, TZ, "graphml", estado)
    assert b'<node id="a:1"' in dados and f'<node id="{T}"'.encode() not in dados
    assert rs.descrever(estado, {"a:1": "Celular do titular"})[-1] == (
        "contas de Celular do titular juntadas num titular só"
    )
    # Sem a junção, o mesmo estado volta a separar.
    assert T in {n["id"] for n in rs.rede_do_estado(dois, TZ, rs.estado_padrao())["nos"]}


def test_visao_com_contas_escolhidas(dois):
    dois.execute("UPDATE contas SET numero = 'tel:5527922222222' WHERE id = 3")
    x = f"t:{rd.chave_tel('5527922222222')}"
    sem_numero = [
        c["conta_id"]
        for a in rd.rede(dois, TZ)["aparelhos"]
        if a["fonte_id"] == 1
        for c in a["contas"]
        if c["no"].startswith("c:")
    ]
    # Estado guardado como JSON: as chaves das contas chegam em texto.
    estado = rs.estado_padrao() | {"juntar": [1], "contas": {"3": "separada", str(sem_numero[0]): "oculta"}}
    g = rs.rede_do_estado(dois, TZ, estado)
    ids = {n["id"] for n in g["nos"]}
    assert {"a:1", x} <= ids and T not in ids
    completa = rd.rede(dois, TZ, juntar=[1], contas=rs.contas_do_estado(estado))
    partes = rs.descrever(estado, {}, completa["aparelhos"])
    assert any(p.startswith("contas de Celular do titular juntadas num titular só (") for p in partes)
    assert any(p.startswith("separadas do titular de Celular do titular: ") for p in partes)
    assert any(p.startswith("contas ocultas de Celular do titular (fora da rede): ") for p in partes)
    dados, _, _ = rs.exportar(dois, TZ, "csv", estado)
    leiame = zipfile.ZipFile(io.BytesIO(dados)).read("LEIAME.txt").decode("utf-8")
    assert "fora da rede" in leiame


FIXTURE_CAMINHO = Path(__file__).parents[1] / "web/src/lib/rede_caminho.fixture.json"


CASOS_CAMINHO = json.loads(FIXTURE_CAMINHO.read_text(encoding="utf-8"))["casos"]


@pytest.mark.parametrize("caso", CASOS_CAMINHO, ids=lambda c: c["nome"])
def test_caminho_igual_ao_da_pagina(caso):
    """O mesmo caso de teste roda no navegador (web/src/lib/rede.test.ts): o pacote mostra o caminho da interface."""
    arestas = json.loads(FIXTURE_CAMINHO.read_text(encoding="utf-8"))["arestas"]
    pares: dict[tuple[str, str], int] = {}
    for e in arestas:
        if e["camada"] in caso["camadas"]:
            par = tuple(sorted((e["source"], e["target"])))
            pares[par] = pares.get(par, 0) + e["n"]
    assert rd.saida.menores_caminhos(pares, caso["a"], caso["b"], caso["k"]) == caso["esperado"]
