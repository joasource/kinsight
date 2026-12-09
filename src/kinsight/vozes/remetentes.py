"""Vozes × remetentes (Etapa 5): o que a base de mensagens diz sobre quem enviou cada áudio.

O agrupamento continua **só acústico**: o remetente não entra no cálculo das vozes. Assim voz e remetente
são duas fontes independentes que se conferem uma à outra, sem argumento circular.

**Autoria declarada**: o remetente de um áudio *original* — não marcado como encaminhado pelo aplicativo e
que não é cópia de um conteúdo (mesmo SHA-256) que já tinha aparecido antes enviado por outra pessoa (a
ocorrência mais antiga é a original). Encaminhados e cópias são **voz de terceiro**: ficam fora de toda
evidência de quem fala.

**Voz do remetente**: a voz da maioria dos áudios originais de um remetente (mín. ``MIN_AUDIOS`` e
``MIN_FRACAO``). Vira a sugestão "Voz X = remetente"; um áudio original de outra voz tem a voz **diferente
do remetente** (outra pessoa usando o aparelho, encaminhamento sem marca, erro do agrupamento…).

Casos sem remetente (exportação do IPED) não têm autoria declarada: nada disto muda o que já existia.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict

from kinsight.ingest import conteudo_vazio
from kinsight.ingest.paths import format_phone
from kinsight.ingest.ufdr import telefone_do_id

MIN_AUDIOS = 3  # áudios originais do remetente na voz para sugerir "voz do remetente"
MIN_FRACAO = 0.6  # fração dos áudios originais (com voz) do remetente que estão nessa voz
FORTE_MIN_AUDIOS = 5  # sugestão forte: pode ser aceita em lote pelo analista
FORTE_MIN_FRACAO = 0.9


def chave(remetente: str | None, de_titular: int | None, conta_numero: str | None) -> str | None:
    """Telefone (só dígitos, com DDI) ou identificador bruto de quem enviou."""
    if remetente:
        return telefone_do_id(remetente) or remetente
    if de_titular == 1 and conta_numero:
        return conta_numero.split(":")[-1]
    return None


def rotulo(ch: str | None) -> str:
    return (format_phone(ch) if ch and ch.isdigit() else ch) or "—"


def autoria(conn: sqlite3.Connection) -> tuple[dict[int, str], dict[int, str]]:
    """(áudio original → remetente, áudio de terceiro → motivo "encaminhado" | "copia")."""
    autor: dict[int, str] = {}
    terceiros: dict[int, str] = {}
    primeiro: dict[str, str] = {}
    for r in conn.execute("""
            SELECT a.id, a.sha256, a.tamanho, a.remetente, a.de_titular, a.encaminhada, ct.numero AS conta_numero
            FROM audios a LEFT JOIN contas ct ON ct.id = a.conta_id
            WHERE a.tipo = 'audio' AND (a.remetente IS NOT NULL OR a.de_titular = 1)
              -- Backup do WhatsApp no Drive: a pasta Enviados diz quem enviou o arquivo, não quem fala nele (áudio
              -- encaminhado de outra pessoa).
              AND json_extract(a.detalhes, '$.backup_google.telefone') IS NULL
            ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id"""):
        k = chave(r["remetente"], r["de_titular"], r["conta_numero"])
        if not k:
            continue
        sha = None if not r["sha256"] or conteudo_vazio(r["sha256"], r["tamanho"]) else r["sha256"].upper()
        original = primeiro.setdefault(sha, k) if sha else k
        if r["encaminhada"] == 1:
            terceiros[r["id"]] = "encaminhado"
        elif original != k:
            terceiros[r["id"]] = "copia"
        else:
            autor[r["id"]] = k
    return autor, terceiros


def dominantes(
    conn: sqlite3.Connection, autor: dict[int, str]
) -> tuple[dict[str, tuple[int, int, int]], dict[int, int]]:
    """(remetente → (voz dele, áudios originais nela, originais do remetente com voz), áudio → voz)."""
    voz_de = {a: v for a, v in conn.execute("SELECT audio_id, voz_id FROM voz_audios") if a in autor}
    por_rem: dict[str, Counter] = defaultdict(Counter)
    for a, v in voz_de.items():
        por_rem[autor[a]][v] += 1
    out = {}
    for k, cont in por_rem.items():
        (vid, n), total = cont.most_common(1)[0], sum(cont.values())
        if n >= MIN_AUDIOS and n >= MIN_FRACAO * total:
            out[k] = (vid, n, total)
    return out, voz_de


def atualizar(conn: sqlite3.Connection) -> tuple[dict[str, tuple[int, int, int]], dict[int, str]]:
    """Grava ``voz_audios.confere_remetente`` (1 voz do remetente, 0 outra voz, NULL sem autoria declarada ou
    remetente sem voz definida). Devolve (voz de cada remetente, autoria) para as sugestões."""
    autor, _ = autoria(conn)
    conn.execute("UPDATE voz_audios SET confere_remetente = NULL WHERE confere_remetente IS NOT NULL")
    if not autor:
        return {}, autor
    dom, voz_de = dominantes(conn, autor)
    conn.executemany(
        "UPDATE voz_audios SET confere_remetente = ? WHERE audio_id = ?",
        [(int(v == dom[autor[a]][0]), a) for a, v in voz_de.items() if autor[a] in dom],
    )
    return dom, autor


def sugestoes(conn: sqlite3.Connection, dom: dict[str, tuple[int, int, int]], autor: dict[int, str]) -> list[dict]:
    """Sugestões "voz do remetente" (a gravar em voz_sugestoes com tipo 'remetente')."""
    contas = {r[1].split(":")[-1]: r[0] for r in conn.execute("SELECT id, numero FROM contas")}
    na_voz: Counter = Counter()
    for a, v in conn.execute("SELECT audio_id, voz_id FROM voz_audios"):
        if a in autor:
            na_voz[v] += 1
    out = []
    for k, (vid, n, total) in dom.items():
        conta = contas.get(k)
        quem = f"a conta apreendida {rotulo(k)}" if conta else rotulo(k)
        out.append(
            {
                "voz_id": vid,
                "telefone": k,
                "conta_id": conta,
                "apoio": n,
                "total": total,
                "justificativa": (
                    f"{n} dos {total} áudios originais enviados por {quem} (com voz definida) têm esta voz; "
                    f"a voz tem {na_voz[vid]} áudios originais com remetente conhecido. Encaminhados e cópias de "
                    "áudios de outras pessoas não contam."
                ),
            }
        )
    return out


def forte(apoio: int | None, total: int | None) -> bool:
    return bool(apoio and total and apoio >= FORTE_MIN_AUDIOS and apoio >= FORTE_MIN_FRACAO * total)


def conferencia(conn: sqlite3.Connection, limite: int = 30) -> dict | None:
    """Quanto voz e remetente concordam nos áudios originais (geral, por conta e por conversa)."""
    autor, terceiros = autoria(conn)
    if not autor and not terceiros:
        return None
    rows = conn.execute("""SELECT va.confere_remetente AS ok, a.conversa_id, a.conta_id FROM voz_audios va
                           JOIN audios a ON a.id = va.audio_id WHERE va.confere_remetente IS NOT NULL""").fetchall()

    def resumo(itens) -> dict:
        c = Counter(r["ok"] for r in itens)
        tot = c[1] + c[0]
        return {"confere": c[1], "diverge": c[0], "fracao": round(c[1] / tot, 3) if tot else None}

    por_conv, por_conta = defaultdict(list), defaultdict(list)
    for r in rows:
        por_conv[r["conversa_id"]].append(r)
        por_conta[r["conta_id"]].append(r)
    conversas = sorted(
        ({"conversa_id": c} | resumo(v) for c, v in por_conv.items()), key=lambda d: (-d["diverge"], d["fracao"] or 0)
    )
    com_voz = conn.execute("SELECT count(*) FROM voz_audios").fetchone()[0]
    return {
        "originais": len(autor),
        "encaminhados": sum(m == "encaminhado" for m in terceiros.values()),
        "copias": sum(m == "copia" for m in terceiros.values()),
        "com_voz": com_voz,
        "geral": resumo(rows),
        "contas": [{"conta_id": c} | resumo(v) for c, v in sorted(por_conta.items(), key=lambda kv: kv[0] or 0)],
        "conversas": [d for d in conversas if d["diverge"]][:limite],
        "conversas_com_divergencia": sum(1 for d in conversas if d["diverge"]),
    }


def da_voz(conn: sqlite3.Connection, voz_id: int) -> list[dict]:
    """Remetentes dos áudios desta voz: originais de cada um e, à parte, os de terceiros (encaminhados/cópias)."""
    autor, terceiros = autoria(conn)
    if not autor and not terceiros:
        return []
    orig, terc = Counter(), Counter()
    for a, r, t, n in conn.execute(
        """SELECT va.audio_id, a.remetente, a.de_titular, ct.numero FROM voz_audios va
                                      JOIN audios a ON a.id = va.audio_id LEFT JOIN contas ct ON ct.id = a.conta_id
                                      WHERE va.voz_id = ?""",
        (voz_id,),
    ):
        if a in autor:
            orig[autor[a]] += 1
        elif a in terceiros:
            terc[chave(r, t, n)] += 1
    from kinsight.nomes import nome_de

    out = []
    for k in sorted(set(orig) | set(terc), key=lambda k: (-orig[k], -terc[k])):
        nf = nome_de(conn, k)
        out.append(
            {
                "chave": k,
                "rotulo": rotulo(k),
                "nome": nf["nome"] if nf else None,
                "originais": orig[k],
                "terceiros": terc[k],
            }
        )
    return out
