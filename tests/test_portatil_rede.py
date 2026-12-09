"""Caso portátil (F4): o módulo Rede de vínculos, recalculado sobre o recorte."""

from __future__ import annotations

import json
import re
from pathlib import Path

from kinsight import rede as rd
from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from kinsight.export.portatil import rede as prede
from kinsight.query import Filtros
from kinsight.rede import saidas as rs
from kinsight.rede import visoes as rv
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture


def _dados(pasta: Path, arquivo: str) -> dict:
    texto = (pasta / arquivo).read_text(encoding="utf-8")
    return {json.loads(k): json.loads(v) for k, v in re.findall(r'^window\.K\.dados\[("[^"]+")\]=(.*);$', texto, re.M)}


def _carga(pasta: Path, arquivo: str) -> dict[str, str]:
    texto = (pasta / arquivo).read_text(encoding="utf-8")
    return json.loads(re.search(r"Object\.assign\(window\.K\.carga\|\|\{\},(\{.*\})\);", texto).group(1))


def _ids(conn) -> list[int]:
    return [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id")]


def _camadas(g: dict) -> set[str]:
    return {e["camada"] for e in g["arestas"]}


def test_rede_do_recorte_e_visoes(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    estado = rs.estado_padrao()
    v = rv.criar(conn, "Núcleo", estado, {"t:x": [1.5, 2.5]}, "descrição", "analista-sentinela")
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False)
    pasta = Path(r["pasta"])
    dados = _dados(pasta, "dados/rede.js")
    carga = _carga(pasta, "dados/rede.js")
    variantes = dados["/portatil/rede"]
    # a rede inteira do recorte (sem parâmetros); a visão padrão pede os mesmos parâmetros: uma rede só
    assert variantes == [{"p": {}, "k": "/rede#0"}]
    base = _dados(pasta, carga["/rede#0"])["/rede#0"]
    esperado = rd.rede(
        conn, cc.timezone, Filtros(ids=_ids(conn), principal_so_nos_ids=True), 3, rd.aparelhos_separaveis(conn)
    )
    assert {n["id"] for n in base["nos"]} == {n["id"] for n in esperado["nos"]}
    assert len(base["arestas"]) == len(esperado["arestas"])
    # a prova de cada ligação: o nome das conversas que a sustentam (o leitor tem os itens)
    nomes = dados["/portatil/rede/conversas"]
    usadas = {c for e in base["arestas"] for c in e["conversas"]}
    assert usadas and set(nomes) == {str(c) for c in usadas}
    assert all(isinstance(x["nome"], str) and x["nome"] and isinstance(x["grupo"], bool) for x in nomes.values())
    # a visão: lista, detalhe com as posições, sem o autor
    lista = dados["/rede/visoes"]
    assert [x["nome"] for x in lista] == ["Núcleo"] and lista[0]["autor"] is None and "posicoes" not in lista[0]
    assert dados[f"/rede/visoes/{v['id']}"]["posicoes"] == {"t:x": [1.5, 2.5]}
    assert "analista-sentinela" not in "".join(p.read_text(encoding="utf-8") for p in pasta.rglob("rede*.js"))
    base_man = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    manifesto = json.loads(re.search(r'\["/portatil/manifesto"\]=(.*);\n', base_man).group(1))
    assert manifesto["rede"]["visoes"] == 1 and manifesto["rede"]["nos"] == len(base["nos"])


def test_visao_com_filtro_tem_a_sua_rede(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    estado = rs.estado_padrao() | {"filtros": {"de": "2999-01-01"}}  # depois de tudo: rede vazia
    rv.criar(conn, "Futuro", estado, None)
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False)
    pasta = Path(r["pasta"])
    dados = _dados(pasta, "dados/rede.js")
    carga = _carga(pasta, "dados/rede.js")
    por_param = {json.dumps(x["p"], sort_keys=True): x["k"] for x in dados["/portatil/rede"]}
    assert set(por_param) >= {"{}", '{"de": "2999-01-01"}'}
    vazia = _dados(pasta, carga[por_param['{"de": "2999-01-01"}']])[por_param['{"de": "2999-01-01"}']]
    assert vazia["arestas"] == []
    assert _dados(pasta, carga[por_param["{}"]])[por_param["{}"]]["arestas"]


def test_parametros_como_a_pagina_os_pede():
    """O que ``abrirVisao`` (Rede.tsx) manda: os filtros, ``separar`` (aparelhos de vários nós que a visão não juntou)
    e ``contas`` ordenadas por id."""
    aparelhos = [
        {"fonte_id": 1, "nos": 2},
        {"fonte_id": 2, "nos": 1},
        {"fonte_id": 3, "nos": 3},
    ]
    estado = {"filtros": {"de": "2024-01-01", "ate": ""}, "juntar": [3], "contas": {"12": "oculta", "5": "separada"}}
    assert prede._params(estado, aparelhos) == {"de": "2024-01-01", "separar": "1", "contas": "5:separada,12:oculta"}
    assert prede._params({"filtros": {}, "juntar": [1, 3]}, aparelhos) == {}


def test_sem_camadas_de_ia_nao_ha_ligacao_por_ia(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    completo = pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)
    sem = [c for c in Recorte().camadas if c not in ("ia", "fatos", "membros")]
    r = pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=Recorte(camadas=sem))
    for pasta, tem in ((Path(completo["pasta"]), True), (Path(r["pasta"]), False)):
        g = _dados(pasta, _carga(pasta, "dados/rede.js")["/rede#0"])["/rede#0"]
        assert not (_camadas(g) & {"citacao", "fato", "membro"}) or tem
        if not tem:
            assert not (_camadas(g) & {"citacao", "fato", "membro"})
            assert all(n["sugestao"] is None for n in g["nos"])
            # a saída foi refeita: todo nó tem ligação (ou é titular) e os números batem com as arestas que ficaram
            usados = {x for e in g["arestas"] for x in (e["source"], e["target"])}
            assert all(n["id"] in usados or n["titular"] for n in g["nos"])


