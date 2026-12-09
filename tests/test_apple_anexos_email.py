"""Etapa 3b: anexos de e-mail da Apple abrem (parte MIME dentro do .eml lido do zip) e conferem o SHA-256."""

from __future__ import annotations

import hashlib
import json
import shutil
from email import message_from_bytes
from email.message import EmailMessage
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.anexos_io import ArquivoIndisponivel, abrir_anexo, referencia
from tests.apple_sintetico import ALVO, APPLE_ID, gerar_retorno, zip_stored

PDF = b"%PDF-1.4 sintetico " + bytes(range(256)) * 4
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40
LOGO = b"\x89PNG\r\n\x1a\n" + b"logo"
INTERNO = b"From: a@b.com\r\nSubject: Encaminhado\r\n\r\ncorpo interno\r\n"


def _eml() -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "joao@exemplo.com", APPLE_ID, "Documentos"
    m["Date"], m["Message-ID"] = "Fri, 19 Sep 2025 10:00:00 -0300", "<m3b-1@exemplo.com>"
    m.set_content("Seguem os arquivos.")
    m.add_attachment(PDF, maintype="application", subtype="pdf", filename="contrato.pdf")
    m.add_attachment(PNG, maintype="image", subtype="png", filename="foto.png")
    m.add_attachment(PDF + b"2", maintype="application", subtype="octet-stream", filename="extrato.pdf")
    m.add_attachment(PDF + b"3", maintype="aplication", subtype="pdf", filename="erro.pdf")  # erro real do alvo
    m.add_attachment(LOGO, maintype="image", subtype="png", disposition="inline", cid="<logo@x>")
    m.add_attachment(message_from_bytes(INTERNO))  # message/rfc822 de verdade: a mensagem aninhada
    return m.as_bytes()


def _retorno(pasta: Path) -> Path:
    gerar_retorno(pasta)
    pref = f"{ALVO}/{APPLE_ID}-{ALVO}"
    zip_stored(pasta / f"{ALVO}-MAIL-200.zip", {f"{pref}/mail/MAIL/INBOX/2025-09-19T13:00:00-1.eml": _eml()})
    return pasta


