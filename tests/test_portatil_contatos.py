"""Caso portátil (F2): o módulo Contatos, ligações e apagados (listas sobre o recorte)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from kinsight.db import now_iso
from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture


def _lista(pasta: Path, nome: str) -> dict:
    t = (pasta / f"dados/contatos/{nome}.js").read_text(encoding="utf-8")
    return json.loads(re.search(rf'^window\.K\.dados\["/portatil/{nome}"\]=(.*);$', t, re.M).group(1))


def _contato(conn, nome: str, telefone: str | None, fonte: int = 1) -> int:
    cid = conn.execute(
        "INSERT INTO contatos (fonte_id, origem_id, app, nome) VALUES (?, ?, 'telefone', ?)", (fonte, nome, nome)
    ).lastrowid
    if telefone:
        conn.execute(
            "INSERT INTO contato_ids (contato_id, tipo, valor, valor_norm) VALUES (?, 'telefone', ?, ?)",
            (cid, telefone, telefone),
        )
    return cid


def test_listas_do_caso_inteiro_e_so_o_ligado_no_parcial(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    # a conversa 1 (titular x Contato Um, com ligação e item apagado) e a 3 (outro número, com item apagado)
    conn.execute(
        "UPDATE audios SET deleted = 1, texto = 'SENTINELA-APAGADO-FORA' "
        "WHERE id = (SELECT min(id) FROM audios WHERE conversa_id = 3)"
    )
    _contato(conn, "SENTINELA-CONTATO-DENTRO", "5527911111111")  # número da conversa 1
    _contato(conn, "SENTINELA-CONTATO-FORA", "5527977777777")  # número que não é de conversa nenhuma
    _contato(conn, "SENTINELA-CONTATO-SEM-TELEFONE", None)
    fora = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em, fora_em) VALUES ('ufdr', 'x', 'x', ?, ?)",
        (now_iso(), now_iso()),
    ).lastrowid
    _contato(conn, "SENTINELA-CONTATO-FONTE-FORA", "5527911111111", fonte=fora)
    conn.commit()
    # caso inteiro: a agenda toda das fontes ativas, as ligações e os apagados
    pasta = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    nomes = {c["nome"] for c in _lista(pasta, "contatos")["itens"]}
    assert {
        "SENTINELA-CONTATO-DENTRO",
        "SENTINELA-CONTATO-FORA",
        "SENTINELA-CONTATO-SEM-TELEFONE",
        "Contato Um",
    } <= nomes
    assert "SENTINELA-CONTATO-FONTE-FORA" not in _texto_do_pacote(pasta)
    lig = _lista(pasta, "ligacoes")["itens"]
    assert len(lig) == 2 and {x["conversa_id"] for x in lig} == {1, 5}
    assert next(x for x in lig if x["conversa_id"] == 1)["duracao"] == 155 and lig[0]["apagado"] in (0, 1)
    assert {x["id"] for x in _lista(pasta, "apagados")["itens"]} >= {
        r[0] for r in conn.execute("SELECT id FROM audios WHERE deleted = 1")
    }
    assert _verificar(pasta).returncode == 0
    # só a conversa 1: o contato do número dela fica; os de fora, a ligação da conversa 5 e o apagado da 3 saem
    p2 = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, conversas=[1])["pasta"])
    nomes2 = {c["nome"] for c in _lista(p2, "contatos")["itens"]}
    assert "SENTINELA-CONTATO-DENTRO" in nomes2 and "Contato Um" in nomes2
    assert not nomes2 & {"SENTINELA-CONTATO-FORA", "SENTINELA-CONTATO-SEM-TELEFONE", "SENTINELA-CONTATO-FONTE-FORA"}
    assert [x["conversa_id"] for x in _lista(p2, "ligacoes")["itens"]] == [1]
    assert _lista(p2, "contatos")["completo"] is False and _lista(pasta, "contatos")["completo"] is True
    assert {x["conversa_id"] for x in _lista(p2, "apagados")["itens"]} == {1}
    assert "SENTINELA-APAGADO-FORA" not in _texto_do_pacote(p2) and "SENTINELA-CONTATO-FORA" not in _texto_do_pacote(p2)


def test_recorte_de_itens_tira_ligacao_e_apagado_e_sem_o_modulo_nada_vai(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL AND tipo != 'ligacao'")]
    p = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False, recorte=Recorte(itens=ids))["pasta"])
    assert _lista(p, "ligacoes")["itens"] == []  # o recorte tirou as ligações
    man = (p / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    assert '"contatos":{"contatos":' in man
    p2 = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, modulos=["conversas"])["pasta"])
    assert not (p2 / "dados/contatos.js").exists() and not (p2 / "dados/contatos").exists()
