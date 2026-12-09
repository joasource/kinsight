"""Retorno do Google (etapa 3): Gmail em itens, anexos, lixeira, apagados, parte repetida e ações com IP."""

from __future__ import annotations

import hashlib
import json

import pytest

from kinsight.anexos_io import referencia
from kinsight.db import SCHEMA_VERSION
from kinsight.ingest.google import acessos, cruzar, gmail, inventario, mensagens
from kinsight.ingest.google.hashes_pdf import interpretar
from tests.google_sintetico import (
    EMAIL,
    IMAGEM_INLINE,
    IP_USUARIO,
    MSG_REPETIDA,
    OUTRO,
    PDF_ANEXO,
    gerar_dados,
    internos_dados,
    internos_gmail,
)
from tests.test_google_dados import contar, importar, parametros, rodar


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


def item(conn, sid):
    r = conn.execute(
        "SELECT * FROM audios WHERE app = 'email' AND json_extract(detalhes, '$.gmail.server_id') = ?", (str(sid),)
    ).fetchone()
    return r, json.loads(r["detalhes"])


@pytest.fixture
def importado(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g", internos_dados() | internos_gmail())
    return importar(cfg, inst, caso, conn, tmp_path / "g")


def test_emails_viram_itens(conn, importado):
    f = importado[EMAIL]
    g = f["dados"]["gmail"]
    assert (g["mboxes"], g["emails"], g["repetidos"], g["alterados"], g["recusados"]) == (3, 8, 7, 0, []), g
    assert importado[OUTRO]["dados"]["gmail"]["emails"] == 1
    r = gmail.resumo(conn, f["fonte_id"])
    assert (r["emails"], r["enviados"], r["lixeira"], r["apagados"], r["anexos"]) == (8, 2, 1, 1, 3)
    assert contar(conn, "SELECT count(*) FROM audios WHERE app = 'email' AND duplicata_de IS NOT NULL") == 0

    r, d = item(conn, 1001)
    assert r["de_titular"] == 0 and r["nome"] == "Nas duas" and r["ts_utc"] == "2025-06-03T13:00:00Z"
    assert r["texto"].startswith("Assunto: Nas duas") and r["msg_uid"] == MSG_REPETIDA
    assert d["gmail"]["categoria"] == "Pessoal" and d["gmail"]["rotulos"] == ["Caixa de entrada", "Não lido"]
    assert d["gmail"]["entrega"]["ip_conexao"] == "198.51.100.25"
    assert d["tambem_nas_contas"] == [OUTRO] and len(d["origem"]) == 2  # parte principal e repetida

    r, d = item(conn, 1002)
    assert r["de_titular"] == 1 and d["gmail"]["datas"]["aberto"] == "2025-06-03T14:00:00Z"
    r, d = item(conn, 1004)
    assert (r["deleted"], r["estado_origem"], d["gmail"]["apagado_em"]) == (1, "Lixeira", "2025-06-04T10:00:00Z")
    assert d["gmail"]["historico"][0]["acao"] == "moveu para a Lixeira"
    assert d["gmail"]["historico"][2]["acao"] == "removeu: rótulo interno ^zz"
    r, d = item(conn, 2001)
    assert (r["deleted"], r["estado_origem"], d["gmail"]["apagado_em"]) == (
        1, "Apagado definitivamente", "2025-07-01T09:00:00Z",
    )  # fmt: skip
    r, _ = item(conn, 1005)
    assert (r["deleted"], r["estado_origem"]) == (0, "Spam")
    _, d = item(conn, 1006)
    assert "Meu rótulo, com vírgula" in d["gmail"]["rotulos"]
    r, d = item(conn, 1007)
    assert r["msg_uid"] == "gmail:1007" and r["ts_utc"] == "2025-06-03T13:00:05Z" and d["gmail"]["sem_informacao"]
    assert parametros(conn, importado[OUTRO]["fonte_id"])["gmail"]["sem_informacao"] is True
    assert parametros(conn, f["fonte_id"])["gmail"]["sem_informacao"] is False


def test_anexos_abrem_com_sha256_conferido(conn, importado):
    r, _ = item(conn, 1002)
    anexos = conn.execute("SELECT * FROM anexos WHERE audio_id = ? ORDER BY seq", (r["id"],)).fetchall()
    assert [a["nome"] for a in anexos] == ["comprovante.pdf", "logo.png", "Encaminhado sintético.eml"]
    for a, esperado in zip(anexos, (PDF_ANEXO, IMAGEM_INLINE), strict=False):
        with referencia(conn, a["id"]).abrir() as f:
            dados = f.read()
        assert dados == esperado and hashlib.sha256(dados).hexdigest().upper() == a["sha256"]
    mbox = conn.execute("SELECT * FROM fonte_arquivos WHERE id = ?", (anexos[0]["contentor_id"],)).fetchone()
    assert mbox["categoria"] == "mbox" and mbox["sha256"] and mbox["sha512"] and mbox["contentor_pai_id"]


def test_acoes_com_ip_viram_acessos_fora_dos_logins(cfg, conn, importado):
    f = importado[EMAIL]["fonte_id"]
    linhas = conn.execute("SELECT * FROM acessos_conta WHERE tipo = 'email' ORDER BY ts_epoch, id").fetchall()
    assert [(x["tipo_original"], x["ip"], x["ocorrencia"]) for x in linhas] == [
        ("Gmail: moveu para a Lixeira", IP_USUARIO, 1),
        ("Gmail: moveu para a Lixeira", IP_USUARIO, 2),
        ("Gmail: apagou definitivamente", "2001:db8::7", 1),
    ]
    assert [x["item_id"] for x in linhas] == [item(conn, 1004)[0]["id"]] * 2 + [item(conn, 2001)[0]["id"]]
    assert gmail.resumo(conn, f)["acoes_ip"] == 3
    ips = {r[0] for r in conn.execute("SELECT ip FROM acessos_conta")}
    assert "198.51.100.25" not in ips  # o IP do servidor que entregou ao Gmail não é acesso
    assert not any(x["ip"] == IP_USUARIO for x in cruzar.ips_comuns(conn))  # só a conta principal usou
    from zoneinfo import ZoneInfo

    assert acessos.listar(conn, ZoneInfo("America/Sao_Paulo"), tipo="email")[0] == 3


def test_reler_pula_o_que_ja_foi_lido(cfg, inst, caso, conn, importado):
    antes = [contar(conn, f"SELECT count(*) FROM {t}") for t in ("audios", "anexos", "acessos_conta", "fonte_arquivos")]
    r = rodar(cfg, inst, caso, conn, "ler_dados_google")
    g = {x["dados"]["gmail"]["pulados"]: x["dados"]["gmail"]["mboxes"] for x in r["fontes"]}
    assert g == {3: 0, 1: 0}
    assert antes == [
        contar(conn, f"SELECT count(*) FROM {t}") for t in ("audios", "anexos", "acessos_conta", "fonte_arquivos")
    ]
    r = rodar(cfg, inst, caso, conn, "ler_dados_google", gmail=False)
    assert all(x["dados"].get("gmail") is None for x in r["fontes"])


def test_parte_repetida_alterada_vira_item_proprio(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g", internos_gmail(alterado=True))
    f = importar(cfg, inst, caso, conn, tmp_path / "g")[EMAIL]
    g = f["dados"]["gmail"]
    assert (g["emails"], g["repetidos"], g["alterados"]) == (9, 6, 1)
    assert any("conteúdo diferente" in a for a in g["avisos"])


def test_demais_para_depois_nao_le_o_gmail(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g", internos_dados() | internos_gmail())
    f = importar(cfg, inst, caso, conn, tmp_path / "g", demais="depois")[EMAIL]
    assert f["dados"]["gmail"]["mboxes"] == 0
    assert contar(conn, "SELECT count(*) FROM audios WHERE app = 'email'") == 0


def test_objetos_colados():
    assert mensagens.objetos(' {"a": 1}{"a": 2}\n') == [{"a": 1}, {"a": 2}]
    with pytest.raises(ValueError):
        mensagens.objetos('{"a": 1} lixo')
    assert mensagens.ip_de_conexao("não é base64") == "não é base64"
    assert SCHEMA_VERSION >= 41


def test_filtro_categoria_triagem_e_api(cfg, inst, caso, conn, importado):
    from kinsight.cruzamento import cruzamento
    from kinsight.filtros_prontos import FILTROS
    from kinsight.pipeline.blocos import planejar
    from kinsight.processamento import situacao
    from kinsight.query import Filtros

    def ids(f):
        where, p = f.sql("America/Sao_Paulo")
        sql = "SELECT a.id FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id LEFT JOIN revisoes r ON "
        return {r[0] for r in conn.execute(sql + f"r.audio_id = a.id WHERE {where}", p)}

    def itens(*sids):
        return {item(conn, s)[0]["id"] for s in sids}

    assert ids(Filtros(categoria_gmail=["Promoções"])) == itens(1004)
    assert ids(Filtros(categoria_gmail=["Pessoal", "Enviados"])) == itens(1001, 1002, 1003)
    assert any(f[0] == "emails-pessoais" for f in FILTROS)

    def planejados(**kw):
        return {i.audio_id for c in planejar(conn, **kw).conversas for b in c.blocos for i in b}

    promo = itens(1004)
    assert not promo & planejados() and promo <= planejados(incluir_promocoes=True)
    assert itens(1006) <= planejados()  # Atualizações entram
    s = situacao(conn, cfg)["classificacao"]
    assert s["gmail_promocoes"] == 1
    assert situacao(conn, cfg, promocoes=True)["classificacao"]["classificaveis"] == s["classificaveis"] + 1
    (e,) = cruzamento(conn)["emails_em_contas"]
    assert e["assunto"] == "Nas duas" and {c["conta"] for c in e["contas"]} == {EMAIL, OUTRO}


def test_anexo_do_email_sai_com_o_tamanho_da_parte(api, conn, importado):
    anexos = conn.execute("SELECT id, tamanho FROM anexos WHERE contentor_parte IS NOT NULL ORDER BY id").fetchall()
    assert anexos
    for a in anexos:
        r = api.get(f"/api/anexos/{a['id']}/arquivo")
        assert r.status_code == 200 and len(r.content) == a["tamanho"]
        assert r.headers.get("content-length", str(a["tamanho"])) == str(a["tamanho"])
        parte = api.get(f"/api/anexos/{a['id']}/arquivo", headers={"range": "bytes=2-5"})
        assert parte.content == r.content[2:6]
