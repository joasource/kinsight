"""Nomes que as fontes dão a cada número ou identificador (agenda do aparelho, contatos e perfis dos aplicativos).

O rótulo continua sendo só do analista; estes nomes servem para mostrar quem é quem enquanto não há rótulo
(e para o analista adotá-los, se quiser). Ficam em ``nomes_fonte`` — uma linha por chave (telefone só com
dígitos e DDI, id de usuário do aplicativo ou o identificador bruto de um remetente) — e são recalculados a
cada importação: não guardam decisão de ninguém.

Prioridade, da mais para a menos confiável como "nome da pessoa":
1. ``agenda`` — como o dono do aparelho salvou o contato na agenda do telefone (se o contato do aplicativo
   tiver as mesmas palavras, vale a grafia dele: o Cellebrite reordena o nome da agenda);
2. ``contato_app`` — contato salvo no aplicativo (WhatsApp, Messenger…);
3. ``perfil`` — nome que o relatório dá ao participante, ao remetente ou à conta (perfil no aplicativo).
Dentro da mesma origem, o nome mais frequente. Os demais ficam em ``alternativas``.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter

from kinsight.ingest.ufdr import telefone_do_id
from kinsight.query import ativa

ORIGENS = {
    "agenda": "Agenda do aparelho",
    "contato_app": "Contatos do aplicativo",
    "perfil": "Nome nas mensagens do relatório",
}
_PRIORIDADE = {k: i for i, k in enumerate(ORIGENS)}
_LIXO = re.compile(r"^(android_\w+|\w+_db|facebook user|unknown|desconhecido)$", re.I)


def _limpo(nome: str | None, chave: str) -> str | None:
    if not nome:
        return None
    n = " ".join(nome.split())
    if not n or _LIXO.match(n) or re.sub(r"\D", "", n) == chave or not re.search(r"\w", n):
        return None
    return n


def variantes(numero: str) -> list[str]:
    """O próprio número e as formas equivalentes de um celular brasileiro: sem DDI (10/11 dígitos) ganha o 55;
    com e sem o nono dígito (contas antigas do WhatsApp têm o JID sem ele)."""
    out = [numero]
    if not numero.isdigit():
        return out
    n = numero
    if len(n) in (10, 11) and not n.startswith("55"):
        n = "55" + n
        out.append(n)
    if n.startswith("55") and len(n) == 13 and n[4] == "9":
        out.append(n[:4] + n[5:])
    elif n.startswith("55") and len(n) == 12 and n[4] in "6789":
        out.append(n[:4] + "9" + n[4:])
    return out


def _coletar(conn: sqlite3.Connection) -> dict[str, dict[str, Counter]]:
    """chave → origem → Counter(nome)."""
    col: dict[str, dict[str, Counter]] = {}

    def add(chave: str | None, nome: str | None, origem: str, peso: int = 1) -> None:
        if not chave:
            return
        n = _limpo(nome, chave)
        if n:
            col.setdefault(chave, {}).setdefault(origem, Counter())[n] += peso

    for app, nome, norm in conn.execute(
        "SELECT c.app, c.nome, i.valor_norm FROM contatos c JOIN contato_ids i ON i.contato_id = c.id "
        f"WHERE i.tipo IN ('telefone', 'usuario') AND {ativa('c.fonte_id')}"
    ):
        for k in variantes(norm):
            add(k, nome, "agenda" if app == "telefone" else "contato_app")
    # só o que as fontes ativas informam (uma fonte fora do caso não dá nome a ninguém)
    for ident, tel, nome in conn.execute(
        "SELECT identificador, telefone, nome FROM conversa_membros m "
        f"WHERE m.fonte_id IS NULL OR {ativa('m.fonte_id')}"
    ):
        add(tel or ident, nome, "perfil")
    for ident, nome, n in conn.execute(
        "SELECT remetente, remetente_nome, count(*) FROM audios a "
        "WHERE remetente IS NOT NULL AND remetente_nome IS NOT NULL "
        f"AND {ativa()} GROUP BY 1, 2"
    ):
        add(telefone_do_id(ident) or ident, nome, "perfil", n)
    for numero, nome in conn.execute(
        "SELECT numero, nome FROM contas k WHERE nome IS NOT NULL AND (NOT EXISTS "
        "(SELECT 1 FROM audios a WHERE a.conta_id = k.id) OR EXISTS "
        f"(SELECT 1 FROM audios a WHERE a.conta_id = k.id AND {ativa()}))"
    ):
        add(numero.split(":", 1)[-1] if ":" in numero else numero, nome, "perfil")
    return col


def _escolher(origens: dict[str, Counter]) -> tuple[str, str, list[dict]]:
    todos = [(o, nome, n) for o, cnt in origens.items() for nome, n in cnt.items()]
    todos.sort(key=lambda x: (_PRIORIDADE[x[0]], -x[2], x[1]))
    o, nome, _ = todos[0]
    if o == "agenda":
        # O Cellebrite compõe o nome da agenda como "sobrenome nome" ("Souza Ana Maria de"); o contato
        # do aplicativo traz o mesmo nome como o aparelho o exibe. Mesmas palavras → fica a grafia do aplicativo.
        palavras = sorted(nome.casefold().split())
        igual = next(
            (
                x
                for x in todos
                if x[0] == "contato_app" and x[1] != nome and sorted(x[1].casefold().split()) == palavras
            ),
            None,
        )
        if igual:
            o, nome = igual[0], igual[1]
    vistos, alt = {nome.casefold()}, []
    for o2, n2, q in todos:
        if n2.casefold() not in vistos:
            vistos.add(n2.casefold())
            alt.append({"nome": n2, "origem": o2, "vezes": q})
    return nome, o, alt


def atualizar_nomes(conn: sqlite3.Connection) -> int:
    """Recalcula ``nomes_fonte`` a partir do que está no caso (não faz commit). Devolve quantas chaves."""
    col = _coletar(conn)
    linhas = {k: _escolher(v) for k, v in col.items()}
    # Remetentes: a chave é o identificador bruto (JID…), para o SQL ligar direto a audios.remetente.
    for (ident,) in conn.execute("SELECT DISTINCT remetente FROM audios WHERE remetente IS NOT NULL"):
        k = telefone_do_id(ident) or ident
        if ident not in linhas and k in linhas:
            linhas[ident] = linhas[k]
    conn.execute("DELETE FROM nomes_fonte")
    conn.executemany(
        "INSERT INTO nomes_fonte(chave, nome_fonte, origem_nome, alternativas) VALUES (?,?,?,?)",
        [(k, n, o, json.dumps(a, ensure_ascii=False) if a else None) for k, (n, o, a) in linhas.items()],
    )
    return len(linhas)


def nome_de(conn: sqlite3.Connection, chave: str | None) -> dict | None:
    if not chave:
        return None
    r = conn.execute(
        "SELECT nome_fonte, origem_nome, alternativas FROM nomes_fonte WHERE chave = ?", (chave,)
    ).fetchone()
    if r is None:
        return None
    return {"nome": r[0], "origem": r[1], "alternativas": json.loads(r[2]) if r[2] else []}


# ─── Usar os nomes das fontes em lote ────────────────────────────────────────


def _telefone(numero: str) -> bool:
    """Número de telefone (e não id de usuário do Messenger etc., que tem 15+ dígitos)."""
    return numero.isdigit() and 10 <= len(numero) <= 13


def usar_em_lote(
    conn: sqlite3.Connection, numeros: list[str], *, usuario: str | None, pessoas: bool = True, ip: str | None = None
) -> dict:
    """Para cada número: rótulo = nome da fonte e, com ``pessoas``, uma pessoa sugerida em Pessoas com o
    nome e o telefone (se ainda não houver pessoa com o telefone; pessoas com nome provisório são renomeadas).
    Números sem nome na fonte são ignorados. O analista escolhe os números; nada é aplicado sozinho."""
    from kinsight import entidades as ent
    from kinsight.db import audit

    feitos, criadas, ignorados = [], 0, []
    for numero in dict.fromkeys(numeros):
        nf = nome_de(conn, numero)
        if nf is None:
            ignorados.append(numero)
            continue
        nome, origem = nf["nome"], nf["origem"]
        conn.execute("UPDATE conversas SET rotulo = ? WHERE numero = ?", (nome, numero))
        conn.execute("UPDATE contas SET rotulo = ? WHERE numero = ?", (nome, numero))
        audit(
            conn,
            usuario,
            "rotular_participante",
            numero,
            json.dumps({"rotulo": nome, "origem": f"nome_fonte:{origem}"}, ensure_ascii=False),
            ip,
        )
        if pessoas and _telefone(numero):
            existe = conn.execute(
                "SELECT 1 FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id WHERE i.tipo = 'telefone' "
                "AND i.valor_norm = ? AND i.estado != 'rejeitado' AND e.estado IN ('ativa', 'sugerida')",
                (ent.norm_id("telefone", numero),),
            ).fetchone()
            if existe:
                ent.nomear_genericos(conn, usuario=usuario, numero=numero, ip=ip)
            else:
                ent.criar(
                    conn,
                    "pessoa",
                    nome,
                    usuario=usuario,
                    origem="fonte",
                    estado="sugerida",
                    justificativa=f"{ORIGENS[origem]}: “{nome}” para o número {numero}.",
                    ids=[("telefone", numero)],
                    ip=ip,
                )
                criadas += 1
        feitos.append(numero)
    conn.commit()
    return {"rotulados": len(feitos), "pessoas_sugeridas": criadas, "ignorados": ignorados}
