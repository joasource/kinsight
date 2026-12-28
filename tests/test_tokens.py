"""Controle de tokens do MCP: token admin e limitado, permissões, pausa, troca de chave, registro de uso, migração
da instância v4 → v5, API de administração e CLI."""

from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
import stat

import pytest

from kinsight.auth import (
    PERMISSOES_PADRAO,
    PERMISSOES_TOKEN,
    apagar_uso,
    apagar_usuario,
    criar_token,
    criar_usuario,
    editar_token,
    editar_usuario,
    listar_tokens,
    listar_uso,
    pausar_token,
    registrar_uso,
    revogar_token,
    suspender_tokens,
    trocar_chave,
    usuario_do_token,
)
from kinsight.casos import criar_caso, descartar_caso_novo
from kinsight.db import INSTANCIA_VERSION, init_instancia
from kinsight.mcp import analise as fa
from kinsight.mcp import ferramentas as f
from kinsight.mcp.barreira import Recusa
from kinsight.mcp.nucleo import PERMISSAO_DA_FERRAMENTA, conferir_permissao
from kinsight.mcp.servidor import criar_servidor_mcp
from tests.test_mcp import _audios_com_voz, _auditoria, _autorizar, _config, _ctx
from tests.usuarios import usuario

SENHA = "senha-forte-123"


def _admin(inst, login: str = "chefe") -> int:
    return criar_usuario(inst, login, SENHA, "admin")


def _id(inst, login: str) -> int:
    return inst.execute("SELECT id FROM usuarios WHERE login = ?", (login,)).fetchone()[0]


@pytest.fixture
def ligado(rico, cfg, inst, caso):
    """MCP ligado, caso autorizado e um administrador."""
    _config(cfg, habilitado=True, allow_remote=True)
    _autorizar(caso)
    _admin(inst)
    return cfg, inst, caso


# ─── token admin ─────────────────────────────────────────────────────────────


def test_admin_alcanca_caso_criado_depois_mas_nao_sem_autorizacao(ligado):
    cfg, inst, _caso = ligado
    tid, chave = criar_token(inst, "chefe", "tudo", tipo="admin")
    novo = criar_caso(cfg, inst, "Caso Novo")
    ctx = _ctx(cfg, inst, chave)
    with pytest.raises(Recusa, match="autorização"):
        f.painel_caso(ctx, novo.slug)
    _autorizar(novo)
    assert f.painel_caso(ctx, novo.slug)["itens"] == 0
    assert {c["slug"] for c in f.listar_casos(ctx)["casos"]} == {"caso-teste", "caso-novo"}
    r = listar_tokens(inst)[0]
    assert r["casos"] is None and r["permissoes"] is None and r["final"] == chave[-4:]
    assert [u["motivo"] is None for u in listar_uso(inst, tid)] == [True, True, False]


def test_token_admin_so_de_administrador_e_dono_rebaixado_vale_o_acesso_dele(ligado):
    cfg, inst, caso = ligado
    usuario(inst, "comum", caso, "leitura")
    with pytest.raises(ValueError, match="administrador"):
        criar_token(inst, "comum", "x", tipo="admin")
    _admin(inst, "outro")
    _, chave = criar_token(inst, "chefe", "tudo", tipo="admin")
    assert _ctx(cfg, inst, chave).admin
    editar_usuario(inst, _id(inst, "chefe"), ator_id=_id(inst, "outro"), papel="usuario")
    ctx = _ctx(cfg, inst, chave)
    assert not ctx.admin and not ctx.pode("cruzar") and ctx.pode("ler")
    with pytest.raises(Recusa, match="não encontrado"):
        f.painel_caso(ctx, caso.slug)


def test_promovido_nao_abre_token_limitado_para_todos_os_casos(ligado):
    cfg, inst, caso = ligado
    usuario(inst, "comum", caso, "leitura")
    _, chave = criar_token(inst, "comum", "t")
    editar_usuario(inst, _id(inst, "comum"), ator_id=_id(inst, "chefe"), papel="admin")
    novo = criar_caso(cfg, inst, "Caso Novo")
    _autorizar(novo)
    ctx = _ctx(cfg, inst, chave)
    assert [c["slug"] for c in f.listar_casos(ctx)["casos"]] == [caso.slug]


