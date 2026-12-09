"""Caso portátil (F2): o módulo Financeiro e PIX: o cadastro inteiro no pacote do caso inteiro e, no parcial, só as
chaves ligadas a número de conversa do pacote."""

from __future__ import annotations

import json
import re
from pathlib import Path

from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import SENTINELAS, _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture


def _pix(pasta: Path) -> dict:
    texto = (pasta / "dados/financeiro.js").read_text(encoding="utf-8")
    return json.loads(re.search(r'^window\.K\.dados\["/portatil/pix"\]=(.*);$', texto, re.M).group(1))


def _chaves(pix: dict) -> set[str]:
    return {c["chave"] for c in pix["contas"]}


def test_financeiro_inteiro_no_caso_inteiro_e_so_o_ligado_no_parcial(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    convs = [r[0] for r in conn.execute("SELECT id FROM conversas WHERE numero IS NOT NULL ORDER BY id")]
    assert len(convs) >= 2
    dentro, fora = (conn.execute("SELECT numero FROM conversas WHERE id = ?", (c,)).fetchone()[0] for c in convs[:2])
    imp = conn.execute("SELECT min(id) FROM pix_importacoes").fetchone()[0]
    for chave, numero in (("pix-dentro@x.com", dentro), ("pix-fora@x.com", fora)):
        conn.execute(
            "INSERT INTO pix_chaves (importacao_id, chave, numero, nome, eventos, bruto) "
            "VALUES (?, ?, ?, ?, '[]', '{}')",
            (imp, chave, numero, chave),
        )
    conn.commit()
    # caso inteiro: o cadastro todo
    todo = _pix(Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"]))
    assert {"pix-dentro@x.com", "pix-fora@x.com", SENTINELAS["pix"]} <= _chaves(todo)
    # parcial (só a primeira conversa): a chave ligada a ela; a de outra conversa e a sem número ficam de fora
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id = ?", (convs[0],))]
    r = pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=Recorte(itens=ids))
    pasta = Path(r["pasta"])
    assert _chaves(_pix(pasta)) == {"pix-dentro@x.com"}
    tudo = _texto_do_pacote(pasta)
    assert "pix-fora@x.com" not in tudo and SENTINELAS["pix"] not in tudo
    # sem o módulo: nenhuma chave em arquivo nenhum
    r2 = pt.gerar(conn, cc, tmp_path / "c", usuario="u", copiar=False, modulos=["conversas", "painel"])
    assert not (Path(r2["pasta"]) / "dados/financeiro.js").exists()
    assert "pix-fora@x.com" not in _texto_do_pacote(Path(r2["pasta"]))


def test_pacote_parcial_nao_leva_cadastro_de_fora_por_padrao(com_ia, visualizador, tmp_path):  # noqa: F811
    """Módulos padrão e recorte parcial: pessoa sem citação nem conversa e chave sem número ficam de fora."""
    from kinsight import entidades as ent

    conn, cc = com_ia
    ent.criar(conn, "pessoa", "SENTINELA-PESSOA-SEM-VINCULO", usuario="analista", ids=[("documento", "98765432100")])
    conn.commit()
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id")][:3]
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(itens=ids))
    tudo = _texto_do_pacote(Path(r["pasta"]))
    assert "SENTINELA-PESSOA-SEM-VINCULO" not in tudo and SENTINELAS["pix"] not in tudo
    assert SENTINELAS["fio"] not in tudo and SENTINELAS["tema"] not in tudo
    # e no pacote do caso inteiro o cadastro vai
    r2 = pt.gerar(conn, cc, tmp_path / "t", usuario="u", copiar=False)
    assert "SENTINELA-PESSOA-SEM-VINCULO" in _texto_do_pacote(Path(r2["pasta"]))
