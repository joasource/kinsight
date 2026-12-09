"""Caso portátil (F2): o módulo Identificadores citados, contado só sobre o recorte."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight.db import now_iso
from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

SO_FORA = "sentinela-so-fora@exemplo.com"
NOTA = "SENTINELA-NOTA-DO-ANALISTA"


@pytest.fixture
def com_identificadores(com_ia):  # noqa: F811
    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id")]
    dentro, fora = ids[0], ids[-1]
    linhas = [
        (dentro, "cpf", "123.456.789-09", "12345678909"),
        (fora, "cpf", "12345678909", "12345678909"),  # o mesmo valor, também num item de fora
        (fora, "email", SO_FORA, SO_FORA),
    ]
    for aid, tipo, valor, norm in linhas:
        conn.execute(
            "INSERT INTO identificadores (audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
            "VALUES (?, ?, ?, ?, 'texto', 0, 5)",
            (aid, tipo, valor, norm),
        )
    conn.execute(
        "INSERT INTO identificadores_decisoes (tipo, valor_norm, decisao, nota, decidido_por, decidido_em) "
        "VALUES ('cpf', '12345678909', 'confirmado', ?, 'analista', ?)",
        (NOTA, now_iso()),
    )
    conn.commit()
    return conn, cc, [i for i in ids if i != fora]


def _lista(pasta: Path) -> dict:
    texto = (pasta / "dados/identificadores.js").read_text(encoding="utf-8")
    return json.loads(re.search(r'^window\.K\.dados\["/identificadores"\]=(.*);$', texto, re.M).group(1))


def test_identificadores_contados_so_no_recorte(com_identificadores, visualizador, tmp_path):  # noqa: F811
    conn, cc, recorte_ids = com_identificadores
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(itens=recorte_ids))
    pasta = Path(r["pasta"])
    lista = _lista(pasta)
    por = {(i["tipo"], i["valor_norm"]): i for i in lista["identificadores"]}
    assert ("email", SO_FORA) not in por and SO_FORA not in _texto_do_pacote(pasta)  # só existe em item de fora
    cpf = por[("cpf", "12345678909")]
    assert cpf["itens"] == 1  # o item de fora não conta
    assert cpf["decisao"] == "confirmado" and cpf["nota"] == NOTA  # com as camadas, vai
    assert lista["situacao"]["pendentes"] == 0 and lista["ocultos_servico"] == 0


def test_identificadores_sem_camadas_do_analista(com_identificadores, visualizador, tmp_path):  # noqa: F811
    conn, cc, recorte_ids = com_identificadores
    camadas = [c for c in Recorte().camadas if c not in ("triagem", "comentarios")]
    r = pt.gerar(
        conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(itens=recorte_ids, camadas=camadas)
    )
    pasta = Path(r["pasta"])
    cpf = next(i for i in _lista(pasta)["identificadores"] if i["tipo"] == "cpf")
    assert cpf["decisao"] is None and cpf["nota"] is None
    assert NOTA not in _texto_do_pacote(pasta)


def test_ligacoes_nao_vazam_pix_nem_pessoa_de_modulo_ausente(com_identificadores, visualizador, tmp_path):  # noqa: F811
    """O CPF citado no pacote casa com a chave PIX e com o documento de uma pessoa: sem os módulos Financeiro e Pessoas,
    o nome do titular e o da pessoa não podem sair pelas ligações do identificador."""
    from kinsight import entidades as ent

    conn, cc, recorte_ids = com_identificadores
    imp = conn.execute("SELECT min(id) FROM pix_importacoes").fetchone()[0]
    conn.execute(
        "INSERT INTO pix_chaves (importacao_id, chave, cpf_cnpj, nome, eventos, bruto) VALUES (?, 'k-sent', "
        "'12345678909', 'SENTINELA-TITULAR-PIX', '[]', '{}')",
        (imp,),
    )
    ent.criar(conn, "pessoa", "SENTINELA-PESSOA-DO-CPF", usuario="analista", ids=[("documento", "12345678909")])
    conn.commit()
    r = pt.gerar(
        conn,
        cc,
        tmp_path / "s",
        usuario="u",
        copiar=False,
        modulos=["conversas", "identificadores"],
        recorte=Recorte(itens=recorte_ids),
    )
    pasta = Path(r["pasta"])
    cpf = next(i for i in _lista(pasta)["identificadores"] if i["tipo"] == "cpf")
    assert all(x["tipo"] not in ("pix", "pessoa") for x in cpf["ligacoes"])
    tudo = _texto_do_pacote(pasta)
    assert "SENTINELA-TITULAR-PIX" not in tudo and "SENTINELA-PESSOA-DO-CPF" not in tudo
