"""Cruzamento entre casos pelo MCP: barreiras, permissões, alcance, limites, auditoria e protocolo (casos sintéticos de
``entre_casos_sintetico``: ``alfa`` e ``beta`` são da analista; ``gama`` tem as mesmas chaves e ela não o acessa)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from kinsight.auth import PERMISSOES_TOKEN, criar_token, definir_acesso
from kinsight.casos import abrir_caso, ler_config, salvar_config
from kinsight.db import connect
from kinsight.entre_casos.elegiveis import ESQUEMA_MINIMO
from kinsight.mcp import entre_casos as fc
from kinsight.mcp.barreira import Recusa
from kinsight.mcp.nucleo import ErroFerramenta
from tests import entre_casos_sintetico as sint
from tests.test_mcp import _auditoria, _autorizar, _config, _ctx, _rpc

TODAS = list(PERMISSOES_TOKEN)


@pytest.fixture
def x(cfg, inst):
    _config(cfg, habilitado=True, allow_remote=True)
    x = sint.cenario(cfg, inst)
    for nome in sint.TITULAR:
        _autorizar(x[nome][0])
    return x | {"cfg": cfg, "inst": inst}


def _token(x, login="analista", permissoes=TODAS, casos=None, **mais):
    if casos is None and login == "admin" and mais.get("tipo") != "admin":
        casos = list(sint.TITULAR)
    if mais.get("tipo") != "admin":
        mais["permissoes"] = list(permissoes)
    _, chave = criar_token(x["inst"], login, "t", casos, **mais)
    return _ctx(x["cfg"], x["inst"], chave)


def _sem_cruzamento(caso) -> None:
    conn = abrir_caso(caso)
    cc = ler_config(conn, caso.nome)
    cc.autorizacao_entre_casos = None
    salvar_config(conn, cc)
    conn.close()


def _slugs(r) -> list[str]:
    return [c["caso"] for c in r["casos"]]


def _usos(x) -> list[tuple]:
    sql = "SELECT caso, ferramenta, n_itens, recusado FROM tokens_uso ORDER BY id"
    return [tuple(r) for r in x["inst"].execute(sql)]


CHAMADAS = {
    "cruzar_casos": lambda ctx, **kw: fc.cruzar_casos(ctx, **kw),
    "onde_aparece": lambda ctx, **kw: fc.onde_aparece(ctx, sint.COMUM, **kw),
    "buscar_entre_casos": lambda ctx, **kw: fc.buscar_entre_casos(ctx, "CPF", **kw),
}


def test_respostas_com_rotulo_datas_e_prova(x):
    ctx = _token(x)
    r = fc.cruzar_casos(ctx)
    assert _slugs(r) == ["alfa", "beta"] and "não prova" in r["aviso_cruzamento"] and "fora" not in r
    cpf = next(c for c in r["chaves"] if c["tipo"] == "cpf")
    papel = cpf["casos"][0]["papeis"][0]
    assert papel["rotulo"] == "achado por regra, não conferido" and papel["primeira"] == "14/11/2023 19:13"
    r = fc.onde_aparece(ctx, sint.COMUM)
    provas = [v for k in r["chaves"][0]["casos"] for p in k["papeis"] for v in p["provas"]]
    assert provas and all(v["item"] and v["quando"] for v in provas)
    assert not any("visuais" in v for v in provas)  # as miniaturas são só da tela
    r = fc.buscar_entre_casos(ctx, "CPF")
    assert [(b["caso"], b["total"]) for b in r["casos"]] == [("alfa", 1), ("beta", 1)]
    assert r["casos"][0]["itens"][0]["id"] == x["alfa"][1]["cita"]


@pytest.mark.parametrize("nome", CHAMADAS)
def test_token_limitado_precisa_de_cruzar_e_de_ler_para_trechos(x, nome):
    with pytest.raises(Recusa, match="Cruzar casos"):
        CHAMADAS[nome](_token(x, permissoes=["ler"]))
    so_cruzar = _token(x, permissoes=["cruzar"])
    if nome == "cruzar_casos":
        assert CHAMADAS[nome](so_cruzar)["chaves"]
    else:
        with pytest.raises(Recusa, match="Ler mensagens"):
            CHAMADAS[nome](so_cruzar)
    assert x["inst"].execute("SELECT count(*) FROM auditoria WHERE acao = 'mcp_recusado'").fetchone()[0]
    assert any(u[1] == nome and u[3] for u in _usos(x))


@pytest.mark.parametrize("admin", [False, True])
@pytest.mark.parametrize("nome", CHAMADAS)
def test_barreira_de_llm_externo_vale_tambem_para_o_admin(x, nome, admin):
    _autorizar(x["beta"][0], None)
    ctx = _token(x, "admin", tipo="admin") if admin else _token(x)
    r = CHAMADAS[nome](ctx)
    assert r["fora"]["sem_autorizacao_llm_externo"]["quantos"] == 1
    assert "beta" not in json.dumps(r, ensure_ascii=False).lower() and r["atencao"]
    assert ("beta", nome, 0, 1) in _usos(x)
    assert not _auditoria(x["beta"][0], f"mcp_{nome}")


def test_sem_allow_remote_nada_sai(x):
    _config(x["cfg"], habilitado=True, allow_remote=False)
    for chamada in CHAMADAS.values():
        with pytest.raises(Recusa, match="allow_remote"):
            chamada(_token(x))


@pytest.mark.parametrize("nome", CHAMADAS)
def test_autorizacao_de_cruzamento_dispensada_so_ao_admin(x, nome):
    _sem_cruzamento(x["beta"][0])
    r = CHAMADAS[nome](_token(x))
    assert [c["caso"] for c in r["fora"]["sem_autorizacao_de_cruzamento"]["casos"]] == ["beta"]
    assert _slugs(r) == ["alfa"] and r["observacao"]
    assert not _auditoria(x["beta"][0], f"mcp_{nome}")
    r = CHAMADAS[nome](_token(x, "admin", tipo="admin"))
    assert "beta" in _slugs(r) and "fora" not in r


@pytest.mark.parametrize("nome", CHAMADAS)
def test_caso_fora_do_escopo_ou_sem_acesso_nao_existe(x, nome):
    """``gama`` (sem acesso) e ``beta`` (fora do escopo do token) somem da resposta, até da contagem."""
    for alvo, ctx in (("gama", _token(x)), ("beta", _token(x, casos=["alfa"]))):
        com = CHAMADAS[nome](ctx)
        assert alvo not in json.dumps(com, ensure_ascii=False).lower() and "fora" not in com
        erros = []
        for pedido in (alvo, "inexistente"):
            with pytest.raises(Recusa) as e:
                CHAMADAS[nome](ctx, casos=["alfa", pedido])
            erros.append(str(e.value).replace(pedido, "?"))
        assert erros[0] == erros[1]
        x["inst"].execute("UPDATE casos SET arquivado = 1 WHERE slug = ?", (alvo,))
        assert CHAMADAS[nome](ctx) == com
        x["inst"].execute("UPDATE casos SET arquivado = 0 WHERE slug = ?", (alvo,))


def test_sugestoes_so_com_permissao(x):
    sem = _token(x, permissoes=["cruzar", "ler"])
    for chamada in (lambda: fc.cruzar_casos(sem, incluir_sugestoes=True),
                    lambda: fc.onde_aparece(sem, sint.LINK, incluir_sugestoes=True)):  # fmt: skip
        with pytest.raises(Recusa, match="Sugestões"):
            chamada()
    assert not fc.onde_aparece(sem, f"link:{sint.LINK}")["chaves"]
    assert fc.onde_aparece(_token(x), f"link:{sint.LINK}", incluir_sugestoes=True)["chaves"]


def test_limites_e_corte_por_caracteres(x):
    ctx = _token(x)
    todas = fc.cruzar_casos(ctx, forca_min="fraca", limite=999)
    assert todas["total_chaves"] == len(todas["chaves"]) > 3 and todas["proximo_offset"] is None
    zero = fc.cruzar_casos(ctx, limite=0)
    assert zero["chaves"] == [] and zero["total_chaves"] and zero["proximo_offset"] is None
    assert fc.cruzar_casos(ctx, limite=1)["proximo_offset"] == 1
    assert len(fc.buscar_entre_casos(ctx, "grupo", limite_por_caso=999)["casos"][0]["itens"]) <= 20
    ctx.cfg.mcp.max_caracteres = 2000
    cortada = fc.cruzar_casos(ctx, forca_min="fraca", limite=100)
    n = len(cortada["chaves"])
    assert cortada["truncado"] and 0 < n < todas["total_chaves"] and cortada["proximo_offset"] == n
    resto = fc.cruzar_casos(ctx, forca_min="fraca", limite=1, offset=n)
    assert resto["chaves"][0]["uso"] == todas["chaves"][n]["uso"]
    # a auditoria do caso só traz o que de fato saiu
    det = json.loads(_auditoria(x["alfa"][0], "mcp_cruzar_casos")[-2]["detalhes"])
    assert det["chaves"] == [c["uso"] for c in cortada["chaves"]]
    onde = fc.onde_aparece(ctx, sint.COMUM, provas=99)
    assert onde["truncado"]
    saiu = {v["item"] for c in onde["chaves"] for k in c["casos"] for p in k["papeis"] for v in p["provas"]}
    det = json.loads(_auditoria(x["alfa"][0], "mcp_onde_aparece")[-1]["detalhes"])
    assert set(det["itens"]) <= saiu


def test_auditoria_de_um_caso_nao_cita_outro_e_uso_por_caso(x):
    ctx = _token(x)
    for chamada in CHAMADAS.values():
        chamada(ctx)
    fc.buscar_entre_casos(ctx, "no grupo, alfa")
    for nome, outro in (("alfa", "beta"), ("beta", "alfa")):
        for acao in (f"mcp_{f}" for f in CHAMADAS):
            for linha in _auditoria(x[nome][0], acao):
                assert json.loads(linha["detalhes"])["token_nome"] == "t"
                assert outro not in json.dumps(linha, ensure_ascii=False).replace(f"no grupo, {outro}", "")
    ultima = [json.loads(_auditoria(x[n][0], "mcp_buscar_entre_casos")[-1]["detalhes"]) for n in ("alfa", "beta")]
    assert ultima[0]["pesquisa"] == "no grupo, alfa" and "pesquisa" not in ultima[1]
    assert not _auditoria(x["gama"][0], "mcp_cruzar_casos")
    instancia = x["inst"].execute("SELECT detalhes FROM auditoria WHERE acao = 'mcp_cruzar_casos'").fetchone()
    assert json.loads(instancia[0])["casos"] == ["alfa", "beta"]
    usos = {(u[0], u[1]) for u in _usos(x) if not u[3]}
    assert usos == {(c, f) for c in ("alfa", "beta") for f in CHAMADAS}


def test_busca_com_um_caso_falhando_entrega_os_outros(x, monkeypatch):
    original = fc._itens_completos

    def falha(s, *a, **kw):
        if s.cc.nome == "Alfa":
            raise RuntimeError("banco ruim")
        return original(s, *a, **kw)

    monkeypatch.setattr(fc, "_itens_completos", falha)
    r = fc.buscar_entre_casos(_token(x), "CPF")
    assert "erro" in r["casos"][0] and r["casos"][1]["total"] == 1
    assert ("alfa", "buscar_entre_casos", 0, 1) in _usos(x)


def test_busca_recusa_entrada_invalida(x):
    with pytest.raises(ErroFerramenta, match="consulta"):
        fc.buscar_entre_casos(_token(x), "  ")
    with pytest.raises(ErroFerramenta, match="AAAA-MM-DD"):
        fc.buscar_entre_casos(_token(x), "CPF", de="ontem")


def test_caso_antigo_nao_migra(x):
    caso = x["beta"][0]
    antiga = ESQUEMA_MINIMO - 1  # sem cruz_chaves: nem o índice vale
    conn = connect(caso.db_path)
    conn.execute(f"PRAGMA user_version = {antiga}")
    conn.commit()
    conn.close()
    ctx = _token(x)
    assert [c["caso"] for c in fc.cruzar_casos(ctx)["fora"]["sem_indice"]["casos"]] == ["beta"]
    r = fc.buscar_entre_casos(ctx, "CPF")
    assert _slugs(r) == ["alfa"]
    assert [c["caso"] for c in r["fora"]["banco_de_versao_antiga"]["casos"]] == ["beta"]
    fc.onde_aparece(ctx, sint.COMUM)
    conn = connect(caso.db_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == antiga
    conn.close()


def test_menos_de_dois_casos(x):
    uid = x["inst"].execute("SELECT id FROM usuarios WHERE login = 'analista'").fetchone()[0]
    definir_acesso(x["inst"], uid, x["beta"][0].id, None, "teste")
    r = fc.cruzar_casos(_token(x))
    assert r["chaves"] == [] and "não há o que cruzar" in r["observacao"]


def test_chamada_real_pelo_endpoint_mcp(x):
    _, chave = criar_token(x["inst"], "analista", "real", permissoes=TODAS)
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        nomes = {t["name"] for t in _rpc(c, chave, "tools/list").json()["result"]["tools"]}
        assert set(CHAMADAS) <= nomes
        for nome, args in (
            ("cruzar_casos", {}),
            ("onde_aparece", {"chave": sint.COMUM}),
            ("buscar_entre_casos", {"consulta": "CPF"}),
        ):
            r = _rpc(c, chave, "tools/call", {"name": nome, "arguments": args}).json()["result"]
            assert not r.get("isError"), r
            assert "alfa" in r["content"][0]["text"] and "gama" not in r["content"][0]["text"].lower()
        r = _rpc(c, chave, "tools/call", {"name": "cruzar_casos", "arguments": {"casos": ["gama"]}}).json()["result"]
        assert r["isError"] and "não encontrado" in r["content"][0]["text"]
