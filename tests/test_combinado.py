"""Filtro combinado (E/OU/NÃO entre blocos de filtros) na listagem e no que segue os filtros."""

import json

import pytest

from kinsight.query import MAX_BLOCOS, CombinadoInvalido, ler_combinado


def _ids(api, **params) -> set[int]:
    r = api.get("/api/audios/ids", params=params)
    assert r.status_code == 200, r.text
    return set(r.json()["ids"])


def _comb(no: dict) -> str:
    return json.dumps(no)


PIX = {"f": {"tag": "pix"}, "r": "Marcador pix"}
REL3 = {"f": {"relevancia_min": "3"}}
CONVERSA = {"f": {"conversas": "1"}}


def test_ou_e_nao(api):
    todos = _ids(api)
    pix, rel3, conv = _ids(api, tag="pix"), _ids(api, relevancia_min="3"), _ids(api, conversas="1")
    assert pix and rel3 and conv != todos

    assert _ids(api, combinado=_comb({"o": "ou", "i": [PIX, CONVERSA]})) == pix | conv
    assert _ids(api, combinado=_comb({"o": "e", "i": [PIX, REL3]})) == pix & rel3
    assert _ids(api, combinado=_comb({"o": "e", "i": [PIX, {**REL3, "n": 1}]})) == pix - rel3
    assert _ids(api, combinado=_comb({"o": "ou", "n": 1, "i": [PIX, CONVERSA]})) == todos - pix - conv
    # Grupo dentro de grupo: pix OU (conversa 1 E NÃO pix).
    meio = {"o": "e", "i": [CONVERSA, {**PIX, "n": 1}]}
    assert _ids(api, combinado=_comb({"o": "ou", "i": [PIX, meio]})) == pix | (conv - pix)


def test_nao_inclui_o_que_falta(api):
    """NÃO de um filtro que depende de dado ausente (nada analisado pela IA) devolve tudo, não nada."""
    todos = _ids(api)
    assert _ids(api, combinado=_comb({"o": "e", "i": [{"f": {"llm_rel_min": "2"}, "n": 1}]})) == todos


def test_combinado_e_barra(api):
    pix, conv = _ids(api, tag="pix"), _ids(api, conversas="1")
    comb = _comb({"o": "ou", "i": [PIX, REL3]})
    assert _ids(api, conversas="1", combinado=comb) == (pix | _ids(api, relevancia_min="3")) & conv


def test_facetas_e_contagem_seguem_o_combinado(api):
    comb = _comb({"o": "ou", "i": [PIX, CONVERSA]})
    total = api.get("/api/audios", params={"combinado": comb}).json()["total"]
    c = api.get("/api/audios/facetas", params={"campos": "com_tag", "combinado": comb}).json()["campos"]["com_tag"]
    assert sum(x["n"] for x in c) == total

    r = api.get("/api/audios/combinado", params={"combinado": comb, "relevancia_min": "3"}).json()
    assert r["sem_barra"] == total
    assert r["total"] == len(_ids(api, combinado=comb, relevancia_min="3"))
    assert r["blocos"] == [len(_ids(api, tag="pix")), len(_ids(api, conversas="1"))]
    assert api.get("/api/audios/combinado").status_code == 422


@pytest.mark.parametrize(
    "texto",
    [
        "nada",
        _comb({"o": "talvez", "i": [PIX]}),
        _comb({"o": "e", "i": []}),
        _comb({"o": "e", "i": [{"f": {}}]}),
        _comb({"o": "e", "i": [{"f": {"inventado": "1"}}]}),
        _comb({"o": "e", "i": [{"f": {"de": "2024-13-40"}}]}),
        _comb({"o": "e", "i": [{"f": {"hora_de": "25"}}]}),
        _comb({"o": "e", "i": [{"f": {"combinado": "{}"}}]}),
        _comb({"o": "e", "i": [PIX] * (MAX_BLOCOS + 1)}),
        _comb({"o": "e", "i": [{"o": "e", "i": [{"o": "e", "i": [{"o": "e", "i": [PIX]}]}]}]}),
    ],
)
def test_invalido_da_422(api, texto):
    with pytest.raises(CombinadoInvalido):
        ler_combinado(texto)
    assert api.get("/api/audios", params={"combinado": texto}).status_code == 422


def test_ler_combinado_normaliza():
    no = ler_combinado(_comb({"o": "e", "n": True, "i": [{"f": {"verificado": True, "q": " "}, "r": "x"}, PIX]}))
    assert no == {
        "o": "e",
        "n": 1,
        "i": [{"f": {"verificado": "true"}, "r": "x"}, {"f": {"tag": "pix"}, "r": "Marcador pix"}],
    }
