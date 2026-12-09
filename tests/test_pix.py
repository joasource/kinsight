"""Consultas PIX: leitura do CSV, importação cumulativa, titularidade no período, sugestões e API (dados sintéticos)."""

from __future__ import annotations

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from kinsight import entidades as ent
from kinsight import pix, stats
from tests.conftest import COMUM, CONTA_B, CONTATO
from tests.usuarios import usuario

H = {"X-Kinsight": "1"}
CAB = [
    "Chave",
    "CPF/CNPJ",
    "Nome",
    "Agência",
    "Conta",
    "Status",
    "Tipo de Conta",
    "Tipo da chave",
    "Data de Abertura da Conta",
    "Data da Criação",
    "Data Abertura Reivindicação",
    "Última Modificação",
    "Proprietário da chave desde",
    "Número da Conta",
    "CNPJ Instituição Financeira",
    "Nome Fantasia",
    "Eventos da Chave",
    "tipoChaveComputed",
    "id",
]


def evento(n: int, tipo: str, data: str, cpf: str, conta: str = "1234") -> str:
    return (
        f"<br><br>\n <b>{n})</b> Tipo Evento: {tipo}\n <ul>\n <li>Motivo Evento: SOLICITADO_USUARIO</li>\n"
        f" <li>Data do Evento: {data}</li>\n <li>Agencia: 1</li>\n <li>CPF/CNPJ: {cpf}</li>\n"
        f" <li>Número da conta: {conta}</li>\n <li>CNPJ Instituição Financeira: 99999999/XXXX-XX</li>\n"
        f" <li>Tipo da conta: CONTA_CORRENTE</li>\n </ul>\n <hr>"
    )


def linha(chave: str, cpf: str, nome: str, eventos: list[str], status: str = "ATIVO") -> dict:
    return {
        "Chave": chave,
        "CPF/CNPJ": cpf,
        "Nome": nome,
        "Agência": "1" if cpf else "",
        "Conta": "1234",
        "Status": status,
        "Tipo de Conta": "CONTA_CORRENTE" if cpf else "",
        "Tipo da chave": "TELEFONE" if cpf else "",
        "Data da Criação": "01/01/2023 10:00:00",
        "Última Modificação": "01/01/2023 10:00:00",
        "CNPJ Instituição Financeira": "99999999/XXXX-XX" if cpf else "",
        "Eventos da Chave": "".join(eventos),
        "tipoChaveComputed": "TELEFONE",
        "id": "",
    }


def gerar(linhas: list[dict]) -> bytes:
    f = io.StringIO()
    w = csv.DictWriter(f, CAB, quoting=csv.QUOTE_ALL)
    w.writeheader()
    for lin in linhas:
        w.writerow({k: lin.get(k, "") for k in CAB})
    return f.getvalue().encode("utf-8")


# CONTATO: mesmo titular desde 2023. COMUM: trocou de titular depois dos áudios (março–abril de 2024);
# os eventos vêm do mais novo para o mais antigo, com EXCLUIDO e CRIADO no mesmo segundo.
# CONTA_B: chave sem titular atual, excluída antes dos áudios. A última não é número do caso.
L_CONTATO = linha(
    f"+{CONTATO}", "11122233344", "Fulano Sintético", [evento(1, "CRIADO", "01/01/2023 10:00:00", "11122233344")]
)
L_COMUM = linha(
    f"+{COMUM}",
    "55566677788",
    "Beltrana Sintética",
    [
        evento(1, "CRIADO", "01/05/2024 09:00:00", "55566677788"),
        evento(2, "EXCLUIDO", "01/05/2024 09:00:00", "99988877766"),
        evento(3, "CRIADO", "10/02/2022 08:00:00", "99988877766"),
    ],
)
L_DONO = linha(
    f"+{CONTA_B}",
    "",
    "",
    [
        evento(1, "EXCLUIDO", "05/01/2024 12:00:00", "12312312312"),
        evento(2, "CRIADO", "01/06/2021 12:00:00", "12312312312"),
    ],
    status="",
)
L_FORA = linha(
    "+5511900000000", "32132132132", "Pessoa de Fora", [evento(1, "CRIADO", "01/01/2020 00:00:00", "32132132132")]
)
CSV1 = gerar([L_CONTATO, L_COMUM, L_DONO, L_FORA])


