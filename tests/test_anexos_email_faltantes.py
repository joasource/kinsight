"""Releitura que acrescenta os anexos que faltam nos e-mails já importados (Gmail e Apple)."""

import hashlib
import json
from pathlib import Path

import pytest

from kinsight import processamento, tarefas
from kinsight.anexos_io import referencia_da_linha
from kinsight.hashes import limpar_anexos_trocados
from kinsight.ingest.apple import mime
from kinsight.ingest.apple.itens.formatos import ler_email
from kinsight.ingest.google import inventario
from kinsight.ingest.google.hashes_pdf import interpretar, interpretar_carta
from tests import google_sintetico as s
from tests.apple_sintetico import ALVO, APPLE_ID, gerar_retorno, zip_stored
from tests.test_google_revisao import MBOX, PRE, _mensagem_com_imagem_no_corpo

GMAIL = b"X-GM-THRID: 1\r\nX-Gmail-Labels: Inbox\r\nDate: Tue, 3 Jun 2025 10:00:00 -0300\r\n"
EML = _mensagem_com_imagem_no_corpo()


@pytest.fixture(autouse=True)
def pdf(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))
    monkeypatch.setattr(inventario, "ler_carta", lambda c: interpretar_carta(Path(c).read_text(encoding="utf-8")))


def _rodar(cfg, inst, caso, conn, op, **params) -> dict:
    t = tarefas.criar(inst, caso, conn, op, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


def _importar_como_antes(cfg, inst, caso, conn, tmp_path, monkeypatch, origem):
    """Importa com a listagem antiga de partes, que deixava a imagem do corpo de fora."""
    pasta = tmp_path / origem
    with monkeypatch.context() as m:
        m.setattr(mime, "_outras_partes", lambda msg, listadas: [])
        if origem == "google":
            zips = {f"{PRE}.Mail.Messages_001.zip": s.zip_bytes({MBOX: s.mbox_bytes([(1, GMAIL + EML)])})}
            s.gerar_dados(pasta, s.internos_dados() | zips)
            t = _rodar(cfg, inst, caso, conn, "importar_google", pasta=str(pasta))
        else:
            gerar_retorno(pasta)
            membro = f"{ALVO}/{APPLE_ID}-{ALVO}/mail/MAIL/INBOX/1.eml"
            zip_stored(pasta / f"{ALVO}-MAIL-200.zip", {membro: EML})
            t = _rodar(cfg, inst, caso, conn, "importar_apple", pasta=str(pasta))
    assert t["estado"] in ("concluida", "parcial"), t["erro"]
    return pasta


def _anexos(conn):
    return conn.execute("SELECT * FROM anexos ORDER BY seq").fetchall()


@pytest.mark.parametrize("origem", ["google", "apple"])
def test_acrescenta_so_o_que_falta_e_nao_mexe_no_resto(cfg, inst, caso, conn, tmp_path, monkeypatch, origem):
    _importar_como_antes(cfg, inst, caso, conn, tmp_path, monkeypatch, origem)
    [antigo] = _anexos(conn)
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, criado_em) "
        "VALUES (?, 'pdf', 'analista', 'ok', 'corrigido', '2026-01-01T00:00:00Z')",
        (antigo["id"],),
    )
    conn.commit()
    item = conn.execute("SELECT * FROM audios WHERE app = 'email'").fetchone()
    email_antes = conn.execute("SELECT * FROM emails").fetchone()

    t = _rodar(cfg, inst, caso, conn, "completar_anexos_email")
    assert t["estado"] == "concluida", t
    r = t["resultado"]
    assert (r["acrescentados"], r["emails_completados"], r["indices_divergentes"]) == (1, 1, 0), r

    primeiro, novo = _anexos(conn)
    assert dict(primeiro) == dict(antigo)
    assert conn.execute("SELECT count(*) FROM extracoes").fetchone()[0] == 1
    assert (novo["seq"], novo["nome"], novo["tipo"], novo["vinculo"]) == (2, "print.png", "imagem", "email")
    assert novo["membro"] == antigo["membro"] and novo["origem_id"] == antigo["origem_id"].replace("#anexo0", "#anexo1")
    with referencia_da_linha(conn, novo, "anexos").abrir() as f:
        assert hashlib.sha256(f.read()).hexdigest().upper() == novo["sha256"]
    depois = conn.execute("SELECT * FROM audios WHERE id = ?", (item["id"],)).fetchone()
    assert {**dict(depois), "detalhes": None} == {**dict(item), "detalhes": None}
    fichas = json.loads(depois["detalhes"])["anexos_do_email"]
    esperado = ler_email(GMAIL + EML if origem == "google" else EML).anexos
    assert [(a["nome"], a["sha256"], a["indice"]) for a in fichas] == [
        (a["nome"], a["sha256"], a["indice"]) for a in esperado
    ]
    assert dict(conn.execute("SELECT * FROM emails").fetchone()) == dict(email_antes)
    assert processamento.situacao(conn, cfg)

    r = _rodar(cfg, inst, caso, conn, "completar_anexos_email")["resultado"]
    assert r["acrescentados"] == 0 and len(_anexos(conn)) == 2


def test_original_diferente_nao_grava(cfg, inst, caso, conn, tmp_path, monkeypatch):
    _importar_como_antes(cfg, inst, caso, conn, tmp_path, monkeypatch, "apple")
    conn.execute("UPDATE audios SET sha256 = 'X' WHERE app = 'email'")
    conn.commit()
    t = _rodar(cfg, inst, caso, conn, "completar_anexos_email")
    assert t["estado"] == "parcial" and t["resultado"]["divergentes"] == 1 and len(_anexos(conn)) == 1


def test_anexo_gravado_diferente_nao_e_tocado(cfg, inst, caso, conn, tmp_path, monkeypatch):
    _importar_como_antes(cfg, inst, caso, conn, tmp_path, monkeypatch, "apple")
    conn.execute("UPDATE anexos SET sha256 = 'X'")
    conn.commit()
    r = _rodar(cfg, inst, caso, conn, "completar_anexos_email")["resultado"]
    assert r["indices_divergentes"] == 1 and [a["sha256"] for a in _anexos(conn)] == ["X"]


def test_limpar_anexos_trocados_mantem_a_linha_igual(cfg, inst, caso, conn, tmp_path, monkeypatch):
    _importar_como_antes(cfg, inst, caso, conn, tmp_path, monkeypatch, "apple")
    [a] = _anexos(conn)
    limpar_anexos_trocados(conn, a["audio_id"], {1: (a["sha256"], a["tamanho"])})
    assert [x["id"] for x in _anexos(conn)] == [a["id"]]
    limpar_anexos_trocados(conn, a["audio_id"], {1: ("outro", a["tamanho"])})
    assert _anexos(conn) == []
