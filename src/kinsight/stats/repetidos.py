"""Página Conteúdo repetido: cada arquivo (SHA-256) por **envios** e os padrões de circulação, por regra (sem IA).

Um *envio* é uma mensagem; os registros dela (a cópia de outra fonte, ou o outro lado em outra conta do caso) contam
juntos. É por isso que aqui entram também as duplicatas: o registro do segundo aparelho é o que prova o envio.

Só há envio com **horário de mensagem** (``momento.horario_confiavel``). Nas mídias de backup do iCloud a data é a do
arquivo (sem esta regra, ela gerava centenas de "Várias contas"); em pasta ou álbum (Drive, fotos, notas,
calendário) não há mensagem nenhuma. Esses registros contam como presença, nunca como envio.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight.ingest import SHA256_VAZIO
from kinsight.ingest.duplicatas import TOLERANCIA_SHA_S
from kinsight.ingest.sobreposicao import chave_telefone
from kinsight.ingest.ufdr import telefone_do_id
from kinsight.momento import horario_confiavel
from kinsight.query import ativa, fts_query

PADROES = ("lados", "pres", "diss", "rep", "re")
ORDENS = ("n", "conversas", "relevancia", "data")
MIUDO_BYTES = 5 * 1024
CONVERSAS_DISSEMINACAO = 3

_CANDIDATOS = f"""
    SELECT a.sha256 FROM audios a WHERE a.sha256 IS NOT NULL AND upper(a.sha256) != '{SHA256_VAZIO}'
      AND coalesce(a.tamanho, 1) > 0 AND {ativa()} GROUP BY a.sha256 HAVING count(*) > 1
"""

_REGISTROS = """
    SELECT a.id, a.sha256, a.nome, a.tipo, a.tamanho, a.duracao, a.ts_local, a.ts_epoch, a.ts_fonte, a.conta_id,
           a.conversa_id, coalesce(c.dialogo_id, c.id) AS dialogo, c.tipo AS conversa_tipo,
           a.de_titular, a.remetente, a.duplicata_de,
           coalesce(nr.nome_fonte, a.remetente_nome) AS remetente_nome,
           coalesce(c.rotulo, c.nome, nc.nome_fonte, c.numero, c.jid) AS conversa,
           coalesce(k.rotulo, k.nome, k.numero) AS conta, k.numero AS conta_numero,
           l.relevancia AS ia, r.relevancia AS analista,
           (SELECT json_group_array(tag) FROM audio_tags t WHERE t.audio_id = a.id) AS tags
    FROM audios a
    LEFT JOIN conversas c ON c.id = a.conversa_id
    LEFT JOIN contas k ON k.id = a.conta_id
    LEFT JOIN nomes_fonte nc ON nc.chave = c.numero
    LEFT JOIN nomes_fonte nr ON nr.chave = a.remetente
    LEFT JOIN llm_itens l ON l.audio_id = a.id
    LEFT JOIN revisoes r ON r.audio_id = a.id
