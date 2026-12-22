"""Calibração da IA: amostra de referência, rotulagem às cegas, relatório, experimento e glossário (sintético)."""

from __future__ import annotations

import json

import pytest

from kinsight.calibracao_ia import amostra as am
from kinsight.calibracao_ia import experimento as ex
from kinsight.calibracao_ia import glossario as gl
from kinsight.casos import ler_config
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import planejar
from tests.test_llm import Falso


@pytest.fixture
def analisado(banco):
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco))
    return banco


def test_sorteio_por_faixa_sem_herdados_e_com_teste(analisado):
    aid = am.sortear(analisado, 8, semente=7, usuario="ana")
    itens = analisado.execute("SELECT * FROM ref_itens WHERE amostra_id = ? ORDER BY ordem", (aid,)).fetchall()
    # 8 itens analisados de fato (o espelho herda e fica de fora): faixas 3 e 0 completam a cota das vazias.
    assert len(itens) == 8 and [r["ordem"] for r in itens] == list(range(1, 9))
    herdados = {r[0] for r in analisado.execute("SELECT audio_id FROM llm_itens WHERE herdado_de IS NOT NULL")}
    assert not herdados & {r["audio_id"] for r in itens}
    assert {r["rel_ia"] for r in itens} == {0, 3}
    assert all(r["bloco_id"] for r in itens) and {r["parte"] for r in itens} == {"ajuste", "teste"}
    p = json.loads(analisado.execute("SELECT parametros FROM ref_amostras WHERE id = ?", (aid,)).fetchone()[0])
    assert sum(p["populacao"].values()) == analisado.execute("SELECT count(*) FROM llm_itens").fetchone()[0]
    # Mesma semente, mesmo sorteio; itens já sorteados não entram em outra amostra.
    with pytest.raises(ValueError, match="amostras anteriores"):
        am.sortear(analisado, 8, semente=7)


def test_rotulagem_as_cegas_e_revisao(analisado):
    aid = am.sortear(analisado, 8, semente=1)
    it = am.item(analisado, aid)
    assert it["ordem"] == 1 and it["rotulados"] == 0
    texto = json.dumps(it, ensure_ascii=False)
    assert "rel_ia" not in texto and "resumo" not in texto and 'relevancia": null' in texto
    aud = it["item"]["id"]
    am.rotular(analisado, aid, aud, relevancia=2, usuario="ana")
    rev = analisado.execute("SELECT * FROM revisoes WHERE audio_id = ?", (aud,)).fetchone()
    assert rev["relevancia"] == 2 and rev["verificado"] == 1
    assert analisado.execute("SELECT triagem FROM llm_itens WHERE audio_id = ?", (aud,)).fetchone()[0] in (
        "ajustado",
        "confirmado",
    )
    # Próximo pendente avança; "não sei" desfaz a revisão gravada pelo rótulo.
    assert am.item(analisado, aid)["ordem"] == 2
    am.rotular(analisado, aid, aud, relevancia=None, incerto=True, usuario="ana")
    rev = analisado.execute("SELECT * FROM revisoes WHERE audio_id = ?", (aud,)).fetchone()
    assert rev["relevancia"] is None
    assert analisado.execute("SELECT triagem FROM llm_itens WHERE audio_id = ?", (aud,)).fetchone()[0] is None
    # Revisão anterior do analista prevalece: o rótulo não a sobrescreve.
    outro = am.item(analisado, aid, ordem=3)["item"]["id"]
    analisado.execute(
        "INSERT INTO revisoes(audio_id, relevancia, verificado, usuario) VALUES (?, 1, 1, 'bia')", (outro,)
    )
    assert am.rotular(analisado, aid, outro, relevancia=3, usuario="ana") == {"revisao": False}
    assert analisado.execute("SELECT relevancia FROM revisoes WHERE audio_id = ?", (outro,)).fetchone()[0] == 1
    with pytest.raises(ValueError):
        am.rotular(analisado, aid, outro, relevancia=None)


