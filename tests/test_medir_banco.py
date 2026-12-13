"""``scripts/medir_banco.py``: mede numa cópia e não mostra nada que identifique o caso."""

import hashlib
import importlib.util
from pathlib import Path

from kinsight import db

_spec = importlib.util.spec_from_file_location(
    "medir_banco", Path(__file__).resolve().parent.parent / "scripts" / "medir_banco.py"
)
medir_banco = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(medir_banco)


def _preparar(conn) -> Path:
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return db.caminho_do_banco(conn)


def test_mede_por_tabela_sem_tocar_no_original(rico, tmp_path):
    banco = _preparar(rico)
    antes = hashlib.sha256(banco.read_bytes()).hexdigest()

    medida = medir_banco.medir(banco, tmp_path)

    assert medida["total"] == banco.stat().st_size
    assert medida["tabelas"]["audios"] > 0
    assert "audios_fts" in medida["tabelas"]
    assert not any(t.startswith(("audios_fts_", "idx_")) for t in medida["tabelas"])  # somados nas tabelas
    assert sum(medida["tabelas"].values()) <= medida["total"]
    assert hashlib.sha256(banco.read_bytes()).hexdigest() == antes
    assert not list(tmp_path.glob("medir_banco_*"))  # a cópia é apagada


def test_saida_nao_identifica_o_caso(rico, tmp_path, capsys):
    pasta = tmp_path / "operacao-ficticia"
    pasta.mkdir()
    db.copia_seguranca(rico, pasta / "caso.db")
    (tmp_path / "quebrado").mkdir()
    (tmp_path / "quebrado" / "caso.db").write_bytes(b"isto nao e um banco" * 100)

    assert medir_banco.main([str(tmp_path), "--linhas", "3"]) == 1  # um dos dois não abre

    saida = capsys.readouterr()
    assert "caso 1" in saida.out + saida.err and "caso 2" in saida.out + saida.err
    assert "espaço livre" in saida.out and "outras" in saida.out
    assert "operacao-ficticia" not in saida.out + saida.err
    assert str(tmp_path) not in saida.out + saida.err


def test_pasta_sem_banco(tmp_path):
    assert medir_banco.main([str(tmp_path)]) == 1
