"""Controle total do administrador: operações registradas, instantâneos e desfazer.

Toda alteração feita no modo administrador vira uma *operação*, registrada no banco de controle do
caso (``<pasta do caso>/admin.db``). Ele fica separado do caso.db para não mudar a versão do banco do
caso (processos em andamento continuam funcionando) nem inchá-lo com instantâneos grandes.

Antes de mexer, as linhas afetadas são copiadas para o instantâneo da operação — inclusive as que
dependem delas pelas chaves estrangeiras (cascata), descobertas no próprio esquema do banco. Isso
permite **desfazer** a operação; o desfazer é, ele próprio, uma operação (e pode ser desfeito).

Nada é bloqueado: conflitos (linhas alteradas depois) e tarefas em andamento só geram aviso, e a
ação pode ser forçada. O instantâneo expira em ``RETENCAO_DIAS`` (lixeira); o registro da operação
pode ser apagado, com ou sem rastro na auditoria.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from kinsight.db import audit, caminho_do_banco, now_iso

ARQUIVO = "admin.db"
RETENCAO_DIAS = 30
LIMIAR_BACKUP = 1000  # operações com mais linhas que isso fazem backup do caso.db antes

# Colunas calculadas a partir de outras linhas: são refeitas ao fim de cada operação (inclusive do
# desfazer) e não contam como conflito.
DERIVADAS = {"audios": ("n_ocorrencias", "sessao")}


def _recalcular_audios(conn: sqlite3.Connection) -> None:
    from kinsight.casos import ler_config
    from kinsight.ingest import atualizar_ocorrencias, calcular_sessoes

    atualizar_ocorrencias(conn)
    calcular_sessoes(conn, ler_config(conn).sessao_gap_minutos)


_RECALCULAR = {"audios": _recalcular_audios}

_SCHEMA = """
PRAGMA adm.journal_mode=WAL;
CREATE TABLE IF NOT EXISTS adm.operacoes (
    id           INTEGER PRIMARY KEY,
    ts           TEXT NOT NULL,
    usuario      TEXT,
    ip           TEXT,
    motivo       TEXT NOT NULL,
    tipo         TEXT NOT NULL,        -- apagar | editar | desfazer | restaurar_backup | …
    descricao    TEXT NOT NULL,
    resumo       TEXT,                 -- JSON {tabela: {apagada: n, alterada: n, inserida: n}}
    n_linhas     INTEGER NOT NULL DEFAULT 0,
    backup       TEXT,                 -- backup do caso.db feito antes (arquivo em backups/)
    forcada      INTEGER NOT NULL DEFAULT 0,   -- executada apesar de conflitos ou tarefas em andamento
    desfeita_em  TEXT,
    desfeita_por TEXT,
    desfeita_op  INTEGER,              -- operação que a desfez
    desfaz_op    INTEGER,              -- (tipo desfazer) operação desfeita
    expurgada_em TEXT                  -- instantâneo descartado (lixeira): não pode mais ser desfeita
);
CREATE TABLE IF NOT EXISTS adm.linhas (
    id      INTEGER PRIMARY KEY,
    op_id   INTEGER NOT NULL REFERENCES operacoes(id) ON DELETE CASCADE,
    tabela  TEXT NOT NULL,
    chave   TEXT NOT NULL,             -- JSON com a chave primária (ou {"rowid": n})
    acao    TEXT NOT NULL,             -- apagada | alterada | inserida
    antes   TEXT,                      -- JSON da linha inteira antes (apagada, alterada)
    depois  TEXT                       -- JSON da linha inteira depois (alterada explícita, inserida)
);
CREATE INDEX IF NOT EXISTS adm.ix_linhas_op ON linhas(op_id, id);
CREATE TABLE IF NOT EXISTS adm.backups (
    arquivo    TEXT PRIMARY KEY,       -- nome dentro de <pasta do caso>/backups/
    criado_em  TEXT NOT NULL,
    tipo       TEXT NOT NULL,          -- auto | manual | pre_restauracao
    motivo     TEXT,
    usuario    TEXT,
    op_id      INTEGER,
    tamanho    INTEGER
);
-- Dados derivados que ficaram desatualizados por uma alteração do admin (busca, análise, vozes…).
CREATE TABLE IF NOT EXISTS adm.pendencias (
    id           INTEGER PRIMARY KEY,
    tipo         TEXT NOT NULL,        -- busca | analise | vozes | sintese | identificacao
    escopo       TEXT NOT NULL,        -- audio:<id> | conversa:<id> | caso
    descricao    TEXT,
    op_id        INTEGER,
    criado_em    TEXT NOT NULL,
    resolvida_em TEXT,
    resolvida_por TEXT
);
CREATE INDEX IF NOT EXISTS adm.ix_pendencias_aberta ON pendencias(resolvida_em, tipo);
-- Pastas/arquivos movidos pela operação (ex.: caso apagado vai para a lixeira da instância).
CREATE TABLE IF NOT EXISTS adm.arquivos (
    id        INTEGER PRIMARY KEY,
    op_id     INTEGER NOT NULL REFERENCES operacoes(id) ON DELETE CASCADE,
    de        TEXT NOT NULL,
    para      TEXT NOT NULL,
    descartar INTEGER NOT NULL DEFAULT 0   -- 1: "para" é lixeira, apagado de vez quando o instantâneo expira
);
-- Itens tocados por cada operação (áudios, conversas): marcação "ajustado pelo administrador" no
-- relatório. Não expira com o instantâneo; sai com o registro da operação.
CREATE TABLE IF NOT EXISTS adm.ajustes (
    op_id INTEGER NOT NULL REFERENCES operacoes(id) ON DELETE CASCADE,
    tipo  TEXT NOT NULL,                   -- audio | conversa
    ref   INTEGER NOT NULL,
    PRIMARY KEY (op_id, tipo, ref)
);
CREATE INDEX IF NOT EXISTS adm.ix_ajustes_ref ON ajustes(tipo, ref);
"""


class Conflito(Exception):
    """Linhas do instantâneo foram alteradas depois da operação."""

    def __init__(self, conflitos: list[dict], total: int):
        super().__init__(f"{total} linha(s) mudaram depois da operação.")
        self.conflitos, self.total = conflitos, total


class TarefasEmAndamento(Exception):
    def __init__(self, tarefas: list[dict]):
        nomes = ", ".join(f"#{t['id']} {t['titulo']}" for t in tarefas)
        super().__init__(f"Há tarefa(s) em andamento neste caso: {nomes}.")
        self.tarefas = tarefas


# ─── Banco de controle ───────────────────────────────────────────────────────


def anexar(conn: sqlite3.Connection) -> None:
    """Anexa o admin.db do caso à conexão (como ``adm``), criando-o se preciso."""
    if any(r[1] == "adm" for r in conn.execute("PRAGMA database_list")):
        return
    caminho = caminho_do_banco(conn)
    if caminho is None:
        raise RuntimeError("Banco do caso sem arquivo: não há onde guardar o controle do admin.")
    conn.commit()
    conn.execute("ATTACH DATABASE ? AS adm", (str(caminho.with_name(ARQUIVO)),))
    conn.executescript(_SCHEMA)
    expurgar_vencidas(conn)


def expurgar_vencidas(conn: sqlite3.Connection, dias: int = RETENCAO_DIAS) -> int:
    """Descarta instantâneos com mais de ``dias`` (a operação continua listada, mas não pode ser desfeita)."""
    limite = (datetime.now(UTC) - timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return expurgar(conn, "ts < ?", (limite,))


def expurgar(conn: sqlite3.Connection, cond: str, params: tuple = ()) -> int:
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT id FROM adm.operacoes WHERE expurgada_em IS NULL AND desfeita_em IS NULL AND ({cond})", params
        )
    ]
    if ids:
        marca = ",".join("?" * len(ids))
        _descartar_arquivos(conn, ids)
        conn.execute(f"DELETE FROM adm.linhas WHERE op_id IN ({marca})", ids)
        conn.execute(f"UPDATE adm.operacoes SET expurgada_em=? WHERE id IN ({marca})", (now_iso(), *ids))
        conn.commit()
    return len(ids)


def _descartar_arquivos(conn: sqlite3.Connection, op_ids: list[int]) -> None:
    """Apaga de vez o que essas operações puseram na lixeira (pastas de casos apagados)."""
    marca = ",".join("?" * len(op_ids))
    for (para,) in conn.execute(f"SELECT para FROM adm.arquivos WHERE descartar=1 AND op_id IN ({marca})", op_ids):
        alvo = Path(para)
        if alvo.is_dir():
            shutil.rmtree(alvo, ignore_errors=True)
        elif alvo.exists():
            alvo.unlink(missing_ok=True)


def tarefas_ativas(inst: sqlite3.Connection, caso_id: int) -> list[dict]:
    return [
        dict(r)
        for r in inst.execute(
            "SELECT id, titulo, operacao, estado FROM tarefas WHERE caso_id=? AND estado IN ('fila','executando') "
            "ORDER BY id",
            (caso_id,),
        )
    ]


def exigir_sem_tarefas(inst: sqlite3.Connection, caso_id: int, forcar: bool) -> bool:
    """Levanta ``TarefasEmAndamento`` se houver tarefa ativa e não for forçado; devolve se houve (forçada)."""
    ativas = tarefas_ativas(inst, caso_id)
    if ativas and not forcar:
        raise TarefasEmAndamento(ativas)
    return bool(ativas)


def registrar_pendencia(
    conn: sqlite3.Connection, tipo: str, escopo: str, descricao: str, op_id: int | None = None
) -> None:
    anexar(conn)
    if (
        conn.execute(
            "SELECT 1 FROM adm.pendencias WHERE tipo=? AND escopo=? AND resolvida_em IS NULL", (tipo, escopo)
        ).fetchone()
        is None
    ):
        conn.execute(
            "INSERT INTO adm.pendencias(tipo, escopo, descricao, op_id, criado_em) VALUES (?,?,?,?,?)",
            (tipo, escopo, descricao, op_id, now_iso()),
        )


# ─── Esquema do caso (descoberto, não fixo) ──────────────────────────────────


def _tabelas(conn: sqlite3.Connection) -> list[str]:
    linhas = conn.execute("SELECT name, sql FROM main.sqlite_master WHERE type='table'").fetchall()
    virtuais = [n for n, s in linhas if (s or "").upper().startswith("CREATE VIRTUAL")]
    return [
        n
        for n, s in linhas
        if not n.startswith("sqlite_")
        and n not in virtuais
        and not any(n.startswith(v + "_") for v in virtuais)
        # o selo da rede é interno: muda sozinho pelos gatilhos, e desfazer uma operação não pode voltá-lo
        and n != "rede_revisao"
    ]


def _colunas(conn: sqlite3.Connection, tabela: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA main.table_info("{tabela}")')]


def _pk(conn: sqlite3.Connection, tabela: str) -> list[str]:
    pk = sorted((r[5], r[1]) for r in conn.execute(f'PRAGMA main.table_info("{tabela}")') if r[5])
    return [c for _, c in pk] or ["rowid"]


def _filhos(conn: sqlite3.Connection, tabela: str) -> list[tuple[str, list[str], list[str], str]]:
    """Tabelas que referenciam ``tabela``: (filha, colunas na filha, colunas no pai, on_delete)."""
    out = []
    for filha in _tabelas(conn):
        fks: dict[int, list] = {}
        for r in conn.execute(f'PRAGMA main.foreign_key_list("{filha}")'):
            if r[2] == tabela:
                fks.setdefault(r[0], []).append(r)
        for rs in fks.values():
            rs.sort(key=lambda r: r[1])
            pai = [r[4] for r in rs] if rs[0][4] else _pk(conn, tabela)
            out.append((filha, [r[3] for r in rs], pai, rs[0][6].upper()))
    return out


def _q(c: str) -> str:
    return "rowid" if c == "rowid" else f'"{c}"'


def _json_linha(conn: sqlite3.Connection, tabela: str) -> str:
    """Expressão SQL que serializa a linha inteira como JSON (BLOBs em hexadecimal)."""
    cols = _colunas(conn, tabela)
    if _pk(conn, tabela) == ["rowid"]:
        cols = ["rowid", *cols]
    partes = [
        f"'{c}', CASE WHEN typeof({_q(c)})='blob' THEN json_object('$hex', hex({_q(c)})) ELSE {_q(c)} END" for c in cols
    ]
    return f"json_object({', '.join(partes)})"


def _json_chave(conn: sqlite3.Connection, tabela: str) -> str:
    return "json_object(" + ", ".join(f"'{c}', {_q(c)}" for c in _pk(conn, tabela)) + ")"


def _decodificar(v):
    return bytes.fromhex(v["$hex"]) if isinstance(v, dict) and "$hex" in v else v


def _cond_chave(chave: dict) -> tuple[str, tuple]:
    return " AND ".join(f"{_q(c)} IS ?" for c in chave), tuple(chave.values())


def _em(cols: list[str]) -> str:
    return _q(cols[0]) if len(cols) == 1 else "(" + ", ".join(_q(c) for c in cols) + ")"


# ─── Operação ────────────────────────────────────────────────────────────────


class Operacao:
    """Transação do admin com instantâneo. Uso::

        with Operacao(conn, usuario=..., motivo=..., tipo="apagar", descricao="…") as op:
            op.apagar("fontes", "id = ?", (3,))

    Ao sair sem erro, grava tudo (caso + controle) e registra na auditoria do caso; com erro, desfaz.
    ``sem_rastro=True`` não guarda instantâneo, registro nem auditoria (a ação não poderá ser desfeita).
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        usuario: str | None,
        motivo: str,
        tipo: str,
        descricao: str,
        ip: str | None = None,
        sem_rastro: bool = False,
        forcada: bool = False,
        backup: str | None = None,
        alvo: str | None = None,
        registra_ajustes: bool = True,
    ):
        if not (motivo or "").strip():
            raise ValueError("Informe o motivo da operação.")
        self.conn, self.usuario, self.motivo, self.tipo = conn, usuario, motivo.strip(), tipo
        self.descricao, self.ip, self.sem_rastro, self.forcada = descricao, ip, sem_rastro, forcada
        self.backup, self.alvo = backup, alvo
        # Índices e sugestões refeitos por tarefa não marcam o item como "ajustado" no relatório.
        self.registra_ajustes = registra_ajustes
        self._apagar_depois: list[Path] = []
        self.id: int | None = None
        self.resumo: dict[str, dict[str, int]] = {}
        self._cache: dict[tuple, object] = {}
        self._mover: list[tuple[Path, Path]] = []

    # Metadados do esquema, uma vez por operação.
    def _meta(self, f, tabela: str):
        k = (f.__name__, tabela)
        if k not in self._cache:
            self._cache[k] = f(self.conn, tabela)
        return self._cache[k]

    def __enter__(self) -> Operacao:
        anexar(self.conn)
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        self.conn.execute("PRAGMA defer_foreign_keys=ON")
        if not self.sem_rastro:
            self.id = self.conn.execute(
                "INSERT INTO adm.operacoes(ts, usuario, ip, motivo, tipo, descricao, backup, forcada) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    now_iso(),
                    self.usuario,
                    self.ip,
                    self.motivo,
                    self.tipo,
                    self.descricao,
                    self.backup,
                    int(self.forcada),
                ),
            ).lastrowid
        return self

    def __exit__(self, tipo_exc, exc, tb) -> None:
        if tipo_exc is not None:
            self.conn.rollback()
            return
        for tabela, f in _RECALCULAR.items():
            if tabela in self.resumo:
                f(self.conn)
        if self.id is not None:
            if self.registra_ajustes:
                self._registrar_ajustes()
            if self.backup:
                self.conn.execute(
                    "UPDATE adm.backups SET op_id=? WHERE arquivo=? AND op_id IS NULL", (self.id, self.backup)
                )
            n = sum(sum(v.values()) for v in self.resumo.values())
            self.conn.execute(
                "UPDATE adm.operacoes SET descricao=?, resumo=?, n_linhas=? WHERE id=?",
                (self.descricao, json.dumps(self.resumo), n, self.id),
            )
        feitos = self._mover_arquivos()
        try:
            self.conn.commit()
        except BaseException:
            for de, para in reversed(feitos):
                shutil.move(str(para), str(de))
            raise
        for alvo in self._apagar_depois:
            if alvo.is_dir():
                shutil.rmtree(alvo, ignore_errors=True)
            else:
                alvo.unlink(missing_ok=True)
        if not self.sem_rastro:
            self._auditar()

    def _auditar(self) -> None:
        """Linha da operação na auditoria. Se a operação apagou linhas da própria auditoria, o id novo fica
        acima de todos os apagados: sem isso o SQLite reaproveitaria um deles, e o desfazer veria conflito
        (e, forçado, sobrescreveria justamente o registro da remoção)."""
        detalhes = json.dumps(
            {"operacao": self.id, "descricao": self.descricao, "motivo": self.motivo, "forcada": self.forcada},
            ensure_ascii=False,
        )
        if "auditoria" not in self.resumo or self.id is None:
            audit(self.conn, self.usuario, f"admin_{self.tipo}", self.alvo or f"operação #{self.id}", detalhes, self.ip)
            return
        prox = self.conn.execute(
            "SELECT max(coalesce((SELECT max(id) FROM main.auditoria), 0), coalesce((SELECT max("
            "json_extract(chave, '$.id')) FROM adm.linhas WHERE tabela='auditoria'), 0)) + 1"
        ).fetchone()[0]
        self.conn.execute(
            "INSERT INTO auditoria(id, ts, usuario, acao, alvo, detalhes, ip) VALUES (?,?,?,?,?,?,?)",
            (
                prox,
                now_iso(),
                self.usuario,
                f"admin_{self.tipo}",
                self.alvo or f"operação #{self.id}",
                detalhes,
                self.ip,
            ),
        )
        self.conn.commit()

    def _mover_arquivos(self) -> list[tuple[Path, Path]]:
        """Move os arquivos pedidos (ainda dentro da transação: se algo falhar, nada fica pela metade)."""
        feitos: list[tuple[Path, Path]] = []
        try:
            for de, para in self._mover:
                para.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(de), str(para))
                feitos.append((de, para))
        except BaseException:
            for de, para in reversed(feitos):
                shutil.move(str(para), str(de))
            self.conn.rollback()
            raise
        return feitos

    def _registrar_ajustes(self) -> None:
        """Guarda quais áudios e conversas a operação tocou (marcação no relatório)."""
        linha = "json_extract(coalesce(depois, antes), '$.{0}')"
        for tipo, tabela_propria, coluna in (("audio", "audios", "audio_id"), ("conversa", "conversas", "conversa_id")):
            self.conn.execute(
                f"INSERT OR IGNORE INTO adm.ajustes(op_id, tipo, ref) SELECT DISTINCT ?, ?, ref FROM ("
                f"SELECT CASE WHEN tabela=? THEN json_extract(chave, '$.id') ELSE {linha.format(coluna)} END AS ref "
                f"FROM adm.linhas WHERE op_id=?) WHERE ref IS NOT NULL",
                (self.id, tipo, tabela_propria, self.id),
            )

    def mover(self, de: Path, para: Path, *, descartar: bool = False) -> None:
        """Move ``de`` para ``para`` junto com a operação (o desfazer traz de volta).

        ``descartar``: ``para`` é uma lixeira — é apagado de vez quando o instantâneo expira.
        """
        de, para = Path(de), Path(para)
        if not de.exists():
            raise LookupError(f"Não encontrado: {de}")
        if para.exists():
            raise FileExistsError(f"Já existe: {para}")
        self._mover.append((de, para))
        if self.id is not None:
            self.conn.execute(
                "INSERT INTO adm.arquivos(op_id, de, para, descartar) VALUES (?,?,?,?)",
                (self.id, str(de), str(para), int(descartar)),
            )

    def descartar_depois(self, alvo: Path) -> None:
        """Apaga ``alvo`` de vez depois que a operação estiver gravada (ações sem rastro)."""
        self._apagar_depois.append(Path(alvo))

    def _conta(self, tabela: str, acao: str, n: int) -> None:
        if n:
            d = self.resumo.setdefault(tabela, {})
            d[acao] = d.get(acao, 0) + n

    def _foto(self, tabela: str, cond: str, params: tuple, acao: str) -> None:
        if self.id is None:
            return
        self.conn.execute(
            f"INSERT INTO adm.linhas(op_id, tabela, chave, acao, antes) SELECT ?, ?, "
            f"{self._meta(_json_chave, tabela)}, ?, {self._meta(_json_linha, tabela)} "
            f'FROM main."{tabela}" WHERE {cond}',
            (self.id, tabela, acao, *params),
        )

    def _depois(self, tabela: str, desde: int) -> None:
        """Completa o JSON "depois" das linhas registradas a partir de ``desde``."""
        if self.id is None:
            return
        pk = self._meta(_pk, tabela)
        onde = " AND ".join(f"{_q(c)} IS json_extract(adm.linhas.chave, '$.{c}')" for c in pk)
        self.conn.execute(
            f'UPDATE adm.linhas SET depois=(SELECT {self._meta(_json_linha, tabela)} FROM main."{tabela}" '
            f"WHERE {onde}) WHERE op_id=? AND id>? AND tabela=?",
            (self.id, desde, tabela),
        )

    def _ultimo(self) -> int:
        return self.conn.execute("SELECT coalesce(max(id), 0) FROM adm.linhas").fetchone()[0]

    # ── Primitivas ──

    def apagar(self, tabela: str, cond: str, params: tuple = ()) -> int:
        """Apaga as linhas e tudo o que depende delas; devolve quantas linhas saíram de ``tabela``."""
        return self._apagar(tabela, cond, tuple(params), 0)

    def _apagar(self, tabela: str, cond: str, params: tuple, nivel: int) -> int:
        if nivel > 12:
            raise RuntimeError(f"Cascata profunda demais a partir de {tabela} (ciclo no esquema?).")
        for filha, cols, pai, acao in self._meta(_filhos, tabela):
            sub = f'{_em(cols)} IN (SELECT {", ".join(_q(c) for c in pai)} FROM main."{tabela}" WHERE {cond})'
            if filha == tabela or acao in ("SET NULL", "SET DEFAULT"):
                # Referência a si mesma ou SET NULL: a linha dependente fica, só perde a referência.
                extra = f" AND NOT ({cond})" if filha == tabela else ""
                self._foto(filha, sub + extra, params + (params if extra else ()), "alterada")
                n = self.conn.execute(
                    f'UPDATE main."{filha}" SET {", ".join(f"{_q(c)}=NULL" for c in cols)} WHERE {sub}{extra}',
                    params + (params if extra else ()),
                ).rowcount
                self._conta(filha, "alterada", n)
            else:
                self._apagar(filha, sub, params, nivel + 1)
        self._foto(tabela, cond, params, "apagada")
        n = self.conn.execute(f'DELETE FROM main."{tabela}" WHERE {cond}', params).rowcount
        self._conta(tabela, "apagada", n)
        return n

    def alterar(self, tabela: str, cond: str, params: tuple, valores: dict) -> int:
        """UPDATE com instantâneo (antes e depois). Não altera a chave primária."""
        if not valores:
            return 0
        if set(valores) & set(self._meta(_pk, tabela)):
            raise ValueError("A chave primária não pode ser alterada.")
        desde = self._ultimo()
        self._foto(tabela, cond, tuple(params), "alterada")
        sets = ", ".join(f"{_q(c)}=?" for c in valores)
        n = self.conn.execute(
            f'UPDATE main."{tabela}" SET {sets} WHERE {cond}', (*(_decodificar(v) for v in valores.values()), *params)
        ).rowcount
        self._depois(tabela, desde)
        self._conta(tabela, "alterada", n)
        return n

    def inserir(self, tabela: str, valores: dict) -> int:
        cols = list(valores)
        cur = self.conn.execute(
            f'INSERT INTO main."{tabela}"({", ".join(_q(c) for c in cols)}) VALUES ({", ".join("?" * len(cols))})',
            tuple(_decodificar(v) for v in valores.values()),
        )
        if self.id is not None:
            chave = {c: (cur.lastrowid if c == "rowid" else valores.get(c)) for c in self._meta(_pk, tabela)}
            if list(chave) == ["id"] and chave["id"] is None:
                chave["id"] = cur.lastrowid
            desde = self._ultimo()
            self.conn.execute(
                "INSERT INTO adm.linhas(op_id, tabela, chave, acao) VALUES (?,?,?,'inserida')",
                (self.id, tabela, json.dumps(chave, separators=(",", ":"))),
            )
            self._depois(tabela, desde)
        self._conta(tabela, "inserida", 1)
        return cur.lastrowid


