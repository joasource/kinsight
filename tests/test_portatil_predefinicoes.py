"""Caso portátil (F5): as predefinições prometem só o que o pacote leva, e o que o analista muda vale sobre elas."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight.cli.entregas import _params_portatil
from kinsight.export import portatil as pt
from kinsight.tarefas.base import operacao
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_camadas import SENT, com_camadas  # noqa: F401 — fixtures
from tests.test_portatil_painel import _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

TODAS_AS_CAMADAS = {
    "transcricao_auto",
    "transcricao_manual",
    "ia",
    "triagem",
    "comentarios",
    "marcadores",
    "fatos",
    "dossie",
    "memoria",
    "perguntas",
}


def _params(predefinicao=None, **opcoes):
    base = dict(
        modulo=None, conversa=None, sem_arquivos=None, de=None, ate=None, relevancia=0, tipo=None, remetente=None,
        contexto=None, item=None, marcador=None, video_max_mb=None, predefinicao=predefinicao, camada=None,
    )  # fmt: skip
    return operacao("portatil").Params.model_validate(_params_portatil(**(base | opcoes)))


def _gerar(conn, cc, base: Path, p) -> Path:
    r = pt.gerar(conn, cc, base, usuario="u", modulos=p.modulos, midia=p.modo_midia(), tipos_midia=p.tipos_midia,
                 recorte=p.recorte(),
                 predefinicao=p.predefinicao)  # fmt: skip
    return Path(r["pasta"])


def _manifesto(pasta: Path) -> dict:
    t = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    return json.loads(re.search(r'"/portatil/manifesto"\]=(.*);$', t, re.M).group(1))


def test_catalogo_e_valores():
    assert list(pt.predefinicoes.PREDEFINICOES) == ["equipe", "integral", "defesa", "prova", "leve", "leve_miniaturas"]
    # os valores só usam camadas que existem
    from kinsight.export.leitor.recorte import CAMADAS

    for k, v in pt.predefinicoes.PREDEFINICOES.items():
        assert set(v["valores"]["camadas"]) <= set(CAMADAS), k
    with pytest.raises(ValueError, match="Predefinição inválida"):
        pt.predefinicoes.validar("xyz", [])
    with pytest.raises(ValueError, match="precisa de ao menos um marcador"):
        pt.predefinicoes.validar("prova", [])
    pt.predefinicoes.validar("prova", ["importante"])


def test_o_que_a_linha_de_comando_pede_vale_sobre_a_predefinicao():
    p = _params("defesa")
    assert p.camadas == ["membros", "origem", "hashes"] and p.modo_midia() == "originais_e_miniaturas"
    assert p.contexto == 0
    p = _params("defesa", sem_arquivos=True, camada=["origem"], contexto=5)
    assert (p.camadas, p.modo_midia(), p.contexto) == (["origem"], "nenhuma", 5)
    p = _params("leve")
    assert p.modo_midia() == "nenhuma" and set(p.camadas) >= TODAS_AS_CAMADAS
    p = _params("leve", sem_arquivos=False)  # --com-arquivos: os originais
    assert p.modo_midia() == "originais"
    p = _params("leve", midia="miniaturas", tipos_midia="imagem, video")  # --midia e --tipos-midia valem sobre tudo
    assert p.modo_midia() == "miniaturas" and p.tipos_midia == ["imagem", "video"]
    assert _params().modo_midia() == "originais_e_miniaturas" and _params().tipos_midia is None
    assert _params().camadas is None  # sem predefinição, o padrão de sempre (todas)


@pytest.mark.parametrize(
    ("chave", "promete", "nao_leva"),
    [
        ("equipe", TODAS_AS_CAMADAS | {"membros", "origem", "hashes"}, set()),
        (
            "integral",
            {"transcricao_auto", "transcricao_manual", "membros", "origem", "hashes"},
            TODAS_AS_CAMADAS - {"transcricao_auto", "transcricao_manual"},
        ),
        ("defesa", {"membros", "origem", "hashes"}, TODAS_AS_CAMADAS),
        ("leve", TODAS_AS_CAMADAS | {"membros", "origem", "hashes"}, set()),
    ],
)
def test_cada_predefinicao_leva_o_que_promete(chave, promete, nao_leva, com_camadas, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_camadas
    pasta = _gerar(conn, cc, tmp_path / chave, _params(chave))
    texto = _texto_do_pacote(pasta).lower()
    for camada in promete:
        for s in SENT[camada]:
            assert s in texto, f"{chave} promete a camada {camada}, mas {s!r} não está no pacote"
    for camada in nao_leva:
        for s in SENT[camada]:
            assert s not in texto, f"{chave} não promete {camada}, mas {s!r} está no pacote"
    reg = _manifesto(pasta)["recorte"]["predefinicao"]
    assert reg == {"chave": chave, "titulo": pt.predefinicoes.PREDEFINICOES[chave]["titulo"], "alterada": False}
    assert (pasta / "midia").exists() == (chave != "leve") or not any((pasta / "midia").glob("*"))


def test_modulos_que_precisam_de_camada_saem_nas_predefinicoes_sem_ia(com_camadas, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_camadas
    pasta = _gerar(conn, cc, tmp_path / "d", _params("defesa"))
    presentes = {m["chave"] for m in _manifesto(pasta)["modulos"] if m["presente"]}
    assert "sintese" not in presentes and "biometria" not in presentes  # exigem fatos e IA
    assert {"painel", "pessoas", "explorador", "rede", "cruzamento"} <= presentes
    assert not (pasta / "rostos").exists()


def test_predefinicao_alterada_diz_que_foi_alterada(com_camadas, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_camadas
    p = _params("defesa", camada=["membros", "origem", "hashes", "transcricao"])
    reg = _manifesto(_gerar(conn, cc, tmp_path / "a", p))["recorte"]["predefinicao"]
    assert reg["chave"] == "defesa" and reg["alterada"] is True
    assert _manifesto(_gerar(conn, cc, tmp_path / "b", _params()))["recorte"]["predefinicao"] is None


def test_previa_traz_camadas_predefinicoes_e_o_que_cada_modulo_exige(com_camadas, visualizador):  # noqa: F811
    conn, _ = com_camadas
    r = pt.previa(conn, None, _params("defesa").recorte(), None, midia="originais")
    assert {c["chave"]: c["ativa"] for c in r["camadas"]} == {
        k: k in ("membros", "origem", "hashes") for k in [c["chave"] for c in r["camadas"]]
    }
    assert [p["chave"] for p in r["predefinicoes"]] == [
        "equipe",
        "integral",
        "defesa",
        "prova",
        "leve",
        "leve_miniaturas",
    ]
    por = {m["chave"]: m for m in r["modulos"]}
    assert por["sintese"]["exige_camadas"] == ["fatos"] and por["sintese"]["selecionado"] is False
    assert por["rede"]["depende"] == ["pessoas"] and por["pessoas"]["depende"] == ["conversas"]
    assert por["painel"]["selecionado"] is True
