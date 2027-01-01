"""Acesso aos bancos SQLite.

Há dois tipos de banco:
- **instância** (``data/instancia.db``): usuários, sessões, registro de casos, fila de tarefas;
- **caso** (``<pasta do caso>/caso.db``): acervo, revisões, auditoria e execuções do caso.
"""

from __future__ import annotations

import fcntl
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 52  # banco do caso
INSTANCIA_VERSION = 6  # banco da instância (v4: tokens do MCP; v5: controle de tokens; v6: cruzamento entre casos)
_SCHEMA = Path(__file__).with_name("schema.sql")
_INSTANCIA = Path(__file__).with_name("instancia.sql")


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(db_path: str | Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _versao(conn: sqlite3.Connection, suportada: int) -> int:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > suportada:
        raise RuntimeError(f"Banco na versão {version}, mais nova que a suportada ({suportada}). Atualize o kinsight.")
    return version


@contextmanager
def _uma_migracao_por_vez(conn: sqlite3.Connection) -> Iterator[None]:
    """Trava entre processos e threads para migrar um banco.

    Logo depois de uma atualização, várias requisições (e a CLI) abrem o mesmo caso juntas; sem a trava cada uma via a
    versão antiga e fazia a própria cópia de segurança, do tamanho do banco inteiro. A trava é na pasta, para não
    deixar arquivo no caso nem interferir nas travas do SQLite sobre o banco."""
    caminho = caminho_do_banco(conn)
    if caminho is None:
        yield
        return
    pasta = os.open(caminho.parent, os.O_RDONLY)
    try:
        fcntl.flock(pasta, fcntl.LOCK_EX)
        yield
    finally:
        os.close(pasta)  # fechar solta a trava


def init_db(conn: sqlite3.Connection) -> None:
    """Cria ou migra o esquema do banco de um caso (idempotente)."""
    if _versao(conn, SCHEMA_VERSION) == SCHEMA_VERSION:
        return  # já atualizado: não toma a trava de escrita (importações longas em andamento)
    with _uma_migracao_por_vez(conn):
        version = _versao(conn, SCHEMA_VERSION)  # quem esperou a trava encontra o banco já atualizado
        if version != SCHEMA_VERSION:
            _atualizar(conn, version)


def _atualizar(conn: sqlite3.Connection, version: int) -> None:
    from kinsight.db.migracoes import migrar_caso

    if 0 < version < SCHEMA_VERSION:
        migrar_caso(conn, version)
    conn.executescript(_SCHEMA.read_text(encoding="utf-8"))
    if 0 < version < 13:
        from kinsight.nomes import atualizar_nomes

        atualizar_nomes(conn)  # v13: nomes das fontes já importadas
    if 0 < version < 17:
        from kinsight.processamento import preencher_impressoes

        preencher_impressoes(conn)  # v17: impressão do texto das classificações já feitas
    if 0 < version < 20:
        from kinsight.ingest.duplicatas import marcar_duplicatas

        marcar_duplicatas(conn)  # v20: conversas ligadas e duplicatas entre as fontes já importadas
    if 20 <= version < 43:
        from kinsight.ingest.duplicatas import marcar_duplicatas

        marcar_duplicatas(conn)  # v43: hashes em maiúsculas passam a casar entre fontes (e as repetições recontadas)
    if 0 < version < 24:
        from kinsight.midia import atualizar_busca

        atualizar_busca(conn)  # v24: busca sem os itens negados pela IA de visão; tabela midia_itens
    if 0 < version < 26:
        from kinsight.marcadores import preencher

        preencher(conn)  # v26: um marcador (com cor) para cada etiqueta já usada
    if 0 < version < 31:
        from kinsight.llm.uso import preencher_historico

        preencher_historico(conn)  # v31: consumo de IA já gravado pelas partes vira histórico em uso_ia
    if 0 < version < 44:
        from kinsight.emails import preencher as preencher_emails

        preencher_emails(conn)  # v44: índice do leitor de e-mails para os já importados
    if version > 0:  # migração que recria tabela leva os gatilhos do selo junto: a rede guardada deixa de valer
        conn.execute("UPDATE rede_revisao SET selo = randomblob(8)")
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def init_instancia(conn: sqlite3.Connection) -> None:
    """Cria o esquema do banco da instância (idempotente)."""
    version = _versao(conn, INSTANCIA_VERSION)
    if version == INSTANCIA_VERSION:
        return
    if 0 < version < INSTANCIA_VERSION:
        _copiar_instancia(conn, version)
    conn.executescript(_INSTANCIA.read_text(encoding="utf-8"))
    if version == 1:
        _instancia_v1_para_v2(conn)
    if 0 < version < 5:
        _instancia_tokens_v5(conn)
    conn.execute(f"PRAGMA user_version = {INSTANCIA_VERSION}")
    conn.commit()


def _copiar_instancia(conn: sqlite3.Connection, versao: int) -> None:
    """Cópia ao lado antes de migrar, como no caso. Só o dono lê: o banco tem os hashes de senha e de token."""
    caminho = caminho_do_banco(conn)
    if caminho is None:
        return
    destino = caminho.with_name(f"{caminho.stem}.v{versao}-{datetime.now():%Y%m%d-%H%M%S}.bak")
    os.close(os.open(destino, os.O_WRONLY | os.O_CREAT, 0o600))  # já nasce fechada, antes de ter conteúdo
    copia_seguranca(conn, destino)


def _instancia_tokens_v5(conn: sqlite3.Connection) -> None:
    """Colunas novas de tokens_acesso (antes da v4 a tabela nem existia e já nasce completa do instancia.sql).

    Os tokens antigos ficam "limitado" e sem lista de permissões, isto é, fazendo o que já faziam."""
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")  # servidor e CLI podem abrir juntos: um só acrescenta
    existentes = {r[1] for r in conn.execute("PRAGMA table_info(tokens_acesso)")}
    for coluna, tipo in (
        ("tipo", "TEXT NOT NULL DEFAULT 'limitado'"),
        ("permissoes", "TEXT"),
        ("pausado_em", "TEXT"),
        ("final", "TEXT"),
    ):
        if coluna not in existentes:
            conn.execute(f"ALTER TABLE tokens_acesso ADD COLUMN {coluna} {tipo}")
    conn.commit()


def _instancia_v1_para_v2(conn: sqlite3.Connection) -> None:
    """Papéis globais → acesso por caso, sem ninguém perder o que já tinha.

    Analista ganha escrita, e leitor ganha leitura, em todos os casos existentes; ambos viram "usuario".
    """
    agora = now_iso()
    for papel, nivel in (("analista", "escrita"), ("leitor", "leitura")):
        conn.execute(
            "INSERT OR IGNORE INTO acessos_caso(usuario_id, caso_id, nivel, concedido_por, concedido_em) "
            "SELECT u.id, c.id, ?, 'migracao', ? FROM usuarios u CROSS JOIN casos c WHERE u.papel = ?",
            (nivel, agora, papel),
        )
    conn.execute("UPDATE usuarios SET papel = 'usuario' WHERE papel <> 'admin'")


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def audit(
    conn: sqlite3.Connection,
    usuario: str | None,
    acao: str,
    alvo: str | None = None,
    detalhes: str | None = None,
    ip: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO auditoria(ts, usuario, acao, alvo, detalhes, ip) VALUES (?,?,?,?,?,?)",
        (now_iso(), usuario, acao, alvo, detalhes, ip),
    )
    conn.commit()


def get_meta(conn: sqlite3.Connection, chave: str) -> str | None:
    row = conn.execute("SELECT valor FROM meta WHERE chave=?", (chave,)).fetchone()
    return row[0] if row else None


def set_meta(conn: sqlite3.Connection, chave: str, valor: str) -> None:
    conn.execute(
        "INSERT INTO meta(chave, valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
        (chave, valor),
    )


def caso_uid(conn: sqlite3.Connection) -> str:
    """Identidade estável do caso (UUID em ``meta``), criada na primeira vez que alguém pergunta.

    Acompanha o ``caso.db`` ao mover, empacotar e importar o caso, então dois pacotes do leitor (ou um pacote e o
    servidor) só trocam marcações se vierem do mesmo ``caso_uid``. Não sobe o esquema: ``meta`` já é chave/valor.
    """
    if uid := get_meta(conn, "caso_uid"):
        return uid
    import uuid

    uid = str(uuid.uuid4())
    set_meta(conn, "caso_uid", uid)
    conn.commit()
    return uid


def copia_seguranca(conn: sqlite3.Connection, destino: str | Path) -> Path:
    """Cópia consistente do banco (API de backup do SQLite), mesmo com o banco em uso."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    alvo = sqlite3.connect(destino)
    try:
        conn.backup(alvo)
    finally:
        alvo.close()
    return destino


def caminho_do_banco(conn: sqlite3.Connection) -> Path | None:
    row = conn.execute("PRAGMA database_list").fetchone()
    return Path(row[2]) if row and row[2] else None