def test_lista_vazia_e_nenhum_caso_e_remover_o_caso_limpa_o_slug(ligado):
    cfg, inst, caso = ligado
    usuario(inst, "comum", caso, "leitura")
    _, nenhum = criar_token(inst, "comum", "vazio", [])
    assert f.listar_casos(_ctx(cfg, inst, nenhum))["casos"] == []
    novo = criar_caso(cfg, inst, "Passageiro")
    criar_token(inst, "chefe", "t", [caso.slug, novo.slug])
    descartar_caso_novo(inst, novo)
    assert json.loads(listar_tokens(inst)[-1]["casos"]) == [caso.slug]


# ─── permissões ──────────────────────────────────────────────────────────────


def test_toda_ferramenta_registrada_esta_no_mapa_e_fora_dele_fecha(ligado):
    cfg, inst, caso = ligado
    nomes = {t.name for t in asyncio.run(criar_servidor_mcp().list_tools())}
    assert nomes == set(PERMISSAO_DA_FERRAMENTA)
    assert {p for p in PERMISSAO_DA_FERRAMENTA.values() if p} <= set(PERMISSOES_TOKEN)
    _, limitado = criar_token(inst, "chefe", "l", [caso.slug], permissoes=list(PERMISSOES_TOKEN))
    _, admin = criar_token(inst, "chefe", "a", tipo="admin")
    with pytest.raises(Recusa):
        conferir_permissao(_ctx(cfg, inst, limitado), "ferramenta_nova", {})
    conferir_permissao(_ctx(cfg, inst, admin), "ferramenta_nova", {"incluir_sugestoes": True})


@pytest.mark.parametrize("permissao", ["ler", "imagens", "rede", "biometria"])
def test_cada_permissao_libera_so_as_suas_ferramentas(ligado, permissao):
    cfg, inst, caso = ligado
    _, chave = criar_token(inst, "chefe", "l", [caso.slug], permissoes=[permissao])
    ctx = _ctx(cfg, inst, chave)
    for ferramenta, pede in PERMISSAO_DA_FERRAMENTA.items():
        if pede in (None, permissao):
            conferir_permissao(ctx, ferramenta, {})
        else:
            with pytest.raises(Recusa, match="permissão"):
                conferir_permissao(ctx, ferramenta, {})


def test_recusa_por_permissao_e_sugestoes_audita_e_registra(ligado):
    cfg, inst, caso = ligado
    tid, chave = criar_token(inst, "chefe", "l", [caso.slug], permissoes=["ler"])
    ctx = _ctx(cfg, inst, chave)
    assert f.painel_caso(ctx, caso.slug)["itens"] > 0
    with pytest.raises(Recusa, match="Rede"):
        fa.resumo_analise(ctx, caso.slug)
    for chamada in (
        lambda: f.buscar_itens(ctx, caso.slug, "a", incluir_sugestoes=True),
        lambda: f.ler_conversa(ctx, caso.slug, 1, incluir_sugestoes=True),
        lambda: f.ler_item(ctx, caso.slug, 1, incluir_sugestoes=True),
    ):
        with pytest.raises(Recusa, match="Sugestões da IA"):
            chamada()
    with pytest.raises(Recusa, match="não encontrado"):
        f.painel_caso(ctx, "segredo-digitado-pelo-cliente")
    uso = listar_uso(inst, tid)
    assert [u["recusado"] for u in uso] == [True] * 5 + [False]
    assert uso[0]["caso"] is None and "segredo" not in json.dumps(uso)
    assert len(listar_uso(inst, tid, recusados=True)) == 5 and listar_uso(inst, tid + 1) == []
    assert inst.execute("SELECT count(*) FROM auditoria WHERE acao = 'mcp_recusado'").fetchone()[0] == 5


