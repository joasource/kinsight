"""Casos de borda do retorno do Google: zip recusado no meio da leitura, registro malformado e entregas incompletas."""

import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from kinsight import tarefas
from kinsight.ingest import remover_fonte
from kinsight.ingest.apple.itens.formatos import Linha, data_ics, ler_email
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


def test_linha_so_de_digitos_no_meio_da_pagina_e_pedaco_do_hash():
    sha = "a" * 60 + "123" + "b" * 65
    linhas = [f"preambulo x.zip:SHA512-{'0' * 128}y.zip:", f"SHA512-{sha[:60]}", "123", sha[63:], "7"]
    texto = "\n".join(linhas) + f"\n\fz.zip:SHA512-{'1' * 128}\n2\n"
    r = interpretar(texto)
    assert (r.de("y.zip"), r.de("z.zip"), r.ilegiveis) == (sha, "1" * 128, 0)


def _wa_com_md5_ilegivel() -> dict:
    wa = f"wa_{s.FONE_WA}"
    membros = s._wa(wa, "Media_WhatsApp Images_IMG-20240312-WA0001.jpg", b"foto um" * 50)
    ficha = next(x for x in membros if x.endswith(".json"))
    membros[ficha] = json.dumps(json.loads(membros[ficha]) | {"md5": "###invalido"}).encode()
    return membros | s._wa("sig_5527999990000", "mensagens.bin", b"outro aplicativo")


def test_backup_md5_ilegivel_nao_sai_como_conferido_e_pasta_desconhecida_e_avisada(cfg, inst, caso, conn, tmp_path):
    internos = s.internos_dados() | {f"{PRE}.DriveMobileBackups.Backup_001.zip": s.zip_bytes(_wa_com_md5_ilegivel())}
    s.gerar_dados(tmp_path / "g", internos)
    t = _rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "g"))
    detalhes = [json.loads(r[0]) for r in conn.execute("SELECT detalhes FROM audios WHERE app = 'whatsapp'")]
    assert detalhes and not any(d["backup_google"].get("md5_conferido") for d in detalhes)
    assert "sig_5527999990000" in json.dumps(t["resultado"], ensure_ascii=False)


def test_importacao_com_zip_recusado_na_leitura_sai_parcial(cfg, inst, caso, conn, tmp_path):
    drive = bytearray(s.zip_bytes(s.membros_drive()))
    drive[drive.rfind(b"PK\x01\x02") + 16] ^= 0xFF
    s.gerar_dados(tmp_path / "g", s.internos_dados() | {f"{PRE}.Drive.Drive_001.zip": bytes(drive)})
    t = _rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "g"))
    assert t["estado"] == "parcial", t["mensagem"]


def test_remover_outra_fonte_nao_zera_a_conta_dos_acessos(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados())
    _rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "g"))
    sql = "SELECT count(*), count(conta_id) FROM acessos_conta"
    antes = tuple(conn.execute(sql).fetchone())
    assert antes[1]
    outra = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', '/x', '2026-01-01T00:00:00Z')"
    ).lastrowid
    conn.commit()
    remover_fonte(conn, outra)
    assert tuple(conn.execute(sql).fetchone()) == antes


@pytest.mark.parametrize(
    "cabecalho",
    [
        b"Date: Fri, 31 Dec 9999 23:59:59 -0300",
        b"Content-Type: text/plain; charset=utf-7",
    ],
)
def test_email_malformado_nao_derruba_a_importacao(cfg, inst, caso, conn, tmp_path, cabecalho):
    ruim = b"From: a@x.com\r\n" + cabecalho + b"\r\n\r\n+2AA-"
    emails = [(1, s.email_bytes(1, "Inbox")), (2, ruim), (3, s.email_bytes(3, "Inbox"))]
    s.gerar_dados(
        tmp_path / "g", s.internos_dados() | {f"{PRE}.Mail.Messages_001.zip": s.zip_bytes({MBOX: s.mbox_bytes(emails)})}
    )
    t = _rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "g"))
    assert t["estado"] == "concluida", (t["erro"], t["mensagem"])
    assert conn.execute("SELECT count(*) FROM audios WHERE app = 'email'").fetchone()[0] == 3


def test_evento_de_agenda_com_data_que_nao_cabe_fica_sem_data():
    linha = Linha("DTSTART", {}, "99991231T235959")
    assert data_ics(linha, ZoneInfo("America/Sao_Paulo")) == (None, False)


def test_zip_interno_ilegivel_e_produto_sem_leitor_nao_descartam_os_outros(tmp_path):
    internos = s.internos_dados() | {
        f"{PRE}.Keep.Content_001.zip": s.zip_bytes({"Keep/nota.json": b"{}"}),
        f"{PRE}.Drive.Drive_001.zip": b"PK isto nao e zip",
    }
    s.gerar_dados(tmp_path / "g", internos)
    inv = inventario.varrer(tmp_path / "g")
    assert [e.erro for e in inv.externos] == [None] and inv.externos[0].internos
    assert len(inv.externos[0].ruins) == 1
    assert any("ainda não lê: Keep" in a for a in inv.avisos)


def test_message_information_que_chega_depois_traz_as_acoes(cfg, inst, caso, conn, tmp_path):
    todos = s.internos_dados() | s.internos_gmail()
    depois = {k: v for k, v in todos.items() if "MessageInformation" in k}
    assert depois
    g = tmp_path / "g"
    g.mkdir()
    (g / f"{s.PROTOCOLO}-1.zip").write_bytes(s.zip_bytes({k: v for k, v in todos.items() if k not in depois}))
    (g / "Valores de Hash 1.pdf").write_text(s.texto_pdf(todos), encoding="utf-8")
    _rodar(cfg, inst, caso, conn, pasta=str(g))
    sql = "SELECT count(*) FROM acessos_conta WHERE tipo = 'email'"
    assert conn.execute(sql).fetchone()[0] == 0
    (g / f"{s.PROTOCOLO}-2.zip").write_bytes(s.zip_bytes(depois))
    _rodar(cfg, inst, caso, conn, pasta=str(g))
    assert conn.execute(sql).fetchone()[0] > 0


def _mensagem_com_imagem_no_corpo() -> bytes:
    """O formato comum do Gmail: imagem colada dentro do ``related``, com um PDF anexado ao lado."""
    return b"\r\n".join(
        [
            b"From: a@x.com",
            b"MIME-Version: 1.0",
            b"Content-Type: multipart/mixed; boundary=M",
            b"",
            b"--M",
            b"Content-Type: multipart/related; boundary=R",
            b"",
            b"--R",
            b"Content-Type: text/html",
            b"",
            b"<img src=cid:i>",
            b"--R",
            b"Content-Type: image/png; name=print.png",
            b"Content-Disposition: inline; filename=print.png",
            b"Content-ID: <i>",
            b"",
            b"png",
            b"--R--",
            b"--M",
            b"Content-Type: application/pdf",
            b"Content-Disposition: attachment; filename=c.pdf",
            b"",
            b"%PDF",
            b"--M--",
            b"",
        ]
    )


def test_imagem_colada_no_corpo_e_email_que_e_so_um_arquivo_sao_anexos():
    assert [a["nome"] for a in ler_email(_mensagem_com_imagem_no_corpo()).anexos] == ["c.pdf", "print.png"]
    so_arquivo = b"Content-Type: application/pdf\r\nContent-Disposition: attachment; filename=s.pdf\r\n\r\n%PDF"
    assert [a["nome"] for a in ler_email(so_arquivo).anexos] == ["s.pdf"]
