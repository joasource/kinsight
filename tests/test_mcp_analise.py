"""MCP: o que o analista já decidiu (resumo_analise, listar_fatos, ler_dossie): só o confirmado por padrão."""

from __future__ import annotations

import json

import pytest

from kinsight import entidades as ent
from kinsight.casos import abrir_caso
from kinsight.mcp import analise as fa
from kinsight.mcp.formato import ORIGEM
from tests.test_mcp import _auditoria, _ctx, mcp_ok  # noqa: F401 — fixture

SUGERIDA = "Pessoa Sugerida Zeta"
DESCARTADA = "Pessoa Descartada Eta"
CONFIRMADA = "Pessoa Confirmada Gama"


def _fato(c, chave: str, estado: str, audio_id: int, conversa_id: int, descricao: str, **extra) -> int:
    campos = {
        "tipo": "transacao",
        "valor": "R$ 100",
        "valor_num": 100.0,
        "partes": json.dumps(["Fulano Citado"]),
        "trecho": "trecho citado sintético",
        "trecho_confere": 1,
    } | extra
    return c.execute(
        "INSERT INTO fatos(chave, tipo, descricao, valor, valor_num, partes, conversa_id, audio_id, trecho, "
        "trecho_confere, estado, nota, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            chave, campos["tipo"], descricao, campos["valor"], campos["valor_num"], campos["partes"], conversa_id,
            audio_id, campos["trecho"], campos["trecho_confere"], estado, campos.get("nota"), "2026-01-01T00:00:00Z",
        ),
    ).lastrowid  # fmt: skip


@pytest.fixture
def analisado(mcp_ok):  # noqa: F811
    """O caso do ``rico`` com fatos nos três estados, resoluções de nome nos três estados e um dossiê por revisar."""
    cfg, inst, caso, token = mcp_ok
    c = abrir_caso(caso)
    a1, a2, a3 = [c.execute("SELECT id, conversa_id FROM audios WHERE id = ?", (i,)).fetchone() for i in (1, 2, 3)]
    sug = ent.criar(c, "pessoa", SUGERIDA, usuario="ana")
    desc = ent.criar(c, "pessoa", DESCARTADA, usuario="ana", estado="descartada")
    conf = ent.criar(c, "pessoa", CONFIRMADA, usuario="ana")
    for entidade, mencao, estado in ((sug, "fulano citado", "sugerido"), (desc, "beltrano citado", "confirmado"),
                                     (conf, "sicrano citado", "confirmado")):  # fmt: skip
        c.execute(
            "INSERT INTO resolucoes(entidade_id, mencao_tipo, mencao_norm, conversa_id, origem, estado, criado_em) "
            "VALUES (?, 'pessoa', ?, 0, 'analista', ?, '2026-01-01T00:00:00Z')",
            (entidade, mencao, estado),
        )
    partes = json.dumps(["Fulano Citado", "Beltrano Citado", "Sicrano Citado"])
    ids = {
        "confirmado": _fato(
            c,
            "k1",
            "confirmado",
            a1["id"],
            a1["conversa_id"],
            "Fato confirmado sintético",
            partes=partes,
            nota="nota do fato",
        ),
        "sugerido": _fato(
            c, "k2", "sugerido", a2["id"], a2["conversa_id"], "Fato só sugerido sintético", tipo="bem", trecho_confere=0
        ),
        "descartado": _fato(c, "k3", "descartado", a3["id"], a3["conversa_id"], "Fato descartado sintético"),
    }
    c.commit()
    c.close()
    return cfg, inst, caso, token, ids, a1["conversa_id"]