def test_sem_biometria_saidas_nao_trazem_voz_nem_rosto(ligado):
    cfg, inst, caso = ligado
    ids = _audios_com_voz(caso)
    _, com = criar_token(inst, "chefe", "com", [caso.slug], permissoes=["ler", "biometria"])
    _, sem = criar_token(inst, "chefe", "sem", [caso.slug], permissoes=["ler"])
    item = next(iter(ids.values()))

    def saidas(chave):
        ctx = _ctx(cfg, inst, chave)
        busca = f.buscar_itens(ctx, caso.slug, modo="exata", com_midia=False, limite=50)
        compacta = f.buscar_itens(ctx, caso.slug, com_midia=False, limite=50, compacto=True)
        um = f.ler_item(ctx, caso.slug, item)
        conversa = f.ler_conversa(ctx, caso.slug, um["conversa_id"])
        return json.dumps([busca, compacta, um, conversa], ensure_ascii=False), busca["total"]

    texto_com, total_com = saidas(com)
    texto_sem, total_sem = saidas(sem)
    assert "falante_voz" in texto_com and "Falante (voz)" in texto_com
    assert "falante_voz" not in texto_sem and "Falante (voz)" not in texto_sem and "aviso_voz" not in texto_sem
    assert total_com == total_sem
    for filtro in ({"voz": 1}, {"rosto": 1}):
        with pytest.raises(Recusa, match="Vozes e rostos"):
            f.buscar_itens(_ctx(cfg, inst, sem), caso.slug, **filtro)


# ─── vida do token ───────────────────────────────────────────────────────────


def test_pausar_suspender_trocar_e_editar_valem_na_hora(ligado):
    cfg, inst, caso = ligado
    tid, chave = criar_token(inst, "chefe", "t", [caso.slug])
    assert pausar_token(inst, tid) and usuario_do_token(inst, chave) is None
    assert pausar_token(inst, tid, False) and usuario_do_token(inst, chave)
    assert suspender_tokens(inst, True) and usuario_do_token(inst, chave) is None
    assert suspender_tokens(inst, False) and usuario_do_token(inst, chave)
    mud = editar_token(inst, tid, nome="novo nome", casos=[], permissoes=["rede"])
    assert set(mud) == {"nome", "casos", "permissoes"} and usuario_do_token(inst, chave)  # a chave é a mesma
    with pytest.raises(Recusa):
        f.painel_caso(_ctx(cfg, inst, chave), caso.slug)
    with pytest.raises(ValueError, match="limitar os casos"):
        editar_token(inst, tid, casos=None)
    assert editar_token(inst, tid, tipo="admin")["tipo"] == ["limitado", "admin"]
    assert f.painel_caso(_ctx(cfg, inst, chave), caso.slug)
    with pytest.raises(ValueError, match="limitar os casos"):
        editar_token(inst, tid, tipo="limitado")
    editar_token(inst, tid, dias=None)
    assert listar_tokens(inst)[0]["expira_em"] is None

    outra = trocar_chave(inst, tid)
    assert outra != chave and usuario_do_token(inst, chave) is None and usuario_do_token(inst, outra)
    assert listar_tokens(inst)[0]["final"] == outra[-4:]
    assert revogar_token(inst, tid) and usuario_do_token(inst, outra) is None
    for acao in (lambda: editar_token(inst, tid, nome="x"), lambda: pausar_token(inst, tid, False)):
        with pytest.raises(ValueError, match="revogado"):
            acao()
    with pytest.raises(ValueError, match="revogado"):
        trocar_chave(inst, tid)
    assert not revogar_token(inst, tid)


def test_caso_indisponivel_nao_derruba_listar_casos(ligado):
    cfg, inst, caso = ligado
    novo = criar_caso(cfg, inst, "Disco Fora")
    shutil.rmtree(novo.pasta)
    _, chave = criar_token(inst, "chefe", "tudo", tipo="admin")
    r = f.listar_casos(_ctx(cfg, inst, chave))
    assert [c["slug"] for c in r["casos"]] == [caso.slug] and r["indisponiveis"] == 1
    assert str(novo.pasta) not in json.dumps(r)
    with pytest.raises(Recusa, match="indisponível") as e:
        f.painel_caso(_ctx(cfg, inst, chave), novo.slug)
    assert str(novo.pasta) not in str(e.value)