def test_metricas_e_estimativa():
    m = am.metricas([(0, 3), (0, 0), (1, 2), (2, 2), (3, 1), (3, 3)])
    assert m["perdidos"] == 2 and m["perdidos_graves"] == 1 and m["falsos_alarmes"] == 1
    assert m["sensibilidade"] == 0.5 and m["precisao"] == round(2 / 3, 4) and m["exagero_3"] == 1
    e = am.estimativa_caso(
        {"0": 1000, "1": 100, "2": 50, "3": 10}, [(0, 3), (0, 0), (0, 0), (0, 0), (1, 2), (2, 2), (3, 3)]
    )
    # Faixa 0: 1 de 4 relevante → ~250 relevantes escondidos entre os 1000 itens com nota 0.
    assert e["faixas"]["0"]["estimados"] == 250 and e["perdidos"] == 350
    assert e["perdidos_intervalo"][0] < 350 < e["perdidos_intervalo"][1]


def test_relatorio_lista_perdidos_primeiro(analisado):
    aid = am.sortear(analisado, 8, semente=3)
    for r in analisado.execute("SELECT audio_id, rel_ia FROM ref_itens WHERE amostra_id = ?", (aid,)).fetchall():
        am.rotular(analisado, aid, r["audio_id"], relevancia=3 if r["rel_ia"] == 0 else r["rel_ia"])
    rel = am.relatorio(analisado, aid)
    assert rel["rotulados"] == 8 and rel["pendentes"] == 0
    assert rel["partes"]["todas"]["perdidos"] == rel["partes"]["todas"]["n"] - rel["partes"]["todas"]["ia_3"]
    assert rel["erros"] and all(e["rel_ia"] == 0 and e["relevancia"] == 3 for e in rel["erros"])
    assert rel["erros"][0]["texto"]


def test_experimento_refaz_o_mesmo_pedido_sem_tocar_no_caso(analisado):
    aid = am.sortear(analisado, 8, semente=5)
    for r in analisado.execute("SELECT audio_id, rel_ia FROM ref_itens WHERE amostra_id = ?", (aid,)).fetchall():
        am.rotular(analisado, aid, r["audio_id"], relevancia=r["rel_ia"])
    antes = [tuple(r) for r in analisado.execute("SELECT audio_id, relevancia, bloco_id FROM llm_itens")]
    prov = Falso()
    r = ex.executar(analisado, prov, ler_config(analisado), aid, variante="atual")
    assert r["partes"]["todas"]["variante"]["exata"] == 1.0 and r["sem_resposta"] == 0
    assert prov.chamadas and all("## Glossário" not in c for c in prov.chamadas)
    assert [tuple(x) for x in analisado.execute("SELECT audio_id, relevancia, bloco_id FROM llm_itens")] == antes
    # Sem termos confirmados, a variante com glossário não roda.
    with pytest.raises(ValueError, match="glossário"):
        ex.executar(analisado, Falso(), ler_config(analisado), aid, variante="glossario")
    gl.salvar(analisado, termo="parceiro", tipo="codigo", significado="sócio no esquema", usuario="ana")
    prov2 = Falso()
    r2 = ex.executar(analisado, prov2, ler_config(analisado), aid, variante="glossario")
    assert r2["blocos_com_glossario"] >= 1
    assert any("“parceiro” — termo em código: sócio no esquema" in c for c in prov2.chamadas)
    assert len(ex.listar(analisado, aid)) == 2


def test_glossario_so_no_trecho_em_que_aparece():
    termos = [gl.Termo("Galego", "pessoa", "Fulano", ["Galegu"]), gl.Termo("a encomenda", "codigo", "dinheiro")]
    base = "## Conversa\nx\n\n## Itens\n[ref 1] 2024 · mensagem: manda pro galegu hoje"
    com = gl.com_glossario(base, termos)
    assert "“Galego” (também escrito: “Galegu”) — pessoa: Fulano" in com and "encomenda" not in com
    assert com.index("## Glossário") < com.index("## Itens")
    assert gl.com_glossario("## Itens\n[ref 1] nada a ver", termos) == "## Itens\n[ref 1] nada a ver"
    assert ex.sem_glossario(com) == base


