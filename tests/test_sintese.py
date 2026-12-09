"""Síntese (Etapa 3c): fios, fatos, dossiês, temas e API, com IA simulada (dados sintéticos)."""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from kinsight import semantica
from kinsight import sintese as st
from kinsight.auth import criar_usuario
from kinsight.casos import ler_config
from kinsight.config import Embeddings, PerfilLLM
from kinsight.db import now_iso
from kinsight.entidades.resolucao import ConsultaIA
from kinsight.llm.provedores import ErroDefinitivo, Provedor, Resposta
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import planejar
from kinsight.sintese import dossie, fatos, fios, temas
from kinsight.sintese.base import MARGEM_JANELA, conversas_com_material, limite_pedido, material, tokens_pedido
from tests.test_llm import Falso as TriagemFalsa
from tests.test_semantica import Falso as EmbeddingsFalso

INEXISTENTE = 999999


class IAFalsa(Provedor):
    """Fatos: um por áudio (citação literal) + um com áudio inexistente. Dossiê: cita áudio válido e inválido."""

    def __init__(self, sufixo: str = ""):
        super().__init__("falso", PerfilLLM(tipo="openai_compat", base_url="http://127.0.0.1:1", modelo="falso"))
        self.pedidos: list[str] = []
        self.sufixo = sufixo

    def _gerar(self, mensagens, schema, nome_schema, **_):
        user = mensagens[-1]["content"]
        self.pedidos.append(nome_schema)
        if nome_schema == "fatos":
            linhas = re.findall(r"\[ref (\d+)\] .*? · relevância \d: (.*)", user)
            dados = {
                "fatos": [
                    {
                        "tipo": "transacao",
                        "descricao": f"Pagamento combinado{self.sufixo}",
                        "quando": "amanhã",
                        "valor": "R$ 2.500,00",
                        "partes": ["Beto"],
                        "ref": int(a),
                        "trecho": t[:10],
                    }
                    for a, t in linhas
                ]
                + [
                    {
                        "tipo": "evento",
                        "descricao": "Fato sem fonte",
                        "quando": "",
                        "valor": "",
                        "partes": [],
                        "ref": INEXISTENTE,
                        "trecho": "x",
                    }
                ]
            }
        elif nome_schema == "dossie":
            ids = list(dict.fromkeys(int(x) for x in re.findall(r"ref (\d+)", user)))
            dados = {
                "sintese": [
                    {"texto": "A conversa trata de pagamentos.", "refs": [ids[0], INEXISTENTE]},
                    {"texto": "Afirmação sem apoio.", "refs": [INEXISTENTE]},
                ],
                "pessoas": [{"nome": "Beto", "papel": "recebe pagamentos", "refs": ids[:1]}],
                "cronologia": [{"texto": f"Evento {a}", "refs": [a]} for a in reversed(ids)],
                "pontos_atencao": [{"texto": "Identificar o Beto.", "refs": ids[:1]}],
            }
        else:
            dados = {"nome": "Pagamentos via Pix", "descricao": "Áudios sobre pagamentos."}
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=5, modelo="falso")


@pytest.fixture
def analisado(banco):
    Analisador(banco, TriagemFalsa(), ler_config(banco)).executar(planejar(banco))
    semantica.indexar(banco, EmbeddingsFalso(), Embeddings())
    return banco


def _conversa_de(conn, texto: str) -> int:
    return conn.execute("SELECT conversa_id FROM audios WHERE transcricao = ?", (texto,)).fetchone()[0]


def test_valor_em_reais():
    assert fatos.valor_em_reais("R$ 2.500,00") == 2500
    assert fatos.valor_em_reais("15 mil") == 15000
    assert fatos.valor_em_reais("1,5 milhão") == 1_500_000
    assert fatos.valor_em_reais("50k") == 50000
    assert fatos.valor_em_reais("US$ 300") is None
    assert fatos.valor_em_reais("uns trocados") is None