def test_uso_registra_itens_sem_conteudo(ligado):
    cfg, inst, caso = ligado
    tid, chave = criar_token(inst, "chefe", "tudo", tipo="admin")
    r = f.buscar_itens(_ctx(cfg, inst, chave), caso.slug, "encomenda")
    [u] = listar_uso(inst, tid)
    assert u["ferramenta"] == "buscar_itens" and u["n_itens"] == len(r["itens"]) > 0
    assert "encomenda" not in json.dumps(u) and len(_auditoria(caso, "mcp_buscar_itens")) == 1


# ─── migração ────────────────────────────────────────────────────────────────

_TOKENS_V4 = """
CREATE TABLE tokens_acesso (
    id INTEGER PRIMARY KEY, usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    nome TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, casos TEXT, criado_em TEXT NOT NULL, criado_por TEXT,
    expira_em TEXT, ultimo_uso_em TEXT, revogado_em TEXT)
"""


def test_instancia_v4_migra_com_copia_e_o_token_antigo_continua_igual(ligado):
    cfg, inst, caso = ligado
    usuario(inst, "comum", caso, "leitura")
    _, chave = criar_token(inst, "comum", "antigo")
    r = inst.execute("SELECT * FROM tokens_acesso").fetchone()
    cols = "id, usuario_id, nome, token_hash, casos, criado_em, criado_por, expira_em, ultimo_uso_em, revogado_em"
    valores = [r[c] for c in cols.split(", ")]
    inst.executescript(f"DROP TABLE tokens_uso; DROP TABLE tokens_acesso; {_TOKENS_V4};")
    inst.execute(f"INSERT INTO tokens_acesso({cols}) VALUES ({','.join('?' * len(valores))})", valores)
    inst.execute("PRAGMA user_version = 4")
    inst.commit()

    init_instancia(inst)
    init_instancia(inst)  # idempotente
    assert inst.execute("PRAGMA user_version").fetchone()[0] == INSTANCIA_VERSION
    [bak] = cfg.instancia_db.parent.glob("instancia.v4-*.bak")
    assert stat.S_IMODE(bak.stat().st_mode) == 0o600
    copia = sqlite3.connect(bak)
    assert copia.execute("SELECT count(*) FROM tokens_acesso").fetchone()[0] == 1
    assert "tipo" not in [c[1] for c in copia.execute("PRAGMA table_info(tokens_acesso)")]
    copia.close()
    t = listar_tokens(inst)[0]
    assert (t["tipo"], t["permissoes"], t["pausado_em"], t["final"]) == ("limitado", None, None, None)
    ctx = _ctx(cfg, inst, chave)
    assert all(ctx.pode(p) for p in PERMISSOES_PADRAO) and not ctx.pode("cruzar")
    assert f.buscar_itens(ctx, caso.slug, "encomenda", incluir_sugestoes=True)["total"] >= 1


# ─── API de administração ────────────────────────────────────────────────────


def test_api_so_para_admin(api, caso):
    api.post("/api/auth/logout")
    assert api.get("/api/tokens").status_code == 401
    assert api.post("/api/auth/login", json={"login": "analista", "senha": SENHA}).status_code == 200
    for metodo, rota, corpo in (
        ("get", "/api/tokens", None),
        ("get", "/api/tokens/uso", None),
        ("post", "/api/tokens", {"usuario": "analista", "nome": "x"}),
        ("patch", "/api/tokens/1", {}),
        ("post", "/api/tokens/1/pausar", {"pausar": True}),
        ("post", "/api/tokens/1/trocar-chave", {}),
        ("post", "/api/tokens/1/revogar", {}),
        ("post", "/api/tokens/suspender", {"suspender": True}),
        ("post", f"/api/tokens/casos/{caso.slug}/autorizacao", {"texto": "x"}),
    ):
        r = api.request(metodo.upper(), rota, json=corpo)
        assert r.status_code == 403, rota


