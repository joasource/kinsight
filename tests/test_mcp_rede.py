"""MCP: rede de vínculos (rede_vinculos e rede_caminho) sobre o caso sintético de dois aparelhos."""

from __future__ import annotations

import json

import pytest

from kinsight import entidades as ent
from kinsight import rede as rd
from kinsight.auth import criar_token
from kinsight.mcp import rede as fr
from kinsight.mcp.barreira import Recusa
from kinsight.mcp.formato import ORIGEM
from tests.test_mcp import _auditoria, _autorizar, _config, _ctx
from tests.test_rede import C, G, T, dois  # noqa: F401 — fixture
from tests.ufdr_sintetico import CONTATO, TERCEIRO, TITULAR
from tests.usuarios import usuario

TERCEIRO_NO = f"t:{rd.chave_tel(TERCEIRO)}"
SUGERIDA = "Pessoa Sugerida Zeta"


@pytest.fixture
def mcp_rede(dois, cfg, inst, caso):  # noqa: F811
    _config(cfg, habilitado=True, allow_remote=True)
    _autorizar(caso)
    usuario(inst, "leitor", caso, "leitura")
    _, token = criar_token(inst, "leitor", "teste")
    return cfg, inst, caso, token, dois


def _sugerir_nome_do_contato(conn) -> None:
    """Pessoa só SUGERIDA com o telefone do contato: a rede a guarda como dica de nome em ``sugestao``."""
    ent.criar(conn, "pessoa", SUGERIDA, usuario="ana", estado="sugerida", ids=[("telefone", CONTATO)])
    conn.commit()


def _relacao(conn, a: str, b: str, estado: str, texto: str, item: int, nota: str | None = None) -> None:
    a, b = sorted((a, b))
    conteudo = {
        "sintese": [{"texto": texto, "itens": [item]}],
        "natureza": [{"tipo": "comercial", "texto": f"{texto} (natureza)", "itens": [item]}],
        "periodo": "01/2026",
    }
    conn.execute(
        "INSERT INTO rede_relacoes(a, b, conteudo, entrada_hash, estado, nota, gerado_em) VALUES (?,?,?,?,?,?,?)",
        (a, b, json.dumps(conteudo), "h", estado, nota, "2026-01-01T00:00:00Z"),
    )
    conn.commit()


def _um_item(conn) -> int:
    return conn.execute("SELECT id FROM audios WHERE tipo != 'sistema' ORDER BY id LIMIT 1").fetchone()[0]


def test_vinculos_traz_vizinhos_com_camada_sentido_e_provas_que_existem(mcp_rede):
    cfg, inst, caso, token, conn = mcp_rede
    ctx = _ctx(cfg, inst, token)
    r = fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR)
    assert r["pessoa"]["no"] == T and r["pessoa"]["titular"] is True
    por_no = {v["no"]: v for v in r["vizinhos"]}
    direta = next(x for x in por_no[C]["ligacoes"] if x["camada"] == "direta")
    assert direta["n"] > 0 and direta["origem"] == ORIGEM["observado"]
    assert direta["enviadas_por_ele"] + direta["recebidas"] == direta["n"] and direta["ligacoes"]["total"] == 2
    ids = [p["id"] for p in direta["provas"]]
    assert 0 < len(ids) <= 3
    existentes = {x[0] for x in conn.execute("SELECT id FROM audios")}
    assert set(ids) <= existentes
    # o grupo é vizinho pela camada "grupo"; a camada padrão não traz "mesmo arquivo" nem IA
    assert any(x["camada"] == "grupo" for x in por_no[rd_grupo(r)]["ligacoes"])
    assert not {"conteudo", "circulacao", "citacao", "fato", "citou", "pix"} & set(r["camadas"])
    # o campo sugestao dos nós nunca sai
    assert "sugestao" not in json.dumps(r)


def rd_grupo(r) -> str:
    return next(v["no"] for v in r["vizinhos"] if v["tipo"] == "grupo")


def test_pessoa_so_sugerida_nunca_aparece_em_vinculos_nem_em_caminho(mcp_rede):
    cfg, inst, caso, token, conn = mcp_rede
    _sugerir_nome_do_contato(conn)
    ctx = _ctx(cfg, inst, token)
    for incluir in (False, True):
        v = fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, incluir_sugestoes=incluir)
        c = fr.rede_caminho(ctx, caso.slug, de_telefone=TITULAR, ate_telefone=CONTATO, incluir_sugestoes=incluir)
        assert SUGERIDA not in json.dumps(v, ensure_ascii=False) + json.dumps(c, ensure_ascii=False)
    # com o contato como pessoa CONFIRMADA o nome já pode sair (é do analista)
    ent.criar(conn, "pessoa", "Pessoa Confirmada Beta", usuario="ana", ids=[("telefone", TERCEIRO)])
    conn.commit()
    v = fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, camadas=["membro", "grupo"])
    assert v["total_vizinhos"] >= 1