def test_fios_acompanha_redacao_e_encerramento(banco):
    cid = _conversa_de(banco, "Vou entregar a encomenda amanhã")
    audios = [r[0] for r in banco.execute("SELECT id FROM audios WHERE conversa_id = ? ORDER BY ts_epoch", (cid,))]
    an = banco.execute(
        "INSERT INTO analises(iniciado_em, estado, perfil, provedor, modelo, prompt_versao) VALUES (?,?,?,?,?,?)",
        (now_iso(), "concluida", "p", "ollama", "m", "2.2"),
    ).lastrowid
    memorias = [
        ["Pagamento de 10 mil combinado para sexta", "Identificar quem é o Beto"],
        ["Pagamento de 10 mil combinado para sexta-feira", "Identificar quem é o Beto"],
        ["Identificar quem é o Beto"],
    ]
    ultimo = None
    for seq, fs in enumerate(memorias):
        ultimo = banco.execute(
            "INSERT INTO analise_blocos(analise_id, conversa_id, seq, audio_ids, entrada_hash, memoria, estado, "
            "criado_em) VALUES (?,?,?,?,?,?,?,?)",
            (
                an,
                cid,
                seq,
                json.dumps([audios[min(seq, len(audios) - 1)]]),
                f"h{seq}",
                json.dumps({"resumo": "", "pessoas": [], "fios_abertos": fs}),
                "ok",
                now_iso(),
            ),
        ).lastrowid
    banco.execute(
        "INSERT INTO memorias_conversa(conversa_id, bloco_id, memoria, atualizado_em) VALUES (?,?,?,?)",
        (cid, ultimo, "{}", now_iso()),
    )
    h = fios.historico(banco, cid)
    assert [(f["texto"], f["situacao"]) for f in h] == [
        ("Pagamento de 10 mil combinado para sexta-feira", "encerrado"),
        ("Identificar quem é o Beto", "aberto"),
    ]
    assert h[0]["audio_inicio"] == audios[0] and h[0]["audio_fim"] == audios[1]

    assert fios.consolidar(banco, [cid]) == {"conversas": 1, "fios": 2, "abertos": 1}
    fid = banco.execute("SELECT id FROM fios WHERE situacao = 'aberto'").fetchone()[0]
    st.decidir_fio(banco, fid, "acompanhar", "Pedir quebra de sigilo", usuario="ana")
    fios.consolidar(banco, [cid])  # refazer mantém a decisão do analista
    assert tuple(banco.execute("SELECT estado, nota FROM fios WHERE id = ?", (fid,)).fetchone()) == (
        "acompanhar",
        "Pedir quebra de sigilo",
    )
    assert banco.execute("SELECT count(*) FROM auditoria WHERE acao = 'fio_decisao'").fetchone()[0] == 1


def test_fatos_referencias_e_decisoes(analisado):
    conn = analisado
    cid = _conversa_de(conn, "Vou entregar a encomenda amanhã")
    mat = material(conn, cid)
    assert [i.relevancia for i in mat.itens] == [3]
    ia = ConsultaIA(conn, IAFalsa(), "sintese_ia")
    r = fatos.extrair(conn, ia, mat, "briefing")
    assert r.fatos == 1 and r.refs_invalidas == 1  # o fato com áudio inexistente foi descartado
    f = conn.execute("SELECT * FROM fatos").fetchone()
    assert f["audio_id"] == mat.itens[0].audio_id and f["trecho_confere"] == 1 and f["valor_num"] == 2500
    assert f["sintese_ia_id"] is not None and f["estado"] == "sugerido"

    st.decidir_fato(conn, f["id"], "confirmado", None, usuario="ana")
    # Mesma resposta: reaproveitada, sem nova chamada, e o fato confirmado continua o mesmo.
    ia2 = ConsultaIA(conn, IAFalsa(), "sintese_ia")
    fatos.extrair(conn, ia2, mat, "briefing")
    assert ia2.chamadas == 0 and ia2.reaproveitadas == 1
    assert [tuple(x) for x in conn.execute("SELECT id, estado FROM fatos")] == [(f["id"], "confirmado")]
    # Outra redação: a sugestão nova entra e a decisão anterior é preservada.
    fatos.extrair(conn, ConsultaIA(conn, IAFalsa(" (v2)"), "sintese_ia"), mat, "outro briefing")
    assert sorted(tuple(x) for x in conn.execute("SELECT descricao, estado FROM fatos")) == [
        ("Pagamento combinado", "confirmado"),
        ("Pagamento combinado (v2)", "sugerido"),
    ]