def test_glossario_cadastro_e_pessoas(analisado):
    with pytest.raises(ValueError, match="significa"):
        gl.salvar(analisado, termo="Tonhão", tipo="pessoa", estado="confirmado")
    t = gl.salvar(analisado, termo="Tonhão", tipo="pessoa", significado="motorista", variantes=["Tonhao", "Tonhãu"])
    assert t["estado"] == "confirmado" and t["variantes"] == ["Tonhãu"]  # "Tonhao" é a mesma grafia sem acento
    with pytest.raises(ValueError, match="já está"):
        gl.salvar(analisado, termo="tonhau", tipo="pessoa", significado="x")
    from kinsight.db import now_iso

    eid = analisado.execute(
        "INSERT INTO entidades(tipo, nome, alvo, origem, criado_em, atualizado_em) "
        "VALUES ('pessoa', 'Ciclano Teste', 1, 'analista', ?, ?)",
        (now_iso(), now_iso()),
    ).lastrowid
    analisado.execute(
        "INSERT INTO entidade_ids(entidade_id, tipo, valor, valor_norm, origem) "
        "VALUES (?, 'apelido', 'Bigode', 'bigode', 'analista')",
        (eid,),
    )
    termos = gl.carregar(analisado)
    assert [t.termo for t in termos] == ["Tonhão", "Bigode"]
    assert termos[1].significado == "pode ser Ciclano Teste (investigado)"
    gl.salvar(analisado, termo_id=t["id"], entidade_id=eid)
    assert gl.carregar(analisado)[0].significado == "Ciclano Teste (investigado); motorista"
    assert gl.assinatura(termos) and gl.assinatura([]) is None


def test_levantamento_por_mencoes_agrupa_grafias(analisado):
    agora = "2024-01-01T00:00:00Z"
    ids = [r[0] for r in analisado.execute("SELECT id FROM audios LIMIT 6")]
    for i, valor in zip(ids, ["Galego", "Galego", "Galegu", "Galego", "Zé", "Zé"], strict=True):
        analisado.execute(
            "INSERT INTO mencoes(audio_id, tipo, valor, valor_norm) VALUES (?, 'pessoa', ?, ?)",
            (i, valor, gl.normalizar(valor)),
        )
    analisado.commit()
    assert gl.levantar_mencoes(analisado) == 1
    s = gl.listar(analisado, "sugerido")
    assert len(s) == 1 and s[0]["termo"] == "Galego" and s[0]["variantes"] == ["Galegu"] and s[0]["ocorrencias"] == 4
    assert gl.exemplos(analisado, s[0]["id"])
    assert gl.levantar_mencoes(analisado) == 0  # já sugerido
    assert agora


class FalsoGlossario(Falso):
    def _gerar(self, mensagens, schema, nome_schema, **kw):
        from kinsight.llm.provedores import Resposta

        if nome_schema != "glossario":
            return super()._gerar(mensagens, schema, nome_schema, **kw)
        self.chamadas.append(mensagens[-1]["content"])
        dados = {
            "termos": [
                {
                    "termo": "encomenda",
                    "variantes": ["encomeda"],
                    "tipo": "codigo",
                    "significado": "droga",
                    "refs": [1],
                    "justificativa": "entrega combinada",
                },
                {
                    "termo": "inventado",
                    "variantes": [],
                    "tipo": "giria",
                    "significado": "x",
                    "refs": [1],
                    "justificativa": "não está no texto",
                },
            ]
        }
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=10, modelo="falso")