# ─── Consulta e desfazer ─────────────────────────────────────────────────────


def listar(conn: sqlite3.Connection, limit: int = 200, so_lixeira: bool = False) -> list[dict]:
    anexar(conn)
    w = "WHERE resumo LIKE '%\"apagada\"%' AND expurgada_em IS NULL AND desfeita_em IS NULL" if so_lixeira else ""
    rows = conn.execute(f"SELECT * FROM adm.operacoes {w} ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_publica(r) for r in rows]


def _publica(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["resumo"] = json.loads(d["resumo"] or "{}")
    d["pode_desfazer"] = (
        d["desfeita_em"] is None
        and d["expurgada_em"] is None
        and ((d["tipo"] == "restaurar_backup" and bool(d["backup"])) or d["n_linhas"] > 0)
    )
    return d


def detalhe(conn: sqlite3.Connection, op_id: int, limit: int = 200) -> dict:
    anexar(conn)
    r = conn.execute("SELECT * FROM adm.operacoes WHERE id=?", (op_id,)).fetchone()
    if r is None:
        raise LookupError(f"Operação #{op_id} não encontrada.")
    d = _publica(r)
    d["linhas"] = [
        {
            "tabela": x["tabela"],
            "chave": json.loads(x["chave"]),
            "acao": x["acao"],
            "antes": json.loads(x["antes"]) if x["antes"] else None,
            "depois": json.loads(x["depois"]) if x["depois"] else None,
        }
        for x in conn.execute("SELECT * FROM adm.linhas WHERE op_id=? ORDER BY id LIMIT ?", (op_id, limit))
    ]
    return d


def _atual(conn: sqlite3.Connection, tabela: str, chave: dict, cache: dict) -> dict | None:
    if tabela not in cache:
        cache[tabela] = _json_linha(conn, tabela)
    cond, p = _cond_chave(chave)
    r = conn.execute(f'SELECT {cache[tabela]} FROM main."{tabela}" WHERE {cond}', p).fetchone()
    return json.loads(r[0]) if r else None


def _sem_derivadas(tabela: str, linha: dict | None) -> dict | None:
    if linha is None or tabela not in DERIVADAS:
        return linha
    return {k: v for k, v in linha.items() if k not in DERIVADAS[tabela]}


def conflitos(conn: sqlite3.Connection, op_id: int, limite: int = 200) -> tuple[list[dict], int]:
    """Linhas que mudaram depois da operação (desfazer sobrescreveria essas mudanças).

    Compara o estado atual de cada linha com o estado em que a operação a deixou (a última entrada
    daquela chave no instantâneo: apagada → não existe; alterada/inserida → igual ao "depois").
    """
    anexar(conn)
    cache: dict = {}
    tabelas = set(_tabelas(conn))
    final: dict[tuple[str, str], sqlite3.Row] = {}
    for x in conn.execute("SELECT tabela, chave, acao, depois FROM adm.linhas WHERE op_id=? ORDER BY id", (op_id,)):
        final[(x["tabela"], json.dumps(json.loads(x["chave"]), sort_keys=True))] = x
    out, total = [], 0
    for (tabela, chave_txt), x in final.items():
        if tabela not in tabelas:
            motivo = "a tabela não existe mais"
        else:
            atual = _sem_derivadas(tabela, _atual(conn, tabela, json.loads(chave_txt), cache))
            depois = _sem_derivadas(tabela, json.loads(x["depois"]) if x["depois"] else None)
            motivo = None
            if x["acao"] == "apagada":
                if atual is not None:
                    motivo = "a linha voltou a existir"
            elif atual is None:
                if x["acao"] == "alterada":
                    motivo = "a linha foi apagada depois"
            elif depois is not None and atual != depois:
                motivo = "a linha foi alterada depois"
        if motivo:
            total += 1
            if len(out) < limite:
                out.append({"tabela": tabela, "chave": json.loads(chave_txt), "acao": x["acao"], "motivo": motivo})
    for a in conn.execute("SELECT de, para FROM adm.arquivos WHERE op_id=? ORDER BY id", (op_id,)):
        motivo = (
            "o arquivo não está mais onde a operação o deixou"
            if not Path(a["para"]).exists()
            else "já existe algo no lugar de origem"
            if Path(a["de"]).exists()
            else None
        )
        if motivo:
            total += 1
            if len(out) < limite:
                out.append({"tabela": "(arquivo)", "chave": {"caminho": a["de"]}, "acao": "movido", "motivo": motivo})
    return out, total


def desfazer(
    conn: sqlite3.Connection,
    op_id: int,
    *,
    usuario: str | None,
    motivo: str,
    ip: str | None = None,
    forcar: bool = False,
    sem_rastro: bool = False,
) -> dict:
    """Desfaz a operação com base no instantâneo; o desfazer é registrado como nova operação."""
    anexar(conn)
    orig = conn.execute("SELECT * FROM adm.operacoes WHERE id=?", (op_id,)).fetchone()
    if orig is None:
        raise LookupError(f"Operação #{op_id} não encontrada.")
    if orig["desfeita_em"]:
        raise ValueError(f"A operação #{op_id} já foi desfeita (pela #{orig['desfeita_op']}).")
    if orig["expurgada_em"]:
        raise ValueError(f"O instantâneo da operação #{op_id} já foi descartado (lixeira esvaziada ou vencida).")
    if orig["tipo"] == "restaurar_backup":
        from kinsight.controle.backups import restaurar_backup

        if not orig["backup"]:
            raise ValueError("Esta restauração não guardou o estado anterior.")
        res = restaurar_backup(
            conn, orig["backup"], usuario=usuario, motivo=motivo, ip=ip, desfaz_op=op_id, sem_rastro=sem_rastro
        )
        return res
    achados, total = conflitos(conn, op_id)
    if total and not forcar:
        raise Conflito(achados, total)

    linhas = conn.execute(
        "SELECT tabela, chave, acao, antes FROM adm.linhas WHERE op_id=? ORDER BY id DESC", (op_id,)
    ).fetchall()
    tabelas = set(_tabelas(conn))
    cache: dict = {}
    with Operacao(
        conn,
        usuario=usuario,
        motivo=motivo,
        tipo="desfazer",
        ip=ip,
        forcada=bool(total),
        sem_rastro=sem_rastro,
        descricao=f"Desfez a operação #{op_id}: {orig['descricao']}",
        alvo=f"operação #{op_id}",
    ) as op:
        for x in linhas:
            t = x["tabela"]
            if t not in tabelas:
                continue
            chave = json.loads(x["chave"])
            cond, p = _cond_chave(chave)
            existe = _atual(conn, t, chave, cache) is not None
            if x["acao"] in ("apagada", "alterada"):
                antes = json.loads(x["antes"])
                if existe:
                    op.alterar(t, cond, p, {k: v for k, v in antes.items() if k not in chave})
                else:
                    op.inserir(t, antes)
            elif existe:  # inserida
                op.apagar(t, cond, p)
        for a in conn.execute("SELECT de, para FROM adm.arquivos WHERE op_id=? ORDER BY id DESC", (op_id,)).fetchall():
            if Path(a["para"]).exists() and not Path(a["de"]).exists():  # forçado: o que não dá, fica
                op.mover(Path(a["para"]), Path(a["de"]))
        if op.id is not None:
            conn.execute("UPDATE adm.operacoes SET desfaz_op=? WHERE id=?", (op_id, op.id))
        if orig["desfaz_op"]:  # desfazer um "desfazer": a operação original volta a valer
            conn.execute(
                "UPDATE adm.operacoes SET desfeita_em=NULL, desfeita_por=NULL, desfeita_op=NULL WHERE id=?",
                (orig["desfaz_op"],),
            )
        conn.execute(
            "UPDATE adm.operacoes SET desfeita_em=?, desfeita_por=?, desfeita_op=? WHERE id=?",
            (now_iso(), usuario, op.id, op_id),
        )
    return {"operacao": op.id, "desfeita": op_id, "conflitos_sobrescritos": total}


def apagar_registro(
    conn: sqlite3.Connection,
    op_id: int,
    *,
    usuario: str | None,
    motivo: str,
    ip: str | None = None,
    sem_rastro: bool = False,
) -> None:
    """Remove a operação do registro (e o instantâneo dela). Sem rastro, nem a auditoria fica sabendo."""
    anexar(conn)
    r = conn.execute("SELECT tipo, descricao, desfeita_em FROM adm.operacoes WHERE id=?", (op_id,)).fetchone()
    if r is None:
        raise LookupError(f"Operação #{op_id} não encontrada.")
    if not r["desfeita_em"]:
        _descartar_arquivos(conn, [op_id])  # o que estava na lixeira por causa dela não volta mais
    conn.execute("DELETE FROM adm.operacoes WHERE id=?", (op_id,))
    conn.commit()
    if not sem_rastro:
        audit(
            conn,
            usuario,
            "admin_apagar_registro",
            f"operação #{op_id}",
            json.dumps({"descricao": r["descricao"], "motivo": motivo}, ensure_ascii=False),
            ip,
        )