def test_dossie_valida_referencias_e_detecta_mudanca(analisado):
    conn = analisado
    convs = conversas_com_material(conn)
    assert len(convs) == 3
    cid = _conversa_de(conn, "Pix feito")
    mat = material(conn, cid)
    aid = mat.itens[0].audio_id
    ia = ConsultaIA(conn, IAFalsa(), "sintese_ia")
    r = dossie.gerar(conn, ia, mat, "briefing")
    assert r.chamadas == 1 and r.refs_invalidas == 2 and r.sem_fonte == 1
    d = st.ver_dossie(conn, cid)
    assert d["dossie"]["sintese"][0]["audios"] == [aid]
    assert d["dossie"]["sintese"][1] == {"texto": "Afirmação sem apoio.", "audios": [], "sem_fonte": True}
    assert d["dossie"]["cronologia"][0]["data"] == mat.itens[0].dia
    assert set(d["audios"]) >= {aid} and d["desatualizado"] is False

    assert dossie.gerar(conn, ConsultaIA(conn, IAFalsa(), "sintese_ia"), material(conn, cid), "b").reaproveitado
    # O analista muda a relevância de um áudio: o dossiê fica desatualizado.
    conn.execute("INSERT INTO revisoes(audio_id, relevancia) VALUES (?, 2)", (aid,))
    item = next(x for x in st.listar_dossies(conn) if x["conversa_id"] == cid)
    assert item["desatualizado"] is True


def test_dossie_de_conversa_grande_por_periodos(analisado, monkeypatch):
    conn = analisado
    cid = _conversa_de(conn, "Pix feito")
    mat = material(conn, cid)
    mat.itens = mat.itens * 3  # três "períodos" de um item cada
    monkeypatch.setattr(dossie, "TOKENS_LOTE", 1)
    prov = IAFalsa()
    r = dossie.gerar(conn, ConsultaIA(conn, prov, "sintese_ia"), mat, "b")
    assert r.chamadas == 4 and prov.pedidos.count("dossie") == 2  # parciais iguais são reaproveitados


class IAJanela(IAFalsa):
    """Dossiê com resposta longa (muitas entradas por áudio) e janela pequena; guarda o tamanho de cada pedido."""

    def __init__(self, context_window: int):
        super().__init__()
        self.perfil = PerfilLLM(
            tipo="openai_compat",
            base_url="http://127.0.0.1:1",
            modelo="falso",
            context_window=context_window,
            max_tokens_saida=100,
        )
        self.tamanhos: list[int] = []

    def _gerar(self, mensagens, schema, nome_schema, **kw):
        self.tamanhos.append(tokens_pedido(mensagens))
        r = super()._gerar(mensagens, schema, nome_schema, **kw)
        if nome_schema == "dossie":
            ids = r.dados["pessoas"][0]["refs"]  # tamanho fixo, como uma IA real presa aos tetos
            r.dados["cronologia"] = [
                {"texto": f"Acontecimento longo número {i} " + "detalhe " * 20, "refs": ids} for i in range(4)
            ]
        return r


