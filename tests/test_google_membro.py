"""Arquivo do Google que é um membro do zip interno (``contentor_membro``, v42): abrir, pular e recusar."""

from __future__ import annotations

import hashlib
import io

import pytest

from kinsight.anexos_io import ArquivoIndisponivel, referencia
from kinsight.export.leitor.itens import _arquivo, _Presenca
from tests.google_sintetico import PROTOCOLO, texto_grande, zip_bytes

MEMBRO = "Drive/pasta/relatório.pdf"
CONTEUDO = texto_grande(7, 900_000)


@pytest.fixture
def anexo(conn, tmp_path):
    interno = zip_bytes({"Drive/outro.txt": texto_grande(8), MEMBRO: CONTEUDO})
    nome = "a@b.com.1.Drive.Drive_001.zip"
    externo = tmp_path / f"{PROTOCOLO}-1.zip"
    externo.write_bytes(zip_bytes({nome: interno}))
    fonte = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('google_telematico', ?, '2026-01-01T00:00:00Z')",
        (str(tmp_path),),
    ).lastrowid
    pai = conn.execute(
        "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho, tamanho) VALUES (?,?,?,?)",
        (fonte, externo.name, str(externo), externo.stat().st_size),
    ).lastrowid
    contentor = conn.execute(
        "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho, tamanho, contentor_pai_id, sha512) "
        "VALUES (?,?,?,?,?,?)",
        (fonte, nome, str(externo), len(interno), pai, hashlib.sha512(interno).hexdigest()),
    ).lastrowid
    item = conn.execute(
        "INSERT INTO audios(fonte_id, nome, tipo, contentor_id, contentor_offset, contentor_tamanho, contentor_membro) "
        "VALUES (?, 'relatório.pdf', 'audio', ?, 0, ?, ?)",
        (fonte, contentor, len(CONTEUDO), MEMBRO),
    ).lastrowid
    anexo = conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, tamanho, contentor_id, contentor_offset, contentor_tamanho, "
        "contentor_membro) VALUES (?, 1, 'documento', 'relatório.pdf', ?, ?, 0, ?, ?)",
        (item, len(CONTEUDO), contentor, len(CONTEUDO), MEMBRO),
    ).lastrowid
    conn.commit()
    return {"anexos": anexo, "audios": item, "externo": externo, "contentor": contentor}


@pytest.mark.parametrize("tabela", ["anexos", "audios"])
def test_abre_inteiro_pula_e_volta(conn, anexo, tabela):
    origem = referencia(conn, anexo[tabela], tabela)
    with origem.abrir() as f:
        assert f.read(10) + f.readall() == CONTEUDO
        f.seek(800_000)
        assert f.read(100) == CONTEUDO[800_000:800_100]
        f.seek(5)
        assert f.read(20) == CONTEUDO[5:25]
        assert f.seek(0, io.SEEK_END) == len(CONTEUDO)
    with origem.caminho_real() as p:
        assert p.read_bytes() == CONTEUDO and p.suffix == ".pdf"


def test_indice_apagado_e_refeito(conn, anexo, caso):
    origem = referencia(conn, anexo["anexos"])
    assert origem.sha256() == hashlib.sha256(CONTEUDO).hexdigest().upper()
    for idx in (caso.pasta / "indices_google").glob("*.idx"):
        idx.unlink()
    assert origem.sha256() == hashlib.sha256(CONTEUDO).hexdigest().upper()


def test_recusa_interno_trocado_e_tamanho_diferente(conn, anexo, caso):
    conn.execute("UPDATE anexos SET contentor_tamanho = 3 WHERE id = ?", (anexo["anexos"],))
    with pytest.raises(ArquivoIndisponivel, match="tamanho"):
        referencia(conn, anexo["anexos"]).abrir()
    conn.execute("UPDATE fonte_arquivos SET sha512 = ? WHERE id = ?", ("0" * 128, anexo["contentor"]))
    with pytest.raises(ArquivoIndisponivel, match="SHA-512"):
        referencia(conn, anexo["audios"], "audios").abrir()


def _linha(conn, contentor: int):
    return conn.execute("SELECT NULL AS arquivo_local, ? AS contentor_id, 'pdf' AS fmt", (contentor,)).fetchone()


def test_leitor_ao_vivo_acha_membro_e_mbox(conn, anexo):
    """O disco tem o zip externo: o tamanho do interno (ou do mbox) não pode ser comparado com o dele (as mídias do
    Google Fotos apareciam como "arquivo não disponível")."""
    interno = anexo["contentor"]
    mbox = conn.execute(
        "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho, tamanho, contentor_pai_id) "
        "SELECT fonte_id, zip_nome || '/Mail/x.mbox', zip_caminho, 123, id FROM fonte_arquivos WHERE id = ?",
        (interno,),
    ).lastrowid
    externo = conn.execute("SELECT contentor_pai_id FROM fonte_arquivos WHERE id = ?", (interno,)).fetchone()[0]
    for contentor in (externo, interno, mbox):
        assert _arquivo(conn, _linha(conn, contentor), "anexos", _Presenca(conn)) == (True, "pdf")
    with anexo["externo"].open("ab") as f:
        f.write(b"x")
    for contentor in (externo, interno, mbox):
        assert _arquivo(conn, _linha(conn, contentor), "anexos", _Presenca(conn)) == (False, None)