def test_ler_eventos_ordem_e_titularidades():
    eventos = pix.ler_eventos(L_COMUM["Eventos da Chave"])
    assert [e["tipo"] for e in eventos] == ["CRIADO", "EXCLUIDO", "CRIADO"]
    assert eventos[0]["data"] == "2022-02-10 08:00:00"
    per = pix.titularidades(eventos)
    assert [(p["cpf_cnpj"], p["inicio"], p["fim"]) for p in per] == [
        ("99988877766", "2022-02-10 08:00:00", "2024-05-01 09:00:00"),
        ("55566677788", "2024-05-01 09:00:00", None),
    ]
    assert pix.alertas({"cpf_cnpj": "55566677788"}, per, "2024-03-22 09:00:00", "2024-04-03 07:00:00") == [
        "outro_titular_no_periodo"
    ]
    assert pix.alertas({"cpf_cnpj": "55566677788"}, per, "2024-06-01 00:00:00", "2024-07-01 00:00:00") == []


def test_numero_sem_nono_digito():
    assert pix.numero_no_caso("+5527999990000", {"552799990000"}) == "552799990000"
    assert pix.numero_no_caso("+5527999990000", {"5527999990000"}) == "5527999990000"
    assert pix.numero_no_caso("+5527999990000", set()) is None


def test_csv_invalido(banco):
    with pytest.raises(pix.PixErro):
        pix.importar(banco, b"a,b\n1,2\n", "x.csv", usuario="t")


def test_importacao_cumulativa(banco):
    r = pix.importar(banco, CSV1, "pix_1.csv", usuario="analista")
    imp = r["importacao"]
    assert not r["repetido"]
    assert (imp["registros"], imp["novas"], imp["atualizadas"], imp["fora_do_caso"]) == (4, 4, 0, 1)
    assert imp["sugestoes"] == 2  # CONTATO e COMUM; CONTA_B não tem titular, a de fora não é do caso

    assert pix.importar(banco, CSV1, "copia.csv", usuario="analista")["repetido"]
    assert banco.execute("SELECT count(*) FROM pix_importacoes").fetchone()[0] == 1

    # nova consulta: CONTATO mudou de nome, COMUM igual, e uma chave nova
    novo = dict(L_CONTATO, Nome="Fulano Sintético da Silva")
    r2 = pix.importar(banco, gerar([novo, L_COMUM, L_FORA]), "pix_2.csv", usuario="analista")["importacao"]
    assert (r2["novas"], r2["atualizadas"], r2["sem_mudanca"]) == (0, 1, 2)
    assert banco.execute("SELECT count(*) FROM pix_chaves WHERE chave = ?", (f"+{CONTATO}",)).fetchone()[0] == 2

    ps = {p["numero"]: p for p in stats.participantes(banco)}
    pix.anexar_participantes(banco, list(ps.values()))
    assert ps[CONTATO]["pix"]["nome"] == "Fulano Sintético da Silva" and ps[CONTATO]["pix"]["alertas"] == []
    assert ps[COMUM]["pix"]["alertas"] == ["outro_titular_no_periodo"] and ps[COMUM]["pix"]["titulares"] == 2
    assert set(ps[CONTA_B]["pix"]["alertas"]) == {"sem_titular", "sem_chave_no_periodo"}

    d = pix.detalhe(banco, COMUM, "2024-03-22 09:00:00", "2024-04-03 07:00:00")
    ch = d["chaves"][0]
    assert [p["no_periodo"] for p in ch["titularidades"]] == [True, False]
    assert len(ch["consultas"]) == 2
    det = json.loads(
        banco.execute("SELECT detalhes FROM auditoria WHERE acao = 'pix_importar' ORDER BY id").fetchone()[0]
    )
    assert det["arquivo"] == "pix_1.csv" and len(det["sha256"]) == 64