def test_dossie_combina_em_etapas_quando_nao_cabe_na_janela(analisado, monkeypatch):
    conn = analisado
    cid = _conversa_de(conn, "Pix feito")
    mat = material(conn, cid)
    mat.itens = mat.itens * 8  # oito "períodos" de um item cada
    monkeypatch.setattr(dossie, "TOKENS_LOTE", 1)
    pedido = dossie._pedido(mat, mat.itens[:1], "b", "p")
    parcial = dossie._parcial_texto(1, "p", IAJanela(10**6)._gerar(pedido, None, "dossie").dados)
    # cabem uns três parciais por pedido de combinação (e o pedido parcial cabe)
    cabe = max(tokens_pedido(pedido), tokens_pedido(dossie._pedido_combinar(mat, "b", [parcial] * 3)))
    prov = IAJanela(context_window=cabe + 100 + MARGEM_JANELA)
    ia = ConsultaIA(conn, prov, "sintese_ia")
    assert tokens_pedido(dossie._pedido_combinar(mat, "b", [parcial] * 8)) > limite_pedido(ia.prov.perfil)
    r = dossie.gerar(conn, ia, mat, "b")
    chaves = [x[0] for x in conn.execute("SELECT chave FROM sintese_ia WHERE chave LIKE ?", (f"dossie|{cid}|j%",))]
    assert chaves and max(prov.tamanhos) <= limite_pedido(ia.prov.perfil)
    assert r.chamadas == 8 + len(chaves) + 1
    assert st.ver_dossie(conn, cid)["dossie"]["cronologia"]


def test_juncao_do_dossie_tem_tetos_e_parciais_nao(analisado, monkeypatch):
    conn = analisado
    cid = _conversa_de(conn, "Pix feito")
    mat = material(conn, cid)
    mat.itens = mat.itens * 3
    monkeypatch.setattr(dossie, "TOKENS_LOTE", 1)
    prov = IAJanela(10**6)
    esquemas: dict[str, dict] = {}
    ia = ConsultaIA(conn, prov, "sintese_ia")
    chamar = ia.__call__

    class Espia:
        def __init__(self):
            self.prov = prov

        def __call__(self, chave, msgs, esquema, nome):
            esquemas[chave] = esquema
            return chamar(chave, msgs, esquema, nome)

    dossie.gerar(conn, Espia(), mat, "b")
    final = esquemas.pop(f"dossie|{cid}|final")
    # parciais com o esquema de sempre (o cache do que já foi gerado continua valendo); junção com tetos
    assert esquemas and all(e is dossie.ESQUEMA for e in esquemas.values())
    assert final is dossie.ESQUEMA_JUNCAO
    props = final["properties"]
    assert props["cronologia"]["maxItems"] == 25 and props["pessoas"]["maxItems"] == 15
    assert props["cronologia"]["items"]["properties"]["refs"]["maxItems"] == dossie.MAX_REFS_JUNCAO
    assert props["sintese"]["items"]["properties"]["texto"]["maxLength"] == 1000
    assert "maxItems" not in dossie.ESQUEMA["properties"]["cronologia"]  # o original não mudou
    assert f"no máximo {dossie.MAX_REFS_JUNCAO} números" in dossie._pedido_combinar(mat, "b", ["x"])[0]["content"]


def test_prompts_usam_refs_curtas_e_a_resposta_volta_aos_numeros_dos_itens(analisado, monkeypatch):
    conn = analisado
    cid = _conversa_de(conn, "Pix feito")
    mat = material(conn, cid)
    base = mat.itens[0]
    mat.itens = [base, replace(base, audio_id=base.audio_id + 4000), replace(base, audio_id=base.audio_id + 4700)]
    ids = [it.audio_id for it in mat.itens]
    assert mat.refs() == {a: n for n, a in enumerate(ids, 1)}
    # fatos: refs do lote, 1..N; ref fora do lote não vira item
    user = fatos.mensagens(mat, mat.itens, "b")[-1]["content"]
    assert "[ref 1]" in user and not any(f"#{a}" in user for a in ids)
    f = fatos.com_ids({"fatos": [{"ref": 1}, {"ref": len(ids)}, {"ref": len(ids) + 1}, {"ref": True}, "x"]}, mat.itens)
    assert [x["audio"] for x in f] == [ids[0], ids[-1], None, None]
    # dossiê: refs da conversa inteira, iguais em qualquer lote (os parciais e a junção usam os mesmos números)
    ultimo = dossie._pedido(mat, mat.itens[-1:], "b", "p")[-1]["content"]
    assert f"[ref {len(ids)}]" in ultimo and "[ref 1]" not in ultimo
    conteudo, invalidas, sem_fonte = dossie.validar(
        {
            "sintese": [{"texto": "x", "refs": [len(ids), 1, 1, 999]}],
            "pessoas": [],
            "cronologia": [],
            "pontos_atencao": [{"texto": "y", "refs": [0]}],
        },
        mat,
    )
    assert conteudo["sintese"][0]["audios"] == [ids[-1], ids[0]] and invalidas == 2 and sem_fonte == 1
    assert dossie._parcial_texto(1, "p", {"cronologia": [{"texto": "z", "refs": [2, 5]}]}).endswith("(ref 2, ref 5)")
    # de ponta a ponta, o que fica gravado são os números dos itens
    dossie.gerar(conn, ConsultaIA(conn, IAFalsa(), "sintese_ia"), mat, "b", refazer=True)
    d = st.ver_dossie(conn, cid)["dossie"]
    assert sorted(a for e in d["cronologia"] for a in e["audios"]) == ids