def test_fatos_so_confirmados_por_padrao_e_sugestoes_rotuladas(analisado):
    cfg, inst, caso, token, ids, _conversa = analisado
    ctx = _ctx(cfg, inst, token)
    padrao = fa.listar_fatos(ctx, caso.slug)
    assert [f["id"] for f in padrao["fatos"]] == [ids["confirmado"]] and padrao["total"] == 1
    f = padrao["fatos"][0]
    assert f["origem"] == ORIGEM["confirmado"] and f["nota_do_analista"] == "nota do fato" and f["trecho"]
    assert padrao["soma_valores_confirmados_reais"] == 100.0
    # só a associação CONFIRMADA e de pessoa ativa vira nome; sugerida e pessoa descartada ficam como citadas
    por_texto = {p["citado_como"]: p for p in f["partes"]}
    assert por_texto["Sicrano Citado"]["pessoa"] == CONFIRMADA
    assert "pessoa" not in por_texto["Fulano Citado"] and "pessoa" not in por_texto["Beltrano Citado"]
    tudo = json.dumps([padrao, fa.listar_fatos(ctx, caso.slug, incluir_sugestoes=True)], ensure_ascii=False)
    assert SUGERIDA not in tudo and DESCARTADA not in tudo
    # com as sugestões: o confirmado primeiro? (ordem do tempo) e cada um com a origem certa; descartado nunca
    todas = fa.listar_fatos(ctx, caso.slug, incluir_sugestoes=True)
    por_id = {x["id"]: x for x in todas["fatos"]}
    assert set(por_id) == {ids["confirmado"], ids["sugerido"]}
    assert por_id[ids["sugerido"]]["origem"] == ORIGEM["ia"] and "trecho" not in por_id[ids["sugerido"]]  # não confere
    assert "Fato descartado" not in json.dumps(todas, ensure_ascii=False)
    # pedir "sugerido" sem autorizar as sugestões é recusado, e descartado não existe como pedido
    with pytest.raises(fa.ErroFerramenta, match="incluir_sugestoes"):
        fa.listar_fatos(ctx, caso.slug, estado="sugerido")
    with pytest.raises(fa.ErroFerramenta, match="estado deve ser"):
        fa.listar_fatos(ctx, caso.slug, estado="descartado")
    assert [x["id"] for x in fa.listar_fatos(ctx, caso.slug, estado="sugerido", incluir_sugestoes=True)["fatos"]] == [
        ids["sugerido"]
    ]


def test_fatos_filtros_paginacao_e_auditoria(analisado):
    cfg, inst, caso, token, _ids, conversa = analisado
    ctx = _ctx(cfg, inst, token)
    assert fa.listar_fatos(ctx, caso.slug, incluir_sugestoes=True, tipo="bem")["total"] == 1
    assert fa.listar_fatos(ctx, caso.slug, incluir_sugestoes=True, busca="sintético")["total"] == 2
    assert fa.listar_fatos(ctx, caso.slug, incluir_sugestoes=True, busca="não existe")["fatos"] == []
    assert fa.listar_fatos(ctx, caso.slug, conversa_id=conversa)["total"] >= 1
    p1 = fa.listar_fatos(ctx, caso.slug, incluir_sugestoes=True, limite=1)
    p2 = fa.listar_fatos(ctx, caso.slug, incluir_sugestoes=True, limite=1, offset=1)
    assert p1["proximo_offset"] == 1 and p2["proximo_offset"] is None and p1["fatos"] != p2["fatos"]
    aud = json.loads(_auditoria(caso, "mcp_listar_fatos")[-1]["detalhes"])
    assert set(aud["itens"]) == {p2["fatos"][0]["item"]}


