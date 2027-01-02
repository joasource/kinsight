"""Backups do banco do caso (``<pasta do caso>/backups/``) e restauração.

Automáticos (antes de operações em massa do admin; guardam-se os ``MANTER_AUTO`` mais recentes),
manuais (nunca apagados sozinhos) e "pré-restauração" (o estado de antes de restaurar, para poder
desfazer a restauração). As cópias feitas pelas migrações (``caso.v*-*.bak``) também aparecem na
lista e podem ser restauradas — o banco é migrado de novo ao reabrir.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from kinsight.controle import Operacao, anexar
from kinsight.db import SCHEMA_VERSION, audit, caminho_do_banco, copia_seguranca, init_db, now_iso

PASTA = "backups"
MANTER_AUTO = 10


def _pasta_caso(conn: sqlite3.Connection) -> Path:
    caminho = caminho_do_banco(conn)
    if caminho is None:
        raise RuntimeError("Banco do caso sem arquivo.")
    return caminho.parent


def criar_backup(
    conn: sqlite3.Connection, tipo: str, *, usuario: str | None, motivo: str | None, op_id: int | None = None
) -> dict:
    anexar(conn)
    conn.commit()
    pasta = _pasta_caso(conn) / PASTA
    nome = f"caso-{datetime.now():%Y%m%d-%H%M%S-%f}"[:-3] + f"-{tipo}.db"
    destino = copia_seguranca(conn, pasta / nome)
    reg = {
        "arquivo": nome,
        "criado_em": now_iso(),
        "tipo": tipo,
        "motivo": motivo,
        "usuario": usuario,
        "op_id": op_id,
        "tamanho": destino.stat().st_size,
    }
    conn.execute(
        "INSERT INTO adm.backups(arquivo, criado_em, tipo, motivo, usuario, op_id, tamanho) "
        "VALUES (:arquivo,:criado_em,:tipo,:motivo,:usuario,:op_id,:tamanho)",
        reg,
    )
    conn.commit()
    if tipo == "auto":
        velhos = conn.execute(
            "SELECT arquivo FROM adm.backups WHERE tipo='auto' ORDER BY criado_em DESC, arquivo DESC LIMIT -1 OFFSET ?",
            (MANTER_AUTO,),
        ).fetchall()
        for (arq,) in velhos:
            _remover(conn, arq)
    return reg


def _remover(conn: sqlite3.Connection, arquivo: str) -> None:
    (_pasta_caso(conn) / PASTA / arquivo).unlink(missing_ok=True)
    conn.execute("DELETE FROM adm.backups WHERE arquivo=?", (arquivo,))
    conn.commit()


def listar_backups(conn: sqlite3.Connection) -> list[dict]:
    anexar(conn)
    pasta = _pasta_caso(conn)
    out = []
    for r in conn.execute("SELECT * FROM adm.backups ORDER BY criado_em DESC"):
        d = dict(r)
        d["existe"] = (pasta / PASTA / d["arquivo"]).is_file()
        out.append(d)
    # Varredura: .db colocado à mão em backups/ (sem registro) também entra na lista, para poder restaurar sem
    # ritual de nome. Nada é gravado aqui; o registro só nasce se o analista usar o arquivo.
    registrados = {d["arquivo"] for d in out}
    for db in sorted((pasta / PASTA).glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
        if db.name in registrados or not db.is_file():
            continue
        st = db.stat()
        out.append(
            {
                "arquivo": db.name,
                "criado_em": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
                "tipo": "importado",
                "motivo": "Arquivo colocado na pasta backups/ sem passar pelo kinsight",
                "usuario": None,
                "op_id": None,
                "tamanho": st.st_size,
                "existe": True,
            }
        )
    for bak in sorted(pasta.glob("caso.v*-*.bak"), reverse=True):
        st, versao = bak.stat(), bak.name.split(".v")[1].split("-")[0]
        out.append(
            {
                "arquivo": bak.name,
                "criado_em": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
                "tipo": "migracao",
                "motivo": f"Cópia automática antes da migração do esquema (v{versao})",
                "usuario": None,
                "op_id": None,
                "tamanho": st.st_size,
                "existe": True,
            }
        )
    return out


def _abrir_leitura(caminho: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{quote(str(caminho))}?mode=ro", uri=True)


def inspecionar_banco(caminho: str | Path) -> dict:
    """Confere se o arquivo é um caso.db do kinsight e resume o que há nele (só leitura, nada é alterado).

    A versão do esquema vem de dentro do banco (``PRAGMA user_version``): o analista não precisa saber nem
    escrever esse número no nome do arquivo.
    """
    p = Path(caminho).expanduser()
    if not p.is_absolute():
        raise ValueError("Informe um caminho absoluto.")
    if not p.is_file():
        raise LookupError(f"Arquivo não encontrado no servidor: {p}")
    st = p.stat()
    try:
        c = _abrir_leitura(p)
    except sqlite3.Error as e:
        raise ValueError(f"Não foi possível abrir como banco SQLite: {e}") from e
    try:
        try:
            versao = c.execute("PRAGMA user_version").fetchone()[0]
            tabelas = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            integridade = c.execute("PRAGMA quick_check").fetchone()[0]
        except sqlite3.DatabaseError as e:
            raise ValueError(f"O arquivo não é um banco SQLite válido: {e}") from e
        if not {"audios", "fontes"} <= tabelas:
            raise ValueError("O arquivo é um banco SQLite, mas não é o banco de um caso do kinsight.")

        def contar(t: str) -> int:
            return c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]

        itens, fontes = contar("audios"), contar("fontes")
    finally:
        c.close()
    compativel = 0 < versao <= SCHEMA_VERSION and integridade == "ok"
    return {
        "caminho": str(p),
        "tamanho": st.st_size,
        "modificado_em": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
        "versao": versao,
        "versao_atual": SCHEMA_VERSION,
        "integridade": integridade,
        "itens": itens,
        "fontes": fontes,
        "compativel": compativel,
        "aviso": (
            f"Banco na versão {versao}, mais nova que a suportada ({SCHEMA_VERSION}). Atualize o kinsight."
            if versao > SCHEMA_VERSION
            else None
            if compativel
            else f"Verificação de integridade falhou: {integridade}"
        ),
    }


def importar_backup(
    conn: sqlite3.Connection,
    caminho: str | Path,
    *,
    usuario: str | None,
    motivo: str | None,
    ip: str | None = None,
    sem_rastro: bool = False,
) -> dict:
    """Traz um caso.db de qualquer pasta do servidor para a lista de backups do caso (sem restaurar).

    A cópia usa a API de backup do SQLite (consistente, e não herda -wal/-shm soltos). Restaurar continua sendo
    o passo seguinte, com motivo e backup de antes.
    """
    info = inspecionar_banco(caminho)
    if not info["compativel"]:
        raise ValueError(info["aviso"])
    anexar(conn)
    pasta = _pasta_caso(conn) / PASTA
    origem = Path(info["caminho"])
    if origem.parent.resolve() == pasta.resolve():
        raise ValueError("O arquivo já está na pasta backups/ deste caso: ele já aparece na lista.")
    nome = f"caso-{datetime.now():%Y%m%d-%H%M%S-%f}"[:-3] + "-importado.db"
    src = _abrir_leitura(origem)
    try:
        destino = copia_seguranca(src, pasta / nome)
    finally:
        src.close()
    reg = {
        "arquivo": nome,
        "criado_em": now_iso(),
        "tipo": "importado",
        "motivo": f"Importado de {origem}" + (f" — {motivo}" if motivo else ""),
        "usuario": usuario,
        "op_id": None,
        "tamanho": destino.stat().st_size,
    }
    conn.execute(
        "INSERT INTO adm.backups(arquivo, criado_em, tipo, motivo, usuario, op_id, tamanho) "
        "VALUES (:arquivo,:criado_em,:tipo,:motivo,:usuario,:op_id,:tamanho)",
        reg,
    )
    conn.commit()
    if not sem_rastro:
        audit(conn, usuario, "admin_importar_backup", nome, json.dumps({"origem": str(origem)}, ensure_ascii=False), ip)
    return reg


def _caminho(conn: sqlite3.Connection, arquivo: str) -> Path:
    """Só aceita arquivos da lista (sem caminhos arbitrários)."""
    if arquivo not in {b["arquivo"] for b in listar_backups(conn)}:
        raise LookupError(f"Backup não encontrado: {arquivo}")
    pasta = _pasta_caso(conn)
    p = pasta / arquivo if arquivo.endswith(".bak") else pasta / PASTA / arquivo
    if not p.is_file():
        raise LookupError(f"Arquivo do backup não está mais no disco: {p}")
    return p


def apagar_backup(
    conn: sqlite3.Connection,
    arquivo: str,
    *,
    usuario: str | None,
    motivo: str,
    ip: str | None = None,
    sem_rastro: bool = False,
) -> None:
    # Não passa por _caminho: arquivo apagado por fora do kinsight deixa a linha na lista, e ela tem de poder sair.
    reg = next((b for b in listar_backups(conn) if b["arquivo"] == arquivo), None)
    if reg is None:
        raise LookupError(f"Backup não encontrado: {arquivo}")
    if arquivo.endswith(".bak"):
        (_pasta_caso(conn) / arquivo).unlink(missing_ok=True)
    else:
        _remover(conn, arquivo)
    if not sem_rastro:
        detalhes = {"motivo": motivo} if reg["existe"] else {"motivo": motivo, "arquivo_sumido": True}
        audit(conn, usuario, "admin_apagar_backup", arquivo, json.dumps(detalhes, ensure_ascii=False), ip)


def restaurar_backup(
    conn: sqlite3.Connection,
    arquivo: str,
    *,
    usuario: str | None,
    motivo: str,
    ip: str | None = None,
    forcada: bool = False,
    desfaz_op: int | None = None,
    sem_rastro: bool = False,
) -> dict:
    """Substitui o conteúdo do caso.db pelo do backup, guardando antes o estado atual.

    O banco de controle (admin.db) não é afetado: o registro de operações continua completo.
    """
    origem = _caminho(conn, arquivo)
    if not (motivo or "").strip():
        raise ValueError("Informe o motivo da operação.")
    info = inspecionar_banco(origem)  # antes de tocar no caso: backup de versão mais nova ou corrompido é recusado
    if not info["compativel"]:
        raise ValueError(info["aviso"])
    antes = criar_backup(conn, "pre_restauracao", usuario=usuario, motivo=f"Antes de restaurar {arquivo}")
    src = sqlite3.connect(origem)
    try:
        conn.commit()
        src.backup(conn, name="main")
    finally:
        src.close()
    init_db(conn)  # backup de versão antiga do esquema: migra
    with Operacao(
        conn,
        usuario=usuario,
        motivo=motivo,
        tipo="restaurar_backup",
        ip=ip,
        forcada=forcada,
        backup=antes["arquivo"],
        sem_rastro=sem_rastro,
        alvo=arquivo,
        descricao=f"Restaurou o backup {arquivo}",
    ) as op:
        if desfaz_op:
            conn.execute(
                "UPDATE adm.operacoes SET desfeita_em=?, desfeita_por=?, desfeita_op=? WHERE id=?",
                (now_iso(), usuario, op.id, desfaz_op),
            )
            if op.id is not None:
                conn.execute("UPDATE adm.operacoes SET desfaz_op=? WHERE id=?", (desfaz_op, op.id))
    if op.id is not None:
        conn.execute("UPDATE adm.backups SET op_id=? WHERE arquivo=?", (op.id, antes["arquivo"]))
        conn.commit()
    return {"operacao": op.id, "backup_anterior": antes["arquivo"]}
