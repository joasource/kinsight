"""Coleções do aparelho (todos os vídeos, fotos e documentos), virtuais — dados sintéticos."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight import colecoes as col
from kinsight.api.routes.audios import CAMPOS_LISTA
from kinsight.casos import ler_config
from kinsight.export import leitor as lt
from kinsight.query import BASE_FROM
from tests.test_arquivos_aparelho import _importar
from tests.ufdr_sintetico import gerar_ufdr


@pytest.fixture
def com_arquivos(conn, tmp_path):
    fid, _ = _importar(conn, gerar_ufdr(tmp_path / "u", soltos=True), tmp_path / "m", arquivos=True)
    conn.commit()
    return conn, fid


def _contagem(conn, tipo: str) -> dict[str, int]:
    return dict(
        conn.execute(
            """SELECT CASE c.tipo WHEN 'arquivos' THEN 'aparelho' WHEN 'status' THEN 'status'
                                       ELSE 'mensagens' END, count(*)
                                FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE a.tipo = ? GROUP BY 1""",
            (tipo,),
        ).fetchall()
    )


def test_lista_junta_mensagens_e_aparelho(com_arquivos):
    conn, _ = com_arquivos
    convs = conn.execute("SELECT count(*) FROM conversas").fetchone()[0]
    lista = {c["id"]: c for c in col.listar(conn)}
    assert "todos-imagem" in lista
    for chave, c in lista.items():
        tipo, fonte = col.ler_chave(chave)
        assert fonte is None and c["tipo_item"] == tipo
        assert c["origens"] == _contagem(conn, tipo) and c["n"] == sum(c["origens"].values())
    img = lista["todos-imagem"]
    assert img["origens"].get("mensagens") and img["origens"].get("aparelho")  # as duas origens juntas
    assert img["copias"] == 0
    # virtual: nada gravado, nenhuma conversa nova
    assert conn.execute("SELECT count(*) FROM conversas").fetchone()[0] == convs
    for ruim in ("todos-audio", "todos-video-x", "5", ""):
        with pytest.raises(KeyError):
            col.ler_chave(ruim)


def test_itens_em_ordem_e_copias(com_arquivos):
    conn, _ = com_arquivos
    linhas = [dict(r) for r in col.itens(conn, "todos-imagem", CAMPOS_LISTA, BASE_FROM)]
    ts = [r["ts_local"] or "" for r in linhas]
    assert ts == sorted(ts) and {r["item_tipo"] for r in linhas} == {"imagem"}
    # o mesmo arquivo em dois lugares: a segunda ocorrência é cópia da primeira
    a, b = linhas[0], linhas[-1]
    conn.execute("UPDATE audios SET sha256 = ? WHERE id IN (?, ?)", ("f" * 64, a["id"], b["id"]))
    itens = [dict(r) for r in col.itens(conn, "todos-imagem", CAMPOS_LISTA, BASE_FROM)]
    col.copias(itens)
    por_id = {i["id"]: i for i in itens}
    assert por_id[a["id"]]["copias"] == 2 and por_id[a["id"]]["copia_de"] is None
    assert por_id[b["id"]]["copias"] == 2 and por_id[b["id"]]["copia_de"] == a["id"]
    assert {c["id"]: c for c in col.listar(conn)}["todos-imagem"]["copias"] == 1


def test_um_por_aparelho(com_arquivos, tmp_path):
    conn, fid = com_arquivos
    outra = conn.execute(
        "INSERT INTO fontes(tipo, caminho, rotulo, importado_em) VALUES ('ufdr', 'x', 'Outro', 'x')"
    ).lastrowid
    img = conn.execute("SELECT id FROM audios WHERE tipo = 'imagem' ORDER BY id LIMIT 1").fetchone()[0]
    conn.execute("UPDATE audios SET fonte_id = ? WHERE id = ?", (outra, img))
    chaves = {c["id"]: c for c in col.listar(conn)}
    assert f"todos-imagem-f{outra}" in chaves and f"todos-imagem-f{fid}" in chaves and "todos-imagem" not in chaves
    assert chaves[f"todos-imagem-f{outra}"]["n"] == 1 and chaves[f"todos-imagem-f{outra}"]["aparelho"] == "Outro"
    with pytest.raises(KeyError):
        col.cabecalho(conn, "todos-imagem")


def test_leitor_colecao(com_arquivos):
    conn, _ = com_arquivos
    lista = lt.lista_colecoes(conn)
    assert lista and all(c["tipo"] == "colecao" for c in lista)
    d = lt.conversa(conn, "todos-imagem")
    assert d["tipo"] == "colecao" and d["fatos"] == [] and d["dossie"] is None
    assert len(d["itens"]) == col.cabecalho(conn, "todos-imagem")["n"]
    for it in d["itens"]:
        cv = conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (it["id"],)).fetchone()[0]
        assert it["conv"]["id"] == cv and it["conv"]["nome"] and it["orig"] in col.ORIGENS
    assert {it["orig"] for it in d["itens"]} >= {"mensagens", "aparelho"}
    with pytest.raises(KeyError):
        lt.conversa(conn, "todos-audio")


def test_pacote_com_colecao(com_arquivos, caso, tmp_path):
    conn, _ = com_arquivos
    cc = ler_config(conn)
    conv_img = conn.execute(
        "SELECT DISTINCT a.conversa_id FROM audios a JOIN conversas c ON c.id = a.conversa_id "
        "WHERE a.tipo = 'imagem' AND c.tipo != 'arquivos'"
    ).fetchone()[0]
    pv = lt.previa(conn, [conv_img], ["todos-imagem"])
    assert pv["colecoes"] == 1 and pv["itens"] >= col.cabecalho(conn, "todos-imagem")["n"]
    r = lt.gerar(conn, cc, tmp_path, usuario="a", conversas=[conv_img], colecoes=["todos-imagem"])
    pasta = Path(r["pasta"])
    html = (pasta / "index.html").read_text(encoding="utf-8")
    dados = json.loads(re.search(r"window\.LEITOR = (.*?);</script>", html, re.S).group(1).replace("<\\/", "</"))
    assert dados["lista"][0]["id"] == "todos-imagem"  # coleções no topo
    colecao = dados["conversas"]["todos-imagem"]
    conversa = dados["conversas"][str(conv_img)]
    # o item que está na conversa e na coleção aponta para a mesma cópia (copiada uma vez só)
    na_conv = {i["id"]: a["arquivo"] for i in conversa["itens"] for a in i.get("anexos", []) if a.get("arquivo")}
    na_col = {i["id"]: a["arquivo"] for i in colecao["itens"] for a in i.get("anexos", []) if a.get("arquivo")}
    comuns = set(na_conv) & set(na_col)
    assert comuns and all(na_conv[i] == na_col[i] for i in comuns)
    man = json.loads((pasta / "manifesto.json").read_text())
    assert man["parametros"]["colecoes"] == ["todos-imagem"] and man["conteudo"]["colecoes"] == 1
    assert man["conteudo"]["itens_colecoes"] == len(colecao["itens"])
    midias = [a["arquivo"] for a in man["arquivos"] if a["arquivo"].startswith("midia/")]
    assert len(midias) == len(set(midias)) and set(na_col.values()) <= set(midias)


def test_api(com_arquivos, cfg, inst, caso):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario

    conn, _ = com_arquivos
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        lista = c.get("/api/colecoes").json()
        assert {x["id"] for x in lista} >= {"todos-imagem"}
        d = c.get("/api/colecoes/todos-imagem").json()
        assert len(d["audios"]) == d["n"] and all("colecao_sha" not in a for a in d["audios"])
        assert {a["colecao_origem"] for a in d["audios"]} >= {"mensagens", "aparelho"}
        assert all(a["copias"] == 1 and a["copia_de"] is None for a in d["audios"])
        assert any(a["anexos"] for a in d["audios"])
        assert c.get("/api/colecoes/todos-audio").status_code == 404
        lv = c.get("/api/leitor/conversas").json()["itens"]
        assert lv[0]["tipo"] == "colecao"
        assert c.get("/api/leitor/conversas/todos-imagem").json()["tipo"] == "colecao"
        assert c.get("/api/leitor/conversas/todos-xyz").status_code == 404
        cid = conn.execute("SELECT id FROM conversas LIMIT 1").fetchone()[0]
        assert c.get(f"/api/leitor/conversas/{cid}").json()["id"] == cid
        assert c.get("/leitor/todos-imagem").status_code == 200
        pv = c.post(
            "/api/operacoes/previa",
            json={"operacao": "leitor", "parametros": {"conversas": [], "colecoes": ["todos-imagem"]}},
        )
        assert pv.status_code == 200 and pv.json()["colecoes"] == 1
        ruim = c.post(
            "/api/operacoes/previa",
            json={"operacao": "leitor", "parametros": {"conversas": [], "colecoes": ["todos-audio"]}},
        )
        assert ruim.status_code in (400, 422)
