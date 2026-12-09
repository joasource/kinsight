"""Intermediários da rede: sinais por regra, decisão do analista, relatório e exportação."""

from __future__ import annotations

import io
import zipfile

import pytest

from kinsight.rede import intermediarios as ri
from kinsight.rede.saidas import csv_zip


def _no(i, tipo="pessoa", **kw):
    base = {"id": i, "label": i.upper(), "tipo": tipo, "grau": 1, "itens": 10, "intermediacao": 0.0}
    return base | kw


def _ar(a, b, camada="direta", n=5, **kw):
    return {"source": a, "target": b, "camada": camada, "n": n} | kw


def _rede():
    """Dois aparelhos (T1, T2) que não se falam; P conversa com os dois; Q é comum; R tem ponte e valor em fatos."""
    nos = [
        _no("t:t1", "titular", titular=True),
        _no("t:t2", "titular", titular=True),
        _no("t:p", itens=3, intermediacao=0.4, comunidade=1, estabilidade=0.5),
        _no("t:q", itens=50, intermediacao=0.01, comunidade=1, estabilidade=1.0),
        _no("t:r", itens=40, intermediacao=0.02, comunidade=2, estabilidade=1.0),
        _no("g:x", "grupo"),
    ]
    arestas = [
        _ar("t:p", "t:t1"),
        _ar("t:p", "t:t2"),
        _ar("t:q", "t:t1"),
        _ar("t:r", "t:t2"),
        _ar("t:r", "t:q", "fato", valor=1500.5),
        _ar("t:q", "g:x", "grupo"),
    ]
    comunidades = [
        {"id": 1, "pontes": [{"no": "t:q", "label": "Q", "comunidades": [2]}]},
        {"id": 2, "pontes": []},
    ]
    return {"nos": nos, "arestas": arestas, "comunidades": comunidades}


def test_sinais_e_ordem():
    c = ri.detectar(_rede())
    por = {x["no"]: x for x in c}
    # P liga dois aparelhos que não se falam, tem intermediação alta com poucos itens e é de fronteira.
    assert [s["codigo"] for s in por["t:p"]["sinais"]] == ["liga_aparelhos", "intermediacao", "fronteira"]
    assert por["t:p"]["pontos"] == 6
    # Q: ponte para outra comunidade + valor em fatos; R: só valor (2 pontos, entra no mínimo).
    assert {s["codigo"] for s in por["t:q"]["sinais"]} == {"ponte", "fatos"}
    assert [s["codigo"] for s in por["t:r"]["sinais"]] == ["fatos"]
    assert "R$ 1.500,50" in por["t:r"]["sinais"][0]["texto"]
    assert [x["no"] for x in c] == ["t:p", "t:q", "t:r"]  # titular e grupo nunca entram
    assert c == ri.detectar(_rede())


def test_titulares_ligados_entre_si_nao_contam_como_aparelhos_separados():
    g = _rede()
    g["arestas"].append(_ar("t:t1", "t:t2"))
    codigos = {s["codigo"] for x in ri.detectar(g) if x["no"] == "t:p" for s in x["sinais"]}
    assert "liga_aparelhos" not in codigos


def test_vizinhos_que_nao_se_falam():
    nos = [_no(f"t:{i}") for i in "abcd"] + [_no("t:z")]
    # z liga a, b, c, d (resposta) e nenhum deles fala com outro; sozinho o sinal vale 1 (abaixo do mínimo)
    arestas = [_ar("t:z", f"t:{i}", "resposta") for i in "abcd"]
    g = {"nos": nos, "arestas": arestas, "comunidades": []}
    assert ri.detectar(g) == []
    g["nos"][-1]["estabilidade"] = 0.3  # + fronteira = 2
    assert [s["codigo"] for s in ri.detectar(g)[0]["sinais"]] == ["vizinhos_isolados", "fronteira"]
    # se os vizinhos se falam entre si, o sinal some (sobra só a fronteira, 1 ponto: fora da lista)
    g["arestas"] += [_ar(f"t:{a}", f"t:{b}", "resposta") for a in "abcd" for b in "abcd" if a < b]
    assert ri.detectar(g) == []


def test_decisao_do_analista(conn):
    g = _rede()
    ri.revisar(conn, g, "t:p", "confirmado", " liga o bloco A ao bloco B ", "ana")
    ri.revisar(conn, g, "t:q", "descartado", None, "ana")
    lista = ri.listar(conn, g)
    est = {x["no"]: x for x in lista["itens"]}
    assert est["t:p"]["estado"] == "confirmado" and est["t:p"]["nota"] == "liga o bloco A ao bloco B"
    assert est["t:q"]["estado"] == "descartado" and est["t:r"]["estado"] == "sugestao"
    assert ri.confirmados(conn) == {"t:p"}
    # recorte diferente: P não é mais apontado, mas a decisão continua visível
    menor = {"nos": [n for n in g["nos"] if n["id"] != "t:p"], "arestas": [], "comunidades": []}
    fora = ri.listar(conn, menor)["fora_do_recorte"]
    assert [x["no"] for x in fora] == ["t:p", "t:q"] and fora[0]["label"] == "T:P"
    assert fora[0]["sinais"][0]["codigo"] == "liga_aparelhos"
    # voltar a sugestão apaga a decisão
    ri.revisar(conn, g, "t:p", "sugestao", None, "ana")
    assert ri.confirmados(conn) == set()


def test_so_pessoa_do_recorte_e_estado_valido(conn):
    g = _rede()
    with pytest.raises(KeyError):
        ri.revisar(conn, g, "g:x", "confirmado", None, "ana")
    with pytest.raises(KeyError):
        ri.revisar(conn, g, "t:nao", "confirmado", None, "ana")
    with pytest.raises(ValueError):
        ri.revisar(conn, g, "t:p", "talvez", None, "ana")


def test_relatorio_e_exportacao_so_com_confirmados(conn):
    g = _rede()
    ri.revisar(conn, g, "t:p", "confirmado", "nota", "ana")
    ri.revisar(conn, g, "t:q", "descartado", None, "ana")
    rel = ri.para_relatorio(conn, g, {"t:p", "t:q", "t:r"})
    assert [x["pessoa"] for x in rel] == ["T:P"] and rel[0]["revisado_por"] == "ana" and rel[0]["sinais"]
    assert ri.para_relatorio(conn, g, {"t:q"}) == []  # fora da figura
    z = zipfile.ZipFile(io.BytesIO(csv_zip({"nos": g["nos"], "arestas": [], "comunidades": []}, [("Caso", "x")], rel)))
    assert "intermediarios.csv" in z.namelist()
    nos = z.read("nos.csv").decode().splitlines()
    assert "Intermediario" in nos[0] and any(x.startswith("t:p,") and "confirmado" in x for x in nos)
    assert "intermediarios.csv" in z.read("LEIAME.txt").decode()
    sem = zipfile.ZipFile(io.BytesIO(csv_zip({"nos": g["nos"], "arestas": [], "comunidades": []}, [("Caso", "x")])))
    assert "intermediarios.csv" not in sem.namelist()


def test_api_lista_e_recusa_no_inexistente(api):
    r = api.get("/api/rede/intermediarios")
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"itens", "fora_do_recorte"}
    r = api.patch("/api/rede/intermediarios", json={"no": "t:nao-existe", "estado": "confirmado"})
    assert r.status_code == 404
    r = api.patch("/api/rede/intermediarios", json={"no": "t:x", "estado": "talvez"})
    assert r.status_code == 422
