"""v43: SHA-256 em maiúsculas. Releitura sobre um banco migrado sem item novo e o mesmo arquivo casando entre o UFDR
e um retorno do Google."""

from __future__ import annotations

import hashlib

import pytest

from kinsight.db import init_db, transaction
from kinsight.ingest.google import inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from kinsight.query import Filtros
from tests import google_sintetico as s
from tests.test_apple_backup import lido, pasta_backup  # noqa: F401 (fixtures)
from tests.test_apple_drive_whatsapp import _rodar
from tests.test_google_dados import importar, rodar


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


def _voltar_para_v42(conn) -> None:
    """Deixa o banco como a versão anterior gravava (hashes dos itens em minúsculas) e migra de novo."""
    with transaction(conn):
        conn.execute("UPDATE audios SET sha256 = lower(sha256)")
        conn.execute("UPDATE anexos SET sha256 = lower(sha256)")
    conn.execute("PRAGMA user_version = 42")
    conn.commit()
    init_db(conn)


def _contagens(conn) -> tuple:
    return tuple(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("audios", "anexos"))


def _minusculos(conn) -> int:
    return sum(
        conn.execute(f"SELECT count(*) FROM {t} WHERE sha256 <> upper(sha256)").fetchone()[0]
        for t in ("audios", "anexos")
    )


def test_google_relido_sobre_banco_migrado_nao_cria_item(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_gmail() | s.internos_drive() | s.internos_backup())
    fontes = importar(cfg, inst, caso, conn, tmp_path / "g")
    assert not _minusculos(conn)
    antes = _contagens(conn)
    _voltar_para_v42(conn)
    assert not _minusculos(conn)
    with transaction(conn):  # esquece o que já foi lido, para a leitura comparar tudo com o que está gravado
        conn.execute("UPDATE fonte_arquivos SET sha512 = NULL WHERE categoria = 'mbox'")
        conn.execute("UPDATE fontes SET parametros = json_remove(parametros, '$.drive', '$.backup_google')")
    r = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fontes[s.EMAIL]["fonte_id"])["fontes"][0]["dados"]
    assert r["gmail"]["mboxes"] and r["drive"]["internos"] and r["backup"]["internos"], r
    assert (r["gmail"]["alterados"], r["drive"]["alterados"]) == (0, 0), r
    assert _contagens(conn) == antes and not _minusculos(conn)


def test_apple_relido_sobre_banco_migrado_nao_cria_item(cfg, inst, caso, conn, lido):  # noqa: F811
    antes = _contagens(conn)
    _voltar_para_v42(conn)
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    assert t["estado"] == "concluida", t
    assert _contagens(conn) == antes and not _minusculos(conn)


def test_mesmo_arquivo_no_ufdr_e_no_google_casa(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_drive())
    importar(cfg, inst, caso, conn, tmp_path / "g")
    sha = hashlib.sha256(s.PDF_DRIVE).hexdigest().upper()  # como o UFDR grava
    with transaction(conn):
        fonte = conn.execute(
            "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', 'x.ufdr', '2026-01-01T00:00:00Z')"
        ).lastrowid
        conn.execute(
            "INSERT INTO audios(fonte_id, nome, tipo, sha256) VALUES (?, 'a.pdf', 'documento', ?)", (fonte, sha)
        )
    where, params = Filtros(sha256=sha.lower()).sql("America/Sao_Paulo")
    achados = conn.execute(f"SELECT a.sha256 FROM audios a WHERE {where}", params).fetchall()
    assert len(achados) >= 2 and {r[0] for r in achados} == {sha}