def _rodar(cfg, inst, caso, conn, nome="importar_apple", **params):
    t = tarefas.criar(inst, caso, conn, nome, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


@pytest.fixture
def lido(cfg, inst, caso, conn, tmp_path):
    pasta = _retorno(tmp_path / "r")
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida", t
    return pasta, t["resultado"]


def _anexos(conn):
    return conn.execute("SELECT * FROM anexos WHERE vinculo = 'email' ORDER BY audio_id, seq").fetchall()


def test_cada_parte_abre_e_confere(lido, conn):
    _, res = lido
    assert res["fontes"][0]["itens"]["emails_anexos"] == 6
    xs = _anexos(conn)
    assert [x["nome"] for x in xs] == [
        "contrato.pdf",
        "foto.png",
        "extrato.pdf",
        "erro.pdf",
        "anexo-5",
        "Encaminhado.eml",
    ]
    # MIME corrigido (octet-stream com nome .pdf, aplication/pdf) e tipo certo
    assert [x["mime"] for x in xs][:4] == ["application/pdf", "image/png", "application/pdf", "application/pdf"]
    assert [x["tipo"] for x in xs] == ["documento", "imagem", "documento", "documento", "imagem", "documento"]
    esperado = [PDF, PNG, PDF + b"2", PDF + b"3", LOGO]
    for x, dados in zip(xs[:5], esperado, strict=True):
        with abrir_anexo(conn, x["id"]) as f:
            lido_ = f.read()
        assert lido_ == dados and hashlib.sha256(dados).hexdigest().upper() == x["sha256"] and x["hash_ok"] == 1
        assert x["tamanho"] == len(dados) and x["arquivo_local"] is None and x["contentor_parte"] is not None
        assert referencia(conn, x["id"]).sha256() == x["sha256"].upper()
    with abrir_anexo(conn, xs[5]["id"]) as f:  # e-mail anexado: a mensagem inteira, abrível como .eml
        assert b"corpo interno" in f.read()
    d = json.loads(conn.execute("SELECT detalhes FROM audios WHERE app = 'email'").fetchone()[0])
    assert [a["inline"] for a in d["anexos_do_email"]] == [False, False, False, False, True, False]
    assert "anexos_nota" not in d


def test_anexo_adulterado_no_zip_e_recusado(lido, conn):
    pasta, _ = lido
    zp = pasta / f"{ALVO}-MAIL-200.zip"
    bruto = zp.read_bytes()
    import base64

    trecho = base64.encodebytes(PNG[:45])[:20]  # começo do base64 de foto.png dentro do .eml (único no arquivo)
    assert bruto.count(trecho) == 1
    zp.write_bytes(bruto.replace(trecho, trecho[:-1] + (b"B" if trecho[-1:] != b"B" else b"C")))  # mesmo tamanho
    xs = _anexos(conn)
    with pytest.raises(ArquivoIndisponivel, match="SHA-256"):
        abrir_anexo(conn, xs[1]["id"])
    assert abrir_anexo(conn, xs[0]["id"]).read() == PDF  # os outros anexos seguem conferindo


def test_zip_de_outro_tamanho_e_recusado(lido, conn):
    pasta, _ = lido
    (pasta / f"{ALVO}-MAIL-200.zip").open("ab").write(b"x")
    with pytest.raises(ArquivoIndisponivel, match="alterado"):
        abrir_anexo(conn, _anexos(conn)[0]["id"])


def test_reexecucao_nao_duplica_e_preserva_a_extracao(cfg, inst, caso, conn, lido):
    antes = [(x["id"], x["seq"]) for x in _anexos(conn)]
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, criado_em) "
        "VALUES (?, 'pdf', 'teste', 'ok', 'texto', '2025-01-01T00:00:00Z')",
        (antes[0][0],),
    )
    conn.commit()
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    assert t["estado"] == "concluida", t
    assert [(x["id"], x["seq"]) for x in _anexos(conn)] == antes
    assert conn.execute("SELECT count(*) FROM extracoes WHERE anexo_id = ?", (antes[0][0],)).fetchone()[0] == 1


def test_e_mail_sem_anexo_continua_sem_anexo(cfg, inst, caso, conn, tmp_path):
    gerar_retorno(tmp_path / "r")
    pref = f"{ALVO}/{APPLE_ID}-{ALVO}"
    simples = f"From: a@b.com\r\nTo: {APPLE_ID}\r\nSubject: oi\r\nDate: Mon, 1 Sep 2025 12:00:00 GMT\r\n\r\ntexto\r\n"
    zip_stored(tmp_path / "r" / f"{ALVO}-MAIL-200.zip", {f"{pref}/mail/MAIL/INBOX/a.eml": simples.encode()})
    assert _rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "r"))["estado"] == "concluida"
    assert not _anexos(conn)


def test_anexo_do_email_pela_api_sob_contrato_estrito(api, lido, conn):
    x = _anexos(conn)[0]
    r = api.get(f"/api/anexos/{x['id']}/arquivo")
    assert r.status_code == 200 and r.content == PDF and r.headers["content-type"].startswith("application/pdf")
    faixa = api.get(f"/api/anexos/{x['id']}/arquivo", headers={"Range": "bytes=5-9"})
    assert faixa.status_code == 206 and faixa.content == PDF[5:10]
    aid = x["audio_id"]
    d = api.get(f"/api/audios/{aid}")
    assert d.status_code == 200, d.text
    assert len(d.json()["anexos"]) == 6


def test_resultado_passa_pelo_contrato(lido):
    from kinsight.api.respostas import conferir
    from kinsight.api.respostas.operacoes.apple import ResultadoApple

    conferir(ResultadoApple, lido[1])


