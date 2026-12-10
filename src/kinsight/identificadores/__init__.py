"""Identificadores citados no texto, cruzados entre conversas e aparelhos.

O cruzamento de fontes (``kinsight.cruzamento``) compara **quem participa** das conversas; aqui entra o que é
**dito** nelas: o telefone digitado ("chama no 27 9…"), o CPF, a chave PIX, a placa, o e-mail, o código de
rastreio, o link, o IMEI — no texto da mensagem, na transcrição do áudio e no texto lido das mídias (OCR, PDF,
fala do vídeo). Para cada um: em quantos itens, conversas e aparelhos aparece, e a que ele se liga no caso — o
número citado no celular A que é a conta de um interlocutor no celular B, o CPF que é titular de uma chave PIX
consultada, a pessoa a quem o telefone já foi atribuído.

A leitura é por regra (``extrair.py``) e incremental: ``identificadores_lidos`` diz quais itens já foram lidos e
com qual versão das regras; um gatilho no banco tira o item dali quando o texto, a transcrição ou o texto das
mídias muda. Contagens só com as fontes ativas e cada mensagem uma vez (``ativa``/``principal``).

O analista confirma ou descarta cada identificador (``identificadores_decisoes``): só os confirmados vão ao
relatório — a regra é determinística, mas um número que parece CPF pode ser outra coisa.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Callable

from kinsight.db import now_iso
from kinsight.identificadores.extrair import ROTULOS, TIPOS, VERSAO, Achado, exibir, extrair
from kinsight.ingest.google.cruzar import (
    imei14,
    imeis_consultados,
    imeis_ufdr,
    rotulo_consulta,
    rotulo_ufdr,
    valores_contas,
)
from kinsight.ingest.sobreposicao import chave_telefone, telefone_da_conta
from kinsight.query import ativa, principal

__all__ = [
    "ROTULOS",
    "TIPOS",
    "VERSAO",
    "Achado",
    "atualizar",
    "contas_google",
    "decidir",
    "do_item",
    "exibir",
    "extrair",
    "ligacoes",
    "listar",
    "situacao",
    "situacao_por_fonte",
]

CAMPOS = ("texto", "transcricao", "midia")
DECISOES = ("confirmado", "descartado")
LOTE = 2000
LIMITE_LISTA = 500
LIMITE_ITENS_DO_ITEM = 100
LIMITE_LIGACOES = 12  # o número do titular é membro de centenas de grupos: o resto vai em ligacoes_total
ORDEM_LIGACOES = ("conta", "aparelho", "conversa", "membro", "agenda", "pix", "google", "pessoa")

# Mensagens de sistema ficam de fora: o texto é do aplicativo ("Missed call from X (5527…@s.whatsapp.net)", "X added
# Y"), não de quem conversa — e, sem este corte, eram a grande maioria das ocorrências.
_COM_TEXTO = "(a.texto IS NOT NULL OR a.transcricao IS NOT NULL OR a.midia IS NOT NULL) AND a.tipo != 'sistema'"

# Mensagem de serviço: canal do WhatsApp (propaganda, receitas, notícias) ou SMS de remetente sem número (operadora,
# banco, código curto), também os SMS que o iPhone registra no biome/knowledgeC. O identificador que só aparece
# nelas fica oculto por padrão (links de operadora, presentes em todos os aparelhos, encabeçavam a lista).
SERVICO = (
    "(c.jid LIKE '%@newsletter' OR (a.app IN ('telefone', 'sms', 'biome', 'knowledgec') AND c.numero IS NULL "
    "AND coalesce(a.de_titular, 0) = 0 "
    "AND coalesce(a.remetente, '') NOT GLOB '*[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]*'))"
)


# ─── Leitura ──────────────────────────────────────────────────────────────────


def _das_fontes(fontes: list[int] | None) -> str:
    # ids inteiros (validados pelo pydantic na operação): entram direto no SQL, como a VERSAO
    return f" AND a.fonte_id IN ({','.join(str(int(f)) for f in fontes)})" if fontes else ""


def _a_ler(conn: sqlite3.Connection, fontes: list[int] | None = None) -> str:
    return (
        f"FROM audios a LEFT JOIN identificadores_lidos l ON l.audio_id = a.id "
        f"WHERE {_COM_TEXTO} AND (l.audio_id IS NULL OR l.versao != '{VERSAO}'){_das_fontes(fontes)}"
    )


def situacao(conn: sqlite3.Connection, fontes: list[int] | None = None) -> dict:
    """Quantos itens com texto já foram lidos e quantos faltam (novos, com texto mudado ou de regras antigas).
    ``fontes``: só os itens delas (as ocorrências são sempre as do caso todo)."""
    com_texto = conn.execute(f"SELECT count(*) FROM audios a WHERE {_COM_TEXTO}{_das_fontes(fontes)}").fetchone()[0]
    pendentes = conn.execute(f"SELECT count(*) {_a_ler(conn, fontes)}").fetchone()[0]
    return {
        "com_texto": com_texto,
        "lidos": com_texto - pendentes,
        "pendentes": pendentes,
        "ocorrencias": ocorrencias(conn),
    }


def ocorrencias(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM identificadores").fetchone()[0]


def situacao_por_fonte(conn: sqlite3.Connection) -> dict[int, dict]:
    """Itens com texto e quantos faltam ler, por fonte (Central de processamento: a leitura roda no caso todo)."""
    out: dict[int, dict] = {}
    for fid, com_texto, pendentes in conn.execute(
        f"SELECT a.fonte_id, count(*), sum(l.audio_id IS NULL OR l.versao != '{VERSAO}') FROM audios a "
        f"LEFT JOIN identificadores_lidos l ON l.audio_id = a.id WHERE {_COM_TEXTO} GROUP BY 1"
    ):
        out[fid] = {"com_texto": com_texto, "lidos": com_texto - (pendentes or 0), "pendentes": pendentes or 0}
    return out


def atualizar(
    conn: sqlite3.Connection,
    progresso: Callable[[int, int], None] | None = None,
    *,
    refazer: bool = False,
    fontes: list[int] | None = None,
) -> dict:
    """Lê os itens que faltam (``refazer``: todos) e grava as ocorrências. ``fontes``: só os itens delas (refazer
    numa fonte não relê as outras). Devolve as contagens."""
    if refazer:
        conn.execute(
            "DELETE FROM identificadores_lidos"
            + (f" WHERE audio_id IN (SELECT a.id FROM audios a WHERE 1{_das_fontes(fontes)})" if fontes else "")
        )
    # o que deixou de ser lido (mensagem de sistema, versão anterior das regras) não fica para trás
    conn.execute("DELETE FROM identificadores WHERE audio_id IN (SELECT id FROM audios WHERE tipo = 'sistema')")
    conn.execute("DELETE FROM identificadores_lidos WHERE audio_id IN (SELECT id FROM audios WHERE tipo = 'sistema')")
    conn.commit()
    ids = [r[0] for r in conn.execute(f"SELECT a.id {_a_ler(conn, fontes)} ORDER BY a.id")]
    achados = 0
    for k in range(0, len(ids), LOTE):
        lote = ids[k : k + LOTE]
        marcas = ",".join("?" * len(lote))
        linhas = conn.execute(f"SELECT id, texto, transcricao, midia FROM audios WHERE id IN ({marcas})", lote)
        novos = []
        for r in linhas:
            for campo in CAMPOS:
                for a in extrair(r[campo]):
                    novos.append((r["id"], a.tipo, a.valor, a.valor_norm, campo, a.inicio, a.fim))
        conn.execute(f"DELETE FROM identificadores WHERE audio_id IN ({marcas})", lote)
        conn.executemany(
            "INSERT INTO identificadores(audio_id, tipo, valor, valor_norm, campo, inicio, fim) VALUES (?,?,?,?,?,?,?)",
            novos,
        )
        conn.executemany(
            "INSERT OR REPLACE INTO identificadores_lidos(audio_id, versao) VALUES (?, ?)", [(i, VERSAO) for i in lote]
        )
        conn.commit()
        achados += len(novos)
        if progresso:
            progresso(min(k + LOTE, len(ids)), len(ids))
    return {"lidos_agora": len(ids), "ocorrencias_agora": achados, **situacao(conn, fontes)}


# ─── Ligações com o resto do caso ─────────────────────────────────────────────


def _rotulos_fontes(conn: sqlite3.Connection) -> dict[int, str]:
    return {r[0]: r[1] or f"Fonte {r[0]}" for r in conn.execute("SELECT id, rotulo FROM fontes")}


def ligacoes(conn: sqlite3.Connection, chaves: list[tuple[str, str]]) -> dict[tuple[str, str], list[dict]]:
    """A que cada identificador ``(tipo, valor_norm)`` se liga no caso: conta de um aparelho, aparelho extraído (pelo
    IMEI), conversa individual, membro de grupo, nome na agenda, chave PIX consultada, conta Google (telefone ou e-mail
    de recuperação, o e-mail da conta, IMEI consultado num ofício), pessoa (entidade) com esse identificador."""
    out: dict[tuple[str, str], list[dict]] = defaultdict(list)
    if not chaves:
        return out
    fontes = _rotulos_fontes(conn)
    tels = {v for t, v in chaves if t == "telefone"}
    docs = {v for t, v in chaves if t in ("cpf", "cnpj")}
    outros = {v for t, v in chaves if t in ("email", "chave_aleatoria", "placa", "imei")}
    emails = {v for t, v in chaves if t == "email"}
    # o IMEI citado com 15 dígitos e o registrado com 14 (sem o verificador, ou com ele recalculado) são o mesmo
    imeis: dict[str, list[str]] = defaultdict(list)
    for t, v in chaves:
        if t == "imei" and (c := imei14(v)) and v not in imeis[c]:
            imeis[c].append(v)

    def pos(tipo: str, valor: str, d: dict) -> None:
        if d not in out[(tipo, valor)]:
            out[(tipo, valor)].append(d)

    if tels:
        # conta do aparelho (titular) e conversa individual, com a fonte de cada uma
        for numero, fonte_id, _conta in conn.execute(
            f"SELECT k.numero, a.fonte_id, k.id FROM contas k JOIN audios a ON a.conta_id = k.id "
            f"WHERE {ativa()} GROUP BY k.id, a.fonte_id"
        ):
            ch = chave_telefone(telefone_da_conta(numero))
            if ch in tels:
                pos(
                    "telefone",
                    ch,
                    {
                        "tipo": "conta",
                        "rotulo": f"conta do aparelho em {fontes[fonte_id]}",
                        "fonte_id": fonte_id,
                        "conversa_id": None,
                        "entidade_id": None,
                    },
                )
        for numero, conversa_id, nome, fonte_id in conn.execute(
            f"SELECT c.numero, c.id, coalesce(c.rotulo, c.nome), min(a.fonte_id) FROM conversas c "
            f"JOIN audios a ON a.conversa_id = c.id WHERE c.tipo = 'individual' AND c.numero IS NOT NULL "
            f"AND {ativa()} GROUP BY c.id"
        ):
            ch = chave_telefone(numero)
            if ch in tels:
                rot = f"conversa individual em {fontes[fonte_id]}" + (f" ({nome})" if nome else "")
                pos(
                    "telefone",
                    ch,
                    {
                        "tipo": "conversa",
                        "rotulo": rot,
                        "fonte_id": fonte_id,
                        "conversa_id": conversa_id,
                        "entidade_id": None,
                    },
                )
        for tel, conversa_id, grupo, fonte_id in conn.execute(
            "SELECT m.telefone, m.conversa_id, coalesce(c.rotulo, c.nome, c.jid), m.fonte_id FROM conversa_membros m "
            "JOIN conversas c ON c.id = m.conversa_id WHERE m.telefone IS NOT NULL"
        ):
            ch = chave_telefone(tel)
            if ch in tels and (fonte_id is None or fonte_id in fontes):
                pos(
                    "telefone",
                    ch,
                    {
                        "tipo": "membro",
                        "rotulo": f"membro do grupo {grupo}",
                        "fonte_id": fonte_id,
                        "conversa_id": conversa_id,
                        "entidade_id": None,
                    },
                )
        for chave, nome, origem in conn.execute("SELECT chave, nome_fonte, origem_nome FROM nomes_fonte"):
            ch = chave_telefone(chave) if (chave or "").isdigit() else None
            if ch in tels:
                onde = {"agenda": "na agenda", "contato_app": "nos contatos do aplicativo"}.get(origem, "no perfil")
                pos(
                    "telefone",
                    ch,
                    {
                        "tipo": "agenda",
                        "rotulo": f"“{nome}” {onde}",
                        "fonte_id": None,
                        "conversa_id": None,
                        "entidade_id": None,
                    },
                )
    # chaves PIX consultadas (pix_chaves): pela chave e pelo CPF/CNPJ do titular
    for chave, numero, doc, nome in conn.execute("SELECT chave, numero, cpf_cnpj, nome FROM pix_chaves"):
        quem = f"chave PIX de {nome}" if nome else "chave PIX consultada"
        d = {"tipo": "pix", "rotulo": quem, "fonte_id": None, "conversa_id": None, "entidade_id": None}
        if numero and (ch := chave_telefone(numero)) in tels:
            pos("telefone", ch, d)
        c = (chave or "").strip().lower()
        if c in outros:
            pos("email" if "@" in c else "chave_aleatoria", c, d)
        digitos = "".join(x for x in (doc or "") if x.isdigit())
        if digitos in docs:
            pos("cpf" if len(digitos) == 11 else "cnpj", digitos, d | {"rotulo": f"titular de {quem}"})
        cd = "".join(x for x in c if x.isdigit())
        if cd in docs and len(c) == len(cd):
            pos("cpf" if len(cd) == 11 else "cnpj", cd, d)
    # contas Google do caso: o telefone e o e-mail de recuperação, os da conta e o próprio e-mail dela
    if tels or emails:
        for v in valores_contas(conn):
            if v.chave in (tels if v.tipo == "telefone" else emails):
                d = {"tipo": "google", "rotulo": v.rotulo, "fonte_id": v.fonte_id, "conversa_id": None}
                pos(v.tipo, v.chave, d | {"entidade_id": None})
    # IMEI: aparelho extraído (UFDR) e IMEI consultado num ofício do Google
    if imeis:
        for chave, lista in imeis_ufdr(conn).items():
            for x in lista if chave in imeis else []:
                d = {"tipo": "aparelho", "rotulo": rotulo_ufdr(x), "fonte_id": x["fonte_id"], "conversa_id": None}
                for vn in imeis[chave]:
                    pos("imei", vn, d | {"entidade_id": None})
        for chave, consultas in imeis_consultados(conn).items():
            for q in consultas if chave in imeis else []:
                d = {"tipo": "google", "rotulo": rotulo_consulta(q), "fonte_id": q["fonte_id"], "conversa_id": None}
                for vn in imeis[chave]:
                    pos("imei", vn, d | {"entidade_id": None})
    # pessoas (entidades ativas) com o identificador
    for tipo_e, vn, eid, nome in conn.execute(
        "SELECT i.tipo, i.valor_norm, e.id, e.nome FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id "
        "WHERE i.estado = 'confirmado' AND e.estado = 'ativa' AND i.tipo IN ('telefone', 'documento', 'email', 'placa')"
    ):
        d = {"tipo": "pessoa", "rotulo": nome, "fonte_id": None, "conversa_id": None, "entidade_id": eid}
        if tipo_e == "telefone" and (ch := chave_telefone(vn)) in tels:
            pos("telefone", ch, d)
        elif tipo_e == "documento" and vn in docs:
            pos("cpf" if len(vn) == 11 else "cnpj", vn, d)
        elif tipo_e in ("email", "placa") and (v := vn.upper() if tipo_e == "placa" else vn) in outros:
            pos(tipo_e, v, d)
    for lista in out.values():
        lista.sort(key=lambda d: (ORDEM_LIGACOES.index(d["tipo"]), d["rotulo"], d["fonte_id"] or 0))
    return out


def contas_google(conn: sqlite3.Connection) -> dict[int, list[dict]]:
    """O que bate no caso, para a aba Conta das fontes Google (fonte → valores): cada telefone e e-mail da conta (o
    dela, os de recuperação, de contato e alternativos), com as ligações (sem a da própria conta: o "telefone de
    recuperação da conta" dela mesma não diz nada) e quantos itens o citam. Só os que batem com algo; ordem de
    ``valores_contas``. Todas as contas de uma vez: a página Fontes mostra todas, e as ligações percorrem os itens."""
    valores = valores_contas(conn)
    if not valores:
        return {}
    chaves = sorted({(v.tipo, v.chave) for v in valores})
    lig = ligacoes(conn, chaves)
    cond = " OR ".join("(i.tipo = ? AND i.valor_norm = ?)" for _ in chaves)
    citados = {
        (r["tipo"], r["valor_norm"]): r["itens"]
        for r in _agregado(conn, f"AND ({cond})", tuple(x for c in chaves for x in c))
    }
    saida: dict[int, list[dict]] = {}
    for v in valores:
        todas = [
            d for d in lig.get((v.tipo, v.chave), []) if not (d["tipo"] == "google" and d["fonte_id"] == v.fonte_id)
        ]
        itens = citados.get((v.tipo, v.chave), 0)
        if todas or itens:
            saida.setdefault(v.fonte_id, []).append(
                {
                    "tipo": v.tipo,
                    "valor": v.valor,
                    "valor_norm": v.chave,
                    "exibir": exibir(v.tipo, v.chave),
                    "papel": v.papel,
                    "itens": itens,
                    "ligacoes": todas[:LIMITE_LIGACOES],
                    "ligacoes_total": len(todas),
                }
            )
    return saida


# ─── Lista e item ─────────────────────────────────────────────────────────────


def _decisoes(conn: sqlite3.Connection) -> dict[tuple[str, str], dict]:
    return {
        (r["tipo"], r["valor_norm"]): dict(r)
        for r in conn.execute(
            "SELECT tipo, valor_norm, decisao, nota, decidido_por, decidido_em FROM identificadores_decisoes"
        )
    }


def _agregado(conn: sqlite3.Connection, where: str = "", params: tuple = ()) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            f"SELECT i.tipo, i.valor_norm, min(i.valor) AS exemplo, count(DISTINCT i.audio_id) AS itens, "
            f"count(DISTINCT a.conversa_id) AS conversas, count(DISTINCT a.fonte_id) AS fontes, "
            f"group_concat(DISTINCT a.fonte_id) AS fontes_ids, min(a.ts_local) AS primeira, "
            f"max(a.ts_local) AS ultima, count(DISTINCT CASE WHEN {SERVICO} THEN i.audio_id END) AS de_servico "
            f"FROM identificadores i JOIN audios a ON a.id = i.audio_id LEFT JOIN conversas c ON c.id = a.conversa_id "
            f"WHERE {ativa()} AND {principal()} {where} GROUP BY i.tipo, i.valor_norm",
            params,
        )
    ]


def _completar(conn: sqlite3.Connection, linhas: list[dict]) -> list[dict]:
    decisoes = _decisoes(conn)
    lig = ligacoes(conn, [(r["tipo"], r["valor_norm"]) for r in linhas])
    for r in linhas:
        r["exibir"] = exibir(r["tipo"], r["valor_norm"])
        r["fontes_ids"] = sorted(int(x) for x in (r["fontes_ids"] or "").split(",") if x)
        r["so_servico"] = r.pop("de_servico") == r["itens"]
        d = decisoes.get((r["tipo"], r["valor_norm"]))
        r["decisao"] = d["decisao"] if d else None
        r["nota"] = d["nota"] if d else None
        todas = lig.get((r["tipo"], r["valor_norm"]), [])
        r["ligacoes"], r["ligacoes_total"] = todas[:LIMITE_LIGACOES], len(todas)
    return linhas


def listar(
    conn: sqlite3.Connection,
    *,
    tipos: list[str] | None = None,
    min_fontes: int = 1,
    min_conversas: int = 1,
    q: str | None = None,
    decisao: str | None = None,
    ligados: bool = False,
    servico: bool = False,
    limite: int = LIMITE_LISTA,
    so_itens: str | None = None,
    campos: tuple[str, ...] | None = None,
) -> dict:
    """Identificadores do caso, agrupados pelo valor normalizado. Ordem: mais aparelhos, mais conversas, mais itens
    (desempate pelo tipo e pelo valor). ``decisao``: confirmado | descartado | pendente. ``servico``: inclui os que só
    aparecem em mensagens de serviço (ocultos por padrão; ``ocultos_servico`` diz quantos). ``so_itens``: subselect de
    ids de ``audios`` (o Caso portátil conta só o que ficou no pacote). ``campos``: só os achados nestes campos
    (``texto``, ``transcricao``, ``midia``); sem a camada de transcrição o pacote conta só o ``texto``."""
    where, params = "", []
    if so_itens:
        where += f" AND i.audio_id IN ({so_itens})"
    if campos:
        where += f" AND i.campo IN ({','.join('?' * len(campos))})"
        params += list(campos)
    if tipos:
        where += f" AND i.tipo IN ({','.join('?' * len(tipos))})"
        params += tipos
    if q and q.strip():
        alvo = q.strip().lower()
        digitos = "".join(c for c in alvo if c.isdigit())
        where += " AND (lower(i.valor) LIKE ? OR i.valor_norm LIKE ?" + (" OR i.valor_norm LIKE ?)" if digitos else ")")
        params += [f"%{alvo}%", f"%{alvo}%"] + ([f"%{digitos}%"] if digitos else [])
    linhas = [
        r
        for r in _agregado(conn, where, tuple(params))
        if r["fontes"] >= min_fontes and r["conversas"] >= min_conversas
    ]
    ocultos = sum(1 for r in linhas if r["de_servico"] == r["itens"])
    if not servico:
        linhas = [r for r in linhas if r["de_servico"] != r["itens"]]
    contagem_tipos: dict[str, int] = defaultdict(int)
    if decisao:
        dec = _decisoes(conn)
        linhas = [
            r for r in linhas if (dec.get((r["tipo"], r["valor_norm"]), {}).get("decisao") or "pendente") == decisao
        ]
    linhas.sort(key=lambda r: (-r["fontes"], -r["conversas"], -r["itens"], TIPOS.index(r["tipo"]), r["valor_norm"]))
    if ligados:
        lig = ligacoes(conn, [(r["tipo"], r["valor_norm"]) for r in linhas])
        linhas = [r for r in linhas if lig.get((r["tipo"], r["valor_norm"]))]
    for r in linhas:
        contagem_tipos[r["tipo"]] += 1
    total = len(linhas)
    return {
        "total": total,
        "cortado": total > limite,
        "ocultos_servico": 0 if servico else ocultos,
        "por_tipo": {t: contagem_tipos[t] for t in TIPOS if contagem_tipos[t]},
        "identificadores": _completar(conn, linhas[:limite]),
        "situacao": situacao(conn),
    }


def do_item(conn: sqlite3.Connection, audio_id: int) -> dict:
    """Os identificadores do item (com onde mais aparecem) e os outros itens do caso que citam algum deles."""
    proprios = [
        dict(r)
        for r in conn.execute(
            "SELECT tipo, valor, valor_norm, campo, inicio, fim FROM identificadores WHERE audio_id = ? "
            "ORDER BY campo, inicio, tipo",
            (audio_id,),
        )
    ]
    chaves = list(dict.fromkeys((p["tipo"], p["valor_norm"]) for p in proprios))
    if not chaves:
        return {"identificadores": [], "itens": [], "marcas": {}, "cortado": False}
    cond = " OR ".join("(i.tipo = ? AND i.valor_norm = ?)" for _ in chaves)
    params = tuple(x for c in chaves for x in c)
    agregados = {(r["tipo"], r["valor_norm"]): r for r in _completar(conn, _agregado(conn, f"AND ({cond})", params))}
    for p in proprios:
        a = agregados.get((p["tipo"], p["valor_norm"]))
        p.update(
            exibir=exibir(p["tipo"], p["valor_norm"]),
            itens=a["itens"] if a else 1,
            conversas=a["conversas"] if a else 1,
            fontes=a["fontes"] if a else 1,
            decisao=a["decisao"] if a else None,
            ligacoes=a["ligacoes"] if a else [],
        )
    outros: dict[int, list[str]] = defaultdict(list)
    for aid, tipo, vn in conn.execute(
        f"SELECT DISTINCT i.audio_id, i.tipo, i.valor_norm FROM identificadores i JOIN audios a ON a.id = i.audio_id "
        f"WHERE ({cond}) AND i.audio_id != ? AND {ativa()} AND {principal()} ORDER BY a.ts_epoch, a.id",
        (*params, audio_id),
    ):
        marca = f"{ROTULOS[tipo]} {exibir(tipo, vn)}"
        if marca not in outros[aid]:
            outros[aid].append(marca)
    ids = list(outros)
    return {
        "identificadores": proprios,
        "itens": ids[:LIMITE_ITENS_DO_ITEM],
        "marcas": {i: " · ".join(outros[i]) for i in ids[:LIMITE_ITENS_DO_ITEM]},
        "cortado": len(ids) > LIMITE_ITENS_DO_ITEM,
    }


# ─── Decisão do analista ──────────────────────────────────────────────────────


def decidir(
    conn: sqlite3.Connection, tipo: str, valor_norm: str, decisao: str | None, nota: str | None, login: str
) -> None:
    """Confirma ou descarta o identificador (``None``: volta a pendente)."""
    if tipo not in TIPOS:
        raise ValueError(f"Tipo de identificador inválido: {tipo}")
    if decisao is None:
        conn.execute("DELETE FROM identificadores_decisoes WHERE tipo = ? AND valor_norm = ?", (tipo, valor_norm))
    else:
        if decisao not in DECISOES:
            raise ValueError(f"Decisão inválida: {decisao}")
        conn.execute(
            "INSERT INTO identificadores_decisoes(tipo, valor_norm, decisao, nota, decidido_por, decidido_em) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(tipo, valor_norm) DO UPDATE SET decisao = excluded.decisao, "
            "nota = excluded.nota, decidido_por = excluded.decidido_por, decidido_em = excluded.decidido_em",
            (tipo, valor_norm, decisao, (nota or "").strip() or None, login, now_iso()),
        )
    conn.commit()


ITENS_NO_RELATORIO = 10  # itens de cada identificador que vão ao Anexo I (os primeiros no tempo)


def confirmados(conn: sqlite3.Connection, conversas: list[int] | None = None) -> list[dict]:
    """Os identificadores confirmados pelo analista, com contagens, ligações e os primeiros itens que os citam (para
    o relatório). ``conversas``: só o que aparece nelas (o recorte do relatório)."""
    dec = {k for k, d in _decisoes(conn).items() if d["decisao"] == "confirmado"}
    if not dec:
        return []
    where, params = "", ()
    if conversas:
        where, params = f"AND a.conversa_id IN ({','.join('?' * len(conversas))})", tuple(conversas)
    linhas = [r for r in _agregado(conn, where, params) if (r["tipo"], r["valor_norm"]) in dec]
    linhas.sort(key=lambda r: (TIPOS.index(r["tipo"]), -r["fontes"], -r["conversas"], r["valor_norm"]))
    for r in linhas:
        r["itens_ids"] = [
            x[0]
            for x in conn.execute(
                f"SELECT DISTINCT i.audio_id FROM identificadores i JOIN audios a ON a.id = i.audio_id "
                f"WHERE i.tipo = ? AND i.valor_norm = ? AND {ativa()} AND {principal()} {where} "
                f"ORDER BY a.ts_epoch, a.id LIMIT ?",
                (r["tipo"], r["valor_norm"], *params, ITENS_NO_RELATORIO),
            )
        ]
    return _completar(conn, linhas)