def test_api_ciclo_do_token_senha_e_segredos_fora_das_respostas(api, inst, caso):
    admin = {"usuario": "admin", "nome": "tudo", "tipo": "admin", "dias": None}
    assert api.post("/api/tokens", json=admin).status_code == 400
    assert api.post("/api/tokens", json=admin | {"senha": "errada-errada"}).status_code == 400
    r = api.post("/api/tokens", json=admin | {"senha": SENHA})
    assert r.status_code == 200
    tid, chave = r.json()["id"], r.json()["chave"]
    lim = api.post("/api/tokens", json={"usuario": "analista", "nome": "l", "permissoes": ["ler"]}).json()

    # promover, editar e trocar a chave de um admin pedem a senha; um limitado não
    assert api.patch(f"/api/tokens/{tid}", json={"nome": "y"}).status_code == 400
    assert api.post(f"/api/tokens/{tid}/trocar-chave", json={}).status_code == 400
    assert api.patch(f"/api/tokens/{lim['id']}", json={"tipo": "admin"}).status_code == 400
    assert api.patch(f"/api/tokens/{tid}", json={"nome": "y", "senha": SENHA}).status_code == 200
    assert api.patch(f"/api/tokens/{lim['id']}", json={"casos": [caso.slug]}).status_code == 200
    nova = api.post(f"/api/tokens/{tid}/trocar-chave", json={"senha": SENHA}).json()["chave"]
    assert usuario_do_token(inst, chave) is None and usuario_do_token(inst, nova)

    assert api.post(f"/api/tokens/{lim['id']}/pausar", json={"pausar": True}).status_code == 200
    d = api.get("/api/tokens").json()
    t_admin, t_lim = d["tokens"]
    assert t_admin["admin"] and t_admin["casos_efetivos"] == [caso.slug] and t_admin["expira_em"] is None
    assert t_lim["estado"] == "pausado" and t_lim["casos"] == [caso.slug] and t_lim["permissoes"] == ["ler"]
    assert d["casos"] == [{"slug": caso.slug, "nome": "Caso Teste", "autorizacao": "falta"}]
    assert api.post("/api/tokens/suspender", json={"suspender": True}).status_code == 200
    assert usuario_do_token(inst, nova) is None
    assert api.get("/api/tokens").json()["mcp"]["suspensos_em"]
    assert api.post("/api/tokens/suspender", json={"suspender": False}).status_code == 200
    assert api.post(f"/api/tokens/{tid}/revogar", json={}).status_code == 200
    assert api.post(f"/api/tokens/{tid}/revogar", json={}).status_code == 400
    assert api.patch(f"/api/tokens/{tid}", json={"nome": "z", "senha": SENHA}).status_code == 400
    assert api.patch("/api/tokens/999", json={}).status_code == 404

    hashes = [r[0] for r in inst.execute("SELECT token_hash FROM tokens_acesso")]
    saidas = api.get("/api/tokens").text + api.get("/api/tokens/uso").text
    saidas += json.dumps([dict(r) for r in inst.execute("SELECT * FROM auditoria")], ensure_ascii=False)
    for segredo in (chave, nova, lim["chave"], SENHA, *hashes):
        assert segredo not in saidas
    acoes = {r[0] for r in inst.execute("SELECT acao FROM auditoria")}
    assert {"token_criar", "token_editar", "token_pausar", "token_trocar_chave", "token_revogar"} <= acoes
    assert {"token_senha_falhou", "tokens_suspender", "tokens_retomar"} <= acoes


# ─── apagar de vez (modo administrador) ──────────────────────────────────────


def _modo(api):
    assert api.post("/api/admin/modo", json={"senha": SENHA, "motivo": "limpeza de teste"}).status_code == 200


def _auditoria_instancia(inst) -> list[dict]:
    return [dict(r) for r in inst.execute("SELECT acao, alvo, detalhes FROM auditoria WHERE acao LIKE '%apagar%'")]