def test_dossie_pedido_maior_que_a_janela_vira_erro(analisado):
    conn = analisado
    cid = _conversa_de(conn, "Pix feito")
    prov = IAJanela(context_window=MARGEM_JANELA + 150)
    with pytest.raises(ErroDefinitivo, match="comporta"):
        dossie.gerar(conn, ConsultaIA(conn, prov, "sintese_ia"), material(conn, cid), "b")
    assert prov.tamanhos == []  # nada foi enviado ao provedor


def test_temas_e_nome_do_analista(analisado):
    conn = analisado
    ids, x = temas.vetores(conn, Embeddings().modelo)
    assert len(ids) == 3 and x.shape[0] == 3
    r = temas.agrupar(conn, Embeddings().modelo, ConsultaIA(conn, IAFalsa(), "sintese_ia"))
    assert r["temas"] == 1 and r["audios"] == 3
    t = st.listar_temas(conn)[0]
    assert t["nome"] == "Pagamentos via Pix" and t["nome_origem"] == "llm" and t["n_audios"] == 3
    st.renomear_tema(conn, t["id"], "Pix do Beto", None, usuario="ana")
    temas.agrupar(conn, Embeddings().modelo, ConsultaIA(conn, IAFalsa(), "sintese_ia"))
    assert [(t["nome"], t["nome_origem"]) for t in st.listar_temas(conn)] == [("Pix do Beto", "analista")]


def test_kmedias_deterministico():
    import numpy as np

    rng = np.random.default_rng(1)
    x = np.vstack([rng.normal(c, 0.05, (20, 4)) for c in ([1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0])])
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    r1, _ = temas.kmedias(x.astype(np.float32), 3)
    r2, _ = temas.kmedias(x.astype(np.float32), 3)
    assert (r1 == r2).all() and len({tuple(r1[i : i + 20]) for i in (0, 20, 40)}) == 3
    assert all(len(set(r1[i : i + 20])) == 1 for i in (0, 20, 40))


@pytest.fixture
def client(analisado, cfg, inst, caso):
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    from kinsight.api.app import create_app

    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        assert (
            c.post(
                "/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"}
            ).status_code
            == 200
        )
        c.headers.update({"X-Kinsight": "1"})
        yield c