def _dossie(c, conversa_id: int, revisado: bool, extra_item: int | None = None) -> None:
    secoes = {
        "sintese": [{"texto": "Síntese sintética do dossiê.", "audios": [1, *([extra_item] if extra_item else [])]}],
        "pessoas": [
            {"nome": "Sicrano Citado", "papel": "papel sintético", "audios": [1]},
            {"nome": "Fulano Citado", "papel": "outro papel", "audios": [2]},
        ],
        "cronologia": [{"texto": "Marco sintético.", "audios": [2]}],
        "pontos_atencao": [],
    }
    c.execute(
        "INSERT INTO dossies(conversa_id, conteudo, entrada_hash, gerado_em, revisado_por, revisado_em, nota) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            conversa_id, json.dumps(secoes), "h", "2026-01-01T00:00:00Z", "ana" if revisado else None,
            "2026-01-02T00:00:00Z" if revisado else None, "nota do dossiê" if revisado else None,
        ),
    )  # fmt: skip
    for texto, estado in (("Fio pendente sintético", "pendente"), ("Fio acompanhado sintético", "acompanhar"),
                          ("Fio descartado sintético", "descartado")):  # fmt: skip
        c.execute(
            "INSERT INTO fios(conversa_id, texto, texto_norm, situacao, audio_inicio, estado, atualizado_em) "
            "VALUES (?,?,?,?,?,?,?)",
            (conversa_id, texto, texto, "aberto", 1, estado, "2026-01-01T00:00:00Z"),
        )
    c.commit()


def test_dossie_so_revisado_por_padrao_e_sem_nome_de_pessoa_nao_confirmada(analisado):
    cfg, inst, caso, token, _ids, conversa = analisado
    c = abrir_caso(caso)
    _dossie(c, conversa, revisado=False)
    c.close()
    ctx = _ctx(cfg, inst, token)
    sem = fa.ler_dossie(ctx, caso.slug, conversa)
    assert sem["dossie"] is None and "não revisado" in sem["status"] and "Síntese sintética" not in json.dumps(sem)
    com = fa.ler_dossie(ctx, caso.slug, conversa, incluir_sugestoes=True)
    assert com["origem"] == ORIGEM["ia"] and com["dossie"]["sintese"][0]["texto"].startswith("Síntese")
    assert "desatualizado" in com and com["dossie"]["cronologia"][0]["itens"] == [2]
    pessoas = {p["nome"]: p for p in com["dossie"]["pessoas"]}
    assert pessoas["Sicrano Citado"]["pessoa"] == CONFIRMADA and "pessoa" not in pessoas["Fulano Citado"]
    assert SUGERIDA not in json.dumps(com, ensure_ascii=False)
    # fios: o pendente só com sugestões, o acompanhado sempre que há dossiê, o descartado nunca
    assert {f["texto"] for f in com["fios"]} == {"Fio pendente sintético", "Fio acompanhado sintético"}
    assert com["total_fios"] == 2 and com["proximo_offset_fios"] is None
    pag = fa.ler_dossie(ctx, caso.slug, conversa, incluir_sugestoes=True, limite_fios=1)
    assert len(pag["fios"]) == 1 and pag["total_fios"] == 2 and pag["proximo_offset_fios"] == 1
    pag2 = fa.ler_dossie(ctx, caso.slug, conversa, incluir_sugestoes=True, limite_fios=1, offset_fios=1)
    assert pag2["proximo_offset_fios"] is None and pag2["fios"] != pag["fios"]
    # revisado: sai sem pedir sugestões, com a origem de texto da IA confirmado
    c = abrir_caso(caso)
    c.execute("UPDATE dossies SET revisado_por = 'ana', revisado_em = '2026-01-02T00:00:00Z', nota = 'nota do dossiê'")
    c.commit()
    c.close()
    rev = fa.ler_dossie(ctx, caso.slug, conversa)
    assert rev["origem"] == ORIGEM["ia_revisada"] and rev["nota_do_analista"] == "nota do dossiê"
    assert [f["texto"] for f in rev["fios"]] == ["Fio acompanhado sintético"]
    assert "fatos" in rev and isinstance(rev["fatos"], str)  # remete a listar_fatos, não repete os fatos


