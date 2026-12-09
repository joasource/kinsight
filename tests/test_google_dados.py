"""Retorno do Google (etapa 2): leitores dos dados pequenos, ``importar_google`` e ``ler_dados_google``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.ingest.google import conta, datas, interpretar, inventario, leitura
from tests.google_sintetico import (
    ANDROID,
    EMAIL,
    GAIA,
    GAIA_OUTRO,
    OUTRO,
    gerar_dados,
    internos_dados,
    resumo_exportacao,
    subscriber,
    zip_bytes,
)


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


def rodar(cfg, inst, caso, conn, op, **params):
    t = tarefas.criar(inst, caso, conn, op, params, usuario="teste", origem="cli")
    t = tarefas.executar(cfg, t["id"])
    assert t["estado"] in ("concluida", "parcial"), t
    return t["resultado"]


def importar(cfg, inst, caso, conn, pasta, **params):
    r = rodar(cfg, inst, caso, conn, "importar_google", pasta=str(pasta), **params)
    return {f["email"]: f for f in r["fontes"]}


def parametros(conn, fonte_id):
    return json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0])


def contar(conn, sql, *a):
    return conn.execute(sql, a).fetchone()[0]


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("2025-08-24 21:24:09 Z", "2025-08-24T21:24:09Z"),
        ("2025-08-24 21:24:09 UTC", "2025-08-24T21:24:09Z"),
        ("May 22, 2023, 7:19:00 PM UTC", "2023-05-22T19:19:00Z"),
        ("Nov 3, 2025, 12:00:15 AM UTC", "2025-11-03T00:00:15Z"),
        ("2025-06-01T12:30:00.123Z", "2025-06-01T12:30:00Z"),
        ("2025-08-24 21:24:09", None),  # sem UTC explícito não se presume
        ("April 17, 1990", None),
        ("", None),
    ],
)
def test_datas(texto, esperado):
    assert datas.iso(texto) == esperado
    assert datas.dia("April 17, 1990") == "1990-04-17"


def test_subscriber_sem_a_tabela_prevista_avisa_e_le_o_resto():
    html = subscriber().replace(b"No Activity", b"<table><tr><th>Quando</th></tr><tr><td>x</td></tr></table>")
    d = conta.ler_subscriber(html)
    assert d.conta["nome"] == "Fulano Sintético" and d.conta["nascimento"] == "1990-04-17"
    assert d.conta["outros"] == {"Campo Que Não Existia": "valor novo"}
    assert d.conta["telefones"][0]["numero"] == "+5527999990000"
    assert not d.acessos and d.avisos


def test_importar_le_conta_aparelhos_acessos_e_agenda(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g")
    f = importar(cfg, inst, caso, conn, tmp_path / "g")
    d = f[EMAIL]["dados"]
    assert (d["conta"], d["aparelhos"], d["acessos"], d["eventos"], d["recusados"], d["avisos"]) == (
        True, 2, 4, 2, [], [],
    )  # fmt: skip
    assert f[OUTRO]["dados"]["acessos"] == 0 and f[OUTRO]["dados"]["conta"]

    par = parametros(conn, f[EMAIL]["fonte_id"])
    assert par["conta"]["nome"] == "Fulano Sintético"  # a exportação mais recente
    assert "madison" not in par["conta"]
    assert par["conta"]["diferencas"] == {"nome": ["Nome Antigo"]}
    a = {x["android_id"]: x for x in par["aparelhos"]}
    assert a[ANDROID]["imeis"][0] == "356938035643809" and a[ANDROID]["cadastro"] == "2023-05-22T19:19:00Z"
    assert a[ANDROID]["localizacao"]["nome"] == "Galaxy"
    assert [x["nome"] for x in par["localizacao"]["aparelhos"]] == ["iPhone velho"]
    assert par["localizacao"]["apagada_em"] == "2025-06-01T12:30:00Z" and par["localizacao"]["ligada"] is False
    assert par["waze"]["email"] == "fulano@x.com" and par["waze"]["contas_conectadas"] == ["Google: Fulano"]
    assert par["periodos"]["GoogleAccount.SubscriberInfo"]["inicio"] == "2025-01-01T00:00:00Z"
    assert "inicio" not in par["periodos"]["Timeline.Settings"]

    # duas linhas idênticas ficam; a parte repetida não soma; o Android ID em hex casa com o da ficha
    linhas = conn.execute("SELECT * FROM acessos_conta ORDER BY ts_epoch, ocorrencia").fetchall()
    assert [(x["tipo"], x["ocorrencia"]) for x in linhas] == [("login", 1), ("login", 2), ("logout", 1), ("falha", 1)]
    assert linhas[0]["android_id"] == ANDROID and linhas[3]["idfv"] == "ABCD-IDFV"
    assert contar(conn, "SELECT nome FROM contas WHERE numero = ?", f"google:{EMAIL}") == "Fulano Sintético"

    itens = conn.execute("SELECT * FROM audios ORDER BY ts_epoch").fetchall()
    assert [(i["app"], i["ts_fonte"], i["origem"]) for i in itens] == [("calendario", "agendado", "google")] * 2
    det = json.loads(itens[0]["detalhes"])
    assert det["repete"] == "FREQ=WEEKLY" and det["meet"].endswith("aaa-bbbb-ccc")
    assert det["ocorrencias_excluidas"] == ["2025-06-08T13:00:00Z"]
    assert json.loads(itens[1]["detalhes"])["excecao_de"] == "2025-06-15T13:00:00Z"
    nota = contar(conn, "SELECT notas FROM conversas WHERE app = 'calendario'")
    assert nota == f"Compartilhada com: conta Google {GAIA_OUTRO} ({OUTRO})"


def test_reler_nao_duplica_e_demais_depois_le_so_o_cadastro(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g")
    f = importar(cfg, inst, caso, conn, tmp_path / "g", demais="depois")[EMAIL]
    assert (f["dados"]["acessos"], f["dados"]["eventos"], f["dados"]["aparelhos"], f["adiados"]) == (4, 0, 2, 1)
    r = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=f["fonte_id"])
    r2 = r["fontes"][0]["dados"]
    assert r2["acessos_novos"] == 0 and r2 | {"acessos_novos": 4} == f["dados"]

    f2 = importar(cfg, inst, caso, conn, tmp_path / "g")[EMAIL]
    assert (f2["dados"]["eventos"], f2["adiados"]) == (2, 0)
    rodar(cfg, inst, caso, conn, "ler_dados_google")
    assert contar(conn, "SELECT count(*) FROM audios") == 2
    assert contar(conn, "SELECT count(*) FROM acessos_conta") == 4
    assert contar(conn, "SELECT count(*) FROM auditoria WHERE acao = 'ler_dados_google'") >= 4


def test_zip_interno_alterado_e_recusado(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g")
    f = importar(cfg, inst, caso, conn, tmp_path / "g")[OUTRO]
    nome = f"{OUTRO}.{GAIA_OUTRO}.GoogleAccount.SubscriberInfo_001.zip"
    conn.execute("DELETE FROM acessos_conta")
    conn.execute("UPDATE fontes SET parametros = json_remove(parametros, '$.conta') WHERE id = ?", (f["fonte_id"],))
    conn.commit()
    # o externo é trocado depois da importação: o interno já não confere com o cadastro
    membros = internos_dados() | {nome: zip_bytes({"Google Account/s.SubscriberInfo.html": subscriber(nome="Outro")})}
    gerar_dados(tmp_path / "g", membros)
    r = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=f["fonte_id"])
    d = r["fontes"][0]["dados"]
    assert d["recusados"] and "SHA-512" in d["recusados"][0] and not d["conta"]
    assert "conta" not in parametros(conn, f["fonte_id"])


def test_arquivo_grande_ao_lado_nao_recusa_o_resumo(cfg, inst, caso, conn, tmp_path, monkeypatch):
    nome = f"{EMAIL}.{GAIA}.MyActivity.MyActivity_001.zip"
    atividade = {"My Activity/Google Play Store/MyActivity.html": b"x" * 200_000}
    membros = internos_dados() | {nome: zip_bytes(atividade | resumo_exportacao("MyActivity", "MyActivity"))}
    gerar_dados(tmp_path / "g", membros)
    monkeypatch.setattr(leitura, "LIMITE", 100_000)
    r = rodar(cfg, inst, caso, conn, "importar_google", pasta=str(tmp_path / "g"))
    assert not [x for f in r["fontes"] for x in (f.get("dados") or {}).get("recusados", [])]
    pars = [json.loads(p[0]) for p in conn.execute("SELECT parametros FROM fontes")]
    assert any("MyActivity" in k for p in pars for k in p.get("periodos") or {})


def test_remover_fonte_leva_os_acessos(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g")
    f = importar(cfg, inst, caso, conn, tmp_path / "g")[EMAIL]
    conn.execute("DELETE FROM audios WHERE fonte_id = ?", (f["fonte_id"],))
    conn.execute("DELETE FROM fontes WHERE id = ?", (f["fonte_id"],))
    assert contar(conn, "SELECT count(*) FROM acessos_conta") == 0


def test_validar_sem_fonte_google(conn):
    from kinsight.tarefas.base import operacao

    op = operacao("ler_dados_google")
    with pytest.raises(ValueError, match="não tem fonte"):
        op.validar(op.Params(), conn)
    with pytest.raises(ValueError, match="só para fontes"):
        op.validar(op.Params(fonte_id=99), conn)
