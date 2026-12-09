"""Caso portátil (F5): o recorte por fonte (por celular): a fonte que fica de fora não está em arquivo nenhum."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight.casos import ConfigCaso
from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from tests.test_multifonte import caso_um, dois_aparelhos  # noqa: F401 — fixtures
from tests.test_portatil import _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import _texto_do_pacote
from tests.test_ufdr import importado  # noqa: F401 — fixture


def _manifesto(pasta: Path) -> dict:
    t = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    return json.loads(re.search(r'"/portatil/manifesto"\]=(.*);$', t, re.M).group(1))


def _identidade(conn, fonte: int) -> list[str]:
    """O que identifica a fonte e o aparelho dela: o que não pode estar no pacote que a deixou de fora."""
    f = conn.execute("SELECT rotulo, caminho, sha256 FROM fontes WHERE id = ?", (fonte,)).fetchone()
    a = conn.execute("SELECT nome, imei, modelo FROM aparelhos WHERE fonte_id = ?", (fonte,)).fetchone()
    return [x.lower() for x in (*f, *(a or ())) if x and len(str(x)) >= 6]


@pytest.mark.parametrize(("fica", "sai"), [(1, 2), (2, 1)])
def test_fonte_de_fora_nao_deixa_rastro(fica, sai, dois_aparelhos, visualizador, tmp_path):  # noqa: F811
    conn, _ = dois_aparelhos
    cc = ConfigCaso(nome="Teste")
    pasta = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False, recorte=Recorte(fontes=[fica]))["pasta"])
    texto = _texto_do_pacote(pasta).lower()
    proprios = _identidade(conn, fica)
    assert proprios and all(x in texto for x in proprios[:1]), "a fonte que fica precisa estar no pacote"
    for x in _identidade(conn, sai):
        assert x not in texto or x in proprios, f"a fonte de fora deixou {x!r} no pacote"
    m = _manifesto(pasta)
    assert [f["id"] for f in m["fontes"]] == [fica] and [a["fonte_id"] for a in m["aparelhos"]] == [fica]
    assert m["recorte"]["parcial"] is True and any("só o aparelho" in d for d in m["recorte"]["descricao"])
    # o recorte por fonte é parcial: o que descreve o caso todo não vai (dossiês, temas, agenda inteira, momentos)
    assert "/momento/fora-do-padrao" not in (pasta / "dados/cruzamento.js").read_text(encoding="utf-8")
    assert m["cruzamento"]["varias"] is False
    itens = {r[0] for r in conn.execute("SELECT id FROM audios WHERE fonte_id = ?", (sai,))}
    leitor = json.dumps(_texto_do_pacote(pasta))
    assert not any(f'"id":{i},' in leitor for i in list(itens)[:50])
    assert _verificar(pasta).returncode == 0


def test_validar_fonte_inexistente(dois_aparelhos):  # noqa: F811
    from kinsight.tarefas.base import operacao

    conn, _ = dois_aparelhos
    op = operacao("portatil")
    p = op.Params.model_validate({"fontes": [99]})
    with pytest.raises(ValueError, match="Fontes inexistentes"):
        op.validar(p, conn)
    op.validar(op.Params.model_validate({"fontes": [1]}), conn)


def test_previa_conta_so_a_fonte(dois_aparelhos, visualizador):  # noqa: F811
    conn, _ = dois_aparelhos
    todos = pt.previa(conn, None, Recorte(), None, False)
    um = pt.previa(conn, None, Recorte(fontes=[1]), None, False)
    assert 0 < um["itens"] < todos["itens"] and any("só o aparelho" in x for x in um["recorte"])
