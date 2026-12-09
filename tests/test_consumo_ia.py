"""Consumo de IA: registro de cada chamada (uso_ia), histórico reconstituído e o painel da API."""

from __future__ import annotations

import pytest

from kinsight.casos import ler_config
from kinsight.config import PerfilLLM
from kinsight.db import now_iso
from kinsight.llm import uso
from kinsight.llm.provedores import ErroCortado, ErroDefinitivo, Provedor, Resposta
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import planejar
from tests.test_llm import Falso


class Sequencia(Provedor):
    """Devolve, chamada a chamada, o que está na lista (exceção é levantada)."""

    def __init__(self, passos, **kw):
        perfil = PerfilLLM(tipo="openai_compat", base_url="http://127.0.0.1:1", modelo="m", **kw)
        super().__init__("azure-teste", perfil)
        self.passos = list(passos)

    def _gerar(self, mensagens, schema, nome_schema, **_):
        p = self.passos.pop(0)
        if isinstance(p, Exception):
            raise p
        return Resposta(texto="{}", dados={}, tokens_entrada=p[0], tokens_saida=p[1], modelo="m")


def _linhas(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM uso_ia ORDER BY id")]


def test_triagem_registra_cada_chamada(caso, banco):
    banco.execute("DELETE FROM uso_ia")
    banco.commit()
    with uso.medir(caso.db_path, origem="analise_llm", tarefa_id=7, usuario="ana"):
        prov = Falso(pular_primeira=1)
        Analisador(banco, prov, ler_config(banco)).executar(planejar(banco))
    linhas = _linhas(banco)
    assert len(linhas) == len(prov.chamadas) > 1
    assert {(r["finalidade"], r["origem"], r["tipo"], r["remoto"], r["estado"]) for r in linhas} == {
        ("triagem", "analise_llm", "openai_compat", 0, "ok")
    }
    assert all(r["tarefa_id"] == 7 and r["usuario"] == "ana" and r["historico"] == 0 for r in linhas)
    assert sum(r["tokens_entrada"] for r in linhas) == 100 * len(prov.chamadas)


def test_falhas_e_cortadas_tambem_contam(caso, conn):
    conn.execute("DELETE FROM uso_ia")
    conn.commit()
    with uso.medir(caso.db_path, origem="sintese"):
        prov = Sequencia([ErroCortado(77), (10, 5)], preco_entrada=2.0, preco_saida=8.0)
        prov.gerar([], {}, "fatos")
        ruim = Sequencia([ErroDefinitivo("HTTP 401")])
        with pytest.raises(ErroDefinitivo):
            ruim.gerar([], {}, "dossie")
    linhas = _linhas(conn)
    assert [(r["finalidade"], r["estado"], r["tokens_entrada"], r["tokens_saida"]) for r in linhas] == [
        ("fatos", "cortada", 0, 77),
        ("fatos", "ok", 10, 5),
        ("dossie", "falha", 0, 0),
    ]
    assert linhas[1]["custo_usd"] == pytest.approx((10 * 2 + 5 * 8) / 1e6)
    assert linhas[2]["custo_usd"] is None  # perfil sem preço


def test_fora_de_tarefa_nao_registra(conn):
    conn.execute("DELETE FROM uso_ia")
    conn.commit()
    Sequencia([(1, 1)]).gerar([], {}, "triagem")
    assert _linhas(conn) == []


def test_historico_reconstituido(banco):
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco))
    banco.execute(
        "INSERT INTO sintese_ia(chave, entrada_hash, modelo, pedido, tokens_entrada, tokens_saida, criado_em) "
        "VALUES ('pergunta|3', 'h1', 'gemma', '[]', 40, 4, ?), ('fatos|1|0', 'h2', 'gemma', '[]', 30, 3, ?)",
        (now_iso(), now_iso()),
    )
    banco.execute("DELETE FROM uso_ia")
    assert uso.preencher_historico(banco) > 2
    assert uso.preencher_historico(banco) == 0  # só com a tabela vazia
    linhas = _linhas(banco)
    assert all(r["historico"] == 1 for r in linhas)
    tri = [r for r in linhas if r["finalidade"] == "triagem"]
    a = banco.execute("SELECT tokens_entrada, provedor FROM analises").fetchone()
    assert sum(r["tokens_entrada"] for r in tri) == a[0] and tri[0]["tipo"] == a[1]
    outras = {(r["finalidade"], r["origem"], r["tokens_entrada"]) for r in linhas if r["finalidade"] != "triagem"}
    assert outras == {("pergunta", "pergunta", 40), ("fatos", "sintese", 30)}


def _inserir(conn, **kw):
    base = {
        "ts": now_iso(),
        "perfil": "azure",
        "tipo": "azure",
        "modelo": "gpt",
        "remoto": 1,
        "finalidade": "triagem",
        "origem": "analise_llm",
        "estado": "ok",
        "tokens_entrada": 1000,
        "tokens_saida": 100,
        "custo_usd": 0.5,
    } | kw
    conn.execute(f"INSERT INTO uso_ia({', '.join(base)}) VALUES ({', '.join('?' * len(base))})", list(base.values()))


def test_api_consumo(api, conn, inst):

    conn.execute("DELETE FROM uso_ia")
    _inserir(conn)
    _inserir(conn, perfil="local", tipo="ollama", modelo="gemma", remoto=0, custo_usd=None, finalidade="fatos")
    _inserir(conn, estado="falha", tokens_entrada=0, tokens_saida=0, custo_usd=None)
    _inserir(conn, ts="2020-01-01T00:00:00Z", tokens_entrada=5, tokens_saida=5, custo_usd=1.0)
    conn.commit()
    r = api.get("/api/llm/consumo", params={"dias": 30})
    assert r.status_code == 200, r.text
    d = r.json()
    t = d["totais"]
    assert (t["chamadas"], t["falhas"], t["tokens_entrada"], t["tokens_saida"]) == (3, 1, 2000, 200)
    assert t["custo_usd"] == pytest.approx(0.5) and t["remotos"] == 1100
    assert d["anterior"]["chamadas"] == 0
    assert {p["tipo"]: p["chamadas"] for p in d["provedores"]} == {"azure": 2, "ollama": 1}
    assert {f["finalidade"] for f in d["finalidades"]} == {"triagem", "fatos"}
    assert sum(x["tokens_entrada"] for x in d["por_dia"]) == 2000
    assert d["casos"][0]["chamadas"] == 3
    tudo = api.get("/api/llm/consumo").json()
    assert tudo["totais"]["chamadas"] == 4 and tudo["anterior"] is None
    todos = api.get("/api/llm/consumo/todos", params={"dias": 30}).json()
    assert todos["totais"]["chamadas"] == 3 and todos["sem_registro"] == []

    api.post("/api/auth/logout")
    assert api.post("/api/auth/login", json={"login": "analista", "senha": "senha-forte-123"}).status_code == 200
    assert api.get("/api/llm/consumo").status_code == 403
