"""Pessoas e entidades do caso (Etapa 3b).

Três peças:

- **entidades**: pessoa, empresa, veículo, conta financeira ou local, com nome canônico e a marca de alvo;
- **identificadores** (``entidade_ids``): nomes, apelidos, telefones, e-mails, documentos, placas;
- **resoluções**: "o nome X citado na conversa Y é a entidade Z" (ou em todo o caso, conversa 0).

Telefones ligam a entidade diretamente às conversas (interlocutor) e às contas (titular) com o mesmo
número. Tudo que regras ou IA propõem nasce como sugestão e só passa a valer quando um analista
confirma; cada decisão vai para a auditoria do caso.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Literal

from kinsight.db import audit, now_iso
from kinsight.ingest.paths import format_phone
from kinsight.pipeline.analise import normalizar
from kinsight.query import FONTES_FORA

TIPOS = ("pessoa", "empresa", "veiculo", "conta_financeira", "local")
TIPOS_ID = ("nome", "apelido", "telefone", "email", "documento", "placa", "conta")
# Tipo de menção da IA → tipo de entidade que ela pode designar.
ENTIDADE_DA_MENCAO = {
    "pessoa": "pessoa",
    "telefone": "pessoa",
    "empresa": "empresa",
    "veiculo": "veiculo",
    "conta_financeira": "conta_financeira",
    "local": "local",
}

Decisao = Literal["confirmar", "rejeitar"]
Objeto = Literal["entidade", "id", "resolucao"]


# ─── Normalização ────────────────────────────────────────────────────────────


def normalizar_telefone(valor: str) -> str:
    """Só dígitos, com DDI 55 quando o número brasileiro vier sem ele (10 ou 11 dígitos)."""
    d = re.sub(r"\D", "", valor or "")
    return "55" + d if len(d) in (10, 11) else d


def norm_id(tipo: str, valor: str) -> str:
    if tipo == "telefone":
        return normalizar_telefone(valor)
    if tipo == "email":
        return (valor or "").strip().casefold()
    if tipo in ("documento", "placa", "conta"):
        return re.sub(r"[^0-9a-z]", "", normalizar(valor))
    return normalizar(valor)


def mesmo_telefone(a: str, b: str) -> bool:
    """Compara pelos 8 últimos dígitos (menções costumam vir sem DDI/DDD)."""
    a, b = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
    return len(a) >= 8 and len(b) >= 8 and a[-8:] == b[-8:]


# ─── Escrita ─────────────────────────────────────────────────────────────────


def _entidade(conn: sqlite3.Connection, entidade_id: int) -> sqlite3.Row:
    e = conn.execute("SELECT * FROM entidades WHERE id = ?", (entidade_id,)).fetchone()
    if e is None:
        raise KeyError(f"Entidade #{entidade_id} não existe.")
    return e


def criar(
    conn: sqlite3.Connection,
    tipo: str,
    nome: str,
    *,
    usuario: str | None,
    origem: str = "analista",
    estado: str = "ativa",
    alvo: bool = False,
    descricao: str | None = None,
    justificativa: str | None = None,
    ids: list[tuple[str, str]] | None = None,
    ip: str | None = None,
) -> int:
    """Cria a entidade com o nome como identificador e os ``ids`` (tipo, valor) adicionais."""
    if tipo not in TIPOS:
        raise ValueError(f"Tipo de entidade inválido: {tipo}")
    nome = " ".join((nome or "").split())
    if not nome:
        raise ValueError("Informe o nome.")
    agora = now_iso()
    eid = conn.execute(
        "INSERT INTO entidades(tipo, nome, descricao, alvo, origem, estado, justificativa, criado_em, criado_por, "
        "atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (tipo, nome, descricao, int(alvo), origem, estado, justificativa, agora, usuario, agora),
    ).lastrowid
    estado_ids = "sugerido" if estado == "sugerida" else "confirmado"
    for t, v in [("nome", nome), *(ids or [])]:
        adicionar_id(conn, eid, t, v, origem=origem, estado=estado_ids, usuario=usuario, auditar=False)
    audit(
        conn,
        usuario,
        "entidade_criar",
        f"entidade #{eid}",
        json.dumps({"tipo": tipo, "nome": nome, "origem": origem, "estado": estado, "alvo": alvo}),
        ip,
    )
    return eid


def adicionar_id(
    conn: sqlite3.Connection,
    entidade_id: int,
    tipo: str,
    valor: str,
    *,
    origem: str,
    estado: str = "confirmado",
    usuario: str | None = None,
    auditar: bool = True,
    ip: str | None = None,
) -> int | None:
    """Acrescenta um identificador. Devolve o id, ou None se ficou vazio ou já existia."""
    if tipo not in TIPOS_ID:
        raise ValueError(f"Tipo de identificador inválido: {tipo}")
    valor = " ".join((valor or "").split())
    vn = norm_id(tipo, valor)
    if not vn:
        return None
    decidido = (usuario, now_iso()) if estado != "sugerido" else (None, None)
    cur = conn.execute(
        "INSERT OR IGNORE INTO entidade_ids(entidade_id, tipo, valor, valor_norm, origem, estado, decidido_por, "
        "decidido_em) VALUES (?,?,?,?,?,?,?,?)",
        (entidade_id, tipo, valor, vn, origem, estado, *decidido),
    )
    if not cur.rowcount:
        if estado == "confirmado":  # reafirmado pelo analista: confirma o que estava sugerido
            conn.execute(
                "UPDATE entidade_ids SET estado='confirmado', decidido_por=?, decidido_em=? "
                "WHERE entidade_id=? AND tipo=? AND valor_norm=? AND estado='sugerido'",
                (usuario, now_iso(), entidade_id, tipo, vn),
            )
        return None
    if auditar:
        audit(
            conn,
            usuario,
            "entidade_id_adicionar",
            f"entidade #{entidade_id}",
            json.dumps({"tipo": tipo, "valor": valor, "estado": estado}),
            ip,
        )
    return cur.lastrowid


def remover_id(conn: sqlite3.Connection, id_: int, *, usuario: str | None, ip: str | None = None) -> None:
    r = conn.execute("SELECT * FROM entidade_ids WHERE id = ?", (id_,)).fetchone()
    if r is None:
        raise KeyError("Identificador não encontrado.")
    conn.execute("DELETE FROM entidade_ids WHERE id = ?", (id_,))
    audit(
        conn,
        usuario,
        "entidade_id_remover",
        f"entidade #{r['entidade_id']}",
        json.dumps({"tipo": r["tipo"], "valor": r["valor"]}),
        ip,
    )


def atualizar(
    conn: sqlite3.Connection, entidade_id: int, campos: dict[str, Any], *, usuario: str | None, ip: str | None = None
) -> None:
    e = _entidade(conn, entidade_id)
    permitidos = {k: v for k, v in campos.items() if k in ("nome", "descricao", "alvo", "tipo")}
    if "tipo" in permitidos and permitidos["tipo"] not in TIPOS:
        raise ValueError("Tipo de entidade inválido.")
    if "nome" in permitidos:
        permitidos["nome"] = " ".join((permitidos["nome"] or "").split())
        if not permitidos["nome"]:
            raise ValueError("O nome não pode ficar vazio.")
    if "alvo" in permitidos:
        permitidos["alvo"] = int(bool(permitidos["alvo"]))
    if not permitidos:
        return
    sets = ", ".join(f"{k} = ?" for k in permitidos)
    conn.execute(
        f"UPDATE entidades SET {sets}, atualizado_em = ? WHERE id = ?", (*permitidos.values(), now_iso(), entidade_id)
    )
    if "nome" in permitidos:
        adicionar_id(conn, entidade_id, "nome", permitidos["nome"], origem="analista", usuario=usuario, auditar=False)
    antes = {k: e[k] for k in permitidos}
    audit(
        conn,
        usuario,
        "entidade_editar",
        f"entidade #{entidade_id}",
        json.dumps({"antes": antes, "depois": permitidos}, ensure_ascii=False),
        ip,
    )


# ─── Nomes de titulares e contatos ───────────────────────────────────────────


def nomes_genericos(numero: str) -> tuple[str, str]:
    """Nomes provisórios dados a quem só se conhece pelo número (titular de conta, contato de uma voz)."""
    fmt = format_phone(numero)
    return f"Titular da conta {fmt}", f"Contato {fmt}"


def rotulo_do_numero(conn: sqlite3.Connection, numero: str | None) -> str | None:
    """Nome que o analista deu ao número: rótulo da conta ou, sem ele, de uma conversa com o número."""
    if not numero:
        return None
    r = conn.execute(
        """SELECT rotulo FROM contas WHERE numero = ? AND trim(coalesce(rotulo, '')) != ''
                        UNION ALL SELECT rotulo FROM conversas WHERE numero = ? AND trim(coalesce(rotulo, '')) != ''
                        LIMIT 1""",
        (numero, numero),
    ).fetchone()
    return " ".join(r[0].split()) if r else None


def nomear_genericos(
    conn: sqlite3.Connection, *, usuario: str | None, numero: str | None = None, ip: str | None = None
) -> int:
    """Pessoas ainda com nome provisório ("Titular da conta …", "Contato …") passam a ter o nome real:
    o rótulo que o analista deu ao número ou, sem rótulo, outro nome confirmado do próprio cadastro.
    ``numero``: só as pessoas com este telefone. Devolve quantas foram renomeadas."""
    w, p = "", []
    if numero:
        w, p = " AND i.valor_norm = ?", [numero]
    rows = conn.execute(
        f"""
        SELECT e.id, e.nome, i.valor_norm AS numero FROM entidades e JOIN entidade_ids i ON i.entidade_id = e.id
        WHERE e.tipo = 'pessoa' AND e.estado IN ('ativa', 'sugerida') AND i.tipo = 'telefone'
          AND i.estado != 'rejeitado' AND (e.nome LIKE 'Titular da conta %' OR e.nome LIKE 'Contato %'){w}""",
        p,
    ).fetchall()
    n = 0
    for r in rows:
        genericos = nomes_genericos(r["numero"])
        if r["nome"] not in genericos:
            continue
        real = rotulo_do_numero(conn, r["numero"])
        if not real:
            outro = conn.execute(
                f"SELECT valor FROM entidade_ids WHERE entidade_id = ? AND tipo = 'nome' AND estado = 'confirmado' "
                f"AND valor NOT IN ({','.join('?' * len(genericos))}) ORDER BY id LIMIT 1",
                (r["id"], *genericos),
            ).fetchone()
            real = outro[0] if outro else None
        if real and real not in genericos:
            atualizar(conn, r["id"], {"nome": real}, usuario=usuario, ip=ip)
            n += 1
    return n


def resolver(
    conn: sqlite3.Connection,
    entidade_id: int,
    mencao_tipo: str,
    mencao_valor: str,
    conversa_id: int = 0,
    *,
    origem: str,
    estado: str = "sugerido",
    confianca: str | None = None,
    justificativa: str | None = None,
    evidencias: list[int] | None = None,
    usuario: str | None = None,
    ip: str | None = None,
    mencao_norm: str | None = None,
) -> int | None:
    """Registra que a menção (nesta conversa, ou 0 = em todo o caso) designa a entidade.

    Não sobrescreve decisão de analista; uma sugestão nova só atualiza outra sugestão.
    """
    norm = mencao_norm or (norm_id("telefone", mencao_valor) if mencao_tipo == "telefone" else normalizar(mencao_valor))
    if not norm:
        return None
    atual = conn.execute(
        "SELECT * FROM resolucoes WHERE entidade_id=? AND mencao_tipo=? AND mencao_norm=? AND conversa_id=?",
        (entidade_id, mencao_tipo, norm, conversa_id),
    ).fetchone()
    agora = now_iso()
    decidido = (usuario, agora) if estado != "sugerido" else (None, None)
    ev = json.dumps(evidencias or [])
    if atual is not None:
        if atual["estado"] != "sugerido" and estado == "sugerido":
            return atual["id"]  # já decidido: não reabre
        conn.execute(
            "UPDATE resolucoes SET origem=?, confianca=?, justificativa=?, evidencias=?, estado=?, "
            "decidido_por=?, decidido_em=? WHERE id=?",
            (origem, confianca, justificativa, ev, estado, *decidido, atual["id"]),
        )
        rid = atual["id"]
    else:
        rid = conn.execute(
            "INSERT INTO resolucoes(entidade_id, mencao_tipo, mencao_norm, conversa_id, origem, confianca, "
            "justificativa, evidencias, estado, decidido_por, decidido_em, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                entidade_id,
                mencao_tipo,
                norm,
                conversa_id,
                origem,
                confianca,
                justificativa,
                ev,
                estado,
                *decidido,
                agora,
            ),
        ).lastrowid
    if estado == "confirmado":
        _rejeitar_concorrentes(conn, rid, usuario)
    if estado != "sugerido":
        audit(
            conn,
            usuario,
            f"resolucao_{estado}",
            f"entidade #{entidade_id}",
            json.dumps({"mencao": mencao_valor, "tipo": mencao_tipo, "conversa_id": conversa_id}, ensure_ascii=False),
            ip,
        )
    return rid


def _rejeitar_concorrentes(conn: sqlite3.Connection, resolucao_id: int, usuario: str | None) -> None:
    """Um nome, numa conversa, designa uma só entidade: as outras sugestões para ele caem."""
    r = conn.execute("SELECT * FROM resolucoes WHERE id = ?", (resolucao_id,)).fetchone()
    conn.execute(
        "UPDATE resolucoes SET estado='rejeitado', decidido_por=?, decidido_em=? "
        "WHERE mencao_tipo=? AND mencao_norm=? AND conversa_id=? AND id != ? AND estado='sugerido'",
        (usuario, now_iso(), r["mencao_tipo"], r["mencao_norm"], r["conversa_id"], resolucao_id),
    )


def decidir(
    conn: sqlite3.Connection,
    objeto: Objeto,
    id_: int,
    decisao: Decisao,
    *,
    usuario: str | None,
    outra_entidade: int | None = None,
    ip: str | None = None,
) -> None:
    """Confirma ou rejeita uma sugestão. ``outra_entidade`` (resolução): a menção é de outra entidade."""
    agora = now_iso()
    if objeto == "entidade":
        e = _entidade(conn, id_)
        if decisao == "confirmar":
            conn.execute("UPDATE entidades SET estado='ativa', atualizado_em=? WHERE id=?", (agora, id_))
            conn.execute(
                "UPDATE entidade_ids SET estado='confirmado', decidido_por=?, decidido_em=? "
                "WHERE entidade_id=? AND estado='sugerido'",
                (usuario, agora, id_),
            )
        else:
            conn.execute("UPDATE entidades SET estado='descartada', atualizado_em=? WHERE id=?", (agora, id_))
            conn.execute(
                "UPDATE resolucoes SET estado='rejeitado', decidido_por=?, decidido_em=? "
                "WHERE entidade_id=? AND estado='sugerido'",
                (usuario, agora, id_),
            )
        audit(conn, usuario, f"entidade_{decisao}", f"entidade #{id_}", json.dumps({"nome": e["nome"]}), ip)
    elif objeto == "id":
        r = conn.execute("SELECT * FROM entidade_ids WHERE id = ?", (id_,)).fetchone()
        if r is None:
            raise KeyError("Identificador não encontrado.")
        conn.execute(
            "UPDATE entidade_ids SET estado=?, decidido_por=?, decidido_em=? WHERE id=?",
            ("confirmado" if decisao == "confirmar" else "rejeitado", usuario, agora, id_),
        )
        audit(
            conn,
            usuario,
            f"entidade_id_{decisao}",
            f"entidade #{r['entidade_id']}",
            json.dumps({"tipo": r["tipo"], "valor": r["valor"]}, ensure_ascii=False),
            ip,
        )
    else:
        r = conn.execute("SELECT * FROM resolucoes WHERE id = ?", (id_,)).fetchone()
        if r is None:
            raise KeyError("Sugestão não encontrada.")
        if outra_entidade is not None and outra_entidade != r["entidade_id"]:
            _entidade(conn, outra_entidade)
            conn.execute(
                "UPDATE resolucoes SET estado='rejeitado', decidido_por=?, decidido_em=? WHERE id=?",
                (usuario, agora, id_),
            )
            valor = _valor_exibicao(conn, r["mencao_tipo"], r["mencao_norm"])
            resolver(
                conn,
                outra_entidade,
                r["mencao_tipo"],
                valor,
                r["conversa_id"],
                origem="analista",
                estado="confirmado",
                usuario=usuario,
                evidencias=json.loads(r["evidencias"] or "[]"),
                ip=ip,
                mencao_norm=r["mencao_norm"],
            )
            return
        estado = "confirmado" if decisao == "confirmar" else "rejeitado"
        conn.execute(
            "UPDATE resolucoes SET estado=?, decidido_por=?, decidido_em=? WHERE id=?", (estado, usuario, agora, id_)
        )
        if estado == "confirmado":
            _rejeitar_concorrentes(conn, id_, usuario)
            # a entidade sugerida junto com a resolução passa a valer
            conn.execute(
                "UPDATE entidades SET estado='ativa', atualizado_em=? WHERE id=? AND estado='sugerida'",
                (agora, r["entidade_id"]),
            )
            conn.execute(
                "UPDATE entidade_ids SET estado='confirmado', decidido_por=?, decidido_em=? "
                "WHERE entidade_id=? AND estado='sugerido' AND tipo IN ('nome','apelido')",
                (usuario, agora, r["entidade_id"]),
            )
        audit(
            conn,
            usuario,
            f"resolucao_{decisao}",
            f"entidade #{r['entidade_id']}",
            json.dumps({"mencao": r["mencao_norm"], "conversa_id": r["conversa_id"]}, ensure_ascii=False),
            ip,
        )


def mesclar(
    conn: sqlite3.Connection, destino: int, origem_id: int, *, usuario: str | None, ip: str | None = None
) -> None:
    """Junta ``origem_id`` em ``destino`` (identificadores, resoluções, vozes e rostos identificados); a origem fica
    como "mesclada"."""
    if destino == origem_id:
        raise ValueError("Escolha duas entidades diferentes.")
    d, o = _entidade(conn, destino), _entidade(conn, origem_id)
    conn.execute(
        "INSERT OR IGNORE INTO entidade_ids(entidade_id, tipo, valor, valor_norm, origem, estado, "
        "decidido_por, decidido_em) SELECT ?, tipo, valor, valor_norm, origem, estado, decidido_por, "
        "decidido_em FROM entidade_ids WHERE entidade_id = ?",
        (destino, origem_id),
    )
    conn.execute("DELETE FROM entidade_ids WHERE entidade_id = ?", (origem_id,))
    conn.execute("UPDATE OR IGNORE resolucoes SET entidade_id = ? WHERE entidade_id = ?", (destino, origem_id))
    conn.execute("DELETE FROM resolucoes WHERE entidade_id = ?", (origem_id,))
    conn.execute("UPDATE vozes SET entidade_id = ? WHERE entidade_id = ?", (destino, origem_id))
    conn.execute("UPDATE voz_sugestoes SET entidade_id = ? WHERE entidade_id = ?", (destino, origem_id))
    conn.execute("UPDATE rosto_grupos SET entidade_id = ? WHERE entidade_id = ?", (destino, origem_id))
    conn.execute("UPDATE rosto_sugestoes SET entidade_id = ? WHERE entidade_id = ?", (destino, origem_id))
    conn.execute(
        "UPDATE entidades SET estado='mesclada', mesclada_em=?, atualizado_em=? WHERE id=?",
        (destino, now_iso(), origem_id),
    )
    if o["alvo"] and not d["alvo"]:
        conn.execute("UPDATE entidades SET alvo=1 WHERE id=?", (destino,))
    audit(
        conn,
        usuario,
        "entidade_mesclar",
        f"entidade #{destino}",
        json.dumps({"mesclada": origem_id, "nome": o["nome"]}, ensure_ascii=False),
        ip,
    )


# ─── Consultas ───────────────────────────────────────────────────────────────

# Áudios em que a entidade é citada (resoluções confirmadas), só das fontes ativas no caso.
SQL_CITACOES = f"""
    SELECT r.entidade_id, m.audio_id, m.valor FROM resolucoes r
    JOIN mencoes m ON m.tipo = r.mencao_tipo AND m.valor_norm = r.mencao_norm
    JOIN audios a ON a.id = m.audio_id AND (r.conversa_id = 0 OR r.conversa_id = a.conversa_id)
      AND a.fonte_id NOT IN {FONTES_FORA}
    WHERE r.estado = 'confirmado'
