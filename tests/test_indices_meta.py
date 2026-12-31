"""Migração com uma cópia de segurança só, e os contadores do caso lidos pelos índices."""

import sqlite3
import threading
import time
from pathlib import Path

from kinsight.db import SCHEMA_VERSION, connect, init_db, migracoes

ANTERIOR = Path(__file__).parent / "data" / "esquemas" / "v49.sql"


def test_aberturas_simultaneas_fazem_uma_copia_so(tmp_path, monkeypatch):
    # conta as chamadas, não os arquivos: cópias no mesmo segundo têm o mesmo nome e se sobrescrevem
    copias = []
    copiar = migracoes.copia_seguranca

    def copiar_devagar(conn, destino):
        copias.append(destino)
        time.sleep(0.2)  # banco grande demora a copiar: os outros chegam no meio
        return copiar(conn, destino)

    monkeypatch.setattr(migracoes, "copia_seguranca", copiar_devagar)
    db = tmp_path / "caso.db"
    conn = sqlite3.connect(db)
    conn.executescript(ANTERIOR.read_text(encoding="utf-8"))
    conn.execute("PRAGMA user_version = 49")
    conn.commit()
    conn.close()
    erros: list[Exception] = []
    largada = threading.Barrier(6)

    def abrir():
        c = connect(db)
        try:
            largada.wait()
            init_db(c)
        except Exception as e:  # a falha numa thread não derrubaria o teste
            erros.append(e)
        finally:
            c.close()

    threads = [threading.Thread(target=abrir) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not erros
    assert len(copias) == 1
    conn = connect(db)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    conn.close()
