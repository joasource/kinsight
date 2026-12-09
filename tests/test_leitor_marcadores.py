"""Leitor por marcador: filtro do recorte (OU entre os marcadores), contexto, conversas automáticas, modelo "Itens
marcados" e a camada "Marcadores do analista" (chips, painel e manifesto; desligada, não vaza nome nem cor)."""

from __future__ import annotations

import pytest

from kinsight import marcadores as mk
from kinsight import tarefas
from kinsight.casos import abrir_caso
from kinsight.export import leitor as lt
from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.recorte import Recorte
from tests.test_leitor_recorte import _dados, _manifesto
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture


def _marcar(conn, ids: list[int], nome: str, comentario: str | None = None) -> None:
    mk.aplicar(conn, ids, [nome], False, "ana")
    if comentario:
        mk.editar(conn, nome, {"comentario": comentario}, "ana")
    conn.commit()


def _duas_conversas(conn) -> tuple[dict, dict]:
    """Uma conversa com ao menos 4 itens e outra qualquer."""
    convs = sorted(lt.lista(conn), key=lambda c: -c["n"])
    assert convs[0]["n"] >= 4 and len(convs) >= 2
    return lt.conversa(conn, convs[0]["id"]), lt.conversa(conn, convs[1]["id"])


def test_filtro_ou_contexto_e_conversas_automaticas(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    a, b = _duas_conversas(conn)
    ordem = [i["id"] for i in a["itens"]]
    meio, outro = ordem[2], b["itens"][0]["id"]
    _marcar(conn, [meio], "pix", "pagamentos combinados")
    _marcar(conn, [outro], "obra")
    _marcar(conn, [ordem[-1]], "fora-do-filtro")

    # OU: um item de cada marcador, nas conversas dos marcados (nenhuma escolhida).
    sel = rc.selecionar(conn, [a["id"], b["id"]], [], Recorte(marcadores=["pix", "obra"]))
    assert sel == {a["id"]: [meio], b["id"]: [outro]}
    assert lt.conversas_do_pacote(conn, [], Recorte(marcadores=["pix", "obra"])) == sorted([a["id"], b["id"]])
    # Conversa escolhida: o filtro vale só dentro dela.
    assert lt.conversas_do_pacote(conn, [a["id"]], Recorte(marcadores=["obra"])) == [a["id"]]

    # Contexto ao redor do marcado.
    sel = rc.selecionar(conn, [a["id"]], [], Recorte(marcadores=["pix"], contexto=1))
    assert sel[a["id"]] == ordem[1:4]

    pv = lt.previa(conn, [], recorte=Recorte(marcadores=["pix"], contexto=1))
    assert pv["marcados"] == 1 and pv["itens"] == 3 and pv["conversas"] == 1 and not pv["padrao"]

    valores = rc.MODELOS["marcados"]["valores"]
    rec = Recorte(modelo="marcados", marcadores=["pix", "obra"], contexto=0, camadas=valores["camadas"])
    r = lt.gerar(conn, cc, tmp_path, usuario="ana", recorte=rec)
    _, d = _dados(r)
    assert sorted(int(k) for k in d["conversas"]) == sorted([a["id"], b["id"]])
    it = next(i for i in d["conversas"][str(a["id"])]["itens"] if i["id"] == meio)
    assert it["marcadores"] == ["pix"]
    painel = {m["nome"]: m for m in d["marcadores"]}
    assert set(painel) == {"pix", "obra"}  # só os que estão no pacote
    assert painel["pix"]["itens"] == [meio] and painel["pix"]["comentario"] == "pagamentos combinados"
    assert painel["pix"]["cor"].startswith("#")
    assert any("algum dos marcadores pix, obra" in x for x in d["recorte"]["descricao"])
    man = _manifesto(r)
    assert man["recorte"]["marcadores"] == ["pix", "obra"] and man["recorte"]["modelo"] == "marcados"
    assert {m["nome"] for m in man["marcadores"]} == {"pix", "obra"}


def test_camada_desligada_nao_vaza_nome_nem_cor(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    a, _ = _duas_conversas(conn)
    alvo = a["itens"][1]["id"]
    _marcar(conn, [alvo], "marcador-sigiloso", "COMENTARIO-DO-MARCADOR")
    cor = mk.obter(conn, "marcador-sigiloso")["cor"]
    valores = rc.MODELOS["integral"]["valores"]
    rec = Recorte(modelo="integral", marcadores=["marcador-sigiloso"], camadas=valores["camadas"])
    r = lt.gerar(conn, cc, tmp_path, usuario="ana", recorte=rec)
    html, d = _dados(r)
    assert [i["id"] for c in d["conversas"].values() for i in c["itens"]] == [alvo]  # o filtro vale…
    man = (tmp_path / r["nome"] / "manifesto.json").read_text(encoding="utf-8")
    for segredo in ("marcador-sigiloso", "COMENTARIO-DO-MARCADOR", cor):  # …mas nada do marcador vai junto
        assert segredo not in html and segredo not in man
    assert d["marcadores"] == [] and _manifesto(r)["recorte"]["marcadores"] == 1
    assert any("1 marcador(es) escolhido(s)" in x for x in d["recorte"]["descricao"])
    # A auditoria do caso guarda os nomes.
    aud = conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'leitor_pacote' ORDER BY id DESC").fetchone()[0]
    assert "marcador-sigiloso" in aud


def test_ao_vivo_mostra_os_marcadores(ufdr_sintetizado):  # noqa: F811
    conn, cc = ufdr_sintetizado
    a, _ = _duas_conversas(conn)
    _marcar(conn, [a["itens"][0]["id"]], "pix")
    assert lt.conversa(conn, a["id"])["itens"][0]["marcadores"] == ["pix"]
    assert {"nome": "pix", "n": 1}.items() <= next(
        m for m in lt.info(conn, cc)["marcadores"] if m["nome"] == "pix"
    ).items()


def test_validacoes():
    with pytest.raises(ValueError, match="Itens marcados"):
        Recorte(modelo="marcados").validar()


def test_operacao_valida_marcador(cfg, inst, caso):
    conn = abrir_caso(caso)
    try:
        with pytest.raises(ValueError, match="Marcador não encontrado"):
            tarefas.criar(inst, caso, conn, "leitor", {"marcadores": ["nao-existe"]}, usuario="t", origem="cli")
        with pytest.raises(ValueError, match="Itens marcados"):
            tarefas.criar(inst, caso, conn, "leitor", {"modelo": "marcados"}, usuario="t", origem="cli")
    finally:
        conn.close()


def test_manifesto_leva_a_identidade_do_caso(ufdr_sintetizado, tmp_path):  # noqa: F811
    """caso_uid é o mesmo em todos os pacotes do caso (e no banco); pacote_id muda a cada pacote; fontes com SHA-256."""
    from kinsight.db import caso_uid, get_meta

    conn, cc = ufdr_sintetizado
    r1 = lt.gerar(conn, cc, tmp_path / "um", usuario="a")
    r2 = lt.gerar(conn, cc, tmp_path / "dois", usuario="a")
    m1, m2 = _manifesto(r1), _manifesto(r2)
    assert m1["caso_uid"] == m2["caso_uid"] == caso_uid(conn) == get_meta(conn, "caso_uid")
    assert len(m1["caso_uid"]) == 36 and m1["pacote_id"] != m2["pacote_id"]
    assert m1["fontes"] and all("sha256" in f for f in m1["fontes"])


def test_pagina_do_pacote_leva_a_identidade_para_levar_marcas(ufdr_sintetizado, tmp_path):  # noqa: F811
    """A página do leitor exportado leva o pacote_id e o caso_uid do manifesto (libera marcar e levar as marcas)."""
    conn, cc = ufdr_sintetizado
    r = lt.gerar(conn, cc, tmp_path / "um", usuario="a")
    _, d = _dados(r)
    m = _manifesto(r)
    assert d["levar_marcas"] is True
    assert d["pacote_id"] == m["pacote_id"] and d["caso_uid"] == m["caso_uid"]


def test_lista_traz_marcas_por_conversa_so_se_pedido(ufdr_sintetizado):  # noqa: F811
    """Chip "Com marcador…" da lista ao vivo: marcador → mensagens marcadas, só nas fontes ativas; o pacote não pede."""
    conn, _ = ufdr_sintetizado
    a, b = _duas_conversas(conn)
    ids = [i["id"] for i in a["itens"]]
    _marcar(conn, ids[:2], "pix")
    _marcar(conn, [ids[0]], "obra")
    assert all("marcas" not in c for c in lt.lista(conn))
    por = {c["id"]: c["marcas"] for c in lt.lista(conn, com_marcas=True)}
    assert por[a["id"]] == {"obra": 1, "pix": 2}
    assert por[b["id"]] == {}
    mk.aplicar(conn, [ids[0]], ["pix"], True, "ana")  # tirar acompanha a contagem
    conn.commit()
    por = {c["id"]: c["marcas"] for c in lt.lista(conn, com_marcas=True)}
    assert por[a["id"]] == {"obra": 1, "pix": 1}


def test_pacote_leva_marcas_por_conversa_so_com_a_camada_e_so_do_recorte(ufdr_sintetizado, tmp_path):  # noqa: F811
    """Chip "Com marcador…" da lista do pacote: `marcas` só com a camada Marcadores e só do que o recorte levou."""
    conn, cc = ufdr_sintetizado
    a, b = _duas_conversas(conn)
    ids = [i["id"] for i in a["itens"]]
    _marcar(conn, ids[:2], "pix")
    _marcar(conn, [ids[0]], "obra")
    outro = b["itens"][0]["id"]
    _marcar(conn, [outro], "fora")
    camadas = list(rc.TODAS)
    # Recorte pelo marcador "pix": só pix (e as suas mensagens) entra; "obra" e "fora" saem com o contexto zerado.
    rec = Recorte(modelo="integral", marcadores=["pix"], contexto=0, camadas=camadas)
    _, d = _dados(lt.gerar(conn, cc, tmp_path / "com", usuario="ana", recorte=rec))
    marcas = {c["id"]: c["marcas"] for c in d["lista"] if c.get("tipo") != "colecao"}
    assert marcas[a["id"]].get("pix") == 2 and "fora" not in {n for m in marcas.values() for n in m}
    # Camada desligada: o campo nem existe na lista.
    sem = [c for c in camadas if c != "marcadores"]
    rec = Recorte(modelo="integral", marcadores=["pix"], contexto=0, camadas=sem)
    _, d = _dados(lt.gerar(conn, cc, tmp_path / "sem", usuario="ana", recorte=rec))
    assert all("marcas" not in c for c in d["lista"])
