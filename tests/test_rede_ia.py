"""IA na rede de vínculos (kinsight.rede.ia): relacionamento A–B e papel provável, com IA simulada."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from kinsight import rede as rd
from kinsight.casos import ler_config
from kinsight.config import PerfilLLM
from kinsight.entidades.resolucao import ConsultaIA
from kinsight.llm.provedores import Provedor, Resposta
from kinsight.rede import ia as ri
from tests.test_rede import TZ, C, G, T, dois  # noqa: F401 — fixture

INEXISTENTE = 9999


class IAFalsa(Provedor):
    """Relação: cita a primeira e a última ref recebidas e uma inexistente; papel: cita a evidência 1 e uma
    inexistente."""

    def __init__(self):
        super().__init__("falso", PerfilLLM(tipo="openai_compat", base_url="http://127.0.0.1:1", modelo="falso"))
        self.pedidos: list[str] = []

    def _gerar(self, mensagens, schema, nome_schema, **_):
        user = mensagens[-1]["content"]
        self.pedidos.append(nome_schema)
        refs = list(dict.fromkeys(int(x) for x in re.findall(r"ref (\d+)", user)))
        if nome_schema == "relacao":
            dados = {
                "sintese": [{"texto": "Conversam sobre a obra.", "refs": [refs[0], INEXISTENTE]}],
                "natureza": [
                    {"tipo": "comercial", "justificativa": "Tratam de serviço (B) [ref 1].", "refs": [refs[0]]},
                    {"tipo": "inventada", "justificativa": "?", "refs": []},
                ],
                "marcos": [{"texto": f"Marco {x}", "refs": [x]} for x in reversed(refs[:3])],
                "assuntos": [{"texto": "obra", "refs": refs[:2]}],
                "pontos_atencao": [{"texto": "Sem apoio.", "refs": [INEXISTENTE]}],
            }
        else:
            dados = {
                "candidatos": [
                    {
                        "papel": "intermediario",
                        "detalhe": "liga o titular ao grupo",
                        "confianca": "media",
                        "justificativa": "Fala com os dois lados.",
                        "refs": [1, INEXISTENTE],
                        "contradiz": "",
                        "refs_contradiz": [],
                    }
                ]
            }
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=5, modelo="falso")


@pytest.fixture
def rede(dois):  # noqa: F811
    return ri.montar_rede(dois, TZ)


def test_material_da_relacao(dois, rede):  # noqa: F811
    m = ri.material_relacao(dois, rede, T, C)
    assert m.linhas and m.total == len(m.linhas) and not m.amostra
    # Ligações não viram linhas: entram como contexto (sem ref), com quem ligou.
    assert m.ligacoes == 2 and m.contexto[0].startswith("Ligações telefônicas entre A e B: 2")
    assert all(" · de " in ln.texto for ln in m.linhas)
    assert list(m.refs().values()) == list(range(1, len(m.linhas) + 1))
    # A ordem do par não importa; o mesmo material dá o mesmo hash.
    m2 = ri.material_relacao(dois, rede, C, T)
    assert (m2.a, m2.b) == (m.a, m.b) and m2.hash() == m.hash()
    with pytest.raises(ValueError):
        ri.par(T, T)


def test_amostra_prefere_os_relevantes_e_espaca_o_resto(monkeypatch):
    linhas = [
        ri.LinhaRelacao(i, f"2024-01-{i % 28 + 1:02d}", "x" * 40, 3 if i in (5, 77) else None) for i in range(100)
    ]
    monkeypatch.setattr(ri.relacao, "MAX_TOKENS_MATERIAL", linhas[0].custo() * 10)
    am = ri._amostra(linhas)
    ids = [ln.item_id for ln in am]
    assert len(am) == 10 and {5, 77} <= set(ids) and ids == sorted(ids)
    assert max(ids) > 50  # espaçada no tempo, não só o começo


def test_gerar_relacao_valida_refs_e_reaproveita(dois, rede):  # noqa: F811
    prov = IAFalsa()
    ia = ConsultaIA(dois, prov, "sintese_ia")
    m = ri.material_relacao(dois, rede, T, C)
    res = ri.gerar_relacao(dois, ia, m, "briefing")
    assert res.chamadas == 1 and res.refs_invalidas == 2 and res.sem_fonte == 2
    v = ri.ver_relacao(dois, rede, C, T)
    c = v["relacao"]["conteudo"]
    ids = [ln.item_id for ln in m.linhas]
    assert c["sintese"][0]["itens"] == [ids[0]]
    assert [n["tipo"] for n in c["natureza"]] == ["comercial", "indeterminada"] and c["natureza"][1]["sem_fonte"]
    # Sem "(B)" e com a ref do texto trocada pelo número do item.
    assert c["natureza"][0]["texto"] == f"Tratam de serviço (#{ids[0]})."
    datas = [e["data"] for e in c["marcos"]]
    assert datas == sorted(datas) and all(datas)
    assert c["pontos_atencao"][0]["sem_fonte"] and not v["desatualizado"]
    assert v["relacao"]["estado"] == "sugestao" and ids[0] in v["itens"]
    assert c["rotulos"]["a"] == m.rotulo_a and c["contexto"] == m.contexto
    # Mesmo material e modelo: não chama de novo.
    assert ri.gerar_relacao(dois, ia, m, "briefing").reaproveitado and prov.pedidos == ["relacao"]
    # Revisão; gerar de novo volta a sugestão.
    ri.revisar(dois, "rede_relacoes", {"a": m.a, "b": m.b}, "confirmado", " ok ", "ana")
    x = dois.execute("SELECT estado, revisado_por, nota FROM rede_relacoes").fetchone()
    assert tuple(x) == ("confirmado", "ana", "ok")
    ri.gerar_relacao(dois, ia, m, "briefing", refazer=True)
    assert dois.execute("SELECT estado, revisado_por FROM rede_relacoes").fetchone()[0] == "sugestao"
    with pytest.raises(KeyError):
        ri.revisar(dois, "rede_papeis", {"no": T}, "confirmado", None, "ana")
    with pytest.raises(ValueError):
        ri.revisar(dois, "rede_relacoes", {"a": m.a, "b": m.b}, "talvez", None, "ana")


def test_relacao_grande_em_lotes_e_juncao(dois, rede, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ri.relacao, "TOKENS_LOTE", 1)
    prov = IAFalsa()
    m = ri.material_relacao(dois, rede, T, C)
    n = len(m.linhas)
    assert n > 1 and ri.chamadas_relacao(m) == n + 1
    res = ri.gerar_relacao(dois, ConsultaIA(dois, prov, "sintese_ia"), m, "b")
    assert res.chamadas == n + 1 and prov.pedidos.count("relacao") == n + 1
    c = json.loads(dois.execute("SELECT conteudo FROM rede_relacoes").fetchone()[0])
    validos = {ln.item_id for ln in m.linhas}
    assert all(set(e["itens"]) <= validos for s in ri.SECOES_RELACAO for e in c[s])


def test_par_sem_material(dois, rede):  # noqa: F811
    outro = next(n for n in rede.nos if n.startswith("u:messenger:"))
    m = ri.material_relacao(dois, rede, C, outro)
    assert not m.linhas
    with pytest.raises(ri.SemMaterial):
        ri.gerar_relacao(dois, ConsultaIA(dois, IAFalsa(), "sintese_ia"), m, "b")


def test_papel_usa_relacoes_e_marca_evidencias(dois, rede):  # noqa: F811
    ia = ConsultaIA(dois, IAFalsa(), "sintese_ia")
    with pytest.raises(ri.SemMaterial):
        ri.gerar_papel(dois, ia, ri.material_papel(dois, rede, C), "b")  # nenhuma evidência ainda
    with pytest.raises(ri.SemMaterial):
        ri.material_papel(dois, rede, G)  # grupo não tem papel
    ri.gerar_relacao(dois, ia, ri.material_relacao(dois, rede, T, C), "b")
    m = ri.material_papel(dois, rede, C)
    assert [e.tipo for e in m.evidencias] == ["relacao"] and m.metricas["grau"] >= 1
    assert m.vizinhos and ri._texto_metricas(m.metricas, False).startswith("ligada diretamente")
    res = ri.gerar_papel(dois, ia, m, "b")
    assert res.refs_invalidas == 1 and res.sem_fonte == 0
    v = ri.ver_papel(dois, rede, C)
    c = v["papel"]["conteudo"]
    assert c["candidatos"][0]["papel"] == "intermediario" and c["candidatos"][0]["evidencias"] == [1]
    assert list(c["evidencias"]) == ["1"] and c["evidencias"]["1"]["par"] == sorted([T, C])
    assert v["material"]["por_tipo"] == {"relacao": 1} and not v["desatualizado"] and v["metricas"]["grau"] >= 1
    # Descartar a relação muda as evidências do papel: fica desatualizado.
    ri.revisar(dois, "rede_relacoes", dict(zip(("a", "b"), ri.par(T, C), strict=True)), "descartado", None, "ana")
    assert ri.ver_papel(dois, rede, C)["desatualizado"]
    lista = ri.listar(dois, TZ)
    assert lista["relacoes"][0]["estado"] == "descartado" and lista["papeis"][0]["desatualizado"]
    assert lista["papeis"][0]["papel"] == "intermediario" and lista["relacoes"][0]["existe"]


def test_operacao_rede_ia_como_tarefa(cfg, inst, caso, dois, monkeypatch):  # noqa: F811
    from kinsight import tarefas
    from kinsight.tarefas.operacoes.analise import rede

    prov = IAFalsa()
    monkeypatch.setattr(rede, "provedor_da_analise", lambda p, c: prov)
    op = rede.RedeIA()
    with pytest.raises(ValueError):
        op.validar(op.Params(), dois)
    params = {"pares": [f"{C}|{T}"], "nos": [C], "mais_fortes": 2}
    prev = op.prever(op.Params(**params), dois, ler_config(dois))
    assert prev["pares"] >= 1 and prev["pessoas"] == 1 and prev["chamadas_relacao"] >= 1 and not prev["remoto"]
    t = tarefas.criar(inst, caso, dois, "rede_ia", params, usuario="t", origem="cli")
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    res = r["resultado"]
    assert res["relacoes"]["redigidos"] >= 1 and res["papeis"]["redigidos"] == 1 and not res["falhas"]
    # De novo: nada mudou, nenhuma chamada.
    r2 = tarefas.executar(cfg, tarefas.criar(inst, caso, dois, "rede_ia", params, usuario="t", origem="cli")["id"])
    assert r2["resultado"]["chamadas"] == 0 and r2["resultado"]["papeis"]["sem_mudanca"] == 1


def test_api_ia_na_rede(cfg, inst, caso, dois):  # noqa: F811
    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario
    from tests.usuarios import usuario

    ia = ConsultaIA(dois, IAFalsa(), "sintese_ia")
    rede = ri.montar_rede(dois, TZ)
    ri.gerar_relacao(dois, ia, ri.material_relacao(dois, rede, T, C), "b")
    ri.gerar_papel(dois, ia, ri.material_papel(dois, rede, C), "b")
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "leitor", caso, "leitura")
    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "leitor", "senha": "senha-forte-123"}).status_code == 200
        v = c.get("/api/rede/relacao", params={"a": C, "b": T}).json()
        assert v["relacao"]["estado"] == "sugestao" and v["material"]["itens"] > 0 and v["itens"]
        assert c.get("/api/rede/relacao", params={"a": C, "b": C}).status_code == 400
        p = c.get("/api/rede/papel", params={"no": C}).json()
        assert p["papel"]["conteudo"]["candidatos"] and p["metricas"]
        g = c.get("/api/rede/papel", params={"no": G}).json()
        assert g["papel"] is None and g["material"] is None and g["motivo"]
        assert c.patch("/api/rede/papel", json={"no": C, "estado": "confirmado"}).status_code == 403
        lista = c.get("/api/rede/ia").json()
        assert len(lista["relacoes"]) == 1 and len(lista["papeis"]) == 1
        c.post("/api/auth/logout")
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        corpo = {"a": C, "b": T, "estado": "confirmado", "nota": "conferido"}
        assert c.patch("/api/rede/relacao", json=corpo).json() == {"ok": True}
        assert c.patch("/api/rede/relacao", json=corpo | {"b": C}).status_code == 400
        assert c.patch("/api/rede/papel", json={"no": G, "estado": "confirmado"}).status_code == 404
        v = c.get("/api/rede/relacao", params={"a": T, "b": C}).json()["relacao"]
        assert (v["estado"], v["revisado_por"], v["nota"]) == ("confirmado", "admin", "conferido")


def test_migracao_v22_cria_as_tabelas(conn):
    from kinsight.db import SCHEMA_VERSION, init_db

    conn.execute("DROP TABLE rede_relacoes")
    conn.execute("DROP TABLE rede_papeis")
    conn.execute("PRAGMA user_version = 22")
    conn.commit()
    init_db(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION >= 23
    assert conn.execute("SELECT count(*) FROM rede_relacoes").fetchone()[0] == 0


def test_relatorio_traz_as_sugestoes_das_pessoas_da_figura(dois, tmp_path):  # noqa: F811
    from kinsight.export import relatorio as rel
    from kinsight.rede import saidas as rs
    from kinsight.rede import visoes as rv
    from tests.test_relatorio import _texto_docx

    ia = ConsultaIA(dois, IAFalsa(), "sintese_ia")
    rede = ri.montar_rede(dois, TZ)
    ri.gerar_relacao(dois, ia, ri.material_relacao(dois, rede, T, C), "b")
    ri.gerar_papel(dois, ia, ri.material_papel(dois, rede, C), "b")
    v = rv.criar(dois, "Núcleo", rs.estado_padrao(), None, None, "ana")

    def gerar(pasta, **kw):
        r = rel.gerar(
            dois, ler_config(dois), "Caso", tmp_path / pasta, usuario="ana", copiar=False, rede_visoes=[v["id"]], **kw
        )
        return _texto_docx(tmp_path / pasta / r["nome"] / "relatorio.docx")

    texto = gerar("a")
    for trecho in (
        "Relacionamentos e papéis sugeridos pela IA",
        "natureza: Comercial",
        "não revisado",
        "Intermediário / elo",
        "(sem item de apoio)",
        "UFDR ",
    ):
        assert trecho in texto, trecho
    # Só o revisado: as sugestões saem; confirmada, a relação volta sem a marca.
    assert "sugeridos pela IA" not in gerar("b", so_revisado=True)
    ri.revisar(dois, "rede_relacoes", dict(zip(("a", "b"), ri.par(T, C), strict=True)), "confirmado", "ok", "ana")
    texto = gerar("c", so_revisado=True)
    assert "natureza: Comercial" in texto and "revisado por ana" in texto and "Intermediário" not in texto


def test_juncao_leva_a_justificativa_da_natureza():
    d = {"natureza": [{"tipo": "comercial", "justificativa": "Tratam de serviço.", "refs": [3]}], "sintese": []}
    t = ri._parcial_texto(1, "jan a fev", d)
    assert "comercial: Tratam de serviço. (ref 3)" in t and "None" not in t


def test_posicao_de_intermediacao(dois, rede, monkeypatch):  # noqa: F811
    saida = rd._saida(rede, 3)
    pessoas = [n for n in saida["nos"] if n["tipo"] in ("pessoa", "titular")]
    for i, n in enumerate(pessoas):
        n["intermediacao"] = [0.5, 0.5, 0.2][i] if i < 3 else 0.0
    assert ri.metricas(rede, pessoas[0]["id"])["posicao_intermediacao"] == 1
    assert ri.metricas(rede, pessoas[1]["id"])["posicao_intermediacao"] == 1  # empate divide a posição
    assert ri.metricas(rede, pessoas[2]["id"])["posicao_intermediacao"] == 3
    if len(pessoas) > 3:
        m = ri.metricas(rede, pessoas[3]["id"])
        assert m["posicao_intermediacao"] is None and "intermediação" not in ri._texto_metricas(m, False)
