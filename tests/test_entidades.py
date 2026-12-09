"""Pessoas e entidades: regras, IA simulada, decisões, fusão e API (dados sintéticos)."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from kinsight import entidades as ent
from kinsight.auth import criar_usuario
from kinsight.casos import ConfigCaso
from kinsight.config import PerfilLLM
from kinsight.entidades import resolucao as rz
from kinsight.llm.provedores import Provedor, Resposta
from kinsight.pipeline.analise import normalizar
from tests.usuarios import usuario

BRIEFING = "Investigado: Fulano de Tal Junior, vulgo Juninho, telefone (27) 99999-0001."


class IAFalsa(Provedor):
    def __init__(self):
        super().__init__("falso", PerfilLLM(tipo="openai_compat", base_url="http://127.0.0.1:1", modelo="falso"))
        self.pedidos: list[str] = []

    def _gerar(self, mensagens, schema, nome_schema, **_):
        user = mensagens[-1]["content"]
        self.pedidos.append(nome_schema)
        if nome_schema == "entidades_briefing":
            dados = {
                "entidades": [
                    {
                        "tipo": "pessoa",
                        "nome": "Fulano de Tal Junior",
                        "apelidos": ["Juninho"],
                        "telefones": ["(27) 99999-0001"],
                        "documentos": [],
                        "descricao": "Investigado.",
                        "alvo": True,
                    }
                ]
            }
        else:
            mencao = re.search(r"“(.+?)”", user).group(1)
            alvo = re.search(r"\[id (\d+)\] Fulano", user)
            audios = [int(x) for x in re.findall(r"\[áudio (\d+)\]", user)]
            if normalizar(mencao) == "juninho" and alvo:
                dados = {
                    "escolha": int(alvo.group(1)),
                    "nova": False,
                    "nome_sugerido": "",
                    "descricao": "",
                    "confianca": "media",
                    "justificativa": "Apelido e assunto compatíveis com o alvo.",
                    "audios": [*audios[:1], 999],
                }
            else:
                dados = {
                    "escolha": 0,
                    "nova": True,
                    "nome_sugerido": f"{mencao} (motorista)",
                    "descricao": "Motorista.",
                    "confianca": "baixa",
                    "justificativa": "Pessoa recorrente não cadastrada.",
                    "audios": audios,
                }
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=5, modelo="falso")


def _mencionar(conn, texto_audio: str, tipo: str, valor: str) -> int:
    aid = conn.execute("SELECT id FROM audios WHERE transcricao = ?", (texto_audio,)).fetchone()[0]
    conn.execute(
        "INSERT INTO mencoes(audio_id, tipo, valor, valor_norm, confere) VALUES (?,?,?,?,1)",
        (aid, tipo, valor, normalizar(valor) if tipo != "telefone" else ent.normalizar_telefone(valor)),
    )
    return aid


@pytest.fixture
def caso_mencoes(banco):
    """Menções como as que a análise por LLM gravaria (a conversa do item 1 tem o 'Juninho' duas vezes)."""
    _mencionar(banco, "Vou entregar a encomenda amanhã", "pessoa", "Juninho")
    _mencionar(banco, "Beleza, chegou?", "pessoa", "juninho")
    _mencionar(banco, "Beleza, chegou?", "pessoa", "Beto")
    _mencionar(banco, "Vou entregar a encomenda amanhã", "pessoa", "Beto")
    numero_conta = banco.execute("SELECT numero FROM contas ORDER BY id LIMIT 1").fetchone()[0]
    _mencionar(banco, "Pix feito", "telefone", numero_conta[-9:])  # citado sem DDI/DDD
    banco.commit()
    return banco


def test_normalizacao_e_nomes_parecidos():
    assert ent.normalizar_telefone("(27) 99999-0001") == "5527999990001"
    assert ent.mesmo_telefone("5527999990001", "99999-0001")
    assert rz.nomes_parecidos("juninho", "fulano de tal junior")
    assert rz.nomes_parecidos("julinho", "julio")
    assert not rz.nomes_parecidos("juninho", "julio")


def test_titulares_e_regras(caso_mencoes):
    conn = caso_mencoes
    assert rz.semear_contas(conn, "t") == 2
    assert rz.semear_contas(conn, "t") == 0  # idempotente
    cands = rz.candidatos(conn)
    assert {(c.tipo, c.norm) for c in cands} >= {("pessoa", "juninho"), ("pessoa", "beto")}
    feitos = rz.aplicar_regras(conn, cands)
    tel = conn.execute("SELECT * FROM resolucoes WHERE mencao_tipo = 'telefone'").fetchone()
    assert tel["confianca"] == "alta" and tel["origem"] == "regra" and tel["estado"] == "sugerido"
    assert len(feitos) == 1
    # nome confirmado vira regra (confiança média)
    eid = ent.criar(conn, "pessoa", "Beto Silva", usuario="t", ids=[("apelido", "Beto")])
    rz.aplicar_regras(conn, rz.candidatos(conn))
    assert (
        conn.execute(
            "SELECT count(*) FROM resolucoes WHERE entidade_id = ? AND confianca = 'media'", (eid,)
        ).fetchone()[0]
        == 1
    )  # uma conversa com "Beto"


def test_ia_briefing_e_associacao(caso_mencoes):
    conn = caso_mencoes
    ia = rz.ConsultaIA(conn, IAFalsa())
    cfg = ConfigCaso(nome="t", briefing=BRIEFING)
    assert rz.extrair_do_briefing(conn, ia, cfg, "t") == 1
    alvo = conn.execute("SELECT * FROM entidades WHERE origem = 'briefing'").fetchone()
    assert alvo["estado"] == "sugerida" and alvo["alvo"] == 1
    assert rz.extrair_do_briefing(conn, ia, cfg, "t") == 0  # não duplica…
    assert ia.chamadas == 1 and ia.reaproveitadas == 1  # …e reaproveita o pedido idêntico
    fila = rz.para_ia(rz.candidatos(conn), set(), 2, None)
    assert {c.norm for c in fila} == {"juninho", "beto"}
    r = rz.sugerir_com_ia(conn, ia, cfg, fila, "t")
    assert (r.associados, r.novas) == (1, 1)
    j = conn.execute("SELECT * FROM resolucoes WHERE mencao_norm = 'juninho'").fetchone()
    assert j["entidade_id"] == alvo["id"] and j["origem"] == "llm" and j["confianca"] == "media"
    assert 999 not in json.loads(j["evidencias"])  # áudio inventado pela IA é descartado
    beto = conn.execute("SELECT * FROM entidades WHERE origem = 'llm'").fetchone()
    assert beto["nome"] == "Beto" and beto["descricao"] == "Motorista." and beto["estado"] == "sugerida"
    # menções com sugestão pendente não voltam para a fila
    assert rz.para_ia(rz.candidatos(conn), set(), 2, None) == []


def test_decisoes_perfil_e_fusao(caso_mencoes):
    conn = caso_mencoes
    a = ent.criar(conn, "pessoa", "Fulano de Tal Junior", usuario="t", alvo=True)
    b = ent.criar(conn, "pessoa", "Outro Fulano", usuario="t")
    conv = conn.execute("SELECT conversa_id FROM audios WHERE transcricao = 'Beleza, chegou?'").fetchone()[0]
    r1 = ent.resolver(conn, a, "pessoa", "Juninho", conv, origem="llm", confianca="media")
    r2 = ent.resolver(conn, b, "pessoa", "Juninho", conv, origem="regra", confianca="baixa")
    ent.decidir(conn, "resolucao", r1, "confirmar", usuario="analista")
    assert conn.execute("SELECT estado FROM resolucoes WHERE id = ?", (r2,)).fetchone()[0] == "rejeitado"
    # uma sugestão nova não reabre o que o analista decidiu
    ent.resolver(conn, b, "pessoa", "Juninho", conv, origem="llm")
    assert conn.execute("SELECT estado FROM resolucoes WHERE id = ?", (r2,)).fetchone()[0] == "rejeitado"
    p = ent.perfil(conn, a)
    assert len(p["citacoes"]) == 2 and p["resolucoes"][0]["n"] == 2
    # "Beto" confirmado para b: aparece como coocorrência de a
    ent.resolver(conn, b, "pessoa", "Beto", conv, origem="analista", estado="confirmado", usuario="t")
    assert ent.perfil(conn, a)["coocorrencias"][0]["id"] == b
    # a menção era de outra pessoa: reatribuir
    ent.decidir(conn, "resolucao", r1, "rejeitar", usuario="t", outra_entidade=b)
    assert ent.perfil(conn, a)["citacoes"] == [] and len(ent.perfil(conn, b)["citacoes"]) == 2
    # fusão: identificadores e resoluções vão para o destino
    ent.mesclar(conn, a, b, usuario="t")
    assert tuple(conn.execute("SELECT estado, mesclada_em FROM entidades WHERE id = ?", (b,)).fetchone()) == (
        "mesclada",
        a,
    )
    pa = ent.perfil(conn, a)
    assert {i["valor"] for i in pa["ids"]} >= {"Outro Fulano", "Fulano de Tal Junior"} and pa["citacoes"]
    audit = conn.execute("SELECT acao FROM auditoria WHERE acao LIKE 'resolucao_%' OR acao LIKE 'entidade_%'")
    assert {r[0] for r in audit} >= {"entidade_criar", "resolucao_confirmado", "entidade_mesclar"}


def test_contrato_perfil_e_sugestoes(caso_mencoes):
    """Perfil com resoluções, citações e coocorrências e a fila de sugestões batem com o contrato da API
    (partes que o caso sintético comum não tem)."""
    from fastapi.encoders import jsonable_encoder

    from kinsight.api.respostas.entidades import EntidadePerfil, Sugestoes

    def confere(modelo, cru):
        cru = jsonable_encoder(cru)
        assert modelo.model_validate(cru).model_dump(mode="json", exclude_unset=True) == cru

    conn = caso_mencoes
    rz.extrair_do_briefing(conn, rz.ConsultaIA(conn, IAFalsa()), ConfigCaso(nome="t", briefing=BRIEFING), "t")
    a = ent.criar(conn, "pessoa", "Fulano de Tal Junior", usuario="t", alvo=True, ids=[("apelido", "Juninho")])
    b = ent.criar(conn, "pessoa", "Outro Fulano", usuario="t")
    conv = conn.execute("SELECT conversa_id FROM audios WHERE transcricao = 'Beleza, chegou?'").fetchone()[0]
    ent.resolver(conn, a, "pessoa", "Juninho", conv, origem="analista", estado="confirmado", usuario="t")
    ent.resolver(conn, b, "pessoa", "Beto", 0, origem="analista", estado="confirmado", usuario="t")
    ent.resolver(conn, b, "pessoa", "Juninho", conv, origem="llm", confianca="media")
    ent.adicionar_id(conn, b, "telefone", "5527999990001", origem="regra", estado="sugerido")
    p = ent.perfil(conn, a)
    assert p["citacoes"] and p["coocorrencias"] and p["resolucoes"]
    confere(EntidadePerfil, p)
    s = ent.sugestoes(conn)
    assert s["entidades"] and s["ids"] and s["resolucoes"] and s["resolucoes"][0]["evidencias"] is not None
    confere(Sugestoes, s)


def test_telefone_liga_conversas_e_contas(banco):
    numero = banco.execute("SELECT numero FROM contas ORDER BY id LIMIT 1").fetchone()[0]
    eid = ent.criar(banco, "pessoa", "Dono", usuario="t", ids=[("telefone", numero)])
    p = ent.perfil(banco, eid)
    assert len(p["contas"]) == 1
    outra = banco.execute(
        "SELECT numero FROM conversas WHERE numero IS NOT NULL AND numero != ? LIMIT 1", (numero,)
    ).fetchone()[0]
    e2 = ent.criar(banco, "pessoa", "Contato", usuario="t", ids=[("telefone", outra)])
    assert ent.perfil(banco, e2)["conversas"]


def test_titular_generico_recebe_nome_real(caso_mencoes):
    from kinsight.ingest.paths import format_phone

    conn = caso_mencoes
    a, b = [r[0] for r in conn.execute("SELECT numero FROM contas ORDER BY id")]
    conn.execute("UPDATE contas SET rotulo = 'Fulano Titular' WHERE numero = ?", (a,))
    assert rz.semear_contas(conn, "t") == 2
    nome = {
        r[1]: r[0]
        for r in conn.execute(
            "SELECT e.nome, i.valor_norm FROM entidades e JOIN entidade_ids i ON i.entidade_id = e.id "
            "WHERE i.tipo = 'telefone'"
        )
    }
    assert nome[a] == "Fulano Titular" and nome[b] == f"Titular da conta {format_phone(b)}"  # sem rótulo ainda
    eid_b = conn.execute(
        "SELECT entidade_id FROM entidade_ids WHERE tipo = 'telefone' AND valor_norm = ?", (b,)
    ).fetchone()[0]
    # sem rótulo: um nome confirmado do próprio cadastro vale (ex.: vindo do PIX)
    ent.adicionar_id(conn, eid_b, "nome", "Beltrano da Silva", origem="analista", usuario="t")
    assert rz.semear_contas(conn, "t") == 0
    assert ent.perfil(conn, eid_b)["nome"] == "Beltrano da Silva"
    # nome dado pelo analista não é trocado
    assert ent.nomear_genericos(conn, usuario="t") == 0
    # "Contato …" criado por uma voz recebe o rótulo quando o analista rotula o número
    outro = conn.execute(
        "SELECT numero FROM conversas WHERE numero NOT IN (?, ?) AND numero IS NOT NULL LIMIT 1", (a, b)
    ).fetchone()[0]
    eid_c = ent.criar(conn, "pessoa", f"Contato {format_phone(outro)}", usuario="t", ids=[("telefone", outro)])
    conn.execute("UPDATE conversas SET rotulo = 'Ciclano' WHERE numero = ?", (outro,))
    assert ent.nomear_genericos(conn, usuario="t", numero=outro) == 1
    assert ent.perfil(conn, eid_c)["nome"] == "Ciclano"
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'entidade_editar'").fetchone()[0] == 2


@pytest.fixture
def client(caso_mencoes, cfg, inst, caso):
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "leitor", caso, "leitura")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        yield c


def _login(c, user):
    assert (
        c.post(
            "/api/auth/login", json={"login": user, "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"}
        ).status_code
        == 200
    )


def test_api_pessoas(client):
    h = {"X-Kinsight": "1"}
    _login(client, "leitor")
    assert client.post("/api/entidades", json={"nome": "X"}, headers=h).status_code == 403
    _login(client, "admin")
    p = client.post(
        "/api/entidades", json={"nome": "Fulano de Tal", "alvo": True, "ids": [["apelido", "Juninho"]]}, headers=h
    ).json()
    eid = p["id"]
    assert p["alvo"] and {i["valor"] for i in p["ids"]} == {"Fulano de Tal", "Juninho"}
    ni = client.get("/api/entidades/nao-identificados").json()["itens"]
    juninho = next(i for i in ni if i["norm"] == "juninho")
    assert juninho["n"] == 2
    # o analista liga a menção à pessoa (vale para a conversa)
    p = client.post(
        f"/api/entidades/{eid}/resolucoes",
        headers=h,
        json={"mencao_valor": juninho["valor"], "conversa_id": juninho["conversa_id"]},
    ).json()
    assert len(p["citacoes"]) == 2
    lista = client.get("/api/entidades").json()
    assert lista["itens"][0]["id"] == eid and lista["itens"][0]["n_citacoes"] == 2
    # filtro do Explorador
    auds = client.get("/api/audios", params={"entidade": eid}).json()
    assert auds["total"] == 2
    # painel do áudio mostra a pessoa na menção
    det = client.get(f"/api/audios/{auds['itens'][0]['id']}").json()
    assert any(m["entidade_id"] == eid for m in det["llm"]["mencoes"]) if det["llm"] else True
    # sugestão e decisão
    sug = client.post("/api/entidades", json={"nome": "Beto"}, headers=h).json()
    client.post(f"/api/entidades/{sug['id']}/ids", json={"tipo": "telefone", "valor": "(27) 98888-7777"}, headers=h)
    assert client.get(f"/api/entidades/{sug['id']}").json()["ids"][-1]["valor_norm"] == "5527988887777"
    r = client.post(
        "/api/entidades/decidir",
        headers=h,
        json={"itens": [{"objeto": "entidade", "id": sug["id"], "decisao": "rejeitar"}]},
    )
    assert r.status_code == 200
    assert client.get("/api/entidades/sugestoes").json()["total"] == 0
    assert (
        client.post(
            "/api/entidades/decidir",
            headers=h,
            json={"itens": [{"objeto": "resolucao", "id": 9999, "decisao": "confirmar"}]},
        ).status_code
        == 404
    )


def test_api_rotular_numero_nomeia_contato_provisorio(client, caso_mencoes):
    from kinsight.ingest.paths import format_phone

    h = {"X-Kinsight": "1"}
    _login(client, "admin")
    numero = caso_mencoes.execute("SELECT numero FROM conversas WHERE numero IS NOT NULL LIMIT 1").fetchone()[0]
    p = client.post(
        "/api/entidades", headers=h, json={"nome": f"Contato {format_phone(numero)}", "ids": [["telefone", numero]]}
    ).json()
    assert client.patch(f"/api/participantes/{numero}", headers=h, json={"rotulo": "Fulano"}).status_code == 200
    assert client.get(f"/api/entidades/{p['id']}").json()["nome"] == "Fulano"
