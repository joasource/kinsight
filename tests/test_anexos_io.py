"""Acesso aos bytes dos anexos (kinsight.anexos_io): arquivo solto e fatia de zip "stored" (retorno da Apple)."""

from __future__ import annotations

import io
import tarfile
import zipfile

import pytest

from kinsight.anexos_io import (
    ArquivoIndisponivel,
    abrir_anexo,
    caminho_real,
    existe,
    referencia,
    tem_arquivo_sql,
)
from kinsight.db import SCHEMA_VERSION, init_db

CONTEUDO = bytes(range(256)) * 40  # 10.240 bytes


def _zip_stored(caminho, membros: dict[str, bytes]) -> dict[str, tuple[int, int]]:
    """Grava um zip sem compressão; devolve nome → (início do dado, tamanho), como no diretório central."""
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_STORED) as z:
        for nome, dados in membros.items():
            z.writestr(nome, dados)
    achados = {}
    with zipfile.ZipFile(caminho) as z, open(caminho, "rb") as f:
        for i in z.infolist():
            f.seek(i.header_offset + 26)
            n, m = int.from_bytes(f.read(2), "little"), int.from_bytes(f.read(2), "little")
            achados[i.filename] = (i.header_offset + 30 + n + m, i.file_size)
    return achados


@pytest.fixture
def base(conn):
    conn.execute("INSERT INTO fontes(id, tipo, caminho, importado_em) VALUES (1, 'apple_telematico', '/x', 'agora')")
    conn.execute("INSERT INTO audios(id, fonte_id, nome, tipo) VALUES (1, 1, 'item', 'imagem')")
    conn.commit()
    return conn


def _anexo(conn, anexo_id, **campos):
    cols = {"id": anexo_id, "audio_id": 1, "seq": anexo_id, "tipo": "imagem", "nome": "foto.jpg"} | campos
    conn.execute(
        f"INSERT INTO anexos({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        list(cols.values()),
    )
    conn.commit()


def test_arquivo_solto_e_o_proprio_caminho(base, tmp_path):
    p = tmp_path / "solto.bin"
    p.write_bytes(CONTEUDO)
    _anexo(base, 1, arquivo_local=str(p))
    with abrir_anexo(base, 1) as f:
        assert f.read() == CONTEUDO
    with caminho_real(base, 1) as c:
        assert c == p
    assert p.exists() and existe(base, 1)


def test_fatia_do_zip_com_seek_e_leitura_parcial(base, tmp_path):
    zp = tmp_path / "1234567-CLOUDPHOTOLIBRARY-1.zip"
    pos = _zip_stored(zp, {"a/x.jpg": b"antes", "a/foto.jpg": CONTEUDO, "a/depois.txt": b"depois"})
    base.execute(
        "INSERT INTO fonte_arquivos(id, fonte_id, zip_nome, zip_caminho, tamanho) VALUES (1, 1, ?, ?, ?)",
        (zp.name, str(zp), zp.stat().st_size),
    )
    ini, tam = pos["a/foto.jpg"]
    _anexo(base, 1, contentor_id=1, contentor_offset=ini, contentor_tamanho=tam, membro="a/foto.jpg")
    with abrir_anexo(base, 1) as f:
        assert f.read(5) == CONTEUDO[:5]
        f.seek(-4, 2)
        assert f.read() == CONTEUDO[-4:] and f.read() == b""  # não vaza para o membro seguinte
        f.seek(300)
        assert f.tell() == 300 and f.read(2) == CONTEUDO[300:302]
    ref = referencia(base, 1)
    assert ref.sha256() == __import__("hashlib").sha256(CONTEUDO).hexdigest().upper()
    with caminho_real(base, 1) as c:  # cópia temporária com a extensão do nome, apagada ao sair
        assert c.suffix == ".jpg" and c.read_bytes() == CONTEUDO and "cache_anexos" in str(c)
    assert not c.exists()
    assert base.execute(f"SELECT count(*) FROM anexos a WHERE {tem_arquivo_sql('a')}").fetchone()[0] == 1


def test_membro_em_tar_dentro_do_zip(base, tmp_path):
    """Media_N.tar guardado sem compressão: início do dado = início do tar + cabeçalho (512) do membro."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for nome, dados in (("Media/um.jpg", b"primeiro"), ("Media/dois.jpg", CONTEUDO)):
            info = tarfile.TarInfo(nome)
            info.size = len(dados)
            t.addfile(info, io.BytesIO(dados))
    zp = tmp_path / "drive.zip"
    pos = _zip_stored(zp, {"Media_1.tar": buf.getvalue()})
    ini_tar, _ = pos["Media_1.tar"]
    with tarfile.open(fileobj=io.BytesIO(buf.getvalue())) as t:
        offset = ini_tar + t.getmember("Media/dois.jpg").offset_data
    base.execute(
        "INSERT INTO fonte_arquivos(id, fonte_id, zip_nome, zip_caminho, tamanho) VALUES (1, 1, 'drive.zip', ?, ?)",
        (str(zp), zp.stat().st_size),
    )
    _anexo(base, 1, contentor_id=1, contentor_offset=offset, contentor_tamanho=len(CONTEUDO))
    with abrir_anexo(base, 1) as f:
        assert f.read() == CONTEUDO


def test_zip_alterado_ou_ausente_e_recusado(base, tmp_path):
    zp = tmp_path / "a.zip"
    pos = _zip_stored(zp, {"f.bin": CONTEUDO})
    base.execute(
        "INSERT INTO fonte_arquivos(id, fonte_id, zip_nome, zip_caminho, tamanho) VALUES (1, 1, 'a.zip', ?, ?)",
        (str(zp), zp.stat().st_size),
    )
    _anexo(base, 1, contentor_id=1, contentor_offset=pos["f.bin"][0], contentor_tamanho=len(CONTEUDO))
    assert existe(base, 1)
    with open(zp, "ab") as f:
        f.write(b"lixo")
    assert not existe(base, 1)
    with pytest.raises(ArquivoIndisponivel):
        abrir_anexo(base, 1)
    zp.unlink()
    with pytest.raises(ArquivoIndisponivel):
        abrir_anexo(base, 1)


def test_anexo_sem_arquivo(base):
    _anexo(base, 1)
    assert not referencia(base, 1) and not existe(base, 1) and not existe(base, 99)
    with pytest.raises(ArquivoIndisponivel):
        abrir_anexo(base, 1)


@pytest.mark.parametrize("carimbo", [32, 33])  # 33 = carimbado por uma versão em desenvolvimento sem as colunas
def test_migracao_v32_acrescenta_contentor(conn, carimbo):
    conn.execute("DROP TRIGGER anexos_fmt_au")  # v38: banco antigo não tinha
    conn.execute("DROP INDEX ix_anexos_presenca")  # v50
    for col in ("contentor_id", "contentor_offset", "contentor_tamanho"):
        if col == "contentor_id":
            conn.execute("DROP INDEX ix_anexos_contentor")
        conn.execute(f"ALTER TABLE anexos DROP COLUMN {col}")
    conn.execute("DROP TABLE fonte_arquivos")
    conn.execute(f"PRAGMA user_version = {carimbo}")
    conn.commit()
    init_db(conn)
    assert {r[1] for r in conn.execute("PRAGMA table_info(anexos)")} >= {
        "contentor_id",
        "contentor_offset",
        "contentor_tamanho",
    }
    assert conn.execute("SELECT count(*) FROM fonte_arquivos").fetchone()[0] == 0
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