def test_relacao_e_papel_so_confirmados_por_padrao_e_rotulados(mcp_rede):
    cfg, inst, caso, token, conn = mcp_rede
    item = _um_item(conn)
    _relacao(conn, T, C, "confirmado", "Texto confirmado sintético", item, nota="nota da analista")
    _relacao(conn, T, G, "sugestao", "Texto só sugerido sintético", item)
    _relacao(conn, T, TERCEIRO_NO, "descartado", "Texto descartado sintético", item)
    conn.execute(
        "INSERT INTO rede_papeis(no, conteudo, entrada_hash, estado, gerado_em) VALUES (?,?,?,?,?)",
        (
            C,
            json.dumps(
                {
                    "candidatos": [
                        {
                            "papel": "fornecedor",
                            "confianca": "media",
                            "justificativa": "Papel sintético.",
                            "evidencias": [1],
                            "detalhe": "",
                            "contradiz": "",
                        }
                    ],
                    "evidencias": {"1": {"tipo": "mensagem", "texto": "x", "itens": [item]}},
                }
            ),
            "h",
            "sugestao",
            "2026-01-01T00:00:00Z",
        ),
    )
    conn.execute(
        "INSERT INTO rede_intermediarios(no, rotulo, estado, nota, revisado_em) VALUES (?,?,?,?,?)",
        (T, "x", "confirmado", "intermediário sintético", "2026-01-01T00:00:00Z"),
    )
    conn.commit()
    ctx = _ctx(cfg, inst, token)
    padrao = fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR)
    textos = json.dumps(padrao, ensure_ascii=False)
    assert "Texto confirmado sintético" in textos and "nota da analista" in textos
    assert "Texto só sugerido" not in textos and "Texto descartado" not in textos
    [rel] = padrao["relacoes"]
    assert rel["origem"] == ORIGEM["ia_revisada"] and rel["com"]["no"] == C and rel["natureza"][0]["tipo"]
    assert padrao["intermediario_confirmado"] == {"nota_do_analista": "intermediário sintético"} and not padrao["papel"]
    # o papel do contato era só sugestão
    assert fr.rede_vinculos(ctx, caso.slug, telefone=CONTATO)["papel"] is None
    todas = fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, incluir_sugestoes=True)
    assert {x["origem"] for x in todas["relacoes"]} == {ORIGEM["ia_revisada"], ORIGEM["ia"]}
    assert "Texto descartado" not in json.dumps(todas, ensure_ascii=False)
    papel = fr.rede_vinculos(ctx, caso.slug, telefone=CONTATO, incluir_sugestoes=True)["papel"]
    assert papel["origem"] == ORIGEM["ia"] and papel["candidatos"][0]["itens"] == [item]


def test_camadas_da_ia_exigem_incluir_sugestoes_e_valores_invalidos_sao_recusados(mcp_rede):
    cfg, inst, caso, token, _conn = mcp_rede
    ctx = _ctx(cfg, inst, token)
    with pytest.raises(fr.ErroFerramenta, match="incluir_sugestoes"):
        fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, camadas=["direta", "fato"])
    with pytest.raises(fr.ErroFerramenta, match="desconhecida"):
        fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, camadas=["inventada"])
    assert (
        "fato"
        in fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, camadas=["fato"], incluir_sugestoes=True)["camadas"]
    )
    with pytest.raises(fr.ErroFerramenta, match="exatamente um"):
        fr.rede_vinculos(ctx, caso.slug)
    with pytest.raises(fr.ErroFerramenta, match="exatamente um"):
        fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, no=T)
    with pytest.raises(fr.ErroFerramenta, match="não está na rede"):
        fr.rede_vinculos(ctx, caso.slug, telefone="5511988887777")
    with pytest.raises(fr.ErroFerramenta, match="não está na rede"):
        fr.rede_vinculos(ctx, caso.slug, entidade_id=99999)
    with pytest.raises(fr.ErroFerramenta, match="não está na rede"):
        fr.rede_vinculos(ctx, caso.slug, no="n:alguem")  # nó citado pela IA só com incluir_sugestoes