def test_levantamento_pela_ia_descarta_o_que_nao_esta_no_texto(analisado):
    r = gl.levantar_ia(analisado, FalsoGlossario(), ler_config(analisado))
    assert r["novos"] == 1 and r["chamadas"] >= 1
    s = gl.listar(analisado, "sugerido")
    assert [x["termo"] for x in s] == ["encomenda"] and s[0]["significado"] == "droga"
    assert s[0]["variantes"] == []  # "encomeda" não aparece em nenhum texto lido
    # Pedido idêntico: reaproveitado.
    r2 = gl.levantar_ia(analisado, FalsoGlossario(), ler_config(analisado))
    assert r2["chamadas"] == 0 and r2["novos"] == 0


def test_analise_com_glossario_ligado_refaz_so_conversas_com_termos(analisado):
    cc = ler_config(analisado)
    gl.salvar(analisado, termo="galpão", tipo="lugar", significado="depósito da organização")
    # Desligado: nada muda, tudo reaproveitado.
    p0 = Falso()
    s0 = Analisador(analisado, p0, cc).executar(planejar(analisado))
    assert p0.chamadas == [] and s0.blocos_cache == s0.blocos
    ligado = cc.model_copy(update={"glossario_na_analise": True})
    p1 = Falso()
    an = Analisador(analisado, p1, ligado)
    s1 = an.executar(planejar(analisado))
    assert len(p1.chamadas) == 1 and "“galpão” — lugar: depósito da organização" in p1.chamadas[0]
    assert s1.blocos_cache == s1.blocos - 1
    hashes = {r[0] for r in analisado.execute("SELECT contexto_hash FROM analises")}
    assert len(hashes) == 2


def test_api_calibracao(analisado, cfg, inst, caso):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario
    from tests.usuarios import usuario

    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "leitor", caso, "leitura")
    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})

        def entrar(u):
            assert c.post("/api/auth/login", json={"login": u, "senha": "senha-forte-123"}).status_code == 200

        entrar("leitor")
        assert c.post("/api/calibracao/amostras", json={"n": 8}).status_code == 403
        entrar("admin")
        a = c.post("/api/calibracao/amostras", json={"n": 8}).json()
        assert a["itens"] == 8 and a["rotulados"] == 0
        it = c.get(f"/api/calibracao/amostras/{a['id']}/item").json()
        assert "rel_ia" not in it and it["item"]["texto"] and "antes" in it
        r = c.put(f"/api/calibracao/amostras/{a['id']}/itens/{it['item']['id']}", json={"relevancia": 2})
        assert r.status_code == 200 and r.json() == {"revisao": True}
        assert c.put(f"/api/calibracao/amostras/{a['id']}/itens/{it['item']['id']}", json={}).status_code == 400
        rel = c.get(f"/api/calibracao/amostras/{a['id']}/relatorio").json()
        assert rel["rotulados"] == 1 and rel["pendentes"] == 7
        assert c.get(f"/api/calibracao/itens/{it['item']['id']}/vizinhos").status_code == 200
        t = c.post(
            "/api/calibracao/glossario", json={"termo": "galpão", "tipo": "lugar", "significado": "depósito"}
        ).json()
        assert t["estado"] == "confirmado"
        assert c.put(f"/api/calibracao/glossario/{t['id']}", json={"estado": "ignorado"}).json()["estado"] == "ignorado"
        g = c.get("/api/calibracao/glossario").json()
        assert g["contagem"] == {"ignorado": 1} and g["na_analise"] is False
        assert c.delete(f"/api/calibracao/glossario/{t['id']}").status_code == 200
        assert c.delete(f"/api/calibracao/amostras/{a['id']}").status_code == 200
        acoes = {r[0] for r in analisado.execute("SELECT acao FROM auditoria")}
        assert {"calibracao_amostra", "calibracao_rotulo", "glossario_criar", "calibracao_amostra_apagar"} <= acoes


