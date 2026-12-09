"""Caso portátil sem o módulo Conversas ("só mídias"): sem a página de conversas, sem o texto das mensagens e sem o
que é da conversa; as mídias seguem no Explorador e na Análise (que abrem o item pelos dados da conversa)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kinsight.export import portatil as pt
from kinsight.export.portatil.modulos import escolhidos
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _conversa, _lista_base, _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_midia import com_minis, midias  # noqa: F401 — fixtures
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

MIDIA = {"audio", "imagem", "video", "documento", "figurinha"}


def test_conversas_deixa_de_ser_fixo_e_so_midias_tem_regras():
    assert next(m.chave for m in escolhidos(None)) == "conversas"  # sem escolha: todos, com Conversas
    assert {m.chave for m in escolhidos(["explorador"])} == {"explorador", "integridade"}
    assert {m.chave for m in escolhidos(["explorador", "painel", "biometria", "financeiro"])} >= {
        "explorador",
        "painel",
    }
    with pytest.raises(ValueError, match="Pessoas"):
        escolhidos(["explorador", "pessoas"])
    with pytest.raises(ValueError, match="Explorador"):
        escolhidos(["painel"])


def test_pacote_so_de_midias(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    r = pt.gerar(conn, cc, tmp_path / "m", usuario="u", modulos=["explorador"], midia="originais")
    pasta = Path(r["pasta"])
    assert not (pasta / "conversas.html").exists()
    assert not list((pasta / "dados" / "busca").glob("*")) if (pasta / "dados" / "busca").exists() else True
    assert "conversas.html" not in (pasta / "LEIA-ME.html").read_text(encoding="utf-8")
    manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    assert "conversas" not in manifesto["modulos"]
    assert manifesto["parametros"]["recorte"]["so_midias"] is True
    assert any("só as mídias" in x for x in manifesto["recorte"]["descricao"])
    ids = _lista_base(pasta)["frag"]["ids"]
    assert ids
    itens = [it for cid in ids for it in _conversa(pasta, cid)["itens"]]
    assert itens and {it["tipo"] for it in itens} <= MIDIA
    assert not any(it.get("texto") or it.get("resposta") for it in itens)
    assert list((pasta / "midia").glob("*"))
    _verificar(pasta)


def test_so_midias_de_conversas_escolhidas(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    tudo = Path(pt.gerar(conn, cc, tmp_path / "t", usuario="u", modulos=["explorador"])["pasta"])
    ids = _lista_base(tudo)["frag"]["ids"]
    um = ids[0]
    pasta = Path(pt.gerar(conn, cc, tmp_path / "u", usuario="u", modulos=["explorador"], conversas=[um])["pasta"])
    assert _lista_base(pasta)["frag"]["ids"] == [um]
    _verificar(pasta)


def test_com_conversas_nada_muda(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    pasta = Path(pt.gerar(conn, cc, tmp_path / "c", usuario="u")["pasta"])
    assert (pasta / "conversas.html").exists()
    manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    assert manifesto["parametros"]["recorte"]["so_midias"] is False
    itens = [it for cid in _lista_base(pasta)["frag"]["ids"] for it in _conversa(pasta, cid)["itens"]]
    assert any(it.get("texto") for it in itens)