def test_sugestoes_de_identidade(banco):
    # já existe uma pessoa com o telefone de CONTATO: recebe nome e CPF como identificadores sugeridos
    eid = ent.criar(banco, "pessoa", "Contato conhecido", usuario="t", ids=[("telefone", CONTATO)])
    pix.importar(banco, CSV1, "pix_1.csv", usuario="analista")
    ids = {
        (i["tipo"], i["valor_norm"], i["estado"], i["origem"])
        for i in banco.execute("SELECT * FROM entidade_ids WHERE entidade_id = ?", (eid,))
    }
    assert ("documento", "11122233344", "sugerido", "pix") in ids

    nova = banco.execute("SELECT * FROM entidades WHERE origem = 'pix'").fetchone()
    assert nova["nome"] == "Beltrana Sintética" and nova["estado"] == "sugerida"
    assert "outro CPF/CNPJ" in nova["justificativa"]
    assert len(ent.sugestoes(banco)["entidades"]) == 1

    # rejeitada, não volta numa nova consulta
    ent.decidir(banco, "entidade", nova["id"], "rejeitar", usuario="t")
    r = pix.importar(banco, gerar([dict(L_COMUM, Agência="2")]), "pix_2.csv", usuario="analista")
    assert r["importacao"]["sugestoes"] == 0
    assert banco.execute("SELECT count(*) FROM entidades WHERE origem = 'pix'").fetchone()[0] == 1


@pytest.fixture
def client(banco, cfg, inst, caso):
    usuario(inst, "analista", caso, "escrita")
    usuario(inst, "leitor", caso, "leitura")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        yield c


def login(c, user):
    assert c.post("/api/auth/login", json={"login": user, "senha": "senha-forte-123"}, headers=H).status_code == 200


def test_api(client):
    login(client, "leitor")
    assert client.post("/api/pix/importar", params={"arquivo": "p.csv"}, content=CSV1, headers=H).status_code == 403
    login(client, "analista")
    r = client.post(
        "/api/pix/importar", params={"arquivo": "p.csv"}, content=CSV1, headers={**H, "Content-Type": "text/csv"}
    )
    assert r.status_code == 200 and r.json()["importacao"]["novas"] == 4
    r = client.post("/api/pix/importar", params={"arquivo": "x.csv"}, content=b"x\n1\n", headers=H)
    assert r.status_code == 422
    ps = {p["numero"]: p for p in client.get("/api/participantes").json()}
    assert ps[COMUM]["pix"]["alertas"] == ["outro_titular_no_periodo"]
    d = client.get(f"/api/pix/numero/{COMUM}").json()
    assert d["chaves"][0]["titularidades"][0]["no_periodo"] is True
    assert client.get("/api/pix/numero/5500000000000").status_code == 404
    assert [i["arquivo"] for i in client.get("/api/pix/importacoes").json()] == ["p.csv"]


def _ids_telefone(conn, numero):
    return {
        (r["entidade_id"], r["estado"])
        for r in conn.execute(
            "SELECT entidade_id, estado FROM entidade_ids WHERE tipo = 'telefone' AND valor_norm = ?", (numero,)
        )
    }


def test_escolher_titular_anterior(banco):
    pix.importar(banco, CSV1, "pix_1.csv", usuario="analista")
    sugerida = banco.execute(
        "SELECT id FROM entidades WHERE origem = 'pix' AND nome = 'Beltrana Sintética'"
    ).fetchone()[0]
    with pytest.raises(pix.PixErro):
        pix.escolher_titular(banco, COMUM, "00000000000", usuario="analista")

    e = pix.escolher_titular(
        banco, COMUM, "999.888.777-66", nome="Titular Anterior", observacao="pelo contexto", usuario="analista"
    )
    assert e["cpf_cnpj"] == "99988877766" and e["nome"] == "Titular Anterior"
    eid = e["entidade_id"]
    assert banco.execute("SELECT estado FROM entidades WHERE id = ?", (eid,)).fetchone()[0] == "ativa"
    assert _ids_telefone(banco, COMUM) == {(eid, "confirmado"), (sugerida, "rejeitado")}

    # a checagem continua: o alerta do período segue visível junto com a escolha
    ps = {p["numero"]: p for p in stats.participantes(banco)}
    pix.anexar_participantes(banco, list(ps.values()))
    assert ps[COMUM]["pix"]["alertas"] == ["outro_titular_no_periodo"]
    assert ps[COMUM]["pix"]["escolhido"]["nome"] == "Titular Anterior"
    assert ps[COMUM]["pix"]["nome"] == "Beltrana Sintética"  # titular atual da chave, para comparação

    # a escolha sobrevive a uma nova consulta e não gera nova sugestão para o número
    r = pix.importar(banco, gerar([dict(L_COMUM, Agência="9")]), "pix_2.csv", usuario="analista")
    assert r["importacao"]["sugestoes"] == 0
    assert pix.detalhe(banco, COMUM)["escolhido"]["cpf_cnpj"] == "99988877766"

    # desfazer devolve Pessoas ao estado anterior
    pix.desfazer_titular(banco, COMUM, usuario="analista")
    assert _ids_telefone(banco, COMUM) == {(eid, "confirmado"), (sugerida, "sugerido")}
    assert banco.execute("SELECT estado FROM entidades WHERE id = ?", (eid,)).fetchone()[0] == "descartada"
    assert banco.execute("SELECT count(*) FROM pix_titular_escolhido").fetchone()[0] == 0
    acoes = [r[0] for r in banco.execute("SELECT acao FROM auditoria WHERE acao LIKE 'pix_titular%' ORDER BY id")]
    assert acoes == ["pix_titular_escolher", "pix_titular_desfazer"]