def test_recorte_menor_tem_rede_menor(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = _ids(conn)
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(itens=ids[:2]))
    pasta = Path(r["pasta"])
    g = _dados(pasta, _carga(pasta, "dados/rede.js")["/rede#0"])["/rede#0"]
    inteira = rd.rede(conn, cc.timezone, Filtros(), 3, rd.aparelhos_separaveis(conn))
    assert sum(e["n"] for e in g["arestas"] if e["camada"] == "direta") <= 2
    assert sum(e["n"] for e in inteira["arestas"] if e["camada"] == "direta") > 2


def test_sem_o_modulo_nao_ha_rede(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, modulos=["conversas", "painel"])
    pasta = Path(r["pasta"])
    assert not (pasta / "dados/rede.js").exists() and not (pasta / "dados/rede").exists()


def _no(i: str, tipo: str = "pessoa", titular: bool = False) -> dict:
    return {"id": i, "tipo": tipo, "label": i, "titular": titular, "sugestao": {"entidade_id": 1, "nome": "x"}}


def _ar(a: str, b: str, camada: str, n: int = 1) -> dict:
    return {"source": a, "target": b, "camada": camada, "n": n, "primeiro": f"2024-01-0{n}T00:00:00Z", "ultimo": None}


def test_limitar_tira_as_camadas_que_o_pacote_nao_leva():
    g = {
        "nos": [_no("T", "titular", True), _no("A"), _no("B"), _no("C"), _no("D"), _no("E")],
        "arestas": [
            _ar("T", "A", "direta"),
            _ar("T", "B", "direta"),
            _ar("A", "C", "fato"),  # só por fato (IA): C some
            _ar("B", "D", "membro"),  # só membro calado: D some
            _ar("T", "E", "agenda"),  # agenda de quem não está na rede por outra camada
            _ar("T", "A", "agenda"),  # agenda de quem está: fica
        ],
        "periodo": {}, "max_direto": 3, "comunidades": [], "aparelhos": [],
    }  # fmt: skip
    todas = Recorte()
    assert prede._limitar(g, todas, False) is g  # tudo levado, caso inteiro: nada muda
    parcial = prede._limitar(g, todas, True)
    assert {n["id"] for n in parcial["nos"]} == {"T", "A", "B", "C", "D"}
    assert [(e["source"], e["target"], e["camada"]) for e in parcial["arestas"]].count(("T", "E", "agenda")) == 0
    sem = Recorte(camadas=[c for c in todas.camadas if c not in ("ia", "fatos", "membros")])
    r = prede._limitar(g, sem, False)
    assert {n["id"] for n in r["nos"]} == {"T", "A", "B", "E"}  # C e D soltos saem; E fica (caso inteiro, agenda)
    assert {e["camada"] for e in r["arestas"]} == {"direta", "agenda"}
    assert all(n["sugestao"] is None for n in r["nos"])
    assert r["periodo"]["primeiro"] == "2024-01-01T00:00:00Z"


def _conteudo_relacao(item: int) -> str:
    return json.dumps(
        {
            "sintese": [{"texto": "Conversam sobre a obra.", "itens": [item]}],
            "natureza": [{"texto": "Trabalho", "tipo": "trabalho", "itens": [item]}],
            "marcos": [],
            "assuntos": [],
            "pontos_atencao": [],
            "periodo": "2024",
            "rotulos": {"a": "x", "b": "y"},
            "contexto": [],
            "amostra": None,
            "ligacoes": 0,
            "sem_fonte": 0,
        }
    )