def test_api_sintese(client, analisado):
    conn = analisado
    ia = ConsultaIA(conn, IAFalsa(), "sintese_ia")
    for cid in conversas_com_material(conn):
        mat = material(conn, cid)
        fatos.extrair(conn, ia, mat, "b")
        dossie.gerar(conn, ia, mat, "b")
    fios.consolidar(conn)
    temas.agrupar(conn, Embeddings().modelo, ia)

    p = client.get("/api/sintese").json()
    n_mem = conn.execute("SELECT count(*) FROM memorias_conversa").fetchone()[0]
    assert p["dossies"] == 3 and p["fatos"] == {"sugerido": 3} and p["temas"] == 1 and p["fios"]["aberto"] == n_mem
    lista = client.get("/api/sintese/dossies").json()["itens"]
    assert len(lista) == 3 and all(x["gerado_em"] and x["fatos"] == 1 for x in lista)
    cid = lista[0]["conversa_id"]
    d = client.get(f"/api/sintese/dossies/{cid}").json()
    assert d["dossie"]["pessoas"][0]["identificacao"] == {"texto": "Beto"} and len(d["fatos"]) == 1
    assert client.get("/api/sintese/dossies/424242").status_code == 404
    r = client.post(f"/api/sintese/dossies/{cid}/revisao", json={"revisado": True, "nota": "ok"}).json()
    assert r["revisado_por"] == "admin"

    fs = client.get("/api/sintese/fatos").json()
    assert fs["total"] == 3 and fs["soma_valores"] == 7500 and fs["itens"][0]["conversa"]["nome"]
    fid = fs["itens"][0]["id"]
    decidido = client.post(f"/api/sintese/fatos/{fid}", json={"estado": "descartado"}).json()
    assert decidido["estado"] == "descartado"
    assert decidido["partes"] == fs["itens"][0]["partes"] and decidido["conversa"] == fs["itens"][0]["conversa"]
    assert client.get("/api/sintese/fatos").json()["total"] == 2
    assert client.get("/api/sintese/fatos", params={"estado": "descartado"}).json()["total"] == 1

    lt = client.get("/api/sintese/linha-do-tempo").json()
    assert lt["total"] == 3 and [e["tipo"] for e in lt["itens"]].count("audio") == 1  # o do fato descartado
    datas = [e["ts_local"] for e in lt["itens"]]
    assert datas == sorted(datas)
    assert client.get("/api/sintese/linha-do-tempo", params={"audios": False}).json()["total"] == 2
    so_eventos = {"tipos": "evento,bem", "audios": False}
    assert client.get("/api/sintese/linha-do-tempo", params=so_eventos).json()["total"] == 0
    assert client.get("/api/sintese/linha-do-tempo", params={"tipos": "x"}).status_code == 422

    t = client.get("/api/sintese/temas").json()["itens"][0]
    td = client.get(f"/api/sintese/temas/{t['id']}").json()
    assert td["audios"][0]["conversa"]
    # O detalhe traz os mesmos números da lista (antes vinham sem conversas/início/fim).
    assert {k: td[k] for k in t} == t
    assert client.patch(f"/api/sintese/temas/{t['id']}", json={"nome": "Novo"}).json()["nome_origem"] == "analista"

    fio = client.get("/api/sintese/fios", params={"situacao": "aberto"}).json()["itens"][0]
    assert client.post(f"/api/sintese/fios/{fio['id']}", json={"estado": "resolvido"}).status_code == 200
    assert client.post("/api/sintese/fios/1", json={"estado": "invalido"}).status_code == 422
    acoes = {r[0] for r in conn.execute("SELECT acao FROM auditoria")}
    assert {"dossie_revisao", "fato_decisao", "tema_renomear", "fio_decisao"} <= acoes


def test_operacao_sintese_como_tarefa(cfg, inst, caso, analisado, monkeypatch):
    from kinsight import tarefas
    from kinsight.tarefas.operacoes.analise import sintese

    monkeypatch.setattr(sintese, "provedor_da_analise", lambda p, c: IAFalsa())
    monkeypatch.setattr(sintese, "_cfg_embeddings", lambda: Embeddings())
    op = sintese.Sintetizar()
    prev = op.prever(op.Params(), analisado, ler_config(analisado))
    assert prev["conversas"] == 3 and prev["chamadas_fatos"] == 3 and prev["temas_previstos"] == 1
    t = tarefas.criar(inst, caso, analisado, "sintese", {}, usuario="t", origem="cli")
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    res = r["resultado"]
    assert res["fatos"]["fatos"] == 3 and res["dossies"]["redigidos"] == 3 and res["temas"]["temas"] == 1
    assert res["chamadas"] == 7 and not res["falhas"]
    # De novo: nada muda, nenhuma chamada nova.
    r2 = tarefas.executar(cfg, tarefas.criar(inst, caso, analisado, "sintese", {}, usuario="t", origem="cli")["id"])
    assert r2["resultado"]["chamadas"] == 0 and r2["resultado"]["dossies"]["sem_mudanca"] == 3


