"""Membros dos grupos pelo banco do WhatsApp no UFDR: quem saiu ou foi removido (com a data), quando cada um entrou
e o dono do grupo. O relatório da extração lista os participantes sem dizer quem já saiu (numa parte grande da
lista podem ser ex-membros): a situação de cada um vem do banco; quem o banco não conhece fica como o relatório diz.

Android (``msgstore.db``): ``group_participant_user`` (``rank`` 0 membro, 1 administrador, 2 dono; ``add_timestamp``
nas versões novas) e ``group_past_participant_user`` (``is_leave`` 1 saiu, 0 removido; ``timestamp`` em ms). Nas
versões novas o participante vem pelo LID; o telefone sai da ``jid_map``. O titular é ``status_me`` ou ``lid_me``.
iPhone (``ChatStorage.sqlite``): ``ZWAGROUPMEMBER`` (``ZISADMIN``, ``ZISACTIVE`` 0 = ex-membro), sem datas, e o
criador do grupo em ``ZWAGROUPINFO.ZCREATORJID``.

Lê todos os bancos do WhatsApp do UFDR (WhatsApp, Business e variantes; a cópia de backup repete o principal e
só confirma). O ``-wal`` ao lado do banco entra junto (o que o aplicativo ainda não tinha passado para o banco).
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from kinsight.db import now_iso
from kinsight.ingest.ufdr import Arquivo, Relatorio, telefone_do_id

# Como a Cellebrite nomeia o banco no caminho lógico; o local no ZIP às vezes é só files/Database/<nome>.
_NOMES = {"msgstore.db": "android", "chatstorage.sqlite": "iphone"}
EU = ""  # o titular (status_me): o identificador vem da conta da conversa


@dataclass
class Participante:
    titular: bool = False
    admin: bool | None = None
    dono: bool = False
    entrou_em: str | None = None  # ISO UTC
    saiu_em: str | None = None
    como_saiu: str | None = None  # saiu | removido | ex (o banco não diz como)
    ex: bool = False


# JID do grupo → identificador (JID de telefone, LID sem telefone conhecido ou EU) → participante
Grupos = dict[str, dict[str, Participante]]


@dataclass
class ResultadoMembros:
    bancos: list[str] = field(default_factory=list)  # caminhos lógicos lidos
    grupos_banco: int = 0  # grupos com participantes no banco
    grupos: int = 0  # conversas do caso completadas
    atuais_novos: int = 0  # membros atuais que o relatório não listava
    ex_membros: int = 0
    ex_no_relatorio: int = 0  # dos ex-membros, os que o relatório listava como participantes
    com_entrada: int = 0
    donos: int = 0
    sem_telefone: int = 0  # participantes só pelo LID, sem telefone no banco: não entram
    avisos: list[str] = field(default_factory=list)


def _iso_ms(ms) -> str | None:
    if not ms or ms <= 0:
        return None
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tabelas(c: sqlite3.Connection) -> set[str]:
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _colunas(c: sqlite3.Connection, t: str) -> set[str]:
    return {r[1] for r in c.execute(f"PRAGMA table_info({t})")}


def _android(c: sqlite3.Connection) -> Grupos:
    tab = _tabelas(c)
    if "group_participant_user" not in tab or "jid" not in tab:
        return {}
    jid = {i: (u or "", s or "", raw) for i, u, s, raw in c.execute("SELECT _id, user, server, raw_string FROM jid")}
    lid = dict(c.execute("SELECT lid_row_id, jid_row_id FROM jid_map")) if "jid_map" in tab else {}

    def ident(row: int) -> str | None:
        u, s, raw = jid.get(lid.get(row, row)) or jid.get(row) or ("", "", None)
        if s in ("status_me", "lid_me"):
            return EU
        return raw or (f"{u}@{s}" if u and s else None)

    out: Grupos = {}
    cols = _colunas(c, "group_participant_user")
    entrada = "add_timestamp" if "add_timestamp" in cols else "NULL"
    pendente = "coalesce(pending, 0)" if "pending" in cols else "0"
    for g, u, rank, ts in c.execute(
        f"SELECT group_jid_row_id, user_jid_row_id, rank, {entrada} FROM group_participant_user WHERE {pendente} = 0"
    ):
        gj, uj = ident(g), ident(u)
        if not gj or uj is None:
            continue
        out.setdefault(gj, {})[uj] = Participante(
            titular=uj == EU, admin=(rank or 0) >= 1, dono=rank == 2, entrou_em=_iso_ms(ts)
        )
    if "group_past_participant_user" in tab:
        for g, u, saiu, ts in c.execute(
            "SELECT group_jid_row_id, user_jid_row_id, is_leave, timestamp FROM group_past_participant_user "
            "ORDER BY timestamp"  # a última saída vale
        ):
            gj, uj = ident(g), ident(u)
            if not gj or uj is None or (uj in out.get(gj, {}) and not out[gj][uj].ex):
                continue  # voltou ao grupo: é membro atual
            out.setdefault(gj, {})[uj] = Participante(
                titular=uj == EU, ex=True, saiu_em=_iso_ms(ts), como_saiu="saiu" if saiu else "removido"
            )
    return out


def _iphone(c: sqlite3.Connection) -> Grupos:
    if not {"ZWAGROUPMEMBER", "ZWACHATSESSION"} <= _tabelas(c):
        return {}
    cols = _colunas(c, "ZWAGROUPMEMBER")
    ativo = "m.ZISACTIVE" if "ZISACTIVE" in cols else "1"
    out: Grupos = {}
    for g, u, admin, at in c.execute(
        f"SELECT s.ZCONTACTJID, m.ZMEMBERJID, m.ZISADMIN, {ativo} FROM ZWAGROUPMEMBER m "
        "JOIN ZWACHATSESSION s ON s.Z_PK = m.ZCHATSESSION "
        "WHERE s.ZCONTACTJID LIKE '%@g.us' AND m.ZMEMBERJID IS NOT NULL"
    ):
        p = Participante(admin=bool(admin))
        if at == 0:
            p.ex, p.admin, p.como_saiu = True, None, "ex"
        out.setdefault(g, {})[u] = p
    if "ZWAGROUPINFO" in _tabelas(c) and "ZCREATORJID" in _colunas(c, "ZWAGROUPINFO"):
        for g, u in c.execute(
            "SELECT s.ZCONTACTJID, i.ZCREATORJID FROM ZWAGROUPINFO i JOIN ZWACHATSESSION s ON s.Z_PK = i.ZCHATSESSION"
        ):
            if (p := out.get(g, {}).get(u)) is not None and not p.ex:
                p.dono = True
    return out


def _candidatos(rel: Relatorio, membros: set[str]) -> list[tuple[int, str, Arquivo, Arquivo | None]]:
    """(prioridade, tipo, banco, -wal ao lado) de cada banco do WhatsApp no UFDR; o do aplicativo (0) antes da
    cópia de backup decifrada pela Cellebrite (1, ``msgstore.db.crypt14/msgstore.db``), que é mais antiga."""
    por_logico = {rel.caminho_logico(a.caminho).lower(): a for a in rel.arquivos.values() if a.local in membros}
    out = []
    for c, a in por_logico.items():
        nome = c.rsplit("/", 1)[-1]
        tipo = _NOMES.get(nome)
        if tipo == "iphone" and "whatsapp" not in c:
            continue
        if tipo:
            out.append((1 if ".crypt" in c else 0, tipo, a, por_logico.get(c + "-wal")))
    return sorted(out, key=lambda x: x[0])


def ler(zf: zipfile.ZipFile, rel: Relatorio, res: ResultadoMembros | None = None) -> Grupos:
    """Participantes de todos os bancos do WhatsApp do UFDR, juntos. Entre os bancos dos aplicativos (WhatsApp e
    Business), membro atual em qualquer um é atual; o backup só acrescenta quem os outros não têm e datas."""
    res = res if res is not None else ResultadoMembros()
    grupos: Grupos = {}
    prioridade: dict[tuple[str, str], int] = {}
    for prio, tipo, a, wal in _candidatos(rel, set(zf.namelist())):
        with tempfile.TemporaryDirectory() as d:
            alvo = Path(d) / "banco.db"
            for origem, destino in ((a, alvo), (wal, Path(f"{alvo}-wal"))):
                if origem is not None:
                    with zf.open(origem.local) as src, open(destino, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
            try:
                c = sqlite3.connect(alvo)  # cópia temporária: aberta para escrita, para o -wal valer
                try:
                    lidos = _android(c) if tipo == "android" else _iphone(c)
                finally:
                    c.close()
            except sqlite3.DatabaseError:
                continue  # banco cifrado ou de outro formato
        res.bancos.append(rel.caminho_logico(a.caminho))  # lido, mesmo sem grupo nenhum
        for g, ps in lidos.items():
            if not g.endswith("@g.us"):
                continue  # lista de transmissão / status
            atual = grupos.setdefault(g, {})
            for u, p in ps.items():
                q = atual.get(u)
                if q is None or (q.ex and not p.ex and prioridade[g, u] == prio):
                    atual[u], prioridade[g, u] = p, prio
                elif not q.ex and not p.ex:
                    q.admin = q.admin or p.admin
                    q.dono = q.dono or p.dono
                    q.entrou_em = q.entrou_em or p.entrou_em
    res.grupos_banco = len(grupos)
    return grupos


def _limpar(conn: sqlite3.Connection, fonte_id: int) -> None:
    """Desfaz o que uma leitura anterior do banco gravou nesta fonte (refazer não duplica nem deixa sobra)."""
    conn.execute("DELETE FROM conversa_membros WHERE fonte_id = ? AND origem = 'banco'", (fonte_id,))
    conn.execute(
        "UPDATE conversa_membros SET entrou_em = NULL, dono = NULL, saiu_em = NULL, como_saiu = NULL "
        "WHERE fonte_id = ? AND (entrou_em IS NOT NULL OR dono IS NOT NULL OR como_saiu IS NOT NULL)",
        (fonte_id,),
    )


def _conversas(conn: sqlite3.Connection, fonte_id: int) -> list[tuple[int, str, str | None]]:
    """(id, JID, conta) das conversas de grupo do WhatsApp da fonte."""
    return conn.execute(
        """SELECT c.id, c.jid, k.numero FROM conversas c LEFT JOIN contas k ON k.id = c.conta_id
           WHERE c.tipo = 'grupo' AND c.jid LIKE '%@g.us' AND c.id IN (
               SELECT conversa_id FROM conversa_membros WHERE fonte_id = :f
               UNION SELECT conversa_id FROM audios WHERE fonte_id = :f AND conversa_id IS NOT NULL)""",
        {"f": fonte_id},
    ).fetchall()


def prever(conn: sqlite3.Connection, fonte_id: int, grupos: Grupos) -> tuple[int, int]:
    """(conversas do caso que o banco completa, ex-membros com telefone nelas), sem gravar."""
    com = [grupos[j] for _, j, _ in _conversas(conn, fonte_id) if j in grupos]
    return len(com), sum(p.ex for ps in com for u, p in ps.items() if u == EU or telefone_do_id(u))


def gravar(conn: sqlite3.Connection, fonte_id: int, grupos: Grupos, res: ResultadoMembros) -> ResultadoMembros:
    """Completa os membros das conversas de grupo da fonte com o que o banco traz. Só mexe nas linhas desta fonte:
    dois aparelhos com o mesmo número dividem as conversas, e a linha que outro aparelho gravou fica como ele disse
    (refazer a leitura de um não desfaz nem sobrescreve a do outro)."""
    _limpar(conn, fonte_id)
    conversas = _conversas(conn, fonte_id)
    sem_tel: set[str] = set()
    for cid, gjid, conta in conversas:
        ps = grupos.get(gjid)
        if not ps:
            continue
        res.grupos += 1
        existentes, outra_fonte = {}, set()
        for ident, tel, fonte in conn.execute(
            "SELECT identificador, telefone, fonte_id FROM conversa_membros WHERE conversa_id = ?", (cid,)
        ):
            existentes[ident] = tel
            if fonte != fonte_id:
                outra_fonte.add(ident)
        por_tel = {t: i for i, t in existentes.items() if t}
        for u, p in ps.items():
            if u == EU:
                tel = telefone_do_id(conta) if conta else None
                if not tel:
                    continue
                u = f"{tel}@s.whatsapp.net"
            tel = telefone_do_id(u)
            if tel is None:
                sem_tel.add(u)  # LID sem telefone no banco: não dá para dizer quem é
                continue
            ja = u if u in existentes else por_tel.get(tel)
            if ja in outra_fonte:
                continue  # a linha é de outro aparelho com o mesmo número
            if ja is not None:
                # O relatório lista também quem já saiu: a situação vem do banco.
                conn.execute(
                    "UPDATE conversa_membros SET entrou_em = ?, dono = ?, saiu_em = ?, como_saiu = ?, "
                    "admin = coalesce(admin, ?) WHERE conversa_id = ? AND identificador = ?",
                    (p.entrou_em, int(p.dono), p.saiu_em, p.como_saiu, p.admin, cid, ja),
                )
                res.ex_no_relatorio += p.ex
            else:
                conn.execute(
                    "INSERT INTO conversa_membros(conversa_id, identificador, telefone, admin, titular, fonte_id, "
                    "origem, entrou_em, saiu_em, como_saiu, dono) VALUES (?,?,?,?,?,?,'banco',?,?,?,?)",
                    (cid, u, tel, p.admin, int(p.titular), fonte_id, p.entrou_em, p.saiu_em, p.como_saiu, int(p.dono)),
                )
                existentes[u] = tel
                por_tel[tel] = u
                res.atuais_novos += not p.ex
            res.ex_membros += p.ex
            res.com_entrada += bool(p.entrou_em)
            res.donos += p.dono
    res.sem_telefone = len(sem_tel)
    # registro na fonte: a tela das fontes diz se já foi lido e o quê
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    par["membros_banco"] = {"lido_em": now_iso()} | res.__dict__
    conn.execute("UPDATE fontes SET parametros = ? WHERE id = ?", (json.dumps(par, ensure_ascii=False), fonte_id))
    return res


def completar(
    conn: sqlite3.Connection, zf: zipfile.ZipFile, rel: Relatorio, fonte_id: int, *, tolerante: bool = False
) -> ResultadoMembros:
    """Lê os bancos e grava. ``tolerante`` (na importação, onde isto é um complemento): se a leitura falhar (entrada
    corrompida no ZIP, disco temporário cheio…), nada é gravado e fica o aviso; a fonte segue como não lida."""
    res = ResultadoMembros()
    try:
        grupos = ler(zf, rel, res)
    except Exception as e:
        if not tolerante:
            raise
        res.bancos.clear()
        res.avisos.append(
            f"Banco do WhatsApp não lido ({type(e).__name__}: {e}): ficam só os membros do relatório. "
            "Dá para tentar de novo em Fontes › Membros dos grupos."
        )
        return res
    if not res.bancos:
        res.avisos.append("Nenhum banco do WhatsApp legível no UFDR: ficam só os membros do relatório.")
    return gravar(conn, fonte_id, grupos, res)