def test_vinculos_por_entidade_confirmada_pagina_e_e_deterministico(mcp_rede):
    cfg, inst, caso, token, conn = mcp_rede
    eid = ent.criar(conn, "pessoa", "Pessoa Confirmada Alfa", usuario="ana", ids=[("telefone", CONTATO)])
    conn.commit()
    ctx = _ctx(cfg, inst, token)
    r = fr.rede_vinculos(ctx, caso.slug, entidade_id=eid)
    assert r["pessoa"]["pessoa_confirmada"] is True and r["pessoa"]["rotulo"] == "Pessoa Confirmada Alfa"
    assert r["pessoa"]["no"] == f"e:{eid}"
    # paginação: uma por página, sem repetir; duas chamadas iguais dão o mesmo resultado
    todos = fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, provas=0)
    assert todos["total_vizinhos"] >= 2
    vistos = []
    off = 0
    while off is not None:
        p = fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, provas=0, limite=1, offset=off)
        vistos += [v["no"] for v in p["vizinhos"]]
        off = p["proximo_offset"]
    assert vistos == [v["no"] for v in todos["vizinhos"]]
    assert fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR, provas=0) == todos


def test_caminho_entre_duas_pessoas_com_prova_e_sem_caminho(mcp_rede):
    cfg, inst, caso, token, _conn = mcp_rede
    ctx = _ctx(cfg, inst, token)
    r = fr.rede_caminho(ctx, caso.slug, de_telefone=TITULAR, ate_telefone=CONTATO)
    assert r["de"]["no"] == T and r["para"]["no"] == C and r["caminhos"]
    c = r["caminhos"][0]
    assert c["passos"] == 1 and [n["no"] for n in c["nos"]] == [T, C]
    lig = next(x for x in c["ligacoes"][0]["ligacoes"] if x["camada"] == "direta")
    assert lig["origem"] == ORIGEM["observado"] and lig["provas"] and "id" in lig["provas"][0]
    # o terceiro fala com o contato, não com o titular: dois passos, passando pelo contato
    via_contato = fr.rede_caminho(ctx, caso.slug, de_telefone=TITULAR, ate_telefone=TERCEIRO)
    assert [n["no"] for n in via_contato["caminhos"][0]["nos"]] == [T, C, TERCEIRO_NO]
    # quem só é membro calado do grupo: pelas camadas padrão de conversa não há caminho
    calado = "t:552766666666"
    sem = fr.rede_caminho(ctx, caso.slug, de_telefone=TITULAR, ate_no=calado)
    assert sem["caminhos"] == [] and "sem_caminho" in sem
    com_membro = fr.rede_caminho(ctx, caso.slug, de_telefone=TITULAR, ate_no=calado, camadas=["grupo", "membro"])
    assert com_membro["caminhos"] and com_membro["caminhos"][0]["passos"] == 2
    with pytest.raises(fr.ErroFerramenta, match="diferentes"):
        fr.rede_caminho(ctx, caso.slug, de_telefone=TITULAR, ate_telefone=TITULAR)


def test_auditoria_registra_as_provas_e_a_barreira_vale(mcp_rede):
    cfg, inst, caso, token, _conn = mcp_rede
    ctx = _ctx(cfg, inst, token)
    r = fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR)
    saidas = {p["id"] for v in r["vizinhos"] for lig in v["ligacoes"] for p in lig.get("provas", [])}
    aud = json.loads(_auditoria(caso, "mcp_rede_vinculos")[-1]["detalhes"])
    assert saidas and saidas <= set(aud["itens"]) and aud["parametros"]["telefone"] == TITULAR
    fr.rede_caminho(ctx, caso.slug, de_telefone=TITULAR, ate_telefone=CONTATO)
    assert _auditoria(caso, "mcp_rede_caminho")
    _autorizar(caso, None)  # sem a autorização para LLM externo a rede não sai
    with pytest.raises(Recusa):
        fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR)


def test_rede_fica_no_cache_entre_chamadas_e_uma_gravacao_de_fora_a_invalida(mcp_rede, monkeypatch):
    """A auditoria de cada chamada grava no caso: sem reancorar, toda chamada remontaria a rede."""
    from kinsight.rede import montagem

    cfg, inst, caso, token, conn = mcp_rede
    ctx = _ctx(cfg, inst, token)
    montagem._cache.clear()
    montadas = []
    construir = montagem._construir
    monkeypatch.setattr(montagem, "_construir", lambda *a, **k: montadas.append(1) or construir(*a, **k))
    fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR)
    fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR)
    assert len(montadas) == 1  # a segunda saiu do cache, mesmo com a auditoria da primeira no meio
    conn.execute("UPDATE audios SET texto = texto || ' ' WHERE id = ?", (_um_item(conn),))
    conn.commit()  # outra conexão confirmou uma gravação: a rede pode ter mudado
    fr.rede_vinculos(ctx, caso.slug, telefone=TITULAR)
    assert len(montadas) == 2