def test_estimativa_de_tempo_da_sintese_por_janela(analisado):
    from kinsight.sintese.qualidade import estimar_caso

    conn = analisado
    ia = ConsultaIA(conn, IAFalsa(), "sintese_ia")
    for cid in conversas_com_material(conn):
        fatos.extrair(conn, ia, material(conn, cid), "b")  # histórico de respostas reais (tokens_saida = 5)
    provas = [
        {
            "janela": j,
            "max_tokens_saida": s,
            "lote_fatos": lf,
            "chamadas": [
                {"parte": "fatos", "segundos": 4.0, "tokens_saida": 40},
                {"parte": "dossie", "segundos": 8.0, "tokens_saida": 80},
            ],
        }
        for j, s, lf in ((16384, 6000, 3000), (32768, 8192, 4096))
    ]
    est = estimar_caso(conn, PerfilLLM(modelo="m"), provas, [{"janela": 16384, "tokens_s": 40.0}])
    assert [e["janela"] for e in est] == [16384, 32768]
    n = len(conversas_com_material(conn))
    assert est[0]["chamadas_fatos"] == n and est[0]["chamadas_dossie"] == n and est[0]["segundos"] > 0
    assert estimar_caso(conn, PerfilLLM(modelo="m"), [], []) == []


def test_comparacao_em_rascunho_nao_altera_o_caso_e_reaproveita_o_cache(analisado):
    from kinsight.sintese.comparacao import amostra, comparar

    conn = analisado
    cid = _conversa_de(conn, "Pix feito")
    ia = ConsultaIA(conn, IAFalsa(), "sintese_ia")
    fatos.extrair(conn, ia, material(conn, cid), "b")
    dossie.gerar(conn, ia, material(conn, cid), "b")
    antes = (
        conn.execute("SELECT count(*) FROM fatos").fetchone()[0],
        conn.execute("SELECT conteudo FROM dossies WHERE conversa_id = ?", (cid,)).fetchone()[0],
        conn.execute("SELECT count(*) FROM sintese_ia").fetchone()[0],
    )
    atual, cand = IAFalsa(), IAFalsa(" (janela maior)")
    cand.perfil = cand.perfil.model_copy(
        update={"context_window": 32768, "max_tokens_saida": 8192, "modelo": "falso-2"}
    )
    r = comparar(conn, atual, cand, [cid], "b", log=lambda _: None)
    cv = r["conversas"][0]
    assert cv["atual"]["chamadas"] == 0 and cv["atual"]["reaproveitadas"] >= 2  # tudo do cache do caso
    assert cv["candidata"]["chamadas"] >= 1 and "janela maior" in cv["candidata"]["fatos_lista"][0]["descricao"]
    assert cv["atual"]["fatos"] == cv["candidata"]["fatos"] and cv["candidata"]["dossie"]["sintese"]
    assert r["candidata"]["context_window"] == 32768 and r["totais"]["candidata"]["erros"] == 0
    depois = (
        conn.execute("SELECT count(*) FROM fatos").fetchone()[0],
        conn.execute("SELECT conteudo FROM dossies WHERE conversa_id = ?", (cid,)).fetchone()[0],
        conn.execute("SELECT count(*) FROM sintese_ia").fetchone()[0],
    )
    assert depois == antes  # o caso não mudou
    assert amostra(conn, 2) == conversas_com_material(conn)[:2] and amostra(conn, 5, [cid]) == [cid]


def test_api_conversas_para_comparacao(client, analisado):
    lista = client.get("/api/llm/conversas-sintese").json()
    assert [c["id"] for c in lista] == conversas_com_material(analisado)
    assert all(c["itens"] >= 1 and "nome" in c for c in lista)
    assert lista == sorted(lista, key=lambda c: -c["itens"])
