"""Caso portátil (F2): o módulo Pessoas, recalculado sobre o recorte."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight import entidades as ent
from kinsight.db import now_iso
from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import SENTINELAS, _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

PESSOA = "SENTINELA-PESSOA-DO-CADASTRO"
DESCRICAO = "SENTINELA-DESCRICAO-DO-ANALISTA"
JUSTIFICATIVA = "SENTINELA-JUSTIFICATIVA-DA-IA"


@pytest.fixture
def com_pessoa(com_ia):  # noqa: F811
    """Uma pessoa citada em dois itens: um fica no recorte (``dentro``) e o outro não (``fora``)."""
    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id")]
    dentro, fora = ids[0], ids[-1]
    eid = ent.criar(conn, "pessoa", PESSOA, usuario="analista", descricao=DESCRICAO)
    for i in (dentro, fora):
        conn.execute(
            "INSERT INTO mencoes (audio_id, tipo, valor, valor_norm) VALUES (?, 'pessoa', 'Sentinela', 'sentinela')",
            (i,),
        )
    conn.execute(
        "INSERT INTO resolucoes (entidade_id, mencao_tipo, mencao_norm, conversa_id, origem, confianca, justificativa, "
        "evidencias, estado, decidido_por, criado_em) VALUES (?, 'pessoa', 'sentinela', 0, 'llm', 'alta', ?, ?, "
        "'confirmado', 'analista', ?)",
        (eid, JUSTIFICATIVA, json.dumps([dentro, fora]), now_iso()),
    )
    conn.commit()
    return conn, cc, eid, dentro, fora, [i for i in ids if i != fora]


def _dados(pasta: Path, arquivo: str) -> dict:
    texto = (pasta / arquivo).read_text(encoding="utf-8")
    return {json.loads(k): json.loads(v) for k, v in re.findall(r'^window\.K\.dados\[("[^"]+")\]=(.*);$', texto, re.M)}


def test_pessoas_recalculadas_sobre_o_recorte(com_pessoa, visualizador, tmp_path):  # noqa: F811
    conn, cc, eid, dentro, fora, recorte_ids = com_pessoa
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(itens=recorte_ids))
    pasta = Path(r["pasta"])
    lista = _dados(pasta, "dados/pessoas.js")["/entidades"]
    p = lista["itens"][[x["nome"] for x in lista["itens"]].index(PESSOA)]
    assert p["n_citacoes"] == 1 and p["n_sugestoes"] == 0 and lista["pendentes"] == 0 and p["criado_por"] is None
    # o perfil vai em arquivo à parte, carregado sob demanda (a lista aponta para ele)
    assert f'"/entidades/{eid}":"dados/pessoas/{eid}.js"' in (pasta / "dados/pessoas.js").read_text(encoding="utf-8")
    perfil = _dados(pasta, f"dados/pessoas/{eid}.js")[f"/entidades/{eid}"]
    assert [c["id"] for c in perfil["citacoes"]] == [dentro]  # a citação de fora do recorte não existe
    assert [x["n"] for x in perfil["resolucoes"]] == [1] and perfil["resolucoes"][0]["evidencias"] == [dentro]
    assert perfil["resolucoes"][0]["decidido_por"] is None
    tudo = _texto_do_pacote(pasta)
    assert str(fora) not in json.dumps([c["id"] for c in perfil["citacoes"]])
    assert JUSTIFICATIVA in tudo and DESCRICAO in tudo  # com as camadas, vão


def test_pessoas_sem_camadas(com_pessoa, visualizador, tmp_path):  # noqa: F811
    conn, cc, eid, _dentro, _fora, recorte_ids = com_pessoa
    camadas = [c for c in Recorte().camadas if c not in ("ia", "comentarios", "triagem", "fatos")]
    r = pt.gerar(
        conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(itens=recorte_ids, camadas=camadas)
    )
    pasta = Path(r["pasta"])
    tudo = _texto_do_pacote(pasta)
    for s in (JUSTIFICATIVA, DESCRICAO, SENTINELAS["resumo"]):
        assert s not in tudo, s
    perfil = _dados(pasta, f"dados/pessoas/{eid}.js")[f"/entidades/{eid}"]
    assert perfil["citacoes"][0]["resumo"] is None and perfil["citacoes"][0]["relevancia"] is None
    assert PESSOA in tudo  # o cadastro em si é o que o módulo entrega


def test_sem_o_modulo_nao_ha_pessoas(com_pessoa, visualizador, tmp_path):  # noqa: F811
    conn, cc, *_ = com_pessoa
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, modulos=["conversas", "painel"])
    pasta = Path(r["pasta"])
    # (o nome da pessoa ainda aparece nas menções resolvidas das próprias mensagens: isso é do leitor, não do módulo)
    assert not (pasta / "dados/pessoas.js").exists() and not (pasta / "dados/pessoas").exists()
    assert '"/entidades' not in _texto_do_pacote(pasta)