def test_apagar_exige_o_modo_administrador_e_usuario_comum_fica_de_fora(api, inst):
    tid, _ = criar_token(inst, "analista", "x")
    revogar_token(inst, tid)
    registrar_uso(inst, tid, None, "listar_casos")
    rotas = (f"/api/tokens/{tid}/apagar", "/api/tokens/apagar-inativos", "/api/tokens/uso/apagar")
    for rota in rotas:
        assert api.post(rota, json={}).status_code == 423, rota
    assert api.get("/api/tokens/uso/total").json() == {"registros": 1}
    api.post("/api/auth/logout")
    assert api.post("/api/auth/login", json={"login": "analista", "senha": SENHA}).status_code == 200
    for rota in rotas:
        assert api.post(rota, json={}).status_code == 403, rota
    assert api.get("/api/tokens/uso/total").status_code == 403
    assert len(listar_tokens(inst)) == 1 and len(listar_uso(inst)) == 1


def test_apagar_token_leva_o_uso_nao_reaproveita_o_id_e_audita_sem_a_chave(api, inst):
    a, _ = criar_token(inst, "analista", "fica")
    b, chave = criar_token(inst, "analista", "sai")
    for t in (a, b, b):
        registrar_uso(inst, t, None, "listar_casos")
    hashes = [r[0] for r in inst.execute("SELECT token_hash FROM tokens_acesso")]
    _modo(api)
    # o ativo também sai, e para na hora
    r = api.post(f"/api/tokens/{b}/apagar", json={})
    assert r.status_code == 200 and r.json() == {"apagados": 1, "registros": 2}
    assert usuario_do_token(inst, chave) is None
    assert [u["token_id"] for u in listar_uso(inst)] == [a]
    assert api.post(f"/api/tokens/{b}/apagar", json={}).status_code == 404
    assert criar_token(inst, "analista", "novo")[0] == b + 1

    linha = _auditoria_instancia(inst)[0]
    assert linha["acao"] == "token_apagar" and linha["alvo"] == "analista"
    assert json.loads(linha["detalhes"]) == {
        "quantidade": 1,
        "registros_de_uso": 2,
        "tokens": [{"id": b, "nome": "sai", "login": "analista"}],
        "motivo": "limpeza de teste",
    }
    for segredo in (chave, *hashes):
        assert segredo not in linha["detalhes"]


def test_apagar_inativos_e_sem_rastro(api, inst):
    revogado, _ = criar_token(inst, "analista", "revogado")
    vencido, _ = criar_token(inst, "analista", "vencido")
    vivo, _ = criar_token(inst, "analista", "vivo", dias=None)
    revogar_token(inst, revogado)
    inst.execute("UPDATE tokens_acesso SET expira_em='2020-01-01T00:00:00Z' WHERE id=?", (vencido,))
    inst.commit()
    _modo(api)
    r = api.post("/api/tokens/apagar-inativos", json={"sem_rastro": True})
    assert r.json() == {"apagados": 2, "registros": 0}
    assert [t["id"] for t in listar_tokens(inst)] == [vivo]
    assert _auditoria_instancia(inst) == []
    assert api.post("/api/tokens/apagar-inativos", json={}).status_code == 404


def test_apagar_uso_um_filtro_e_tudo_sem_tocar_a_auditoria_do_caso(api, inst, caso):
    a, _ = criar_token(inst, "analista", "a")
    b, _ = criar_token(inst, "analista", "b")
    for t, motivo in ((a, None), (a, "sem autorização"), (b, None), (b, None)):
        registrar_uso(inst, t, caso.slug, "painel_caso", motivo=motivo)
    antes = _auditoria(caso, "caso_configurar")
    _modo(api)
    apagar = lambda corpo: api.post("/api/tokens/uso/apagar", json=corpo)  # noqa: E731
    um = listar_uso(inst, b)[0]["id"]
    assert apagar({"ids": []}).status_code == 422
    assert apagar({"ids": [um]}).json() == {"apagados": 1}
    assert apagar({"ids": [um]}).status_code == 404
    assert apagar({"recusados": True}).json() == {"apagados": 1}
    assert apagar({"token": a}).json() == {"apagados": 1}
    assert [u["token_id"] for u in listar_uso(inst)] == [b]
    assert apagar({}).json() == {"apagados": 1}
    assert listar_uso(inst) == [] and len(listar_tokens(inst)) == 2
    assert [x["acao"] for x in _auditoria_instancia(inst)] == ["tokens_uso_apagar"] * 4
    assert _auditoria(caso, "caso_configurar") == antes