"""


def _chave_remetente(r: sqlite3.Row) -> str | None:
    """A mesma pessoa vista dos dois lados: o titular é o telefone da sua conta; os demais, o do identificador."""
    if r["de_titular"] == 1:
        return chave_telefone(r["conta_numero"]) or f"conta:{r['conta_id']}"
    if not r["remetente"]:
        return None
    return chave_telefone(telefone_do_id(r["remetente"])) or r["remetente"]


def _envios(registros: list[sqlite3.Row]) -> list[list[sqlite3.Row]]:
    """Junta os registros da mesma mensagem: a ligação de duplicata ou, entre contas diferentes, a mesma conversa
    (ou ligada) em horário próximo. Cada registro de uma conta casa com um envio só."""
    ordem = sorted(registros, key=lambda r: (r["duplicata_de"] is not None, r["ts_epoch"] or 0, r["id"]))
    envios: list[list[sqlite3.Row]] = []
    por_id: dict[int, list[sqlite3.Row]] = {}
    por_dialogo: dict[int, list[list[sqlite3.Row]]] = {}
    for r in ordem:
        envio = por_id.get(r["duplicata_de"]) if r["duplicata_de"] is not None else None
        if envio is None and r["dialogo"] is not None and r["ts_epoch"] is not None:
            perto = [
                (abs(e[0]["ts_epoch"] - r["ts_epoch"]), e[0]["id"], e)
                for e in por_dialogo.get(r["dialogo"], ())
                if e[0]["ts_epoch"] is not None and all(x["conta_id"] != r["conta_id"] for x in e)
            ]
            if perto and (melhor := min(perto, key=lambda p: p[:2]))[0] <= TOLERANCIA_SHA_S:
                envio = melhor[2]
        if envio is None:
            envio = []
            envios.append(envio)
            if r["dialogo"] is not None:
                por_dialogo.setdefault(r["dialogo"], []).append(envio)
        envio.append(r)
        por_id[r["id"]] = envio
    return sorted(envios, key=lambda e: (e[0]["ts_local"] is None, e[0]["ts_local"] or "", e[0]["id"]))


def _quem(r: sqlite3.Row) -> str | None:
    if r["de_titular"] == 1:
        return r["conta"] or "Titular"
    return r["remetente_nome"] or (r["remetente"] and (telefone_do_id(r["remetente"]) or r["remetente"]))


def _unicos(valores) -> list:
    return list(dict.fromkeys(v for v in valores if v))


def _quando(r: sqlite3.Row) -> str:
    ts = r["ts_local"]
    return f"{ts[8:10]}/{ts[5:7]}/{ts[:4]} {ts[11:16]}" if ts and len(ts) >= 16 else "data desconhecida"


def _lista(nomes: list[str], limite: int = 5) -> str:
    resto = len(nomes) - limite
    return ", ".join(nomes[:limite]) + (f" e mais {resto}" if resto > 0 else "")


def _padroes(envios: list[list[sqlite3.Row]]) -> dict[str, str]:
    """Etiqueta → motivo, com os dados do próprio arquivo."""
    achados: dict[str, str] = {}
    for e in envios:
        contas = _unicos(r["conta"] for r in e)
        if len({r["conta_id"] for r in e if r["conta_id"] is not None}) > 1:
            quem = next((q for r in e if (q := _quem(r))), "remetente não identificado")
            achados["lados"] = f"O envio de {_quando(e[0])} por {quem} está registrado em {_lista(contas)}."
            break

    por_remetente: dict[str, dict[int, str]] = {}
    nomes: dict[str, str] = {}
    for e in envios:
        r = next((x for x in e if x["de_titular"] == 1), e[0])
        if (chave := _chave_remetente(r)) and r["dialogo"] is not None:
            por_remetente.setdefault(chave, {}).setdefault(r["dialogo"], r["conversa"] or "sem nome")
            nomes.setdefault(chave, _quem(r) or chave)
    maiores = sorted(por_remetente.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    if maiores and len(maiores[0][1]) >= CONVERSAS_DISSEMINACAO:
        chave, convs = maiores[0]
        achados["diss"] = (
            f"{nomes[chave]} enviou o arquivo para {len(convs)} conversas: {_lista(list(convs.values()))}."
        )

    registros = sorted(
        (r for e in envios for r in e if r["ts_epoch"] is not None and _e_envio(r)),
        key=lambda r: (r["ts_epoch"], r["id"]),
    )
    recebidos: dict[int | None, list[sqlite3.Row]] = {}
    for r in registros:
        if r["de_titular"] == 0:
            recebidos.setdefault(r["conta_id"], []).append(r)
        elif r["de_titular"] == 1:
            antes = next(
                (
                    x
                    for x in recebidos.get(r["conta_id"], ())
                    if x["dialogo"] != r["dialogo"] and x["ts_epoch"] < r["ts_epoch"]
                ),
                None,
            )
            if antes is not None:
                achados["rep"] = (
                    f"Recebido na conversa {antes['conversa']} em {_quando(antes)} e enviado depois para "
                    f"{r['conversa']} em {_quando(r)}."
                )
                break

    por_conversa: dict[int, list[list[sqlite3.Row]]] = {}
    for e in envios:
        if e[0]["dialogo"] is not None:
            por_conversa.setdefault(e[0]["dialogo"], []).append(e)
    vezes = sorted(por_conversa.values(), key=lambda v: (-len(v), v[0][0]["id"]))
    if vezes and len(vezes[0]) > 1:
        v = vezes[0]
        achados["re"] = (
            f"Aparece {len(v)} vezes na conversa {v[0][0]['conversa']}, entre {_quando(v[0][0])} e {_quando(v[-1][0])}."
        )
    return {p: achados[p] for p in PADROES if p in achados}


def _e_envio(r: sqlite3.Row) -> bool:
    return r["conversa_tipo"] not in ("arquivos", "avulso") and horario_confiavel(r["ts_fonte"])


def _separar(registros: list[sqlite3.Row]) -> tuple[list[list[sqlite3.Row]], list[sqlite3.Row]]:
    """(envios, registros soltos, que não provam envio). A cópia solta ligada como duplicata a um envio
    entra nele; as demais não viram envio."""
    envios = _envios([r for r in registros if _e_envio(r)])
    por_id = {r["id"]: e for e in envios for r in e}
    de_copia = {r["duplicata_de"]: e for e in envios for r in e if r["duplicata_de"] is not None}
    soltos = []
    for r in registros:
        if _e_envio(r):
            continue
        envio = por_id.get(r["duplicata_de"]) or de_copia.get(r["id"])
        if envio is None:
            soltos.append(r)
        else:
            envio.append(r)
    return envios, sorted(soltos, key=lambda r: (r["conta"] or "", r["ts_local"] or "", r["id"]))


def _grupo(sha: str, registros: list[sqlite3.Row]) -> dict | None:
    envios, soltos = _separar(registros)
    contas = {r["conta_id"] for r in registros if r["conta_id"] is not None}
    if len(envios) + len(soltos) < 2 and len(contas) < 2:
        return None  # uma mensagem só, da mesma conta (outra extração do mesmo aparelho): não é repetição
    datados = [e[0] for e in envios if e[0]["ts_local"]]
    primeiro = datados[0] if datados else envios[0][0] if envios else None
    achados = _padroes(envios)
    if soltos and len(contas) > 1 and "lados" not in achados:
        nomes = _unicos(sorted(r["conta"] or "" for r in registros))
        achados["pres"] = (
            f"O arquivo está em {_lista(nomes)}. {len(soltos)} registro(s) não provam envio: "
            "arquivo em pasta ou álbum, ou sem o horário da mensagem (a data é a do arquivo, como no backup do iCloud)."
        )
    ia = [r["ia"] for r in registros if r["ia"] is not None]
    analista = [r["analista"] for r in registros if r["analista"] is not None]
    return {
        "sha256": sha,
        "item_id": (primeiro or soltos[0])["id"],
        "nome": (primeiro or soltos[0])["nome"],
        "tipo": (primeiro or soltos[0])["tipo"],
        "tamanho": (primeiro or soltos[0])["tamanho"],
        "duracao": max((r["duracao"] for r in registros if r["duracao"] is not None), default=None),
        "padroes": [{"id": p, "motivo": achados[p]} for p in PADROES if p in achados],
        "envios": len(envios),
        "sem_horario": len(soltos),
        "conversas": len({r["dialogo"] for r in registros if r["dialogo"] is not None}),
        "contas": _unicos(sorted(r["conta"] or "" for r in registros)),
        "n_contas": len(contas),
        "primeiro": datados[0]["ts_local"] if datados else None,
        "ultimo": datados[-1]["ts_local"] if datados else None,
        "origem_remetente": primeiro and _quem(primeiro),
        "origem_conta": primeiro and primeiro["conta"],
        "remetentes": _unicos(_quem(e[0]) for e in envios),
        "nomes_conversas": _unicos(e[0]["conversa"] for e in envios),
        "relevancia_ia": max(ia, default=None),
        "relevancia": max(analista, default=None),
        "marcadores": sorted({t for r in registros for t in json.loads(r["tags"] or "[]")}),
        "ids": sorted(r["id"] for r in registros),
    }


def _miudo(g: dict) -> bool:
    return g["tipo"] == "figurinha" or (g["tipo"] != "audio" and (g["tamanho"] or MIUDO_BYTES) < MIUDO_BYTES)


def _grupos(conn: sqlite3.Connection) -> list[dict]:
    por_sha: dict[str, list[sqlite3.Row]] = {}
    for r in conn.execute(f"{_REGISTROS} WHERE {ativa()} AND a.sha256 IN ({_CANDIDATOS}) ORDER BY a.id"):
        por_sha.setdefault(r["sha256"], []).append(r)
    return [g for sha, rs in por_sha.items() if (g := _grupo(sha, rs))]


_ORDEM = {
    "n": lambda g: (-(g["envios"] + g["sem_horario"]), -g["n_contas"]),
    "conversas": lambda g: (-g["conversas"], -(g["envios"] + g["sem_horario"])),
    "relevancia": lambda g: (-max(g["relevancia"] or -1, g["relevancia_ia"] or -1), -g["envios"]),
    "data": lambda g: (),
}


def filtrar(
    conn: sqlite3.Connection,
    *,
    padrao: str | None = None,
    tipo: str | None = None,
    q: str | None = None,
    ocultar_miudos: bool = True,
    ordem: str = "n",
) -> tuple[list[dict], dict]:
    """(grupos do filtro, na ordem; contagem por etiqueta antes de filtrar por ela)."""
    grupos = _grupos(conn)
    tipos = sorted({g["tipo"] for g in grupos})
    if ocultar_miudos:
        grupos = [g for g in grupos if not _miudo(g)]
    if tipo:
        grupos = [g for g in grupos if g["tipo"] == tipo]
    if q and (termo := q.strip().casefold()):
        no_texto: set[str] = set()
        if fq := fts_query(q):
            no_texto = {
                r[0]
                for r in conn.execute(
                    "SELECT a.sha256 FROM audios a JOIN audios_fts f ON f.rowid = a.id WHERE audios_fts MATCH ?", (fq,)
                )
            }
        grupos = [
            g
            for g in grupos
            if g["sha256"] in no_texto
            or termo
            in " ".join([g["nome"], g["sha256"], *g["remetentes"], *g["nomes_conversas"], *g["contas"]]).casefold()
        ]
    contagens = {"todos": len(grupos), "tipos": tipos}
    for p in PADROES:
        contagens[p] = sum(any(x["id"] == p for x in g["padroes"]) for g in grupos)
    if padrao:
        grupos = [g for g in grupos if any(x["id"] == padrao for x in g["padroes"])]
    grupos.sort(key=lambda g: (*_ORDEM[ordem](g), g["primeiro"] is None, g["primeiro"] or "", g["sha256"]))
    return grupos, contagens


def completar(conn: sqlite3.Connection, grupos: list[dict]) -> list[dict]:
    """Trecho e arquivo para a miniatura, só dos grupos que vão para a tela."""
    for g in grupos:
        marcas = ",".join("?" * len(g["ids"][:900]))
        t = conn.execute(
            f"SELECT coalesce(nullif(transcricao, ''), nullif(texto, ''), midia) FROM audios WHERE id IN ({marcas}) "
            "ORDER BY coalesce(nullif(transcricao, ''), nullif(texto, ''), midia) IS NULL, id LIMIT 1",
            g["ids"][:900],
        ).fetchone()
        g["trecho"] = " ".join(t[0].split())[:200] if t and t[0] else None
        x = conn.execute(
            f"SELECT id, tipo, mime FROM anexos WHERE audio_id IN ({marcas}) AND upper(sha256) = upper(?) "
            "ORDER BY arquivo_local IS NULL AND contentor_id IS NULL, id LIMIT 1",
            (*g["ids"][:900], g["sha256"]),
        ).fetchone()
        g["anexo"] = dict(x) if x else None
    return grupos


def _entrada(envio: list[sqlite3.Row], com_horario: bool) -> dict:
    return {
        "quando": envio[0]["ts_local"],
        "horario_da_mensagem": com_horario,
        "remetente": next((q for r in envio if (q := _quem(r))), None),
        "conversa": envio[0]["conversa"],
        "registros": [
            {
                "item_id": r["id"],
                "conta": r["conta"],
                "direcao": None if r["de_titular"] is None else "enviada" if r["de_titular"] else "recebida",
            }
            for r in sorted(envio, key=lambda r: (r["conta"] or "", r["id"]))
        ],
    }


def ocorrencias(conn: sqlite3.Connection, sha256: str) -> dict | None:
    """Um conteúdo com a linha do tempo: os envios e, depois, os registros que não provam envio."""
    registros = conn.execute(
        f"{_REGISTROS} WHERE {ativa()} AND upper(a.sha256) = upper(?) ORDER BY a.id", (sha256,)
    ).fetchall()
    if not registros or not (g := _grupo(registros[0]["sha256"], registros)):
        return None
    envios, soltos = _separar(registros)
    linha = [_entrada(e, True) for e in envios] + [_entrada([r], False) for r in soltos]
    return {"grupo": completar(conn, [g])[0], "linha": linha}


def linhas_planilha(grupos: list[dict]) -> list[dict]:
    rotulos = {
        "lados": "Várias contas",
        "pres": "Presente em várias contas",
        "diss": "Disseminação",
        "rep": "Repasse",
        "re": "Reenvio",
    }
    return [
        {
            "sha256": g["sha256"],
            "item": g["item_id"],
            "nome": g["nome"],
            "tipo": g["tipo"],
            "padroes": ", ".join(rotulos[p["id"]] for p in g["padroes"]),
            "motivos": " ".join(p["motivo"] for p in g["padroes"]),
            "envios": g["envios"],
            "registros_sem_horario": g["sem_horario"],
            "conversas": g["conversas"],
            "contas": ", ".join(g["contas"]),
            "remetentes": ", ".join(g["remetentes"]),
            "nomes_conversas": ", ".join(g["nomes_conversas"]),
            "primeiro": g["primeiro"],
            "ultimo": g["ultimo"],
            "relevancia_analista": g["relevancia"],
            "relevancia_ia": g["relevancia_ia"],
            "marcadores": ", ".join(g["marcadores"]),
        }
        for g in grupos
    ]