"""
# Conversas em que a entidade é o interlocutor e contas de que é titular (telefone confirmado); a conversa só vista
# por fontes fora do caso não entra.
SQL_CONVERSAS = f"""
    SELECT i.entidade_id, c.id AS conversa_id FROM entidade_ids i
    JOIN conversas c ON c.numero = i.valor_norm WHERE i.tipo = 'telefone' AND i.estado = 'confirmado'
      AND (NOT EXISTS (SELECT 1 FROM audios y WHERE y.conversa_id = c.id)
           OR EXISTS (SELECT 1 FROM audios y WHERE y.conversa_id = c.id AND y.fonte_id NOT IN {FONTES_FORA}))
"""
SQL_CONTAS = """
    SELECT i.entidade_id, ct.id AS conta_id FROM entidade_ids i
    JOIN contas ct ON ct.numero = i.valor_norm WHERE i.tipo = 'telefone' AND i.estado = 'confirmado'
"""


def filtro_audios(entidade_id: int) -> tuple[str, list]:
    """Condição SQL (tabela ``audios a``) dos áudios que citam a entidade ou são de conversa com ela."""
    return (
        f"(a.id IN (SELECT audio_id FROM ({SQL_CITACOES}) WHERE entidade_id = ?) OR "
        f"a.conversa_id IN (SELECT conversa_id FROM ({SQL_CONVERSAS}) WHERE entidade_id = ?))",
        [entidade_id, entidade_id],
    )


def _valor_exibicao(conn: sqlite3.Connection, tipo: str, norm: str) -> str:
    r = conn.execute(
        "SELECT valor, count(*) n FROM mencoes WHERE tipo=? AND valor_norm=? GROUP BY valor ORDER BY n DESC LIMIT 1",
        (tipo, norm),
    ).fetchone()
    return r[0] if r else norm


def _nome_conversa(row: sqlite3.Row | dict | None) -> str | None:
    if row is None:
        return None
    return row["rotulo"] or format_phone(row["numero"]) or row["jid"]


def listar(
    conn: sqlite3.Connection,
    *,
    tipo: str | None = None,
    busca: str | None = None,
    estados: tuple[str, ...] = ("ativa",),
    so_confirmados: bool = False,
) -> list[dict]:
    """``so_confirmados``: a busca só casa nome, apelido ou número que o analista confirmou (MCP); sem isso casa também
    os sugeridos. O rejeitado não casa em nenhum dos dois."""
    w, p = [f"e.estado IN ({','.join('?' * len(estados))})"], list(estados)
    if tipo:
        w.append("e.tipo = ?")
        p.append(tipo)
    if busca and (b := normalizar(busca)):
        digitos = re.sub(r"\D", "", busca) or b
        estado = "estado = 'confirmado'" if so_confirmados else "estado != 'rejeitado'"
        w.append(
            f"(e.id IN (SELECT entidade_id FROM entidade_ids WHERE valor_norm LIKE ? AND {estado}) OR "
            f"e.id IN (SELECT entidade_id FROM entidade_ids WHERE tipo='telefone' AND valor_norm LIKE ? AND {estado}))"
        )
        p += [f"%{b}%", f"%{digitos}%"]
    rows = conn.execute(
        f"""
        SELECT e.*,
          (SELECT count(DISTINCT audio_id) FROM ({SQL_CITACOES}) x WHERE x.entidade_id = e.id) AS n_citacoes,
          (SELECT count(*) FROM ({SQL_CONVERSAS}) x WHERE x.entidade_id = e.id) AS n_conversas,
          (SELECT count(*) FROM ({SQL_CONTAS}) x WHERE x.entidade_id = e.id) AS n_contas,
          (SELECT count(*) FROM resolucoes r WHERE r.entidade_id = e.id AND r.estado = 'sugerido') AS n_sugestoes,
          (SELECT group_concat(valor, ' · ') FROM entidade_ids i WHERE i.entidade_id = e.id
             AND i.tipo = 'apelido' AND i.estado = 'confirmado') AS apelidos,
          (SELECT group_concat(valor_norm, ',') FROM entidade_ids i WHERE i.entidade_id = e.id
             AND i.tipo = 'telefone' AND i.estado = 'confirmado') AS telefones
        FROM entidades e WHERE {" AND ".join(w)}
        ORDER BY e.alvo DESC, n_citacoes + n_conversas DESC, e.nome COLLATE NOCASE""",
        p,
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["alvo"] = bool(d["alvo"])
        d["telefones"] = [format_phone(t) for t in (d["telefones"] or "").split(",") if t]
        out.append(d)
    return out


def perfil(conn: sqlite3.Connection, entidade_id: int) -> dict:
    e = dict(_entidade(conn, entidade_id))
    e["alvo"] = bool(e["alvo"])
    e["ids"] = [
        dict(r) | {"exibicao": format_phone(r["valor_norm"]) if r["tipo"] == "telefone" else r["valor"]}
        for r in conn.execute(
            "SELECT * FROM entidade_ids WHERE entidade_id = ? AND estado != 'rejeitado' "
            "ORDER BY tipo = 'nome' DESC, tipo, valor",
            (entidade_id,),
        )
    ]
    e["resolucoes"] = []
    for r in conn.execute(
        """
            SELECT r.*, c.rotulo, c.numero, c.jid,
              (SELECT count(*) FROM mencoes m JOIN audios a ON a.id = m.audio_id WHERE m.tipo = r.mencao_tipo
                 AND m.valor_norm = r.mencao_norm AND (r.conversa_id = 0 OR a.conversa_id = r.conversa_id)) AS n
            FROM resolucoes r LEFT JOIN conversas c ON c.id = r.conversa_id
            WHERE r.entidade_id = ? AND r.estado != 'rejeitado' ORDER BY r.estado, n DESC""",
        (entidade_id,),
    ):
        d = dict(r)
        d["valor"] = _valor_exibicao(conn, r["mencao_tipo"], r["mencao_norm"])
        d["conversa"] = _nome_conversa(r) if r["conversa_id"] else None
        d["evidencias"] = json.loads(d["evidencias"] or "[]")
        for k in ("rotulo", "numero", "jid"):
            d.pop(k)
        e["resolucoes"].append(d)
    e["conversas"] = [
        dict(r) | {"nome": _nome_conversa(r), "telefone": format_phone(r["numero"])}
        for r in conn.execute(
            f"""
        SELECT c.id, c.rotulo, c.numero, c.jid, c.tipo, c.conta_id, count(a.id) AS n, min(a.ts_local) AS inicio,
               max(a.ts_local) AS fim
        FROM ({SQL_CONVERSAS}) x JOIN conversas c ON c.id = x.conversa_id
        LEFT JOIN audios a ON a.conversa_id = c.id AND a.fonte_id NOT IN {FONTES_FORA}
        WHERE x.entidade_id = ? GROUP BY c.id ORDER BY n DESC""",
            (entidade_id,),
        )
    ]
    e["contas"] = [
        dict(r) | {"telefone": format_phone(r["numero"])}
        for r in conn.execute(
            f"""
        SELECT ct.id, ct.numero, ct.rotulo, ct.email FROM ({SQL_CONTAS}) x JOIN contas ct ON ct.id = x.conta_id
        WHERE x.entidade_id = ?""",
            (entidade_id,),
        )
    ]
    citacoes = conn.execute(
        f"""
        SELECT a.id, a.ts_local, a.conversa_id, c.rotulo, c.numero, c.jid, l.relevancia, l.resumo,
               group_concat(DISTINCT x.valor) AS como
        FROM ({SQL_CITACOES}) x JOIN audios a ON a.id = x.audio_id LEFT JOIN conversas c ON c.id = a.conversa_id
        LEFT JOIN llm_itens l ON l.audio_id = a.id
        WHERE x.entidade_id = ? GROUP BY a.id ORDER BY a.ts_epoch""",
        (entidade_id,),
    ).fetchall()
    e["citacoes"] = [
        {
            "id": r["id"],
            "ts_local": r["ts_local"],
            "conversa_id": r["conversa_id"],
            "conversa": _nome_conversa(r),
            "relevancia": r["relevancia"],
            "resumo": r["resumo"],
            "como": r["como"],
        }
        for r in citacoes
    ]
    ids_audios = [r["id"] for r in citacoes]
    e["coocorrencias"] = (
        [
            dict(r) | {"alvo": bool(r["alvo"])}
            for r in conn.execute(
                f"""
        SELECT e2.id, e2.nome, e2.tipo, e2.alvo, count(DISTINCT x.audio_id) AS n
        FROM ({SQL_CITACOES}) x JOIN entidades e2 ON e2.id = x.entidade_id
        WHERE x.audio_id IN (SELECT value FROM json_each(?)) AND x.entidade_id != ? AND e2.estado = 'ativa'
        GROUP BY e2.id ORDER BY n DESC LIMIT 20""",
                (json.dumps(ids_audios), entidade_id),
            )
        ]
        if ids_audios
        else []
    )
    e["mesclou"] = [
        dict(r)
        for r in conn.execute("SELECT id, nome FROM entidades WHERE mesclada_em = ? ORDER BY nome", (entidade_id,))
    ]
    return e


def sugestoes(conn: sqlite3.Connection, limite: int = 500) -> dict:
    """Pendências de revisão: entidades sugeridas, identificadores sugeridos e resoluções sugeridas."""
    sql_ids = "SELECT id, tipo, valor, estado FROM entidade_ids WHERE entidade_id = ? AND estado != 'rejeitado'"
    ents = [
        dict(r) | {"alvo": bool(r["alvo"]), "ids": [dict(i) for i in conn.execute(sql_ids, (r["id"],))]}
        for r in conn.execute(
            "SELECT * FROM entidades WHERE estado = 'sugerida' ORDER BY alvo DESC, id LIMIT ?", (limite,)
        )
    ]
    ids = [
        dict(r)
        for r in conn.execute(
            """
        SELECT i.*, e.nome AS entidade_nome, e.alvo FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id
        WHERE i.estado = 'sugerido' AND e.estado = 'ativa' ORDER BY e.alvo DESC, e.nome LIMIT ?""",
            (limite,),
        )
    ]
    ress = []
    for r in conn.execute(
        """
            SELECT r.*, e.nome AS entidade_nome, e.alvo, e.estado AS entidade_estado, e.tipo AS entidade_tipo,
                   c.rotulo, c.numero, c.jid,
                   (SELECT count(*) FROM mencoes m JOIN audios a ON a.id = m.audio_id WHERE m.tipo = r.mencao_tipo
                      AND m.valor_norm = r.mencao_norm AND (r.conversa_id = 0 OR a.conversa_id = r.conversa_id)) AS n
            FROM resolucoes r JOIN entidades e ON e.id = r.entidade_id LEFT JOIN conversas c ON c.id = r.conversa_id
            WHERE r.estado = 'sugerido' AND e.estado IN ('ativa', 'sugerida')
            ORDER BY e.alvo DESC, r.confianca = 'alta' DESC, n DESC LIMIT ?""",
        (limite,),
    ):
        d = dict(r)
        d["alvo"] = bool(d["alvo"])
        d["valor"] = _valor_exibicao(conn, r["mencao_tipo"], r["mencao_norm"])
        d["conversa"] = _nome_conversa(r) if r["conversa_id"] else None
        ev = json.loads(d["evidencias"] or "[]")
        d["evidencias"] = [
            dict(a)
            for a in conn.execute(
                "SELECT a.id, a.ts_local, l.resumo FROM audios a LEFT JOIN llm_itens l ON l.audio_id = a.id "
                "WHERE a.id IN (SELECT value FROM json_each(?)) ORDER BY a.ts_epoch",
                (json.dumps(ev[:8]),),
            )
        ]
        for k in ("rotulo", "numero", "jid"):
            d.pop(k)
        ress.append(d)
    return {"entidades": ents, "ids": ids, "resolucoes": ress, "total": len(ents) + len(ids) + len(ress)}


def nao_identificados(conn: sqlite3.Connection, tipo: str = "pessoa", limite: int = 300) -> list[dict]:
    """Menções da IA (por conversa) sem resolução confirmada ou sugerida."""
    rows = conn.execute(
        """
        SELECT m.tipo, m.valor_norm, a.conversa_id, count(*) AS n, count(DISTINCT m.audio_id) AS n_audios,
               group_concat(DISTINCT m.audio_id) AS audios, c.rotulo, c.numero, c.jid
        FROM mencoes m JOIN audios a ON a.id = m.audio_id LEFT JOIN conversas c ON c.id = a.conversa_id
        WHERE m.tipo = ? AND NOT EXISTS (
            SELECT 1 FROM resolucoes r WHERE r.mencao_tipo = m.tipo AND r.mencao_norm = m.valor_norm
              AND (r.conversa_id = 0 OR r.conversa_id = a.conversa_id) AND r.estado IN ('confirmado', 'sugerido'))
        GROUP BY m.tipo, m.valor_norm, a.conversa_id ORDER BY n DESC LIMIT ?""",
        (tipo, limite),
    ).fetchall()
    return [
        {
            "tipo": r["tipo"],
            "norm": r["valor_norm"],
            "valor": _valor_exibicao(conn, r["tipo"], r["valor_norm"]),
            "conversa_id": r["conversa_id"],
            "conversa": _nome_conversa(r),
            "n": r["n"],
            "n_audios": r["n_audios"],
            "audios": [int(x) for x in (r["audios"] or "").split(",") if x][:20],
        }
        for r in rows
    ]