def test_dossie_sem_dossie_conversa_inexistente_e_item_de_fonte_fora(analisado):
    cfg, inst, caso, token, _ids, conversa = analisado
    ctx = _ctx(cfg, inst, token)
    assert fa.ler_dossie(ctx, caso.slug, conversa)["dossie"] is None  # ainda sem dossiê
    with pytest.raises(fa.ErroFerramenta, match="não encontrada"):
        fa.ler_dossie(ctx, caso.slug, 99999)
    c = abrir_caso(caso)
    base = c.execute("SELECT conta_id FROM audios WHERE id = 1").fetchone()
    fonte = c.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', 'fora', '/x', '2026-01-01T00:00:00Z')"
    ).lastrowid
    fora = c.execute(
        "INSERT INTO audios (fonte_id, conta_id, conversa_id, tipo, ts_utc, ts_epoch, texto, sha256, path, nome) "
        "VALUES (?, ?, ?, 'texto', '2026-03-01T10:00:00Z', 1772359800, 'x', ?, 'p', 'n')",
        (fonte, base["conta_id"], conversa, f"{999:064x}"),
    ).lastrowid
    _dossie(c, conversa, revisado=True, extra_item=fora)
    c.execute("UPDATE fontes SET fora_em = '2026-01-01T00:00:00Z' WHERE id = ?", (fonte,))
    c.commit()
    c.close()
    r = fa.ler_dossie(ctx, caso.slug, conversa)
    assert r["dossie"]["sintese"][0]["itens"] == [1] and r["itens_de_fonte_fora_do_caso_omitidos"] == 1
    aud = json.loads(_auditoria(caso, "mcp_ler_dossie")[-1]["detalhes"])
    assert fora not in aud["itens"] and 1 in aud["itens"]


def test_resumo_analise_traz_so_contagens_e_nomes_de_marcador(analisado):
    cfg, inst, caso, token, _ids, conversa = analisado
    c = abrir_caso(caso)
    _dossie(c, conversa, revisado=True)
    c.execute("UPDATE marcadores SET comentario = 'comentário do marcador' WHERE nome = 'pix'")
    c.execute("INSERT INTO rede_relacoes(a, b, conteudo, entrada_hash, estado, gerado_em) VALUES "
              "('a', 'b', '{}', 'h', 'sugestao', '2026-01-01T00:00:00Z')")  # fmt: skip
    c.execute(
        "INSERT INTO llm_itens(audio_id, relevancia, categorias, resumo, trechos_ok, texto_hash, atualizado_em) "
        "VALUES (1, 2, '[\"logistica\"]', 'RESUMO SECRETO IA', 0, 'h1', '2026-01-01T00:00:00Z')"
    )
    c.execute("INSERT INTO llm_item_categorias(audio_id, categoria) VALUES (1, 'logistica')")
    c.commit()
    c.close()
    r = fa.resumo_analise(_ctx(cfg, inst, token), caso.slug)
    pix = next(m for m in r["marcadores"] if m["nome"] == "pix")
    assert pix["itens"] >= 1
    assert r["fatos"]["por_estado"]["confirmado"] == 1 and r["fatos"]["por_estado"]["sugerido"] == 1
    assert r["fatos"]["confirmados_por_tipo"] == {"transacao": 1}
    assert r["dossies"]["gerados"] == 1 and r["dossies"]["revisados"] == 1
    assert r["relevancia_dada_pelo_analista"]  # a fixture dá relevância 3 ao item 1
    assert r["triagem_ia"]["analisados"] == 1
    assert r["triagem_ia"]["trechos_divergentes"] == 1
    assert r["triagem_ia"]["pendentes_relevantes"] == 1
    assert r["triagem_ia"]["por_relevancia"] == {"0": 0, "1": 0, "2": 1, "3": 0}
    assert r["triagem_ia"]["por_estado_triagem"]["pendente"] == 1
    assert r["triagem_ia"]["por_categoria"] == [{"chave": "logistica", "itens": 1, "relevancia_alta": 1}]
    assert r["rede"]["relacoes_por_estado"] == {"sugestao": 1}
    # nada do texto da IA: só contagens, nomes de marcador e o comentário que o analista escreveu
    texto = json.dumps(r, ensure_ascii=False)
    assert "Fato confirmado" not in texto and "Síntese sintética" not in texto and SUGERIDA not in texto
    assert "RESUMO SECRETO IA" not in texto
    assert _auditoria(caso, "mcp_resumo_analise")
