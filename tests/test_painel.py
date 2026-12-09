"""Painel do caso: uma consulta por aba, respeitando os filtros (dados sintéticos com análise e síntese)."""

from __future__ import annotations

from kinsight.config import load_config
from kinsight.entidades import criar
from kinsight.query import Filtros
from kinsight.stats import painel as pn
from tests.test_relatorio import sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture


def test_abas(sintetizado):  # noqa: F811
    conn, cc = sintetizado
    tz = cc.timezone
    total = conn.execute("SELECT count(*) FROM audios WHERE coalesce(tipo, '') != 'sistema'").fetchone()[0]
    numero = conn.execute("SELECT numero FROM conversas WHERE numero IS NOT NULL LIMIT 1").fetchone()[0]
    eid = criar(conn, "pessoa", "Fulano Alvo", usuario="ana", alvo=True, ids=[("telefone", numero)])

    cab = pn.cabecalho(conn, cc)
    assert cab["procedimento"] == "IP 0000/2026" and cab["alvos"][0]["id"] == eid and cab["itens"] == total

    v = pn.visao_geral(conn, tz)
    assert v["resumo"]["itens"] == total and sum(t["n"] for t in v["por_tipo"]) == total
    assert sum(a["n"] for a in v["atividade"]) <= total and v["resumo"]["analisados"] > 0

    p = pn.pessoas(conn, tz)
    alvo = p["alvos"][0]
    assert alvo["nome"] == "Fulano Alvo" and alvo["n"] > 0 and alvo["conversas"] >= 1
    assert any(n["id"] == f"e:{eid}" for n in p["rede"]["nos"]) and p["rede"]["arestas"]
    assert p["por_volume"] and p["por_volume"][0]["n"] >= p["por_volume"][-1]["n"]

    c = pn.conteudo(conn, tz, None, cc)
    n_fatos = conn.execute("SELECT count(*) FROM fatos").fetchone()[0]
    assert sum(f["n"] for f in c["fatos"]) == n_fatos and c["categorias"]
    assert all(sum(x["relevancia"]) == x["n"] for x in c["categorias"])

    t = pn.tempo(conn, tz)
    assert sum(x["n"] for x in t["calor"]) == sum(t["faixas"].values()) and t["cobertura"]

    d = pn.dinheiro(conn, tz)
    n_tr = conn.execute("SELECT count(*) FROM fatos WHERE tipo = 'transacao' AND estado != 'descartado'").fetchone()[0]
    assert d["totais"]["fatos"] == n_tr

    assert "conversas" in pn.comunicacao(conn, tz)

    a = pn.andamento(conn, tz, None, load_config(), admin=False)
    assert a["funil"]["itens"] == total and a["funil"]["classificados"] > 0 and "equipe" not in a
    assert "equipe" in pn.andamento(conn, tz, None, load_config(), admin=True)

    cu = pn.custodia(conn, [], admin=False)
    assert cu["hashes"]["itens"]["total"] > 0 and cu["fontes"] and "auditoria" not in cu

    # Filtros: um período sem itens zera as abas que dependem deles.
    f = Filtros(de="2100-01-01")
    vazio = pn.visao_geral(conn, tz, f)["resumo"]
    assert vazio["itens"] == 0 and vazio["inicio"] is None
    assert vazio["apagados"] == vazio["relevantes"] == vazio["hash_divergente"] == 0  # não nulos (somas do SQL)
    assert pn.pessoas(conn, tz, f)["alvos"][0]["n"] == 0
    assert pn.conteudo(conn, tz, f, cc)["categorias"] == []


def test_filtro_apagado(sintetizado):  # noqa: F811
    conn, cc = sintetizado
    conn.execute("UPDATE audios SET deleted = 1 WHERE id = (SELECT min(id) FROM audios)")
    w, p = Filtros(apagado=True).sql(cc.timezone)
    n = conn.execute(
        f"SELECT count(*) FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id "
        f"LEFT JOIN revisoes r ON r.audio_id = a.id LEFT JOIN llm_itens l ON l.audio_id = a.id "
        f"WHERE {w}",
        p,
    ).fetchone()[0]
    assert n == 1
    assert pn.visao_geral(conn, cc.timezone)["resumo"]["apagados"] == 1


def test_instituicao():
    assert pn.nome_instituicao("18236120/0001-58") == "Nubank (Nu Pagamentos)"
    assert pn.nome_instituicao("37880206/XXXX-XX") is None and pn.nome_instituicao(None) is None