def test_apagar_usuario_nao_libera_o_id_do_token_dele(inst):
    _admin(inst)
    usuario_id = criar_usuario(inst, "comum", SENHA, "usuario")
    tid, _ = criar_token(inst, "comum", "x")
    apagar_usuario(inst, usuario_id)
    assert listar_tokens(inst) == []
    assert criar_token(inst, "chefe", "y", tipo="admin")[0] == tid + 1


def test_cli_apagar_token_e_uso(cfg, inst, caso):
    from typer.testing import CliRunner

    from kinsight.cli import app

    _admin(inst)
    tid, _ = criar_token(inst, "chefe", "tudo", tipo="admin")
    registrar_uso(inst, tid, None, "listar_casos")
    with pytest.raises(ValueError, match="motivo"):
        apagar_uso(inst, usuario="chefe", motivo=" ")
    roda = CliRunner().invoke
    base = ["usuario", "token"]
    assert roda(app, [*base, "apagar-uso", "-m", "teste"]).exit_code != 0
    r = roda(app, [*base, "apagar-uso", "--tudo", "-m", "teste"])
    assert r.exit_code == 0 and listar_uso(inst) == [], r.output
    assert roda(app, [*base, "apagar", "-m", "teste"]).exit_code != 0
    r = roda(app, [*base, "apagar", str(tid), "-m", "teste"])
    assert r.exit_code == 0 and listar_tokens(inst) == [], r.output


def test_api_autorizacao_do_caso_e_disco_desligado(api, cfg, inst, caso):
    rota = f"/api/tokens/casos/{caso.slug}/autorizacao"
    assert api.post(rota, json={"texto": "   "}).status_code == 400
    assert api.post("/api/tokens/casos/nao-existe/autorizacao", json={"texto": "x"}).status_code == 404
    assert api.post(rota, json={"texto": "Autorização sintética 1"}).status_code == 200
    fora = criar_caso(cfg, inst, "Disco Fora")
    shutil.rmtree(fora.pasta)
    casos = {c["slug"]: c["autorizacao"] for c in api.get("/api/tokens").json()["casos"]}
    assert casos == {caso.slug: "registrada", fora.slug: "indisponivel"}
    assert api.post(f"/api/tokens/casos/{fora.slug}/autorizacao", json={"texto": "x"}).status_code == 503
    assert len(_auditoria(caso, "caso_configurar")) == 1


# ─── CLI ─────────────────────────────────────────────────────────────────────


def test_cli_admin_editar_pausar_e_trocar_chave(cfg, inst, caso):
    from typer.testing import CliRunner

    from kinsight.cli import app

    _admin(inst)
    roda = CliRunner().invoke
    base = ["usuario", "token"]
    r = roda(app, [*base, "criar", "chefe", "--nome", "x"])
    assert r.exit_code != 0 and "--admin" in r.output
    r = roda(app, [*base, "criar", "chefe", "--nome", "tudo", "--admin"])
    assert r.exit_code == 0, r.output
    chave = r.output.split()[-1]
    assert usuario_do_token(inst, chave)
    r = roda(app, [*base, "editar", "1", "--limitado", "--casos", caso.slug, "--permissoes", "ler,rede"])
    assert r.exit_code == 0, r.output
    assert json.loads(listar_tokens(inst)[0]["permissoes"]) == ["ler", "rede"]
    assert roda(app, [*base, "pausar", "1"]).exit_code == 0 and usuario_do_token(inst, chave) is None
    assert roda(app, [*base, "retomar", "1"]).exit_code == 0 and usuario_do_token(inst, chave)
    r = roda(app, [*base, "trocar-chave", "1"])
    assert r.exit_code == 0 and usuario_do_token(inst, chave) is None and usuario_do_token(inst, r.output.split()[-1])
    r = roda(app, [*base, "listar"], env={"COLUMNS": "200"})
    assert r.exit_code == 0 and "limitado" in r.output