def test_relatorio_copia_o_anexo_do_email_com_hash(cfg, inst, caso, conn, lido, tmp_path):
    from kinsight.export.relatorio import copias

    assert hasattr(copias, "_copiar_do_zip")
    x = _anexos(conn)[0]
    destino = tmp_path / "copia.pdf"
    res = copias._copiar_do_zip(referencia(conn, x["id"]), destino, x["sha256"])
    assert destino.read_bytes() == PDF and res.get("situacao") != "diverge"


def test_mover_caso_leva_os_anexos_de_email_junto(lido, conn):
    """A fonte segue apontando para os mesmos zips; a parte é resolvida pelo .eml, sem caminho próprio."""
    x = _anexos(conn)[0]
    o = referencia(conn, x["id"])
    assert o.zip and o.parte is not None and o.sha256_parte == x["sha256"]
    novo = Path(o.zip).with_name("copia.zip")
    shutil.copy(o.zip, novo)
    conn.execute("UPDATE fonte_arquivos SET zip_caminho = ?", (str(novo),))
    conn.commit()
    assert abrir_anexo(conn, x["id"]).read() == PDF


def test_caso_v34_ganha_a_coluna_contentor_parte(conn):
    from kinsight.db import SCHEMA_VERSION, init_db

    conn.execute("ALTER TABLE anexos DROP COLUMN contentor_parte")
    conn.execute("PRAGMA user_version = 34")
    init_db(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert "contentor_parte" in {r[1] for r in conn.execute("PRAGMA table_info(anexos)")}


def test_relatorio_leva_o_anexo_do_email_e_o_leitor_nao(cfg, inst, caso, conn, lido, tmp_path):
    from kinsight import marcadores as mk
    from kinsight.casos import ler_config
    from kinsight.export import leitor as lt
    from kinsight.export import relatorio as rel

    mk.aplicar(conn, [r[0] for r in conn.execute("SELECT id FROM audios WHERE app = 'email'")], ["apple"], False, "t")
    conn.commit()
    cc = ler_config(conn, caso.slug)
    r = rel.gerar(conn, cc, caso.slug, tmp_path / "rel", usuario="a", marcadores=["apple"], so_marcadores=True)
    copias = [p.read_bytes() for p in (Path(r["pasta"]) / "arquivos").iterdir()]
    assert PDF in copias and PNG in copias  # byte a byte, decodificados da parte

    from docx import Document
    from openpyxl import load_workbook

    textos = []
    for caminho in sorted(Path(r["pasta"]).glob("*.docx")):
        doc = Document(str(caminho))
        textos += [p.text for p in doc.paragraphs]
        textos += [c.text for t in doc.tables for linha in t.rows for c in linha.cells]
    tudo = "\n".join(textos)
    assert "do material entregue pela Apple" in tudo and "anexo n.º 1 do e-mail" in tudo
    assert "Destinatários" in tudo and "Para: " in tudo and "Assunto" in tudo  # e-mail citado: De, Para e Assunto
    for fora in ("relatório de extração", "apagados no aparelho", "na base do aparelho", "dentro do UFDR", "1 zips"):
        assert fora not in tudo, fora
    wb = load_workbook(Path(r["pasta"]) / "relatorio.xlsx")
    aba = next(n for n in wb.sheetnames if n.startswith("Itens"))
    cab = next(wb[aba].values)
    assert "id_item_no_provedor" in cab and "id_item_ufdr" not in cab

    # O leitor exportado não leva e-mail (etapa 7 do leitor de e-mails: vão pelo Caso portátil): a prévia conta os que
    # ficam de fora e, sem outra conversa, não há pacote a gerar.
    conv = [r[0] for r in conn.execute("SELECT id FROM conversas WHERE app = 'email'")]
    assert lt.previa(conn, conv)["emails_fora"] >= 1
    with pytest.raises(ValueError, match="Nenhuma conversa"):
        lt.gerar(conn, cc, tmp_path / "leitor", usuario="a", conversas=conv)