def test_contrato_experimento_glossario_e_blocos(analisado, cfg, inst, caso, monkeypatch):
    """Rotas que os outros testes não exercitam: experimento com itens que mudaram, exemplos do glossário,
    bloco da análise, memória da conversa e teste do perfil (o modelo de resposta valida em modo estrito)."""
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.api.routes import llm as rotas_llm
    from kinsight.auth import criar_usuario

    aid = am.sortear(analisado, 8, semente=5)
    for r in analisado.execute("SELECT audio_id, rel_ia FROM ref_itens WHERE amostra_id = ?", (aid,)).fetchall():
        am.rotular(analisado, aid, r["audio_id"], relevancia=r["rel_ia"])
    # Nota do sorteio diferente da que a IA dá agora: o item aparece entre os que mudaram.
    analisado.execute("UPDATE ref_itens SET rel_ia = 3 - rel_ia WHERE amostra_id = ? AND ordem = 1", (aid,))
    analisado.commit()
    ex.executar(analisado, Falso(), ler_config(analisado), aid, variante="atual")
    t = gl.salvar(analisado, termo="parceiro", tipo="codigo", significado="sócio no esquema", usuario="ana")
    ids = [r[0] for r in analisado.execute("SELECT id FROM audios ORDER BY id LIMIT 2")]
    analisado.execute("UPDATE glossario SET exemplos = ? WHERE id = ?", (json.dumps(ids), t["id"]))
    analisado.commit()
    monkeypatch.setattr(rotas_llm, "criar_provedor", lambda nome, perfil: Falso())

    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        exps = c.get("/api/calibracao/experimentos", params={"amostra": aid}).json()
        assert len(exps) == 1 and exps[0]["resultado"]["blocos"] >= 1
        e = c.get(f"/api/calibracao/experimentos/{exps[0]['id']}").json()
        assert e["atual"]["mudaram"] and e["atual"]["mudaram"][0]["texto"]
        assert e["atual"]["mudaram"][0]["conversa_id"] is not None
        exemplos = c.get(f"/api/calibracao/glossario/{t['id']}/exemplos").json()
        assert [x["audio_id"] for x in exemplos] == ids
        bloco = analisado.execute("SELECT id, conversa_id FROM analise_blocos ORDER BY id LIMIT 1").fetchone()
        b = c.get(f"/api/llm/blocos/{bloco['id']}").json()
        assert b["pedido"] and b["resposta"]["itens"] is not None
        mem = c.get(f"/api/llm/conversas/{bloco['conversa_id']}/memoria").json()
        assert mem["memoria"]["fios_abertos"] == ["acompanhar pix"]
        perfil = next(iter(cfg.llm.perfis))
        teste = c.post(f"/api/llm/perfis/{perfil}/testar").json()
        assert teste["ok"] is True and teste["refs"] == [1, 2] and teste["modelo"] == "falso"

    # Experimento e glossário como tarefa: o resultado confere com o modelo da operação (modo estrito).
    from kinsight import tarefas
    from kinsight.tarefas.operacoes import calibracao as op_calibracao

    monkeypatch.setattr(op_calibracao, "provedor_da_analise", lambda p, c: FalsoGlossario())
    for op, parametros in [
        ("experimento_calibracao", {"amostra": aid}),
        ("levantar_glossario", {"ia": True}),
        ("levantar_glossario", {"ia": False}),
    ]:
        t = tarefas.criar(inst, caso, analisado, op, parametros, usuario="admin", origem="cli")
        r = tarefas.executar(cfg, t["id"])
        assert r["estado"] == "concluida", (op, r["erro"])


