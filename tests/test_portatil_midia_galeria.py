"""Caso portátil: o Explorador (galeria) com o modo de mídia. Parte de ``test_portatil_midia`` (mesmas fixtures)."""

from __future__ import annotations

from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_explorador import _tabela
from tests.test_portatil_midia import _gerar, com_minis, midias  # noqa: F401 — fixtures
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture


def test_galeria_usa_a_miniatura_e_o_item_aberto_o_original(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    pasta = _gerar(conn, cc, tmp_path / "a")  # original + miniatura
    meta, t = _tabela(pasta)
    com = [i for i, a in enumerate(t["arq"]) if a]
    assert len(com) == 2 and meta["com_midia"] == 2
    assert all(
        t["arq"][i].endswith(".mini.jpg") and (pasta / t["arq"][i]).is_file() for i in com
    )  # a galeria: miniatura
    assert all(
        t["orig"][i] and not t["orig"][i].endswith(".mini.jpg") and (pasta / t["orig"][i]).is_file() for i in com
    )
    # só originais: sem a coluna `orig` (o pacote de antes da escolha do modo não muda de forma)
    _, t0 = _tabela(_gerar(conn, cc, tmp_path / "b", midia="originais"))
    assert "orig" not in t0 and all(not a or not a.endswith(".mini.jpg") for a in t0["arq"])
    # só miniaturas: a galeria mostra a miniatura e não há original nenhum para abrir
    pasta_m = _gerar(conn, cc, tmp_path / "c", midia="miniaturas")
    meta_m, tm = _tabela(pasta_m)
    assert meta_m["com_midia"] == 2 and all(a.endswith(".mini.jpg") for a in tm["arq"] if a)
    assert "orig" not in tm
    # tipo desmarcado: o item sai da galeria
    meta_t, _ = _tabela(_gerar(conn, cc, tmp_path / "d", tipos_midia=["video", "audio", "documento"]))
    assert meta_t["com_midia"] == 1
