"""Arquivo protegido por senha (PDF, Office): detecção, verificação de senha e catálogo/estado do caso
(kinsight.midia.protecao) — arquivos SINTÉTICOS gerados no próprio teste."""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from kinsight.midia import protecao
from tests.test_midia import pdf_texto

pikepdf = pytest.importorskip("pikepdf")
pytestmark = pytest.mark.skipif(not shutil.which("pdftotext"), reason="precisa do poppler")


@pytest.fixture(scope="module")
def pdf_protegido(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("protecao")
    aberto = d / "aberto.pdf"
    aberto.write_bytes(pdf_texto(["SEM SENHA"]))
    protegido = d / "protegido.pdf"
    with pikepdf.open(aberto) as p:
        p.save(protegido, encryption=pikepdf.Encryption(owner="dono", user="1234"))
    return protegido


@pytest.fixture(scope="module")
def pdf_aberto(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("protecao_aberta")
    p = d / "aberto.pdf"
    p.write_bytes(pdf_texto(["SEM SENHA"]))
    return p


def test_detectar_pdf_protegido(pdf_protegido, pdf_aberto):
    assert protecao.detectar(pdf_protegido) == "pdf"
    assert protecao.detectar(pdf_aberto) is None


def test_abrir_pdf_confere_de_verdade(pdf_protegido):
    assert protecao.abrir(pdf_protegido, "1234", "pdf") is True
    assert protecao.abrir(pdf_protegido, "senha-errada", "pdf") is False


def test_tentar_lista(pdf_protegido):
    assert protecao.tentar_lista(pdf_protegido, "pdf", ["outra", "1234", "mais-outra"]) == "1234"
    assert protecao.tentar_lista(pdf_protegido, "pdf", ["outra", "errada"]) is None
    assert protecao.tentar_lista(pdf_protegido, "pdf", []) is None


def test_arquivo_comum_nao_e_protegido(tmp_path):
    p = tmp_path / "nota.txt"
    p.write_text("não é um PDF nem um Office")
    assert protecao.detectar(p) is None


@pytest.mark.skipif(not shutil.which("soffice"), reason="precisa do LibreOffice")
def test_docx_comum_nao_e_protegido(tmp_path):
    """Regressão: um .docx comum (zip OOXML, sem senha) não pode ser acusado como protegido."""
    txt = tmp_path / "nota.txt"
    txt.write_text("conteúdo de teste")
    subprocess.run(
        ["soffice", "--headless", "--convert-to", "docx", str(txt), "--outdir", str(tmp_path)],
        check=True,
        capture_output=True,
        timeout=60,
    )
    docx = tmp_path / "nota.docx"
    assert docx.is_file()
    assert protecao.detectar(docx) is None


def test_office_protegido_detectado(tmp_path, monkeypatch):
    """Sem um .docx com senha à mão para gerar no teste (o LibreOffice não dá isso pela linha de comando): confere
    a lógica do wrapper sobre a API documentada do msoffcrypto-tool (is_encrypted), não o arquivo em si."""
    msoffcrypto = pytest.importorskip("msoffcrypto")

    class _ArquivoFalso:
        def __init__(self, f):
            pass

        def is_encrypted(self):
            return True

    monkeypatch.setattr(msoffcrypto, "OfficeFile", _ArquivoFalso)
    cfb = tmp_path / "protegido.docx"
    cfb.write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 20)  # só o suficiente para o cabeçalho reconhecer como Office
    assert protecao._office_protegido(cfb) is True


def test_zip_legado_protegido(tmp_path):
    """Zip comum (não Office) com senha antiga (ZipCrypto, criado pelo utilitário zip): detectado como "zip", não
    "office" (o cabeçalho PK é o mesmo dos dois; quem desempata é o msoffcrypto-tool dizer que não é Office)."""
    pytest.importorskip("pyzipper")
    if not shutil.which("zip"):
        pytest.skip("precisa do utilitário zip")
    conteudo = tmp_path / "arquivo.txt"
    conteudo.write_text("conteúdo de teste")
    protegido = tmp_path / "legado.zip"
    subprocess.run(
        ["zip", "-P", "abc123", str(protegido), conteudo.name], check=True, cwd=tmp_path, capture_output=True
    )

    assert protecao.detectar(protegido) == "zip"
    assert protecao.abrir(protegido, "abc123", "zip") is True
    assert protecao.abrir(protegido, "senha-errada", "zip") is False


def test_zip_aes_protegido(tmp_path):
    """Zip com senha moderna (AES, via pyzipper): mesma detecção e mesma verificação de senha que o ZipCrypto."""
    pyzipper = pytest.importorskip("pyzipper")
    protegido = tmp_path / "aes.zip"
    with pyzipper.AESZipFile(protegido, "w", encryption=pyzipper.WZ_AES) as z:
        z.setpassword(b"abc123")
        z.writestr("arquivo.txt", "conteúdo de teste")

    assert protecao.detectar(protegido) == "zip"
    assert protecao.abrir(protegido, "abc123", "zip") is True
    assert protecao.abrir(protegido, "senha-errada", "zip") is False


def test_zip_comum_nao_e_protegido(tmp_path):
    """Regressão: um zip comum sem senha não pode ser acusado como protegido."""
    pytest.importorskip("pyzipper")
    conteudo = tmp_path / "arquivo.txt"
    conteudo.write_text("conteúdo de teste")
    comum = tmp_path / "comum.zip"
    with zipfile.ZipFile(comum, "w") as z:
        z.write(conteudo, conteudo.name)

    assert protecao.detectar(comum) is None


# ─── Catálogo e estado por conteúdo (banco do caso) ──────────────────────────


def test_catalogo_e_estado(conn, pdf_protegido):
    assert protecao.senhas_conhecidas(conn) == []
    sid = protecao.registrar_senha(conn, "1234", "manual", "teste")
    assert protecao.senhas_conhecidas(conn) == ["1234"]
    sid2 = protecao.registrar_senha(conn, "1234", "manual", "teste")  # já existia: devolve a mesma
    assert sid == sid2

    assert protecao.tentar_catalogo(conn, pdf_protegido, "pdf") == "1234"

    chave = "conteudo-de-teste"
    assert protecao.consultar(conn, chave) is None
    protecao.marcar_protegido(conn, chave, "pdf")
    r = protecao.consultar(conn, chave)
    assert r["estado"] == "protegido" and r["senha_id"] is None

    protecao.marcar_protegido(conn, chave, "pdf")  # já havia registro: não regride o estado
    assert protecao.consultar(conn, chave)["estado"] == "protegido"

    protecao.marcar_aberto(conn, chave, "pdf", sid)
    r = protecao.consultar(conn, chave)
    assert r["estado"] == "aberto" and r["senha_id"] == sid
