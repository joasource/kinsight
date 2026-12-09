"""Vozes (Etapa 4a): consultas e decisões do analista sobre o agrupamento dos áudios pela voz.

Atenção: o agrupamento por voz é **pista para orientar a análise**, não perícia de comparação de
locutor. Só associações voz → pessoa **confirmadas** pelo analista são usadas fora desta página
(falante provável nos pedidos à IA e no relatório), sempre como "por voz".
"""

from __future__ import annotations

import json
import sqlite3

import numpy as np

from kinsight import entidades as ent
from kinsight.db import audit, now_iso
from kinsight.entidades import _nome_conversa, norm_id, rotulo_do_numero
from kinsight.ingest.paths import format_phone
from kinsight.nomes import nome_de
from kinsight.vozes import remetentes as rm

AVISO = (
    "Agrupamento automático por semelhança de voz: pista para orientar a análise, não perícia de comparação de locutor."
)


def situacao(conn: sqlite3.Connection) -> dict:
    from kinsight.vozes.agrupamento import validacao

    return {
        "vetores": {k: n for k, n in conn.execute("SELECT situacao, count(*) FROM voz_vetores GROUP BY situacao")},
        "audios": conn.execute("SELECT count(*) FROM audios").fetchone()[0],
        "com_voz": conn.execute("SELECT count(*) FROM voz_audios").fetchone()[0],
        "vozes": conn.execute("SELECT count(*) FROM vozes WHERE n_audios > 0").fetchone()[0],
        "confirmadas": conn.execute("SELECT count(*) FROM vozes WHERE estado = 'confirmada'").fetchone()[0],
        "sugestoes": conn.execute("SELECT count(*) FROM voz_sugestoes WHERE estado = 'sugerida'").fetchone()[0],
        "validacao": [v | {"conversa": _nome(conn, v["conversa_id"])} for v in validacao(conn)],
        "remetentes": _conferencia(conn),
        "fortes": len(fortes(conn)),
        "aviso": AVISO,
    }


def _conferencia(conn: sqlite3.Connection) -> dict | None:
    c = rm.conferencia(conn)
    if c is None:
        return None
    contas = {r[0]: r[1] for r in conn.execute("SELECT id, coalesce(nullif(trim(rotulo), ''), numero) FROM contas")}
    for d in c["contas"]:
        d["conta"] = contas.get(d["conta_id"])
    for d in c["conversas"]:
        d["conversa"] = _nome(conn, d["conversa_id"])
    return c


def _nome(conn: sqlite3.Connection, conversa_id: int | None) -> str | None:
    if not conversa_id:
        return None
    return _nome_conversa(conn.execute("SELECT * FROM conversas WHERE id = ?", (conversa_id,)).fetchone())


def _sem_centro(r: sqlite3.Row) -> dict:
    d = dict(r)
    d.pop("centro", None)
    return d


def _pessoa_pelo_nome(conn: sqlite3.Connection, nome: str | None) -> sqlite3.Row | None:
    """Pessoa (ativa ou sugerida) já cadastrada com este nome, sem diferença de acento ou maiúsculas."""
    if not nome:
        return None
    return conn.execute(
        """SELECT e.id, e.nome FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id
                           WHERE i.tipo = 'nome' AND i.valor_norm = ? AND i.estado != 'rejeitado'
                           AND e.tipo = 'pessoa' AND e.estado IN ('ativa', 'sugerida')
                           ORDER BY e.estado = 'ativa' DESC, e.alvo DESC, e.id LIMIT 1""",
        (norm_id("nome", nome),),
    ).fetchone()


def _sugestoes(conn: sqlite3.Connection, voz_id: int) -> list[dict]:
    """Sugestões de identidade da voz. Sem pessoa com o telefone da sugestão, indica ``candidata``: a pessoa
    já cadastrada com o nome que o analista deu ao número; ``nome_sugerido`` é esse nome, para um cadastro novo."""
    out = []
    for r in conn.execute(
        """SELECT s.*, e.nome AS entidade FROM voz_sugestoes s LEFT JOIN entidades e
                             ON e.id = s.entidade_id AND e.estado != 'mesclada'
                             WHERE s.voz_id = ? AND s.estado != 'rejeitada'
                             ORDER BY s.tipo = 'titular' DESC, s.conta_id IS NOT NULL DESC, s.apoio DESC""",
        (voz_id,),
    ):
        d = dict(r)
        if r["entidade"] is None:
            d["entidade_id"] = None
        d["telefone_fmt"] = format_phone(r["telefone"]) if r["telefone"] else None
        d["conversa"] = _nome(conn, r["conversa_id"])
        # nome do número nas fontes (agenda, contatos) só para o remetente que não é a conta apreendida: o nome
        # que o aparelho dá ao próprio número costuma ser outro ("Eu", um grupo…)
        nf = nome_de(conn, r["telefone"]) if r["tipo"] == "remetente" and not r["conta_id"] else None
        d["nome_sugerido"] = rotulo_do_numero(conn, r["telefone"]) or (nf["nome"] if nf else None)
        d["forte"] = r["tipo"] == "remetente" and rm.forte(r["apoio"], r["total"])
        c = None if d["entidade_id"] else _pessoa_pelo_nome(conn, d["nome_sugerido"])
        d["candidata"] = {"id": c["id"], "nome": c["nome"]} if c else None
        out.append(d)
    return out