def test_vizinhos_com_anexos_citacao_ligacao_e_paginacao(analisado):
    """Contexto completo da rotulagem: anexos nos vizinhos, de_titular, figurinha, citação,
    ligação, flags tem_mais_antes/tem_mais_depois e nenhuma chave de nota/resumo da IA."""
    conv_id = analisado.execute("SELECT conversa_id FROM audios WHERE conversa_id IS NOT NULL LIMIT 1").fetchone()[0]
    fonte_id = analisado.execute("SELECT fonte_id FROM audios WHERE conversa_id = ? LIMIT 1", (conv_id,)).fetchone()[0]
    base_ts = 1_700_000_000
    # Insere 5 itens na conversa em sequência controlada: mensagem, figurinha, imagem c/ anexo, ligação e resposta.
    analisado.execute(
        "INSERT INTO audios(fonte_id, conversa_id, nome, tipo, texto, ts_epoch, ts_local, de_titular, deleted) "
        "VALUES (?, ?, 'msg1.txt', 'texto', 'oi primeira', ?, '2024-01-01 10:00:00', 1, 1)",
        (fonte_id, conv_id, base_ts),
    )
    id_msg = analisado.execute("SELECT last_insert_rowid()").fetchone()[0]
    analisado.execute(
        "INSERT INTO audios(fonte_id, conversa_id, nome, tipo, ts_epoch, ts_local, de_titular) "
        "VALUES (?, ?, 'fig.webp', 'figurinha', ?, '2024-01-01 10:01:00', 0)",
        (fonte_id, conv_id, base_ts + 60),
    )
    id_fig = analisado.execute("SELECT last_insert_rowid()").fetchone()[0]
    analisado.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, mime, nome, tamanho, arquivo_local) "
        "VALUES (?, 0, 'figurinha', 'image/webp', 'fig.webp', 1234, 'fig.webp')",
        (id_fig,),
    )
    det_lig = json.dumps({"direcao": "Incoming", "situacao": "Missed", "duracao": "00:00:00"})
    analisado.execute(
        "INSERT INTO audios(fonte_id, conversa_id, nome, tipo, detalhes, ts_epoch, ts_local, de_titular) "
        "VALUES (?, ?, 'lig.call', 'ligacao', ?, ?, '2024-01-01 10:02:00', 0)",
        (fonte_id, conv_id, det_lig, base_ts + 120),
    )
    id_lig = analisado.execute("SELECT last_insert_rowid()").fetchone()[0]
    analisado.execute(
        "INSERT INTO audios(fonte_id, conversa_id, nome, tipo, texto, resposta_id, ts_epoch, ts_local, de_titular) "
        "VALUES (?, ?, 'resp.txt', 'texto', 'respondendo agora', ?, ?, '2024-01-01 10:03:00', 1)",
        (fonte_id, conv_id, id_msg, base_ts + 180),
    )
    id_resp = analisado.execute("SELECT last_insert_rowid()").fetchone()[0]
    analisado.commit()

    # Ao pedir só 1 antes do id_resp, tem_mais_antes é True e o vizinho anterior é a ligação com detalhes.
    v1 = am.vizinhos(analisado, id_resp, antes=1, depois=0)
    assert v1["tem_mais_antes"] is True and v1["tem_mais_depois"] is False
    assert len(v1["antes"]) == 1 and v1["antes"][0]["id"] == id_lig
    assert v1["antes"][0]["ligacao"]["situacao"] == "Missed"

    # Pedindo 10 antes do id_resp, figurinha aparece com anexo completo e mensagem apagada vem marcada.
    v2 = am.vizinhos(analisado, id_resp, antes=10, depois=0)
    por_id = {x["id"]: x for x in v2["antes"]}
    assert id_fig in por_id and por_id[id_fig]["anexos"][0]["nome"] == "fig.webp"
    assert por_id[id_fig]["anexos"][0]["tamanho"] == 1234 and por_id[id_fig]["anexos"][0]["tem_arquivo"] is True
    assert por_id[id_msg]["de_titular"] is True and por_id[id_msg]["apagada"] is True

    # Descrição do id_resp inclui citação apontando para id_msg.
    row_resp = analisado.execute(f"SELECT {am._COLS} FROM audios a WHERE a.id = ?", (id_resp,)).fetchone()
    d_resp = am._descrever(analisado, [row_resp], com_anexos=True)[id_resp]
    assert d_resp["citado"] and d_resp["citado"]["id"] == id_msg and d_resp["citado"]["texto"] == "oi primeira"
    texto_json = json.dumps(v2, ensure_ascii=False)
    assert "rel_ia" not in texto_json and "resumo" not in texto_json
