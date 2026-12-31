"""Servidor MCP (v1, só leitura): tokens, barreira de envio externo, escopo, ferramentas e protocolo."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from kinsight import config as config_mod
from kinsight.auth import criar_token, criar_usuario, revogar_token, usuario_do_token
from kinsight.casos import abrir_caso, ler_config, salvar_config
from kinsight.db import connect
from kinsight.mcp import ferramentas as f
from kinsight.mcp.formato import AVISO as AVISO_ESPERADO
from kinsight.mcp.nucleo import Contexto
from tests.usuarios import usuario

AUT = "Autorização do MPES, procedimento sintético 1/2026."
ACC = {"Accept": "application/json, text/event-stream"}


def _config(cfg, **mcp) -> None:
    m = "\n".join(f"  {k}: {str(v).lower()}" for k, v in mcp.items())
    (cfg.base_dir / "config.yaml").write_text(f"caminhos:\n  dados: data\nmcp:\n{m}\n", encoding="utf-8")
    config_mod.get_config.cache_clear()


def _autorizar(caso, texto: str | None = AUT) -> None:
    c = abrir_caso(caso)
    cc = ler_config(c, caso.nome)
    cc.autorizacao_llm_externo = texto
    salvar_config(c, cc)
    c.close()


@pytest.fixture
def mcp_ok(rico, cfg, inst, caso):
    """Instalação com o MCP ligado, caso autorizado, um usuário com acesso e o token dele."""
    _config(cfg, habilitado=True, allow_remote=True)
    _autorizar(caso)
    usuario(inst, "leitor", caso, "leitura")
    _, token = criar_token(inst, "leitor", "teste")
    return cfg, inst, caso, token


def _ctx(cfg, inst, token) -> Contexto:
    cfg = config_mod.get_config()
    u, t = usuario_do_token(inst, token)
    return Contexto(cfg, inst, u, t, "127.0.0.1")


def _auditoria(caso, acao: str) -> list[dict]:
    c = abrir_caso(caso)
    try:
        return [dict(r) for r in c.execute("SELECT * FROM auditoria WHERE acao = ? ORDER BY id", (acao,))]
    finally:
        c.close()


# ─── tokens ──────────────────────────────────────────────────────────────────


def test_token_guarda_so_o_hash_e_vale_enquanto_o_usuario_vale(inst, caso):
    usuario(inst, "leitor", caso, "leitura")
    tid, token = criar_token(inst, "leitor", "claude-code")
    assert token.startswith("kst_")
    assert token not in json.dumps([dict(r) for r in inst.execute("SELECT * FROM tokens_acesso")])
    assert usuario_do_token(inst, token)[0]["login"] == "leitor"
    assert usuario_do_token(inst, "kst_outro") is None
    inst.execute("UPDATE usuarios SET ativo = 0 WHERE login = 'leitor'")
    assert usuario_do_token(inst, token) is None  # desativar o usuário derruba o token
    inst.execute("UPDATE usuarios SET ativo = 1 WHERE login = 'leitor'")
    assert revogar_token(inst, tid) and usuario_do_token(inst, token) is None


def test_token_expirado_e_admin_exige_casos(inst, caso):
    criar_usuario(inst, "chefe", "senha-forte-123", "admin")
    with pytest.raises(ValueError, match="limitar os casos"):
        criar_token(inst, "chefe", "x")
    _, tok = criar_token(inst, "chefe", "x", [caso.slug])
    assert usuario_do_token(inst, tok)
    inst.execute("UPDATE tokens_acesso SET expira_em = '2000-01-01T00:00:00Z'")
    assert usuario_do_token(inst, tok) is None
    with pytest.raises(ValueError, match="Caso não encontrado"):
        criar_token(inst, "chefe", "x", ["não-existe"])


# ─── barreira, escopo e auditoria ────────────────────────────────────────────


def test_sem_autorizacao_no_caso_recusa_e_audita(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    _autorizar(caso, None)
    ctx = _ctx(cfg, inst, token)
    with pytest.raises(Exception, match="autorização"):
        f.painel_caso(ctx, caso.slug)
    assert len(_auditoria(caso, "mcp_recusado")) == 1
    assert f.listar_casos(ctx)["casos"] == [] and f.listar_casos(ctx)["ocultos_sem_autorizacao"] == 1


def test_sem_allow_remote_nada_e_devolvido(rico, cfg, inst, caso):
    _config(cfg, habilitado=True, allow_remote=False)
    _autorizar(caso)
    usuario(inst, "leitor", caso, "leitura")
    ctx = _ctx(cfg, inst, criar_token(inst, "leitor", "t")[1])
    with pytest.raises(Exception, match="allow_remote"):
        f.painel_caso(ctx, caso.slug)


def test_usuario_sem_acesso_e_token_de_outro_caso_veem_nao_encontrado(mcp_ok, cfg, inst, caso):
    _, _, _, _ = mcp_ok
    usuario(inst, "intruso", caso, None)
    ctx = _ctx(cfg, inst, criar_token(inst, "intruso", "t")[1])
    with pytest.raises(Exception, match="não encontrado"):
        f.painel_caso(ctx, caso.slug)
    assert f.listar_casos(ctx)["casos"] == []
    usuario(inst, "restrito", caso, "leitura")
    ctx2 = _ctx(cfg, inst, criar_token(inst, "restrito", "t")[1])  # sem lista = todos os que enxerga
    assert f.listar_casos(ctx2)["casos"][0]["slug"] == caso.slug


def test_listar_casos_nao_devolve_briefing_e_so_os_autorizados(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    r = f.listar_casos(_ctx(cfg, inst, token))
    assert [c["slug"] for c in r["casos"]] == [caso.slug]
    assert set(r["casos"][0]) == {"slug", "nome", "acesso", "itens"}


# ─── ferramentas ─────────────────────────────────────────────────────────────


def test_painel_conversas_busca_e_leitura_com_referencia(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ctx = _ctx(cfg, inst, token)
    painel = f.painel_caso(ctx, caso.slug)
    assert painel["itens"] > 0 and painel["autorizacao_llm_externo"] == AUT
    conv = f.listar_conversas(ctx, caso.slug)["conversas"]
    assert conv and conv[0]["itens"] > 0
    achados = f.buscar_itens(ctx, caso.slug, "encomenda")
    assert achados["total"] >= 1
    item = achados["itens"][0]
    assert item["sha256"] and "origem" in item and item["id"] and item["link"].endswith(str(item["id"]))
    lido = f.ler_conversa(ctx, caso.slug, achados["itens"][0]["conversa_id"])
    assert lido["total_itens"] >= 1 and lido["markdown"] and "prova" in lido["aviso"]
    um = f.ler_item(ctx, caso.slug, item["id"], contexto=1)
    assert um["item"]["id"] == item["id"] and um["markdown"]
    aud = _auditoria(caso, "mcp_buscar_itens")[0]
    det = json.loads(aud["detalhes"])
    assert item["id"] in det["itens"] and det["caracteres"] > 0 and det["token_nome"] == "teste"


def test_leitura_pagina_sem_partir_item(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ctx = _ctx(cfg, inst, token)
    cid = f.listar_conversas(ctx, caso.slug)["conversas"][0]["id"]
    r = f.ler_conversa(ctx, caso.slug, cid, limite_itens=1)
    if r["total_itens"] > 1:
        assert r["proximo_offset"] == 1
        r2 = f.ler_conversa(ctx, caso.slug, cid, offset=r["proximo_offset"], limite_itens=1)
        assert r2["markdown"] != r["markdown"]


def test_busca_ignora_fonte_fora_do_caso(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    c = abrir_caso(caso)
    c.execute("UPDATE fontes SET fora_em = '2026-01-01T00:00:00Z'")
    c.commit()
    c.close()
    ctx = _ctx(cfg, inst, token)
    assert f.buscar_itens(ctx, caso.slug, "encomenda")["total"] == 0


def test_busca_por_fonte_fora_do_caso_e_recusada(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    c = abrir_caso(caso)
    fid = c.execute("SELECT fonte_id FROM audios WHERE conversa_id IS NOT NULL LIMIT 1").fetchone()[0]
    ctx = _ctx(cfg, inst, token)
    assert f.buscar_itens(ctx, caso.slug, "encomenda", fonte_id=fid)["total"] >= 1
    c.execute("UPDATE fontes SET fora_em = '2026-01-01T00:00:00Z' WHERE id = ?", (fid,))
    c.commit()
    c.close()
    with pytest.raises(f.ErroFerramenta, match="fora do caso"):  # o filtro de fonte não pode reabrir a fonte tirada
        f.buscar_itens(ctx, caso.slug, "encomenda", fonte_id=fid)


def test_busca_semantica_sem_indice_vira_erro_da_ferramenta(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    with pytest.raises(f.ErroFerramenta):
        f.buscar_itens(_ctx(cfg, inst, token), caso.slug, "encomenda", modo="semantica")


def _encher(caso, n: int = 60) -> list[int]:
    """Acrescenta ``n`` mensagens de texto com "encomenda" em 3 conversas: de 3 em 3 o texto se repete (a mesma
    lista reenviada), o resto é único. Devolve os ids."""
    c = abrir_caso(caso)
    base = c.execute(
        "SELECT fonte_id, conta_id, conversa_id FROM audios WHERE conversa_id IS NOT NULL LIMIT 1"
    ).fetchone()
    convs = [r[0] for r in c.execute("SELECT id FROM conversas ORDER BY id LIMIT 3")]
    ids = []
    for k in range(n):
        texto = "encomenda combinada para o galpão " + ("x" * 150 if k % 3 == 0 else f"{k}")
        cur = c.execute(
            "INSERT INTO audios (fonte_id, conta_id, conversa_id, tipo, ts_utc, ts_epoch, texto, remetente, sha256, "
            "path, nome) "
            "VALUES (?, ?, ?, 'texto', ?, ?, ?, '5527999990000', ?, ?, ?)",
            (
                base["fonte_id"], base["conta_id"], convs[k % len(convs)], f"2026-03-01T10:{k:02d}:00Z",
                1772359800 + k * 60, texto, f"{k:064x}", f"msg/{k}", f"msg{k}",
            ),
        )  # fmt: skip
        ids.append(cur.lastrowid)
    c.commit()
    c.close()
    return ids


def test_busca_compacta_so_traz_o_essencial_e_o_modo_completo_nao_muda(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    _encher(caso)
    ctx = _ctx(cfg, inst, token)
    cheio = f.buscar_itens(ctx, caso.slug, "encomenda", limite=50)
    comp = f.buscar_itens(ctx, caso.slug, "encomenda", limite=50, compacto=True)
    assert [i["id"] for i in cheio["itens"]] == [i["id"] for i in comp["itens"]] and len(comp["itens"]) == 50
    assert comp["total"] == cheio["total"] and comp["aviso"] == cheio["aviso"] == AVISO_ESPERADO
    assert {"link", "sha256", "origem", "anexos", "fonte_id", "similaridade"} <= set(cheio["itens"][0])
    for i in comp["itens"]:
        assert set(i) == {"id", "conversa_id", "conversa", "quando", "remetente", "tipo", "trecho"}
    assert all(len(i["trecho"]) <= 120 for i in comp["itens"] if isinstance(i["trecho"], str))
    assert len(json.dumps(comp)) < len(json.dumps(cheio)) / 2
    # os ids vão para a auditoria nos dois modos
    aud = json.loads(_auditoria(caso, "mcp_buscar_itens")[-1]["detalhes"])
    assert set(aud["itens"]) == {i["id"] for i in comp["itens"]} and aud["parametros"]["compacto"] is True


def test_busca_compacta_troca_trecho_repetido_por_igual_a(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    _encher(caso)
    comp = f.buscar_itens(_ctx(cfg, inst, token), caso.slug, "encomenda", limite=50, compacto=True)["itens"]
    por_id = {i["id"]: i for i in comp}
    repetidos = [i for i in comp if isinstance(i["trecho"], dict)]
    assert repetidos
    for i in repetidos:
        assert set(i["trecho"]) == {"igual_a"}
        alvo = por_id[i["trecho"]["igual_a"]]
        assert isinstance(alvo["trecho"], str) and alvo["id"] < i["id"]  # remete ao primeiro, que tem o texto
    textos = [i["trecho"] for i in comp if isinstance(i["trecho"], str)]
    assert len(textos) == len(set(textos))
    # no modo completo o trecho nunca é trocado
    assert all(
        isinstance(i["trecho"], str) for i in f.buscar_itens(_ctx(cfg, inst, token), caso.slug, "encomenda")["itens"]
    )


def test_agrupar_por_conversa_com_limite_zero_bate_com_o_total(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    _encher(caso)
    ctx = _ctx(cfg, inst, token)
    so_conta = f.buscar_itens(ctx, caso.slug, "encomenda", limite=0, agrupar_por_conversa=True)
    assert so_conta["itens"] == [] and so_conta["total"] >= 60
    grupos = so_conta["por_conversa"]
    assert sum(g["ocorrencias"] for g in grupos) == so_conta["total"]
    assert [g["ocorrencias"] for g in grupos] == sorted((g["ocorrencias"] for g in grupos), reverse=True)
    assert set(grupos[0]) == {"conversa_id", "conversa", "ocorrencias", "primeira", "ultima"}
    # é da consulta inteira, não da página; e bate com o total de cada conversa quando se filtra por ela
    pagina = f.buscar_itens(ctx, caso.slug, "encomenda", limite=5, agrupar_por_conversa=True)
    assert pagina["por_conversa"] == grupos and len(pagina["itens"]) == 5
    for g in grupos:
        assert f.buscar_itens(ctx, caso.slug, "encomenda", conversa_id=g["conversa_id"])["total"] == g["ocorrencias"]
    # sem agrupar não há por_conversa, e limite 0 continua valendo 1
    sem = f.buscar_itens(ctx, caso.slug, "encomenda", limite=0)
    assert "por_conversa" not in sem and len(sem["itens"]) == 1


def test_agrupar_por_conversa_e_recusado_fora_do_modo_exata(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ctx = _ctx(cfg, inst, token)
    for modo in ("semantica", "hibrida"):
        with pytest.raises(f.ErroFerramenta, match="modo exata"):
            f.buscar_itens(ctx, caso.slug, "encomenda", modo=modo, agrupar_por_conversa=True)


def test_pessoas(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    assert "pessoas" in f.listar_pessoas(_ctx(cfg, inst, token), caso.slug)


# ─── protocolo (HTTP em /mcp) ────────────────────────────────────────────────


def _rpc(c, token, method, params=None, i=1, url="/mcp/", **cab):
    h = {**ACC, **cab}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return c.post(url, json={"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}, headers=h)


def test_protocolo_ferramentas_e_autenticacao(mcp_ok):
    _cfg, inst, caso, token = mcp_ok
    from kinsight.api.app import create_app

    init = {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
    with TestClient(create_app()) as c:
        assert _rpc(c, None, "initialize", init).status_code == 401
        assert _rpc(c, "kst_errado", "initialize", init).status_code == 401
        assert _rpc(c, token, "initialize", init).status_code == 200
        assert _rpc(c, token, "tools/list", url="/mcp").status_code == 200  # sem a barra final, como o cliente usa
        assert _rpc(c, None, "tools/list", url="/mcp").status_code == 401
        nomes = {t["name"] for t in _rpc(c, token, "tools/list").json()["result"]["tools"]}
        assert {"listar_casos", "buscar_itens", "ler_conversa", "ler_item", "painel_caso"} <= nomes
        r = _rpc(c, token, "tools/call", {"name": "listar_casos", "arguments": {}}).json()["result"]
        assert not r.get("isError") and caso.slug in r["content"][0]["text"]
        r = _rpc(c, token, "tools/call", {"name": "painel_caso", "arguments": {"caso": "nao-existe"}}).json()["result"]
        assert r["isError"]
        # a sessão do navegador (cookie) não vale no /mcp
        criar_usuario(inst, "admin", "senha-forte-123", "admin")
        assert (
            c.post(
                "/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"}
            ).status_code
            == 200
        )
        assert _rpc(c, None, "tools/list").status_code == 401
        # token revogado
        tid = inst.execute("SELECT id FROM tokens_acesso").fetchone()[0]
        revogar_token(inst, tid)
        assert _rpc(c, token, "tools/list").status_code == 401


def test_rota_desligada_nao_cai_na_interface(rico, cfg, inst, caso):
    _config(cfg, habilitado=False)
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        assert c.post("/mcp/", json={}).status_code in (404, 405)


def test_tunel_recusado_quando_nao_aceita(mcp_ok):
    cfg, _inst, _caso, token = mcp_ok
    _config(cfg, habilitado=True, allow_remote=True, aceitar_via_tunel=False)
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        assert _rpc(c, token, "tools/list", **{"CF-Connecting-IP": "203.0.113.9"}).status_code == 403
        assert _rpc(c, token, "tools/list").status_code != 403


def test_instancia_nova_nasce_com_tokens(tmp_path):
    import sqlite3

    from kinsight.db import INSTANCIA_VERSION, init_instancia

    assert INSTANCIA_VERSION == 6
    c = sqlite3.connect(tmp_path / "i.db")
    c.row_factory = sqlite3.Row
    init_instancia(c)
    assert c.execute("SELECT count(*) FROM tokens_acesso").fetchone()[0] == 0


# ─── falante pela voz ────────────────────────────────────────────────────────


def _audios_com_voz(caso) -> dict[str, int]:
    """Quatro áudios sintéticos na mesma conversa: voz confirmada (pessoa A), voz sem confirmação (que tem uma
    pessoa gravada e uma sugestão, mas estado ``sem_identidade``), sem voz, e voz confirmada em áudio com remetente
    declarado de outra pessoa. Devolve ``{papel: id}`` e a conversa em ``conversa``."""
    from kinsight import entidades as ent
    from kinsight import vozes as vz

    c = abrir_caso(caso)
    base = c.execute(
        "SELECT fonte_id, conta_id, conversa_id FROM audios WHERE conversa_id IS NOT NULL LIMIT 1"
    ).fetchone()
    ids: dict[str, int] = {"conversa": base["conversa_id"]}
    for k, papel in enumerate(("confirmada", "pista", "sem_voz", "confirmada_remetente")):
        ids[papel] = c.execute(
            "INSERT INTO audios (fonte_id, conta_id, conversa_id, tipo, ts_utc, ts_epoch, transcricao, remetente, "
            "sha256, path, nome, duracao) VALUES (?, ?, ?, 'audio', ?, ?, ?, ?, ?, ?, ?, 12)",
            (
                base["fonte_id"], base["conta_id"], base["conversa_id"], f"2026-04-01T10:{k:02d}:00Z",
                1775037600 + k * 60, f"gravacao sintetica falada {papel}", "5527988887777" if k == 3 else None,
                f"{900 + k:064x}", f"voz/{k}", f"voz{k}",
            ),
        ).lastrowid  # fmt: skip
    pessoa_a = ent.criar(c, "pessoa", "Pessoa Sintética A", usuario="ana")
    pessoa_b = ent.criar(c, "pessoa", "Pessoa Sintética B", usuario="ana")
    agora = "2026-04-01T00:00:00Z"
    for rotulo, papel in (("Voz 1", "confirmada"), ("Voz 3", "pista")):
        vid = c.execute(
            "INSERT INTO vozes (rotulo, n_audios, criado_em, atualizado_em) VALUES (?, 1, ?, ?)", (rotulo, agora, agora)
        ).lastrowid
        c.execute("INSERT INTO voz_audios (audio_id, voz_id) VALUES (?, ?)", (ids[papel], vid))
        ids["voz_" + papel] = vid
    # a mesma voz confirmada fala também no áudio que tem remetente declarado
    c.execute(
        "INSERT INTO voz_audios (audio_id, voz_id) VALUES (?, ?)", (ids["confirmada_remetente"], ids["voz_confirmada"])
    )
    vz.identificar(c, ids["voz_confirmada"], pessoa_a, usuario="ana")
    # voz sem confirmação: tem pessoa gravada e sugestão pendente, e nada disso pode virar nome
    c.execute("UPDATE vozes SET entidade_id = ? WHERE id = ?", (pessoa_b, ids["voz_pista"]))
    c.execute(
        "INSERT INTO voz_sugestoes (voz_id, tipo, entidade_id, justificativa, criado_em) "
        "VALUES (?, 'contato', ?, 'x', ?)",
        (ids["voz_pista"], pessoa_b, agora),
    )
    c.commit()
    c.close()
    return ids


def test_leitura_diz_quem_fala_so_com_voz_confirmada_e_pista_nas_demais(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ids = _audios_com_voz(caso)
    ctx = _ctx(cfg, inst, token)
    r = f.ler_conversa(ctx, caso.slug, ids["conversa"], de="2026-04-01", ate="2026-04-01")
    linhas = r["markdown"].split("\n")

    def falante_do(papel: str) -> str | None:
        k = next(i for i, x in enumerate(linhas) if x.startswith(f"- **#{ids[papel]}**"))
        seg = linhas[k + 1]
        return seg.strip().removeprefix("Falante (voz): ") if seg.strip().startswith("Falante (voz):") else None

    assert "Pessoa Sintética A (voz confirmada pelo analista" in falante_do("confirmada")
    assert f"Voz {ids['voz_pista']} (voz #" in falante_do("pista") and "sem pessoa confirmada" in falante_do("pista")
    assert falante_do("sem_voz") is None
    # a pessoa gravada e a sugestão da voz sem confirmação nunca viram nome
    assert "Pessoa Sintética B" not in r["markdown"] and "AVISO" not in r["markdown"]
    assert "perícia" in r["aviso_voz"]
    # o remetente continua no cabeçalho e o falante vem em linha separada: podem ser diferentes
    cab = next(x for x in linhas if x.startswith(f"- **#{ids['confirmada_remetente']}**"))
    assert "Falante" not in cab and "Pessoa Sintética A (voz confirmada" in falante_do("confirmada_remetente")


def test_ler_item_e_busca_trazem_o_falante_e_so_nos_itens_com_voz(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ids = _audios_com_voz(caso)
    ctx = _ctx(cfg, inst, token)
    um = f.ler_item(ctx, caso.slug, ids["confirmada"], contexto=0)
    assert "Falante (voz): Pessoa Sintética A" in um["markdown"] and "aviso_voz" in um
    for compacto in (False, True):
        r = f.buscar_itens(ctx, caso.slug, "gravacao sintetica falada", compacto=compacto)
        por_id = {i["id"]: i for i in r["itens"]}
        assert por_id[ids["confirmada"]]["falante_voz"].startswith("Pessoa Sintética A (voz confirmada")
        assert por_id[ids["pista"]]["falante_voz"].startswith(f"Voz {ids['voz_pista']} (voz #")
        assert "falante_voz" not in por_id[ids["sem_voz"]] and "aviso_voz" in r
        assert "Pessoa Sintética B" not in json.dumps(r)


def test_sem_voz_na_conversa_nada_muda_e_o_pacote_para_ia_nao_ganha_a_linha(mcp_ok):
    from kinsight.export.markdown.pacote import _blocos
    from kinsight.export.markdown.selecao import ParamsMarkdown
    from kinsight.pipeline.conteudo import Remetentes

    cfg, inst, caso, token = mcp_ok
    ctx = _ctx(cfg, inst, token)
    cid = f.listar_conversas(ctx, caso.slug)["conversas"][0]["id"]
    antes = f.ler_conversa(ctx, caso.slug, cid)
    assert "Falante (voz)" not in antes["markdown"] and "aviso_voz" not in antes
    ids = _audios_com_voz(caso)
    c = abrir_caso(caso)
    try:
        blocos, _, _ = _blocos(
            c, ParamsMarkdown(conversas=[ids["conversa"]]), "America/Sao_Paulo",
            {"id": ids["conversa"], "categoria": "conversa"}, Remetentes(c),
        )  # fmt: skip
    finally:
        c.close()
    assert any(b.id == ids["confirmada"] for b in blocos)
    assert not any("Falante (voz)" in b.texto for b in blocos)  # só o MCP acrescenta a linha


# ─── identificadores citados ─────────────────────────────────────────────────


def _citar(caso) -> dict[str, int]:
    """Itens sintéticos que citam um CPF e um telefone (o CPF de A só aparece depois dos 400 primeiros caracteres),
    mais um que não cita nada. Lê as regras de identificadores no fim. Devolve ``{rótulo: id}`` e as conversas."""
    from kinsight import identificadores as idf

    c = abrir_caso(caso)
    base = c.execute("SELECT fonte_id, conta_id FROM audios WHERE conversa_id IS NOT NULL LIMIT 1").fetchone()
    conv1, conv2 = [r[0] for r in c.execute("SELECT id FROM conversas ORDER BY id LIMIT 2")]
    textos = {
        "A": (conv1, "combinado " + "x" * 500 + " o cpf é 529.982.247-25 para o pagamento"),
        "B": (conv2, "depositar na conta do cpf 52998224725 hoje"),
        "C": (conv1, "liga no +55 27 99876-1234 depois"),
        "D": (conv1, "mensagem sem nenhum identificador"),
    }
    ids: dict[str, int] = {"conv1": conv1, "conv2": conv2}
    for k, (rotulo, (conv, texto)) in enumerate(textos.items()):
        ids[rotulo] = c.execute(
            "INSERT INTO audios (fonte_id, conta_id, conversa_id, tipo, ts_utc, ts_epoch, texto, remetente, sha256, "
            "path, nome) VALUES (?, ?, ?, 'texto', ?, ?, ?, '5527999990000', ?, ?, ?)",
            (
                base["fonte_id"], base["conta_id"], conv, f"2026-05-01T10:{k:02d}:00Z",
                1777629600 + k * 60, texto, f"{700 + k:064x}", f"id/{k}", f"id{k}",
            ),
        ).lastrowid  # fmt: skip
    c.commit()
    idf.atualizar(c)
    c.commit()
    c.close()
    return ids


def test_busca_por_identificador_acha_os_itens_com_trecho_centrado_e_aviso_de_leitura(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ids = _citar(caso)
    ctx = _ctx(cfg, inst, token)
    # o CPF digitado com ou sem pontuação cai no mesmo valor
    for escrito in ("cpf:529.982.247-25", "CPF:52998224725"):
        r = f.buscar_itens(ctx, caso.slug, identificador=escrito)
        assert {i["id"] for i in r["itens"]} == {ids["A"], ids["B"]} and r["total"] == 2
        assert r["identificador"] == "cpf:52998224725"
        por_id = {i["id"]: i for i in r["itens"]}
        # o CPF de A está depois dos 400 primeiros caracteres: o trecho vem centrado nele
        assert "529.982.247-25" in por_id[ids["A"]]["trecho"] and por_id[ids["A"]]["trecho"].startswith("…")
    # telefone com DDI, sem DDI e com pontuação são o mesmo
    assert {i["id"] for i in f.buscar_itens(ctx, caso.slug, identificador="telefone:27998761234")["itens"]} == {
        ids["C"]
    }
    # combina com o texto e com agrupar_por_conversa/limite 0 (onde ele aparece)
    g = f.buscar_itens(ctx, caso.slug, identificador="cpf:52998224725", limite=0, agrupar_por_conversa=True)
    assert g["itens"] == [] and {x["conversa_id"]: x["ocorrencias"] for x in g["por_conversa"]} == {
        ids["conv1"]: 1,
        ids["conv2"]: 1,
    }
    assert f.buscar_itens(ctx, caso.slug, "depositar", identificador="cpf:52998224725")["total"] == 1
    # modo compacto mantém o trecho centrado
    comp = f.buscar_itens(ctx, caso.slug, identificador="cpf:52998224725", compacto=True)["itens"]
    assert any("529.982.247-25" in i["trecho"] for i in comp if isinstance(i["trecho"], str))
    # leitura: com item ainda não lido, o aviso diz que ausência não prova nada
    c = abrir_caso(caso)
    c.execute("DELETE FROM identificadores_lidos WHERE audio_id = ?", (ids["D"],))
    c.commit()
    c.close()
    lei = f.buscar_itens(ctx, caso.slug, identificador="cpf:52998224725")["leitura"]
    assert lei["pendentes"] >= 1 and "não prova" in lei["aviso"]


def test_busca_por_identificador_recusa_valor_ou_uso_invalido(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    _citar(caso)
    ctx = _ctx(cfg, inst, token)
    for ruim in ("cpf", "foto:abc", "cpf:123", ":x"):
        with pytest.raises(f.ErroFerramenta):
            f.buscar_itens(ctx, caso.slug, identificador=ruim)
    with pytest.raises(f.ErroFerramenta, match="Informe"):
        f.buscar_itens(ctx, caso.slug)
    with pytest.raises(f.ErroFerramenta, match="modo exata"):
        f.buscar_itens(ctx, caso.slug, identificador="cpf:52998224725", modo="semantica")
    # item de fonte fora do caso não entra
    c = abrir_caso(caso)
    c.execute("UPDATE fontes SET fora_em = '2026-01-01T00:00:00Z'")
    c.commit()
    c.close()
    assert f.buscar_itens(ctx, caso.slug, identificador="cpf:52998224725")["total"] == 0


def test_listar_identificadores_rotula_a_decisao_e_filtra_por_conversa(mcp_ok):
    from kinsight import identificadores as idf
    from kinsight.mcp import identificadores as fi

    cfg, inst, caso, token = mcp_ok
    ids = _citar(caso)
    c = abrir_caso(caso)
    idf.decidir(c, "cpf", "52998224725", "confirmado", "nota sintética", "ana")
    c.close()
    ctx = _ctx(cfg, inst, token)
    r = fi.listar_identificadores(ctx, caso.slug)
    por_uso = {x["uso"]: x for x in r["identificadores"]}
    cpf, tel = por_uso["cpf:52998224725"], por_uso["telefone:552798761234"]
    assert cpf["decisao"] == "confirmado pelo analista" and cpf["nota_do_analista"] == "nota sintética"
    assert cpf["itens"] == 2 and cpf["conversas"] == 2 and cpf["rotulo_tipo"]
    assert tel["decisao"].startswith("achado por regra") and "nota_do_analista" not in tel
    assert r["leitura"]["pendentes"] == 0 and "aviso" not in r["leitura"]
    # por conversa: só o que aparece nela
    so2 = fi.listar_identificadores(ctx, caso.slug, conversa_id=ids["conv2"])
    assert [x["uso"] for x in so2["identificadores"]] == ["cpf:52998224725"] and so2["identificadores"][0]["itens"] == 1
    # filtros e paginação
    assert [x["tipo"] for x in fi.listar_identificadores(ctx, caso.slug, tipos=["telefone"])["identificadores"]] == [
        "telefone"
    ]
    assert fi.listar_identificadores(ctx, caso.slug, decisao="confirmado")["total"] == 1
    p1 = fi.listar_identificadores(ctx, caso.slug, limite=1)
    p2 = fi.listar_identificadores(ctx, caso.slug, limite=1, offset=1)
    assert p1["proximo_offset"] == 1 and p1["identificadores"][0]["uso"] != p2["identificadores"][0]["uso"]
    with pytest.raises(f.ErroFerramenta):
        fi.listar_identificadores(ctx, caso.slug, tipos=["foto"])
    # a auditoria registra as chaves que saíram (a ferramenta não devolve itens)
    aud = json.loads(_auditoria(caso, "mcp_listar_identificadores")[0]["detalhes"])
    assert "cpf:52998224725" in aud["parametros"]["devolvidos"] and aud["n_itens"] == 0


# ─── marcadores e relevância do analista ─────────────────────────────────────


def test_busca_por_marcador_e_relevancia_do_analista_sem_consulta(mcp_ok):
    cfg, inst, caso, token = mcp_ok  # a fixture rico põe o marcador "pix" nos itens 1 e 2 e relevância 3 no 1
    _encher(caso)  # itens sem marcador
    ctx = _ctx(cfg, inst, token)
    r = f.buscar_itens(ctx, caso.slug, marcadores=["pix"])
    assert r["total"] >= 1 and {i["id"] for i in r["itens"]} <= {1, 2}
    assert all(i["marcadores"] == ["pix"] for i in r["itens"])
    rel = f.buscar_itens(ctx, caso.slug, relevancia_min=3)
    assert {i["id"] for i in rel["itens"]} == {1}
    # com consulta, os filtros somam (E)
    assert f.buscar_itens(ctx, caso.slug, "encomenda", marcadores=["marcador-que-nao-existe"])["total"] == 0
    # sem marcador, o item não traz a chave; no modo compacto o formato não muda
    outro = f.buscar_itens(ctx, caso.slug, "encomenda", limite=50)["itens"]
    assert any("marcadores" not in i for i in outro)
    comp = f.buscar_itens(ctx, caso.slug, marcadores=["pix"], compacto=True)["itens"]
    assert all(set(i) == {"id", "conversa_id", "conversa", "quando", "remetente", "tipo", "trecho"} for i in comp)
    for ruim in (4, -1):
        with pytest.raises(f.ErroFerramenta, match="0 a 3"):
            f.buscar_itens(ctx, caso.slug, relevancia_min=ruim)
    with pytest.raises(f.ErroFerramenta, match="modo exata"):
        f.buscar_itens(ctx, caso.slug, marcadores=["pix"], modo="semantica")


# ─── triagem da IA (relevância 0..3, categorias, resumo, estado) ─────────────


def _semear_triagem_ia(caso) -> dict[str, int]:
    """Cria itens com níveis 0, 1, 2 e 3 + um item sem triagem, cobrindo pendente, confirmado, ajustado e descartado."""
    c = abrir_caso(caso)
    fonte, conta, conv = c.execute("SELECT fonte_id, conta_id, conversa_id FROM audios WHERE id = 1").fetchone()
    an = c.execute(
        "INSERT INTO analises(estado, provedor, modelo, perfil, remoto, prompt_versao, iniciado_em) "
        "VALUES ('concluida', 'ollama', 'modelo-sintetico', 'padrao', 0, 'v1', '2026-01-01T10:00:00Z')"
    ).lastrowid
    itens = {}
    for chave, texto, rel, cats, resumo, triagem, rev_rel, ok in [
        ("n0", "bom dia tudo bem ia-triage-n0", 0, [], "", None, None, 1),
        ("n1", "contexto geral ia-triage-n1", 1, ["financeiro"], "conversa de contexto", "confirmado", None, 1),
        ("n2", "combinou envio ia-triage-n2", 2, ["logistica"], "combinou envio de caixa", "ajustado", 3, 0),
        ("n3", "falso positivo ia-triage-n3", 3, ["armas"], "alerta descartado", "descartado", 0, 1),
        ("sem", "item sem triagem ia-triage-sem", None, [], "", None, None, None),
    ]:
        aid = c.execute(
            "INSERT INTO audios(fonte_id, conta_id, conversa_id, nome, tipo, texto, ts_utc, sha256) "
            "VALUES (?, ?, ?, ?, 'mensagem', ?, '2026-01-02T12:00:00Z', ?)",
            (fonte, conta, conv, f"ia-{chave}.txt", texto, f"{800 + len(itens):064x}"),
        ).lastrowid
        itens[chave] = aid
        if rel is not None:
            trechos = json.dumps(
                [
                    {"texto": texto[:10], "confere": 1},
                    {"texto": "paráfrase que não confere", "confere": 0},
                ]
            )
            c.execute(
                "INSERT INTO llm_itens(audio_id, analise_id, relevancia, categorias, resumo, trechos, trechos_ok, "
                "texto_hash, triagem, triagem_por, triagem_em, atualizado_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'h', ?, ?, ?, '2026-01-02T13:00:00Z')",
                (
                    aid,
                    an,
                    rel,
                    json.dumps(cats),
                    resumo,
                    trechos,
                    ok,
                    triagem,
                    "ana" if triagem else None,
                    "2026-01-02T13:00:00Z" if triagem else None,
                ),
            )
            for cat in cats:
                c.execute("INSERT INTO llm_item_categorias(audio_id, categoria) VALUES (?, ?)", (aid, cat))
        if rev_rel is not None:
            c.execute(
                "INSERT INTO revisoes(audio_id, relevancia, verificado, usuario, atualizado_em) "
                "VALUES (?, ?, 1, 'ana', '2026-01-02T14:00:00Z')",
                (aid, rev_rel),
            )
    c.execute(
        "INSERT INTO entidades(nome, tipo, estado, origem, criado_em, atualizado_em) "
        "VALUES ('Pessoa Confirmada', 'pessoa', 'ativa', 'analista', '2026-01-01', '2026-01-01')"
    )
    ent_conf = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.execute(
        "INSERT INTO entidades(nome, tipo, estado, origem, criado_em, atualizado_em) "
        "VALUES ('Pessoa Sugerida', 'pessoa', 'ativa', 'llm', '2026-01-01', '2026-01-01')"
    )
    ent_sug = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    c.execute(
        "INSERT INTO mencoes(audio_id, tipo, valor, valor_norm, confere) VALUES (?, 'pessoa', 'Fulano', 'fulano', 1)",
        (itens["n2"],),
    )
    c.execute(
        "INSERT INTO resolucoes(conversa_id, mencao_tipo, mencao_norm, entidade_id, estado, origem, criado_em) "
        "VALUES (0, 'pessoa', 'fulano', ?, 'confirmado', 'analista', '2026-01-01')",
        (ent_conf,),
    )
    c.execute(
        "INSERT INTO mencoes(audio_id, tipo, valor, valor_norm, confere) "
        "VALUES (?, 'pessoa', 'Beltrano', 'beltrano', 1)",
        (itens["n2"],),
    )
    c.execute(
        "INSERT INTO resolucoes(conversa_id, mencao_tipo, mencao_norm, entidade_id, estado, origem, criado_em) "
        "VALUES (0, 'pessoa', 'beltrano', ?, 'sugerido', 'llm', '2026-01-01')",
        (ent_sug,),
    )
    itens["conv"] = conv
    c.commit()
    c.close()
    return itens


def test_buscar_itens_triagem_ia_padrao_e_com_incluir_sugestoes(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ids = _semear_triagem_ia(caso)
    ctx = _ctx(cfg, inst, token)

    # padrão: não vaza triagem_ia nem resumo da IA
    pad = f.buscar_itens(ctx, caso.slug, "ia-triage")
    assert pad["total"] == 5 and "aviso_triagem_ia" not in pad
    assert all("triagem_ia" not in i for i in pad["itens"])
    assert "combinou envio de caixa" not in json.dumps(pad, ensure_ascii=False)

    # com incluir_sugestoes=true: traz níveis 0..3, estados e relevância humana separada
    r = f.buscar_itens(ctx, caso.slug, "ia-triage", incluir_sugestoes=True)
    assert "aviso_triagem_ia" in r
    por_id = {i["id"]: i for i in r["itens"]}
    assert por_id[ids["n0"]]["triagem_ia"]["relevancia"] == 0
    assert por_id[ids["n0"]]["triagem_ia"]["estado"] == "pendente"
    assert "resumo" not in por_id[ids["n0"]]["triagem_ia"]
    assert por_id[ids["n1"]]["triagem_ia"]["relevancia"] == 1
    assert por_id[ids["n1"]]["triagem_ia"]["estado"] == "confirmado"
    assert por_id[ids["n2"]]["triagem_ia"]["relevancia"] == 2
    assert por_id[ids["n2"]]["triagem_ia"]["relevancia_analista"] == 3
    assert por_id[ids["n2"]]["triagem_ia"]["trechos_ok"] is False
    assert por_id[ids["n2"]]["triagem_ia"]["resumo"] == "combinou envio de caixa"
    assert por_id[ids["n3"]]["triagem_ia"]["relevancia"] == 3
    assert por_id[ids["n3"]]["triagem_ia"]["estado"] == "descartado"
    assert por_id[ids["n3"]]["triagem_ia"]["relevancia_analista"] == 0
    assert "triagem_ia" not in por_id[ids["sem"]]

    # modo compacto com incluir_sugestoes=true: sem resumo
    comp = f.buscar_itens(ctx, caso.slug, "ia-triage", compacto=True, incluir_sugestoes=True)
    c_n2 = next(i for i in comp["itens"] if i["id"] == ids["n2"])
    assert c_n2["triagem_ia"] == {
        "relevancia": 2,
        "estado": "ajustado",
        "categorias": ["logistica"],
        "relevancia_analista": 3,
    }


def test_buscar_itens_filtros_triagem_ia_e_validacoes(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ids = _semear_triagem_ia(caso)
    ctx = _ctx(cfg, inst, token)

    # filtros exatos sem consulta (0, 1, [2, 3])
    assert {i["id"] for i in f.buscar_itens(ctx, caso.slug, llm_relevancia=[0], incluir_sugestoes=True)["itens"]} == {
        ids["n0"]
    }
    assert {i["id"] for i in f.buscar_itens(ctx, caso.slug, llm_relevancia=[1], incluir_sugestoes=True)["itens"]} == {
        ids["n1"]
    }
    assert {
        i["id"] for i in f.buscar_itens(ctx, caso.slug, llm_relevancia=[2, 3], incluir_sugestoes=True)["itens"]
    } == {ids["n2"], ids["n3"]}
    assert {
        i["id"] for i in f.buscar_itens(ctx, caso.slug, categorias_ia=["logistica"], incluir_sugestoes=True)["itens"]
    } == {ids["n2"]}
    assert {i["id"] for i in f.buscar_itens(ctx, caso.slug, triagem_ia=["descartado"])["itens"]} == {ids["n3"]}
    assert {
        i["id"] for i in f.buscar_itens(ctx, caso.slug, triagem_ia=["pendente"], incluir_sugestoes=True)["itens"]
    } == {ids["n0"]}

    # agrupar_por_conversa e limite=0 funcionam
    g = f.buscar_itens(
        ctx, caso.slug, llm_relevancia=[2, 3], incluir_sugestoes=True, agrupar_por_conversa=True, limite=0
    )
    assert g["total"] == 2 and g["por_conversa"][0]["ocorrencias"] == 2

    # recusas
    with pytest.raises(f.ErroFerramenta, match="incluir_sugestoes=true"):
        f.buscar_itens(ctx, caso.slug, llm_relevancia=[0])
    with pytest.raises(f.ErroFerramenta, match="incluir_sugestoes=true"):
        f.buscar_itens(ctx, caso.slug, triagem_ia=["pendente"])
    with pytest.raises(f.ErroFerramenta, match="0 a 3"):
        f.buscar_itens(ctx, caso.slug, llm_relevancia=[4], incluir_sugestoes=True)
    with pytest.raises(f.ErroFerramenta, match="triagem_ia inválida"):
        f.buscar_itens(ctx, caso.slug, triagem_ia=["invalido"], incluir_sugestoes=True)
    with pytest.raises(f.ErroFerramenta, match="modo exata"):
        f.buscar_itens(ctx, caso.slug, llm_relevancia=[2], incluir_sugestoes=True, modo="semantica")


def test_ler_item_e_ler_conversa_triagem_ia(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ids = _semear_triagem_ia(caso)
    ctx = _ctx(cfg, inst, token)

    # padrão: sem triagem_ia nem linha no markdown
    pad_item = f.ler_item(ctx, caso.slug, ids["n2"], contexto=1)
    assert "triagem_ia" not in pad_item and "Triagem IA (" not in pad_item["markdown"]
    pad_conv = f.ler_conversa(ctx, caso.slug, ids["conv"])
    assert "Triagem IA (" not in pad_conv["markdown"]

    # com incluir_sugestoes=true
    det = f.ler_item(ctx, caso.slug, ids["n2"], contexto=1, incluir_sugestoes=True)
    assert "aviso_triagem_ia" in det and "Triagem IA (ajustado):" in det["markdown"]
    ti = det["triagem_ia"]
    assert ti["relevancia"] == 2 and ti["relevancia_analista"] == 3 and ti["modelo"] == "modelo-sintetico"
    assert ti["trechos"] == ["combinou e"]  # apenas o trecho que confere literalmente
    mencoes = {m["valor"]: m for m in ti["mencoes"]}
    assert mencoes["Fulano"]["entidade_nome"] == "Pessoa Confirmada"
    assert "entidade_nome" not in mencoes["Beltrano"]  # sugerida nunca vaza

    sem = f.ler_item(ctx, caso.slug, ids["sem"], contexto=0, incluir_sugestoes=True)
    assert sem["triagem_ia"] is None

    conv = f.ler_conversa(ctx, caso.slug, ids["conv"], incluir_sugestoes=True)
    assert "aviso_triagem_ia" in conv and "Triagem IA (ajustado): relevância 2" in conv["markdown"]
    assert "Triagem IA (descartado): relevância 3 | analista: 0" in conv["markdown"]


# ─── mídia (descrição por IA no trecho, na_imagem, com_midia) ───────────────


def test_buscar_itens_midia_trecho_e_filtros(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    c = abrir_caso(caso)
    fonte, conta, conv = c.execute("SELECT fonte_id, conta_id, conversa_id FROM audios WHERE id = 1").fetchone()
    foto_id = c.execute(
        "INSERT INTO audios(fonte_id, conta_id, conversa_id, nome, tipo, texto, midia, ts_utc, sha256) "
        "VALUES (?, ?, ?, 'foto-sintetica.jpg', 'imagem', NULL, 'Descrição: veículo branco estacionado no pátio', "
        "'2026-01-03T10:00:00Z', ?)",
        (fonte, conta, conv, f"{950:064x}"),
    ).lastrowid
    anexo_id = c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome) VALUES (?, 0, 'imagem', 'foto-sintetica.jpg')", (foto_id,)
    ).lastrowid
    c.execute(
        "INSERT INTO midia_itens(audio_id, anexo_id, categoria, detalhe) VALUES (?, ?, 'veiculo', 'carro branco')",
        (foto_id, anexo_id),
    )
    legenda_id = c.execute(
        "INSERT INTO audios(fonte_id, conta_id, conversa_id, nome, tipo, texto, midia, ts_utc, sha256) "
        "VALUES (?, ?, ?, 'video-sintetico.mp4', 'video', 'legenda original', "
        "'Descrição: pessoa em corredor', '2026-01-03T11:00:00Z', ?)",
        (fonte, conta, conv, f"{951:064x}"),
    ).lastrowid
    c.commit()
    c.close()

    ctx = _ctx(cfg, inst, token)
    # busca textual na descrição da mídia traz o trecho da descrição quando não há legenda/transcrição
    r = f.buscar_itens(ctx, caso.slug, "estacionado", tipos=["imagem", "video"])
    assert [i["id"] for i in r["itens"]] == [foto_id]
    assert "veículo branco estacionado no pátio" in r["itens"][0]["trecho"]

    # modo compacto também mostra o trecho da mídia sem quebrar o conjunto de chaves
    comp = f.buscar_itens(ctx, caso.slug, "estacionado", compacto=True)
    assert [i["id"] for i in comp["itens"]] == [foto_id]
    assert "veículo branco estacionado" in comp["itens"][0]["trecho"]
    assert set(comp["itens"][0]) == {
        "id", "conversa_id", "conversa", "quando", "remetente", "tipo", "trecho", "origem_trecho",
    }  # fmt: skip

    # quando há legenda, ela continua tendo prioridade no trecho
    leg = f.buscar_itens(ctx, caso.slug, "corredor", tipos=["video"])
    assert [i["id"] for i in leg["itens"]] == [legenda_id]
    assert leg["itens"][0]["trecho"] == "legenda original"

    # na_imagem e com_midia valem sem consulta no modo exata
    ni = f.buscar_itens(ctx, caso.slug, na_imagem=["veiculo"])
    assert [i["id"] for i in ni["itens"]] == [foto_id]
    cm = f.buscar_itens(ctx, caso.slug, com_midia=True)
    assert {i["id"] for i in cm["itens"]} == {foto_id, legenda_id}

    # validações
    with pytest.raises(f.ErroFerramenta, match="na_imagem inválida"):
        f.buscar_itens(ctx, caso.slug, na_imagem=["inexistente"])
    with pytest.raises(f.ErroFerramenta, match="modo exata"):
        f.buscar_itens(ctx, caso.slug, na_imagem=["veiculo"], modo="semantica")


def test_ler_item_no_teto_leva_o_item_pedido_e_registra_so_o_que_saiu(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    _config(cfg, habilitado=True, allow_remote=True, max_caracteres=2000)
    c = abrir_caso(caso)
    conv = c.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]
    c.execute("UPDATE audios SET texto = ?, transcricao = ? WHERE conversa_id = ?", ("palavra " * 200,) * 2 + (conv,))
    ids = [r[0] for r in c.execute("SELECT id FROM audios WHERE conversa_id = ? ORDER BY ts_epoch, id", (conv,))]
    c.commit()
    c.close()
    alvo = ids[len(ids) // 2]
    r = f.ler_item(_ctx(cfg, inst, token), caso.slug, alvo, contexto=5)
    assert r["truncado"] and f"**#{alvo}**" in r["markdown"] and len(r["markdown"]) <= 2000
    c = abrir_caso(caso)
    det = json.loads(c.execute("SELECT detalhes FROM auditoria WHERE acao = 'mcp_ler_item'").fetchone()[0])
    c.close()
    assert alvo in det["itens"] and all(f"**#{i}**" in r["markdown"] for i in det["itens"])


def test_caso_sem_autorizacao_nao_e_migrado_e_erro_fica_na_auditoria(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    ctx = _ctx(cfg, inst, token)
    with pytest.raises(f.ErroFerramenta):
        f.ler_item(ctx, caso.slug, 999999)
    c = abrir_caso(caso)
    assert c.execute("SELECT count(*) FROM auditoria WHERE acao = 'mcp_erro'").fetchone()[0] == 1
    versao = c.execute("PRAGMA user_version").fetchone()[0]
    c.execute(f"PRAGMA user_version = {versao - 1}")
    c.close()
    _autorizar_sem_migrar(caso, None)
    assert f.listar_casos(ctx)["ocultos_sem_autorizacao"] == 1
    with pytest.raises(Exception, match="autorização"):
        f.painel_caso(ctx, caso.slug)
    c = connect(caso.db_path)
    assert c.execute("PRAGMA user_version").fetchone()[0] == versao - 1
    c.close()


def _autorizar_sem_migrar(caso, texto):
    c = connect(caso.db_path)
    cc = ler_config(c, caso.nome)
    cc.autorizacao_llm_externo = texto
    salvar_config(c, cc)
    c.close()


def test_busca_de_pessoa_so_casa_nome_confirmado(mcp_ok):
    cfg, inst, caso, token = mcp_ok
    c = abrir_caso(caso)
    eid = c.execute(
        "INSERT INTO entidades(nome, tipo, origem, criado_em, atualizado_em) "
        "VALUES ('Pessoa Sintética', 'pessoa', 'manual', 'x', 'x')"
    ).lastrowid
    for valor, estado in (("Apelidocerto", "confirmado"), ("Apelidosugerido", "sugerido")):
        c.execute(
            "INSERT INTO entidade_ids(entidade_id, tipo, valor, valor_norm, origem, estado) "
            "VALUES (?, 'apelido', ?, ?, 'ia', ?)",
            (eid, valor, valor.lower(), estado),
        )
    c.commit()
    c.close()
    ctx = _ctx(cfg, inst, token)
    assert [p["id"] for p in f.listar_pessoas(ctx, caso.slug, "apelidocerto")["pessoas"]] == [eid]
    assert f.listar_pessoas(ctx, caso.slug, "apelidosugerido")["pessoas"] == []