def _gravar_ia(conn, nos: list[str], item: int) -> None:
    a, b = sorted(nos[:2])
    for par, estado in (((a, b), "confirmado"), ((a, nos[2]), "descartado")):
        a1, b1 = sorted(par)
        conn.execute(
            "INSERT INTO rede_relacoes(a, b, conteudo, entrada_hash, modelo, estado, revisado_por, gerado_em) "
            "VALUES (?, ?, ?, 'h', 'm', ?, 'analista-sentinela', '2024-01-01T00:00:00Z')",
            (a1, b1, _conteudo_relacao(item), estado),
        )
    metricas = {"grau": 1, "itens": 2, "ligacoes": 0, "intermediacao": 0, "posicao_intermediacao": None}
    metricas |= {"pessoas": 3, "comunidade": None, "membros_comunidade": None, "ponte_para": []}
    papel = {"candidatos": [], "evidencias": {}, "rotulo": "x", "metricas": metricas}
    papel |= {"evidencias_lidas": 0, "evidencias_total": 0}
    for no, estado in ((nos[0], "sugestao"), (nos[2], "descartado")):
        conn.execute(
            "INSERT INTO rede_papeis(no, conteudo, entrada_hash, modelo, estado, revisado_por, gerado_em) "
            "VALUES (?, ?, 'h', 'm', ?, 'analista-sentinela', '2024-01-01T00:00:00Z')",
            (no, json.dumps(papel), estado),
        )
    conn.execute(
        "INSERT INTO rede_intermediarios(no, rotulo, estado, nota, revisado_por, revisado_em) "
        "VALUES ('t:inexistente', 'Fora', 'confirmado', 'n', 'analista-sentinela', '2024-01-01T00:00:00Z')"
    )
    conn.commit()


def test_ia_da_rede_e_intermediarios(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = _ids(conn)
    g = rd.rede(conn, cc.timezone, Filtros(ids=ids, principal_so_nos_ids=True), 3, rd.aparelhos_separaveis(conn))
    nos = [n["id"] for n in g["nos"] if n["tipo"] in ("pessoa", "titular")]
    assert len(nos) >= 3
    _gravar_ia(conn, nos, ids[0])
    r = pt.gerar(conn, cc, tmp_path / "inteiro", usuario="u", copiar=False)
    pasta = Path(r["pasta"])
    dados = _dados(pasta, "dados/rede.js")
    carga = _carga(pasta, "dados/rede.js")
    # intermediários: um por variante da rede, sem decisões sobre o que não está no pacote
    inter = dados["/portatil/rede/intermediarios"]
    assert set(inter) == {v["k"] for v in dados["/portatil/rede"]}
    assert all(v["fora_do_recorte"] == [] for v in inter.values())
    # IA: só o não descartado, sem o nome de quem revisou, com o relacionamento no formato da rota
    ia = _dados(pasta, carga["/portatil/rede-ia#ia"])["/portatil/rede-ia#ia"]
    a, b = sorted(nos[:2])
    assert list(ia["relacoes"]) == [f"{a}|{b}"] and list(ia["papeis"]) == [nos[0]]
    rel = ia["relacoes"][f"{a}|{b}"]
    assert rel["relacao"]["estado"] == "confirmado" and rel["relacao"]["revisado_por"] is None
    assert rel["material"]["chamadas"] == 0 and str(ids[0]) in {str(k) for k in rel["itens"]}
    assert [(x["a"], x["b"], x["estado"], x["existe"]) for x in ia["lista"]["relacoes"]] == [(a, b, "confirmado", True)]
    assert [x["no"] for x in ia["lista"]["papeis"]] == [nos[0]]
    todo = "".join(p.read_text(encoding="utf-8") for p in pasta.rglob("rede*.js")) + (
        pasta / "dados/rede/ia.js"
    ).read_text(encoding="utf-8")
    assert "analista-sentinela" not in todo and "t:inexistente" not in todo
    # recorte parcial: os intermediários ficam, mas a IA (que cita e lê o caso todo) não
    p = pt.gerar(conn, cc, tmp_path / "parcial", usuario="u", copiar=False, recorte=Recorte(itens=ids[:3]))
    pp = Path(p["pasta"])
    assert "/portatil/rede/intermediarios" in _dados(pp, "dados/rede.js")
    assert not (pp / "dados/rede/ia.js").exists()
    # sem a camada ia: nem uma coisa nem outra
    sem = [c for c in Recorte().camadas if c != "ia"]
    s = pt.gerar(conn, cc, tmp_path / "sem", usuario="u", copiar=False, recorte=Recorte(camadas=sem))
    ps = Path(s["pasta"])
    assert "/portatil/rede/intermediarios" not in _dados(ps, "dados/rede.js") and not (ps / "dados/rede/ia.js").exists()
