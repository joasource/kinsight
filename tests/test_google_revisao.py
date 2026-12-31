"""Casos de borda do retorno do Google: zip recusado no meio da leitura, registro malformado e entregas incompletas."""

import json
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.ingest.google import inventario
from kinsight.ingest.google.hashes_pdf import interpretar, interpretar_carta
from tests import google_sintetico as s

PRE = f"{s.EMAIL}.{s.GAIA}"
MBOX = "Mail/All mail Including Spam and Trash.mbox"


@pytest.fixture(autouse=True)
def pdf(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))
    monkeypatch.setattr(inventario, "ler_carta", lambda c: interpretar_carta(Path(c).read_text(encoding="utf-8")))


def _rodar(cfg, inst, caso, conn, op="importar_google", **params) -> dict:
    t = tarefas.criar(inst, caso, conn, op, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


def _mbox_recusado_no_fim(emails: list) -> bytes:
    """CRC errado no diretório do zip: a passada grava tudo e só no fim recusa."""
    z = bytearray(s.zip_bytes({MBOX: s.mbox_bytes(emails)}))
    z[z.rfind(b"PK\x01\x02") + 16] ^= 0xFF
    return bytes(z)


def test_email_nao_cai_na_conversa_de_outra_pessoa_depois_de_um_zip_recusado(cfg, inst, caso, conn, tmp_path):
    def email(n, de):
        return n, s.email_bytes(n, "Inbox", de=de)

    internos = s.internos_dados() | {
        f"{PRE}.Mail.Messages_001.zip": _mbox_recusado_no_fim([email(1, "a@x.com"), email(2, "b@x.com")]),
        f"{PRE}.Mail.Messages_002.zip": s.zip_bytes(
            {MBOX: s.mbox_bytes([email(3, "c@x.com"), email(4, "a@x.com"), email(5, "b@x.com")])}
        ),
    }
    s.gerar_dados(tmp_path / "g", internos)
    t = _rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "g"))
    assert t["estado"] in ("concluida", "parcial"), t["erro"]
    linhas = conn.execute(
        "SELECT a.remetente, c.jid FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE a.app = 'email'"
    ).fetchall()
    assert len(linhas) == 3
    assert all(jid == f"mail:{de}" for de, jid in linhas), [tuple(r) for r in linhas]


def _atividade(conn) -> list[dict]:
    pars = (json.loads(r[0] or "{}") for r in conn.execute("SELECT parametros FROM fontes"))
    return [p["atividade"] for p in pars if p.get("atividade")]


def test_reler_a_atividade_sem_um_zip_ja_lido_mantem_as_exclusoes(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_atividade())
    _rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "g"))
    antes = _atividade(conn)
    assert antes and antes[0]["exclusoes"]["acoes"]

    # Os zips já lidos saem do disco e chega um zip novo.
    next((tmp_path / "g").glob("*.zip")).rename(tmp_path / "fora.zip")
    novo = {f"{PRE}.MyActivity.MyActivity_009.zip": s.zip_bytes({"My Activity/Search/MyActivity.html": s.pagina()})}
    (tmp_path / "g" / f"{s.PROTOCOLO}-2.zip").write_bytes(s.zip_bytes(novo))
    (tmp_path / "g" / "Valores de Hash 108000000.pdf").write_text(s.texto_pdf(novo), encoding="utf-8")
    t = _rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "g"))
    assert _atividade(conn)[0]["exclusoes"] == antes[0]["exclusoes"], (t["estado"], t["erro"])