def listar(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for r in conn.execute("""
            SELECT v.*, e.nome AS entidade, e.alvo,
                   (SELECT group_concat(DISTINCT a.conta_id) FROM voz_audios va JOIN audios a ON a.id = va.audio_id
                    WHERE va.voz_id = v.id) AS contas
            FROM vozes v LEFT JOIN entidades e ON e.id = v.entidade_id WHERE v.estado != 'fundida'
            ORDER BY v.estado = 'confirmada' DESC, v.n_audios DESC""").fetchall():
        d = _sem_centro(r)
        d["contas"] = [int(x) for x in (r["contas"] or "").split(",") if x]
        d["alvo"] = bool(r["alvo"])
        d["sugestoes"] = _sugestoes(conn, r["id"])
        d["amostras"] = [
            x[0]
            for x in conn.execute(
                "SELECT va.audio_id FROM voz_audios va JOIN voz_vetores vv ON vv.audio_id = va.audio_id "
                "WHERE va.voz_id = ? ORDER BY va.similaridade * min(vv.fala_s, 20) DESC LIMIT 3",
                (r["id"],),
            )
        ]
        out.append(d)
    return out


def ver(conn: sqlite3.Connection, voz_id: int, limite: int = 2000) -> dict:
    r = conn.execute(
        "SELECT v.*, e.nome AS entidade FROM vozes v LEFT JOIN entidades e ON e.id = v.entidade_id WHERE v.id = ?",
        (voz_id,),
    ).fetchone()
    if r is None:
        raise KeyError("Voz não encontrada.")
    audios = [
        dict(x)
        for x in conn.execute(
            """
        SELECT a.id, a.ts_local, a.duracao, a.conversa_id, a.conta_id, va.similaridade, va.fixo, vv.fala_s,
               va.confere_remetente, a.remetente, a.encaminhada,
               coalesce(rv.relevancia, l.relevancia) AS relevancia, l.resumo
        FROM voz_audios va JOIN audios a ON a.id = va.audio_id LEFT JOIN voz_vetores vv ON vv.audio_id = a.id
        LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes rv ON rv.audio_id = a.id
        WHERE va.voz_id = ? ORDER BY va.confere_remetente = 0 DESC, va.similaridade DESC LIMIT ?""",
            (voz_id, limite),
        )
    ]
    nomes = {c: _nome(conn, c) for c in {a["conversa_id"] for a in audios}}
    for a in audios:
        a["conversa"] = nomes.get(a["conversa_id"])
    conversas = [
        {"conversa_id": c, "conversa": nomes.get(c) or _nome(conn, c), "audios": n}
        for c, n in conn.execute(
            "SELECT a.conversa_id, count(*) FROM voz_audios va JOIN audios a ON a.id = va.audio_id WHERE va.voz_id = ? "
            "GROUP BY a.conversa_id ORDER BY 2 DESC",
            (voz_id,),
        )
    ]
    fundidas = [
        dict(x)
        for x in conn.execute(
            "SELECT id, rotulo, decidido_por, decidido_em FROM vozes WHERE estado = 'fundida' AND fundida_em = ? "
            "ORDER BY id",
            (voz_id,),
        )
    ]
    for a in audios:
        a["remetente"] = rm.rotulo(rm.chave(a["remetente"], None, None)) if a["remetente"] else None
    return _sem_centro(r) | {
        "sugestoes": _sugestoes(conn, voz_id),
        "audios": audios,
        "conversas": conversas,
        "aviso": AVISO,
        "remetentes": rm.da_voz(conn, voz_id),
        "divergentes": sum(1 for a in audios if a["confere_remetente"] == 0),
        "parecidas": parecidas(conn, voz_id),
        "fundidas": fundidas,
        "retirados": retirados(conn, voz_id),
    }


def retirados(conn: sqlite3.Connection, voz_id: int) -> list[dict]:
    """Áudios que o analista tirou desta voz, do mais recente ao mais antigo, para poder devolvê-los.

    Um agrupamento posterior pode ter posto o áudio em outra voz: ``voz_atual`` diz qual."""
    out = [
        dict(x)
        for x in conn.execute(
            """
        SELECT a.id, a.ts_local, a.duracao, a.conversa_id, coalesce(rv.relevancia, l.relevancia) AS relevancia,
               l.resumo, x.usuario, x.criado_em, v.id AS voz_atual_id,
               CASE WHEN v.estado = 'confirmada' AND e.nome IS NOT NULL THEN e.nome ELSE v.rotulo END AS voz_atual
        FROM voz_exclusoes x JOIN audios a ON a.id = x.audio_id
        LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes rv ON rv.audio_id = a.id
        LEFT JOIN voz_audios va ON va.audio_id = a.id LEFT JOIN vozes v ON v.id = va.voz_id
        LEFT JOIN entidades e ON e.id = v.entidade_id
        WHERE x.voz_id = ? ORDER BY x.criado_em DESC, a.id""",
            (voz_id,),
        )
    ]
    nomes = {c: _nome(conn, c) for c in {a["conversa_id"] for a in out}}
    for a in out:
        a["conversa"] = nomes.get(a["conversa_id"])
    return out


PARECIDA_MIN = 0.6


def _amostra(conn: sqlite3.Connection, voz_id: int) -> int | None:
    r = conn.execute(
        "SELECT va.audio_id FROM voz_audios va JOIN voz_vetores vv ON vv.audio_id = va.audio_id "
        "WHERE va.voz_id = ? ORDER BY va.similaridade * min(vv.fala_s, 20) DESC LIMIT 1",
        (voz_id,),
    ).fetchone()
    return r[0] if r else None


def parecidas(conn: sqlite3.Connection, voz_id: int, minimo: float = PARECIDA_MIN, limite: int = 8) -> list[dict]:
    """Outras vozes com centro parecido (candidatas a serem o mesmo falante), da mais parecida à menos."""
    r = conn.execute("SELECT centro FROM vozes WHERE id = ?", (voz_id,)).fetchone()
    if r is None or r[0] is None:
        return []
    c = np.frombuffer(r[0], np.float32)
    separadas = {
        r[0] if r[1] == voz_id else r[1]
        for r in conn.execute("SELECT a, b FROM voz_separacoes WHERE a = ? OR b = ?", (voz_id, voz_id))
    }
    out = []
    for o in conn.execute(
        """SELECT v.id, v.rotulo, v.n_audios, v.n_conversas, v.estado, v.centro, e.nome AS entidade
                             FROM vozes v LEFT JOIN entidades e ON e.id = v.entidade_id
                             WHERE v.id != ? AND v.estado != 'fundida' AND v.n_audios > 0 AND v.centro IS NOT NULL""",
        (voz_id,),
    ):
        sim = float(np.frombuffer(o["centro"], np.float32) @ c)
        if sim >= minimo:
            out.append(
                {k: o[k] for k in ("id", "rotulo", "n_audios", "n_conversas", "estado", "entidade")}
                | {"similaridade": round(sim, 3), "separada": o["id"] in separadas}
            )
    out.sort(key=lambda d: -d["similaridade"])
    for d in out[:limite]:
        d["amostra"] = _amostra(conn, d["id"])
    return out[:limite]


def falante(conn: sqlite3.Connection, audio_id: int) -> dict | None:
    r = conn.execute(
        """SELECT v.id, v.rotulo, v.estado, v.entidade_id, e.nome AS entidade, va.similaridade, va.fixo
                        FROM voz_audios va JOIN vozes v ON v.id = va.voz_id
                        LEFT JOIN entidades e ON e.id = v.entidade_id WHERE va.audio_id = ?""",
        (audio_id,),
    ).fetchone()
    return dict(r) if r else None


def falantes_confirmados(conn: sqlite3.Connection, audio_ids: list[int]) -> dict[int, str]:
    """Pessoa (confirmada pelo analista) de cada áudio, pela voz. Só isto sai desta página."""
    out: dict[int, str] = {}
    for i in range(0, len(audio_ids), 900):
        parte = audio_ids[i : i + 900]
        out |= {
            r[0]: r[1]
            for r in conn.execute(
                f"""
            SELECT va.audio_id, e.nome FROM voz_audios va JOIN vozes v ON v.id = va.voz_id
            JOIN entidades e ON e.id = v.entidade_id
            WHERE v.estado = 'confirmada' AND va.audio_id IN ({",".join("?" * len(parte))})""",
                parte,
            )
        }
    return out


ATIPICA_MIN_AUDIOS = 3


def lado_do_papel(papel: str) -> str:
    """Lado do balão numa fonte sem remetente: o titular da conta (dono do backup) é o locutor; as demais
    vozes (contato, titular de outra conta, terceira voz) são interlocutores. Só áudio com voz tem lado."""
    return "locutor" if papel == "titular" else "interlocutor"


def _titulares(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Sugestões de titular (e remetente da própria conta) não rejeitadas, na ordem em que valem (a última vence)."""
    return conn.execute("""SELECT s.voz_id, s.conta_id, s.tipo, s.estado, s.apoio, s.total, ct.numero,
                                  v.estado AS voz_estado
                           FROM voz_sugestoes s LEFT JOIN contas ct ON ct.id = s.conta_id
                           JOIN vozes v ON v.id = s.voz_id WHERE s.estado != 'rejeitada'
                           AND (s.tipo = 'titular' OR (s.tipo = 'remetente' AND s.conta_id IS NOT NULL))
                           ORDER BY s.tipo = 'remetente', s.apoio""").fetchall()


def _conta_da_voz(sugs: list[sqlite3.Row]) -> dict[int, int]:
    """Uma voz só é titular de UMA conta (a de um backup só tem um dono). Se o agrupamento sugeriu a mesma voz
    como titular de duas contas, vale a conta em que ela é mais firme: sugestão aceita, depois a maior fração
    de conversas (apoio/total), depois a conta de menor id. A outra conta perde a sugestão aqui (a voz passa a
    ser "titular de outra conta" nela); no banco a sugestão continua, para o analista decidir em Vozes.
    Exemplo: uma voz titular de duas contas (71% numa, 62% na outra) fazia a segunda pôr à direita centenas de
    áudios do dono da primeira. Sugestão de remetente (autoria declarada) não entra: não se contesta."""
    por_voz: dict[int, list[sqlite3.Row]] = {}
    for s in sugs:
        if s["tipo"] == "titular":
            por_voz.setdefault(s["voz_id"], []).append(s)
    vence: dict[int, int] = {}
    for vid, lista in por_voz.items():
        melhor = min(
            lista,
            key=lambda s: (
                s["estado"] != "aceita",
                -((s["apoio"] or 0) / s["total"] if s["total"] else 0),
                s["conta_id"],
            ),
        )
        vence[vid] = melhor["conta_id"]
    return vence


def _titular_e_contato(
    conn: sqlite3.Connection, c: sqlite3.Row, conversa_id: int
) -> tuple[dict[int, str | None], int | None, int | None, dict]:
    """Titulares conhecidos (voz → número da conta), a voz do titular desta conversa, a do contato (se sugerida) e
    o estado do titular daqui: ``confirmado`` (sugestão aceita ou voz confirmada) e ``em_varias_contas``."""
    # Titulares pelas sugestões não rejeitadas (e confirmadas); conta → voz e voz → número da conta. Com
    # remetente, o titular é a voz do remetente que é a própria conta, e o contato, a do número da conversa.
    sugs = _titulares(conn)
    vence = _conta_da_voz(sugs)
    titular_de: dict[int, str | None] = {}
    titular_aqui = None
    estado_titular = {"confirmado": None, "em_varias_contas": False}
    for s in sugs:
        if s["tipo"] == "titular" and vence[s["voz_id"]] != s["conta_id"]:
            continue
        titular_de[s["voz_id"]] = s["numero"]
        if s["conta_id"] == c["conta_id"]:
            titular_aqui = s["voz_id"]
            estado_titular["confirmado"] = (
                s["estado"] == "aceita" or s["voz_estado"] == "confirmada" or s["tipo"] == "remetente"
            )
    if titular_aqui is None:
        estado_titular["confirmado"] = None
    else:
        estado_titular["em_varias_contas"] = (
            sum(1 for s in sugs if s["tipo"] == "titular" and s["voz_id"] == titular_aqui) > 1
        )
    contato = conn.execute(
        "SELECT voz_id FROM voz_sugestoes WHERE estado != 'rejeitada' AND ((tipo = 'contato' "
        "AND conversa_id = ?) OR (tipo = 'remetente' AND conta_id IS NULL AND telefone = ?)) "
        "ORDER BY tipo = 'remetente' DESC, estado = 'aceita' DESC, apoio DESC LIMIT 1",
        (conversa_id, c["numero"] if c["tipo"] == "individual" else None),
    ).fetchone()
    contato = contato[0] if contato else None
    return titular_de, titular_aqui, contato, estado_titular


def _resumo_por_voz(
    c: sqlite3.Row,
    vozes: dict[int, dict],
    titular_de: dict[int, str | None],
    titular_aqui: int | None,
    contato: int | None,
    totais: dict,
    com_voz: int,
) -> tuple[list[dict], list[dict]]:
    """O resumo por voz, com o papel de cada uma, e as vozes atípicas (já ordenados)."""
    principais = [
        (vid, np.frombuffer(vozes[vid]["_centro"], np.float32))
        for vid in (titular_aqui, contato)
        if vid in vozes and vozes[vid]["_centro"] is not None
    ]
    resumo, atipicas = [], []
    for vid, v in vozes.items():
        v["amostra"] = v.pop("_amostra")[1]
        centro = v.pop("_centro")
        v["segundos"] = round(v["segundos"], 1)
        v["n_audios_total"], v["n_conversas_total"] = totais.get(vid, (v["n_audios"], 1))
        v["fracao"] = round(v["n_audios"] / com_voz, 3)
        v["conta_titular"] = None
        if vid == titular_aqui:
            v["papel"] = "titular"
        elif vid == contato:
            v["papel"] = "contato"
        elif vid in titular_de:
            v["papel"] = "titular_outra"
            v["conta_titular"] = format_phone(titular_de[vid])
        else:
            v["papel"] = "outra"
        v["parecida_com"] = None
        if v["papel"] == "outra" and centro is not None and principais:
            sim, pid = max((float(np.frombuffer(centro, np.float32) @ pc), pid) for pid, pc in principais)
            if sim >= PARECIDA_MIN:
                v["parecida_com"] = {
                    "voz_id": pid,
                    "rotulo": vozes[pid]["rotulo"],
                    "entidade": vozes[pid]["entidade"],
                    "similaridade": round(sim, 3),
                }
        resumo.append(v)
        # Conversa individual: fora o titular e o contato, uma voz com presença real (e não parecida com
        # a de um deles) é atípica.
        if (
            c["tipo"] == "individual"
            and v["papel"] in ("outra", "titular_outra")
            and not v["parecida_com"]
            and v["n_audios"] >= ATIPICA_MIN_AUDIOS
        ):
            originais = v["n_audios"] - v["encaminhados"]
            atipicas.append(
                {
                    "voz_id": vid,
                    "rotulo": v["rotulo"],
                    "entidade": v["entidade"],
                    "n_audios": v["n_audios"],
                    "originais": originais,
                    "leitura": "encaminhamento" if originais == 0 else "outra_pessoa",
                }
            )
    ordem = {"titular": 0, "contato": 1, "titular_outra": 2, "outra": 3}
    resumo.sort(key=lambda v: (ordem[v["papel"]], -v["n_audios"]))
    atipicas.sort(key=lambda a: (a["leitura"] != "outra_pessoa", -a["originais"], -a["n_audios"]))
    return resumo, atipicas


UM_LADO_MIN_AUDIOS = 10
UM_LADO_FRACAO = 0.95


def _um_lado(por_audio: dict[int, dict]) -> str | None:
    """Lado que concentra quase todos os áudios com voz (≥ 10 áudios e ≥ 95%), senão ``None``. Numa fonte sem
    remetente avisa que só um dos lados tem voz identificada (a conversa não é necessariamente unilateral)."""
    n = len(por_audio)
    if n < UM_LADO_MIN_AUDIOS:
        return None
    loc = sum(p["lado"] == "locutor" for p in por_audio.values())
    for lado, k in (("locutor", loc), ("interlocutor", n - loc)):
        if k / n >= UM_LADO_FRACAO:
            return lado
    return None


def na_conversa(conn: sqlite3.Connection, conversa_id: int, encaminhados: set[int] | frozenset = frozenset()) -> dict:
    """Quem fala nesta conversa, pela voz: o falante de cada áudio, o resumo por voz com o papel dela
    (titular da conta, contato, titular de outra conta ou outra), os áudios sem voz e, nas conversas
    individuais, as vozes além dos dois interlocutores (atípicas). Uma "outra" voz parecida com a do
    titular ou do contato (``parecida_com``) tende a ser a mesma pessoa noutro ambiente e não é atípica.

    ``encaminhados``: áudios desta conversa cujo arquivo idêntico está em conversa com outra pessoa
    (ver ``_compartilhados``); servem para ler uma voz atípica como provável encaminhamento."""
    c = conn.execute(
        "SELECT c.id, c.tipo, c.numero, c.conta_id, ct.numero AS conta_numero FROM conversas c "
        "LEFT JOIN contas ct ON ct.id = c.conta_id WHERE c.id = ?",
        (conversa_id,),
    ).fetchone()
    if c is None:
        raise KeyError("Conversa não encontrada.")
    rows = conn.execute(
        """
        SELECT a.id, a.duracao, a.n_ocorrencias, va.voz_id, va.similaridade, va.fixo, va.confere_remetente,
               vv.situacao, vv.fala_s,
               v.rotulo, v.estado, v.entidade_id, v.centro, e.nome AS entidade
        FROM audios a LEFT JOIN voz_audios va ON va.audio_id = a.id LEFT JOIN voz_vetores vv ON vv.audio_id = a.id
        LEFT JOIN vozes v ON v.id = va.voz_id LEFT JOIN entidades e ON e.id = v.entidade_id
        WHERE a.conversa_id = ?""",
        (conversa_id,),
    ).fetchall()

    titular_de, titular_aqui, contato, estado_titular = _titular_e_contato(conn, c, conversa_id)

    _, terc = rm.autoria(conn)
    terceiros = {r["id"]: terc[r["id"]] for r in rows if r["id"] in terc}
    por_audio: dict[int, dict] = {}
    vozes: dict[int, dict] = {}
    sem_voz = {"pouca_fala": 0, "ilegivel": 0, "fora_de_grupo": 0, "nao_processado": 0}
    for r in rows:
        if r["voz_id"] is None:
            k = {"pouca_fala": "pouca_fala", "ilegivel": "ilegivel", "ok": "fora_de_grupo"}.get(
                r["situacao"], "nao_processado"
            )
            sem_voz[k] += 1
            continue
        por_audio[r["id"]] = {
            k: r[k] for k in ("voz_id", "rotulo", "estado", "entidade_id", "entidade", "similaridade", "fixo")
        } | {"confere": r["confere_remetente"]}
        v = vozes.setdefault(
            r["voz_id"],
            {
                "voz_id": r["voz_id"],
                "rotulo": r["rotulo"],
                "estado": r["estado"],
                "entidade_id": r["entidade_id"],
                "entidade": r["entidade"],
                "n_audios": 0,
                "segundos": 0.0,
                "repetidos": 0,
                "encaminhados": 0,
                "divergentes": 0,
                "terceiros": 0,
                "_amostra": (-1.0, None),
                "_centro": r["centro"],
            },
        )
        v["n_audios"] += 1
        v["segundos"] += r["duracao"] or 0
        v["repetidos"] += r["n_ocorrencias"] > 1
        v["encaminhados"] += r["id"] in encaminhados
        v["divergentes"] += r["confere_remetente"] == 0
        v["terceiros"] += r["id"] in terceiros
        nota = (r["similaridade"] or 0) * min(r["fala_s"] or 0, 20)
        if nota > v["_amostra"][0]:
            v["_amostra"] = (nota, r["id"])

    if contato is None and c["tipo"] == "individual":
        # sem sugestão: a voz mais frequente que não é de titular algum (nem do titular desta conta)
        cand = [
            v
            for vid, v in vozes.items()
            if vid != titular_aqui and (vid not in titular_de or titular_de[vid] == c["numero"])
        ]
        if cand:
            contato = max(cand, key=lambda v: v["n_audios"])["voz_id"]

    totais = {}
    if vozes:
        marcas = ",".join("?" * len(vozes))
        totais = {
            r[0]: (r[1], r[2])
            for r in conn.execute(f"SELECT id, n_audios, n_conversas FROM vozes WHERE id IN ({marcas})", list(vozes))
        }
    com_voz = sum(v["n_audios"] for v in vozes.values())
    resumo, atipicas = _resumo_por_voz(c, vozes, titular_de, titular_aqui, contato, totais, com_voz)
    papel_de = {v["voz_id"]: v["papel"] for v in resumo}
    for p in por_audio.values():
        p["papel"] = papel_de[p["voz_id"]]
        p["lado"] = lado_do_papel(p["papel"])
    return {
        "conversa_id": conversa_id,
        "tipo": c["tipo"],
        "total": len(rows),
        "com_voz": com_voz,
        "processadas": conn.execute("SELECT count(*) FROM voz_vetores").fetchone()[0] > 0,
        "por_audio": por_audio,
        "resumo": resumo,
        "sem_voz": sem_voz,
        "atipicas": atipicas,
        "aviso": AVISO,
        "terceiros": terceiros,
        "divergentes": sum(v["divergentes"] for v in resumo),
        "com_remetente": any(p["confere"] is not None for p in por_audio.values()) or bool(terceiros),
        "titular_confirmado": estado_titular["confirmado"],
        "titular_em_varias_contas": estado_titular["em_varias_contas"],
        "um_lado": _um_lado(por_audio),
    }


# ─── Decisões ────────────────────────────────────────────────────────────────


def _voz(conn: sqlite3.Connection, voz_id: int) -> sqlite3.Row:
    r = conn.execute("SELECT * FROM vozes WHERE id = ?", (voz_id,)).fetchone()
    if r is None:
        raise KeyError("Voz não encontrada.")
    return r


def identificar(
    conn: sqlite3.Connection,
    voz_id: int,
    entidade_id: int,
    *,
    usuario: str | None,
    sugestao_id: int | None = None,
    ip: str | None = None,
) -> None:
    _voz(conn, voz_id)
    e = conn.execute("SELECT estado, mesclada_em FROM entidades WHERE id = ?", (entidade_id,)).fetchone()
    if e is not None and e["estado"] == "mesclada" and e["mesclada_em"]:
        entidade_id = e["mesclada_em"]
        e = conn.execute("SELECT estado, mesclada_em FROM entidades WHERE id = ?", (entidade_id,)).fetchone()
    if e is None or e["estado"] in ("mesclada", "descartada"):
        raise KeyError("Pessoa não encontrada.")
    if e["estado"] == "sugerida":
        # o analista reconheceu a pessoa ao identificar a voz: a pessoa sugerida passa a valer
        conn.execute("UPDATE entidades SET estado = 'ativa', atualizado_em = ? WHERE id = ?", (now_iso(), entidade_id))
        conn.execute(
            "UPDATE entidade_ids SET estado = 'confirmado', decidido_por = ?, decidido_em = ? WHERE "
            "entidade_id = ? AND estado = 'sugerido' AND tipo IN ('nome', 'apelido')",
            (usuario, now_iso(), entidade_id),
        )
    conn.execute(
        "UPDATE vozes SET entidade_id = ?, estado = 'confirmada', decidido_por = ?, decidido_em = ? WHERE id = ?",
        (entidade_id, usuario, now_iso(), voz_id),
    )
    if sugestao_id:
        conn.execute(
            "UPDATE voz_sugestoes SET estado = 'aceita', entidade_id = ? WHERE id = ? AND voz_id = ?",
            (entidade_id, sugestao_id, voz_id),
        )
    conn.commit()
    audit(
        conn,
        usuario,
        "voz_identificar",
        str(voz_id),
        json.dumps({"entidade_id": entidade_id, "sugestao_id": sugestao_id}),
        ip,
    )


def desfazer_identificacao(
    conn: sqlite3.Connection, voz_id: int, *, usuario: str | None, ip: str | None = None
) -> None:
    v = _voz(conn, voz_id)
    conn.execute(
        "UPDATE vozes SET entidade_id = NULL, estado = 'sem_identidade', decidido_por = ?, decidido_em = ? "
        "WHERE id = ?",
        (usuario, now_iso(), voz_id),
    )
    conn.execute("UPDATE voz_sugestoes SET estado = 'sugerida' WHERE voz_id = ? AND estado = 'aceita'", (voz_id,))
    conn.commit()
    audit(conn, usuario, "voz_desfazer", str(voz_id), json.dumps({"entidade_id": v["entidade_id"]}), ip)


def rejeitar_sugestao(
    conn: sqlite3.Connection, sugestao_id: int, *, usuario: str | None, ip: str | None = None
) -> None:
    if not conn.execute("UPDATE voz_sugestoes SET estado = 'rejeitada' WHERE id = ?", (sugestao_id,)).rowcount:
        raise KeyError("Sugestão não encontrada.")
    conn.commit()
    audit(conn, usuario, "voz_rejeitar_sugestao", str(sugestao_id), None, ip)


def renomear(conn: sqlite3.Connection, voz_id: int, rotulo: str, *, usuario: str | None, ip: str | None = None) -> None:
    v = _voz(conn, voz_id)
    conn.execute("UPDATE vozes SET rotulo = ? WHERE id = ?", (rotulo, voz_id))
    conn.commit()
    audit(
        conn,
        usuario,
        "voz_renomear",
        str(voz_id),
        json.dumps({"de": v["rotulo"], "para": rotulo}, ensure_ascii=False),
        ip,
    )


def tirar_audio(conn: sqlite3.Connection, audio_id: int, *, usuario: str | None, ip: str | None = None) -> None:
    r = conn.execute("SELECT voz_id FROM voz_audios WHERE audio_id = ?", (audio_id,)).fetchone()
    if r is None:
        raise KeyError("O áudio não está em nenhuma voz.")
    conn.execute("DELETE FROM voz_audios WHERE audio_id = ?", (audio_id,))
    conn.execute(
        "INSERT OR IGNORE INTO voz_exclusoes(audio_id, voz_id, usuario, criado_em) VALUES (?,?,?,?)",
        (audio_id, r[0], usuario, now_iso()),
    )
    _recontar(conn, r[0])
    rm.atualizar(conn)
    conn.commit()
    audit(conn, usuario, "voz_tirar_audio", str(audio_id), json.dumps({"voz_id": r[0]}), ip)


def mover_audio(
    conn: sqlite3.Connection, audio_id: int, voz_id: int, *, usuario: str | None, ip: str | None = None
) -> None:
    _voz(conn, voz_id)
    antes = conn.execute("SELECT voz_id FROM voz_audios WHERE audio_id = ?", (audio_id,)).fetchone()
    conn.execute(
        "INSERT INTO voz_audios(audio_id, voz_id, similaridade, fixo) VALUES (?,?,NULL,1) "
        "ON CONFLICT(audio_id) DO UPDATE SET voz_id = excluded.voz_id, similaridade = NULL, fixo = 1",
        (audio_id, voz_id),
    )
    conn.execute("DELETE FROM voz_exclusoes WHERE audio_id = ? AND voz_id = ?", (audio_id, voz_id))
    for v in {voz_id, antes[0] if antes else None} - {None}:
        _recontar(conn, v)
    rm.atualizar(conn)
    conn.commit()
    audit(
        conn,
        usuario,
        "voz_mover_audio",
        str(audio_id),
        json.dumps({"de": antes[0] if antes else None, "para": voz_id}),
        ip,
    )


def _recontar(conn: sqlite3.Connection, voz_id: int) -> None:
    conn.execute(
        """UPDATE vozes SET n_audios = (SELECT count(*) FROM voz_audios WHERE voz_id = ?),
                    n_conversas = (SELECT count(DISTINCT a.conversa_id) FROM voz_audios va JOIN audios a
                                   ON a.id = va.audio_id WHERE va.voz_id = ?) WHERE id = ?""",
        (voz_id, voz_id, voz_id),
    )


def fundir(conn: sqlite3.Connection, origem: int, destino: int, *, usuario: str | None, ip: str | None = None) -> None:
    """Junta a voz ``origem`` na ``destino`` (decisão do analista, mantida nos próximos agrupamentos)."""
    if origem == destino:
        raise ValueError("Escolha outra voz.")
    o, d = _voz(conn, origem), _voz(conn, destino)
    if "fundida" in (o["estado"], d["estado"]):
        raise ValueError("Esta voz já foi fundida em outra.")
    if o["estado"] == "confirmada" and o["entidade_id"] != d["entidade_id"]:
        raise ValueError("A voz a fundir está identificada como outra pessoa: desfaça a identificação antes.")
    conn.execute("UPDATE voz_audios SET voz_id = ? WHERE voz_id = ?", (destino, origem))
    conn.execute(
        "INSERT OR IGNORE INTO voz_exclusoes(audio_id, voz_id, usuario, criado_em) "
        "SELECT audio_id, ?, usuario, criado_em FROM voz_exclusoes WHERE voz_id = ?",
        (destino, origem),
    )
    conn.execute(
        "UPDATE vozes SET fundida_em = ?, estado = 'fundida', decidido_por = ?, decidido_em = ? "
        "WHERE fundida_em = ? AND estado = 'fundida'",
        (destino, usuario, now_iso(), origem),
    )
    conn.execute(
        "UPDATE vozes SET estado = 'fundida', fundida_em = ?, entidade_id = NULL, decidido_por = ?, "
        "decidido_em = ? WHERE id = ?",
        (destino, usuario, now_iso(), origem),
    )
    conn.execute("DELETE FROM voz_separacoes WHERE a = ? AND b = ?", tuple(sorted((origem, destino))))
    conn.execute("UPDATE voz_sugestoes SET voz_id = ? WHERE voz_id = ? AND estado != 'sugerida'", (destino, origem))
    _recontar(conn, origem)
    _recontar(conn, destino)
    _atualizar_centro(conn, destino)
    _resugerir(conn)
    audit(
        conn,
        usuario,
        "voz_fundir",
        str(destino),
        json.dumps({"origem": origem, "rotulo_origem": o["rotulo"]}, ensure_ascii=False),
        ip,
    )
    conn.commit()


def separar(conn: sqlite3.Connection, origem: int, *, usuario: str | None, ip: str | None = None) -> None:
    """Desfaz a fusão: a voz volta a existir com os áudios mais parecidos com ela, e as duas não se fundem mais."""
    o = _voz(conn, origem)
    if o["estado"] != "fundida" or not o["fundida_em"]:
        raise ValueError("Esta voz não está fundida em outra.")
    destino = o["fundida_em"]
    d = _voz(conn, destino)
    co, cd = np.frombuffer(o["centro"], np.float32), np.frombuffer(d["centro"], np.float32)
    voltam = []
    for r in conn.execute(
        "SELECT va.audio_id, vv.vetor FROM voz_audios va JOIN voz_vetores vv ON "
        "vv.audio_id = va.audio_id WHERE va.voz_id = ? AND va.fixo = 0 AND vv.vetor IS NOT NULL",
        (destino,),
    ):
        v = np.frombuffer(r[1], np.float32)
        if float(v @ co) > float(v @ cd):
            voltam.append((round(float(v @ co), 4), r[0]))
    conn.executemany(
        "UPDATE voz_audios SET voz_id = ?, similaridade = ? WHERE audio_id = ?", [(origem, s, a) for s, a in voltam]
    )
    conn.execute(
        "UPDATE vozes SET estado = 'sem_identidade', fundida_em = NULL, decidido_por = ?, decidido_em = ? WHERE id = ?",
        (usuario, now_iso(), origem),
    )
    conn.execute(
        "INSERT OR IGNORE INTO voz_separacoes(a, b, usuario, criado_em) VALUES (?,?,?,?)",
        (*sorted((origem, destino)), usuario, now_iso()),
    )
    _recontar(conn, origem)
    _recontar(conn, destino)
    _atualizar_centro(conn, destino)
    _resugerir(conn)
    audit(conn, usuario, "voz_separar", str(origem), json.dumps({"de": destino, "audios": len(voltam)}), ip)
    conn.commit()


def _atualizar_centro(conn: sqlite3.Connection, voz_id: int) -> None:
    """Centro = média dos vetores da voz (a identidade entre agrupamentos depende dele)."""
    vs = [
        np.frombuffer(r[0], np.float32)
        for r in conn.execute(
            "SELECT vv.vetor FROM voz_audios va JOIN voz_vetores vv ON vv.audio_id = va.audio_id "
            "WHERE va.voz_id = ? AND vv.vetor IS NOT NULL",
            (voz_id,),
        )
    ]
    if vs:
        c = np.sum(vs, axis=0)
        c = (c / max(float(np.linalg.norm(c)), 1e-12)).astype(np.float32)
        conn.execute("UPDATE vozes SET centro = ? WHERE id = ?", (c.tobytes(), voz_id))


def _resugerir(conn: sqlite3.Connection) -> None:
    from kinsight.vozes.agrupamento import sugerir

    sugerir(conn)


# ─── Aceite em lote das sugestões fortes por remetente ───────────────────────


def fortes(conn: sqlite3.Connection) -> list[dict]:
    """Sugestões "voz do remetente" fortes (≥ rm.FORTE_MIN_AUDIOS áudios originais e ≥ rm.FORTE_MIN_FRACAO de
    concordância) de vozes ainda sem identidade, com a pessoa a que cada uma seria associada. Fica de fora a
    voz que é a de mais de um remetente (ambígua: a mesma pessoa com dois números ou duas vozes misturadas) e o
    remetente que não é telefone sem pessoa cadastrada."""
    rows = conn.execute("""SELECT s.id, s.voz_id FROM voz_sugestoes s JOIN vozes v ON v.id = s.voz_id
                           WHERE s.tipo = 'remetente' AND s.estado = 'sugerida' AND v.estado = 'sem_identidade'
                           ORDER BY s.apoio DESC""").fetchall()
    por_voz: dict[int, list[dict]] = {}
    for r in rows:
        s = next(x for x in _sugestoes(conn, r["voz_id"]) if x["id"] == r["id"])
        por_voz.setdefault(r["voz_id"], []).append(s)
    out = []
    for vid, ss in por_voz.items():
        if len(ss) > 1 or not ss[0]["forte"]:
            continue
        s = ss[0]
        tel = s["telefone"] or ""
        if s["entidade_id"]:
            acao, pessoa = "associar", s["entidade"]
        elif s["candidata"]:
            acao, pessoa = "associar", s["candidata"]["nome"]
        elif tel.isdigit() and 10 <= len(tel) <= 13:
            titular, contato = ent.nomes_genericos(tel)
            acao, pessoa = "cadastrar", s["nome_sugerido"] or (titular if s["conta_id"] else contato)
        else:
            continue
        rotulo = conn.execute("SELECT rotulo FROM vozes WHERE id = ?", (vid,)).fetchone()[0]
        out.append(
            {
                "sugestao_id": s["id"],
                "voz_id": vid,
                "voz": rotulo,
                "telefone": s["telefone"],
                "telefone_fmt": s["telefone_fmt"],
                "apoio": s["apoio"],
                "total": s["total"],
                "acao": acao,
                "pessoa": pessoa,
                "entidade_id": s["entidade_id"] or (s["candidata"] or {}).get("id"),
            }
        )
    return out


def aceitar_fortes(
    conn: sqlite3.Connection, ids: list[int] | None, *, usuario: str | None, ip: str | None = None
) -> list[dict]:
    """Aceita as sugestões fortes (todas ou as ``ids``): associa cada voz à pessoa do telefone, à pessoa com o
    nome dado ao número ou a uma pessoa nova com esse telefone. Cada identificação é auditada, e o lote também."""
    feitos = []
    for f in fortes(conn):
        if ids is not None and f["sugestao_id"] not in ids:
            continue
        eid = f["entidade_id"]
        if eid is None:
            eid = ent.criar(
                conn,
                "pessoa",
                f["pessoa"],
                usuario=usuario,
                ip=ip,
                ids=[("telefone", f["telefone"])],
                descricao="Cadastrada ao aceitar em lote a voz do remetente dos áudios.",
            )
        else:
            ent.adicionar_id(conn, eid, "telefone", f["telefone"], origem="analista", usuario=usuario, ip=ip)
        identificar(conn, f["voz_id"], eid, usuario=usuario, sugestao_id=f["sugestao_id"], ip=ip)
        feitos.append(f | {"entidade_id": eid})
    if feitos:
        audit(
            conn,
            usuario,
            "voz_aceitar_lote",
            f"{len(feitos)} vozes",
            json.dumps(
                [
                    {k: f[k] for k in ("voz_id", "sugestao_id", "entidade_id", "telefone", "apoio", "total", "acao")}
                    for f in feitos
                ]
            ),
            ip,
        )
        conn.commit()
    return feitos