def test_alterar_para_o_titular_atual(banco):
    pix.importar(banco, CSV1, "pix_1.csv", usuario="analista")
    sugerida = banco.execute(
        "SELECT id FROM entidades WHERE origem = 'pix' AND nome = 'Beltrana Sintética'"
    ).fetchone()[0]
    primeira = pix.escolher_titular(banco, COMUM, "99988877766", usuario="analista")["entidade_id"]
    e = pix.escolher_titular(banco, COMUM, "55566677788", usuario="analista")  # alterar
    assert e["entidade_id"] == sugerida and e["nome"] == "Beltrana Sintética"
    assert banco.execute("SELECT estado FROM entidades WHERE id = ?", (sugerida,)).fetchone()[0] == "ativa"
    assert banco.execute("SELECT estado FROM entidades WHERE id = ?", (primeira,)).fetchone()[0] == "descartada"
    assert (sugerida, "confirmado") in _ids_telefone(banco, COMUM)


def test_api_titular(client):
    login(client, "analista")
    client.post("/api/pix/importar", params={"arquivo": "p.csv"}, content=CSV1, headers=H)
    r = client.put(f"/api/pix/numero/{COMUM}/titular", json={"cpf_cnpj": "99988877766"}, headers=H)
    assert r.status_code == 200 and r.json()["nome"] is None
    assert client.get(f"/api/pix/numero/{COMUM}").json()["escolhido"]["cpf_cnpj"] == "99988877766"
    assert (
        client.put(f"/api/pix/numero/{COMUM}/titular", json={"cpf_cnpj": "12345678901"}, headers=H).status_code == 422
    )
    assert client.delete(f"/api/pix/numero/{COMUM}/titular", headers=H).status_code == 200
    assert client.delete(f"/api/pix/numero/{COMUM}/titular", headers=H).status_code == 404
    login(client, "leitor")
    assert (
        client.put(f"/api/pix/numero/{COMUM}/titular", json={"cpf_cnpj": "99988877766"}, headers=H).status_code == 403
    )


def test_usar_em_lote(banco):
    pix.importar(banco, CSV1, "pix_1.csv", usuario="analista")
    # CONTATO: sem advertência → rótulo e titular; COMUM: advertência → ignorado; CONTA_B: sem titular
    r = pix.usar_em_lote(banco, [CONTATO, COMUM, CONTA_B], usuario="analista")
    assert (r["rotulados"], r["titulares_confirmados"]) == (1, 1) and set(r["ignorados"]) == {COMUM, CONTA_B}
    rotulo = banco.execute("SELECT rotulo FROM conversas WHERE numero = ?", (CONTATO,)).fetchone()[0]
    assert rotulo == "Fulano Sintético"
    esc = pix.detalhe(banco, CONTATO)["escolhido"]
    assert esc["cpf_cnpj"] == "11122233344" and esc["observacao"] == pix.OBS_LOTE
    assert banco.execute("SELECT estado FROM entidades WHERE id = ?", (esc["entidade_id"],)).fetchone()[0] == "ativa"

    # com o titular escolhido à mão, o número com advertência também pode ter o rótulo aplicado
    pix.escolher_titular(banco, COMUM, "99988877766", nome="Titular Anterior", usuario="analista")
    r = pix.usar_em_lote(banco, [COMUM, CONTATO], usuario="analista")
    assert (r["rotulados"], r["titulares_confirmados"]) == (2, 0)
    assert banco.execute("SELECT rotulo FROM conversas WHERE numero = ?", (COMUM,)).fetchone()[0] == "Titular Anterior"
