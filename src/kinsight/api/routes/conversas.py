from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from kinsight import colecoes as col
from kinsight import entidades as ent
from kinsight import fontes_ativas, pix, stats
from kinsight import membros as mb
from kinsight import vozes as vz
from kinsight.api.deps import Audit, CasoAtual, Cfg, CfgCaso, Conn, PodeEditar, User, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.conversas import (
    BuscaConversas,
    Colecao,
    ColecaoDetalhe,
    Conversa,
    ConversaDetalhe,
    Meta,
    NomesUsados,
    Participante,
)
from kinsight.api.respostas.vozes import VozesConversa
from kinsight.api.routes.audios import CAMPOS_LISTA, com_anexos, formatar
from kinsight.busca import analisar
from kinsight.cache_banco import CacheBanco
from kinsight.export.leitor import consulta as lt
from kinsight.ingest.paths import format_phone
from kinsight.ingest.sobreposicao import telefone_da_conta
from kinsight.query import (
    APPS_ACERVO,
    BASE_FROM,
    MIDIA_AUSENTE,
    SQL_COMPARTILHADO,
    SQL_CONTEUDO,
    SQL_GOOGLE_FOTOS,
    SQL_MIDIA_AUSENTE,
    SQL_TRANSCRICAO_MANUAL,
    ativa,
    conteudo_do_acervo,
    principal,
    sql_dialogo,
)

router = APIRouter(prefix="/api", tags=["conversas"])

# Nome da conversa segundo a fonte: o do grupo/conversa ou o do número (agenda, contatos, perfil — kinsight.nomes).
_NOME = """coalesce(c.nome, nfc.nome_fonte) AS nome_fonte,
    CASE WHEN c.nome IS NOT NULL THEN 'conversa' ELSE nfc.origem_nome END AS nome_origem,
    nfc.alternativas AS nome_alternativas, ct.nome AS conta_nome"""


class Rotulo(BaseModel):
    rotulo: str | None = Field(default=None, max_length=120)
    notas: str | None = Field(default=None, max_length=20000)


def _conversa_publica(r) -> dict:
    d = dict(r)
    if "nome_alternativas" in d:
        d["nome_alternativas"] = json.loads(d["nome_alternativas"]) if d["nome_alternativas"] else []
    d["telefone"] = format_phone(d.get("numero"))
    d["conta_telefone"] = format_phone(d.get("conta_numero"))
    return d


def _ordenar(d: dict[str, int]) -> dict[str, int]:
    return dict(sorted(d.items(), key=lambda kv: (-kv[1], kv[0])))


def _por_grupo(conn, conta: str) -> dict[str, dict[str, int]]:
    """Itens por conteúdo (conversa, e-mail, …), por tipo de conversa, os de acervo por conteúdo, por tipo de item e
    por situação da transcrição, numa varredura só.

    Cada contagem era uma consulta que varria ``audios`` inteira, e o /meta abre toda página. Os agrupamentos são
    poucos, então um ``GROUP BY`` pelas colunas e a soma em Python dão o mesmo resultado com uma leitura só. O acervo é
    contado pelo ``conversas.app`` (não pelo ``SQL_CONTEUDO``): o backup do WhatsApp tem conversa tipo "arquivos" e não
    é acervo."""
    out: dict[str, dict] = {k: {} for k in ("conteudos", "tipos_conversa", "acervos", "tipos_item", "status")}

    def somar(grupo: str, chave, n: int) -> None:
        out[grupo][chave] = out[grupo].get(chave, 0) + n

    for cont, ctipo, capp, sem_conversa, tipo, status, n in conn.execute(
        f"SELECT {SQL_CONTEUDO}, c.tipo, c.app, c.id IS NULL, a.tipo, a.status_transcricao, count(*) FROM audios a "
        f"LEFT JOIN conversas c ON c.id = a.conversa_id WHERE {conta} GROUP BY 1, 2, 3, 4, 5, 6"
    ):
        somar("conteudos", cont, n)
        somar("tipos_item", tipo, n)
        if status is not None:
            somar("status", status, n)
        if sem_conversa:  # sem conversa o item não tem tipo de conversa nem é acervo
            continue
        somar("tipos_conversa", ctipo, n)
        if capp in APPS_ACERVO:
            somar("acervos", APPS_ACERVO[capp], n)
    return {k: _ordenar(v) for k, v in out.items()}


def _contas_e_periodo(conn) -> tuple[list[dict], tuple[str | None, str | None]]:
    """Contas (com itens e fontes) e o período do caso, de um agrupamento só, que sai inteiro de um índice."""
    por_conta: dict[int | None, dict] = {}
    de, ate = [], []
    for conta_id, fonte_id, n, inicio, fim in conn.execute(
        f"SELECT a.conta_id, a.fonte_id, coalesce(sum({principal()}), 0), min(substr(a.ts_local,1,10)), "
        f"max(substr(a.ts_local,1,10)) FROM audios a WHERE {ativa()} GROUP BY 1, 2"
    ):
        conta = por_conta.setdefault(conta_id, {"n": 0, "fontes": set()})
        conta["n"] += n
        if fonte_id is not None:
            conta["fontes"].add(fonte_id)
        if inicio is not None:
            de.append(inicio)
            ate.append(fim)
    # entram as contas com item em fonte ativa e as que não têm item nenhum
    com_item = {r[0] for r in conn.execute("SELECT id FROM contas WHERE id IN (SELECT conta_id FROM audios)")}
    contas = [
        dict(r)
        | {
            "n": por_conta.get(r["id"], {}).get("n", 0),
            # fontes: os aparelhos em que a conta aparece (para dizer de qual celular ela é quando há vários)
            "fontes": sorted(por_conta.get(r["id"], {}).get("fontes", ())),
            "telefone": format_phone(r["numero"]),
        }
        for r in conn.execute("SELECT * FROM contas ORDER BY id")
        if r["id"] in por_conta or r["id"] not in com_item
    ]
    return contas, (min(de, default=None), max(ate, default=None))


def _contagens(conn) -> dict:
    """A parte do /meta que só depende do banco do caso."""
    contas, periodo = _contas_e_periodo(conn)
    tags = [r[0] for r in conn.execute("SELECT DISTINCT tag FROM audio_tags ORDER BY tag")]
    # Só as fontes ativas: as que estão fora do caso não entram nos números nem nos filtros (vão em "fora").
    nomes = fontes_ativas.rotulos(conn)
    todas = [
        dict(r) | {"rotulo_curto": nomes[r["id"]]["curto"], "rotulo_detalhe": nomes[r["id"]]["detalhe"]}
        for r in conn.execute("SELECT id, tipo, rotulo, caminho, itens, fora_em FROM fontes ORDER BY id")
    ]
    # Os números dos filtros contam como a lista: a mensagem que várias fontes têm vale uma vez.
    conta = f"{ativa()} AND {principal()}"
    g = _por_grupo(conn, conta)
    condicoes = {
        "total": "1",
        "midia_ausente": SQL_MIDIA_AUSENTE,
        "apagados": "(a.deleted = 1 OR a.carved = 1)",
        "transcricoes_manuais": SQL_TRANSCRICAO_MANUAL,
        "so_miniatura": "a.estado_origem = 'so_miniatura'",
        "arquivos_compartilhados": None,
        "emails_gmail": "a.app = 'email' AND a.origem = 'google'",
        "atividades_google": "a.app = 'google_atividade'",
        "fotos_google": SQL_GOOGLE_FOTOS,
        "com_midia": None,
    }
    colunas = ", ".join(f"count(CASE WHEN {w} THEN 1 END) AS {k}" for k, w in condicoes.items() if w)
    n = dict(conn.execute(f"SELECT {colunas} FROM audios a WHERE {conta}").fetchone())
    # à parte: cada uma tem o seu índice parcial, que só vale com a condição no WHERE
    for k, w in (("arquivos_compartilhados", SQL_COMPARTILHADO), ("com_midia", "a.midia IS NOT NULL")):
        n[k] = conn.execute(f"SELECT count(*) FROM audios a WHERE {w} AND {conta}").fetchone()[0]
    n = {k: n[k] for k in condicoes}
    ausente = n.pop("midia_ausente")
    # As que só aparecem quando existem no caso
    opcionais = ("arquivos_compartilhados", "emails_gmail", "atividades_google", "fotos_google")
    return {
        "contas": contas,
        "tags": tags,
        "periodo": {"de": periodo[0], "ate": periodo[1]},
        "fontes": [f for f in todas if not f["fora_em"]],
        "fontes_fora": [f for f in todas if f["fora_em"]],
        "tipos_item": g["tipos_item"] | ({MIDIA_AUSENTE: ausente} if ausente else {}),
        # Natureza do conteúdo (conversa, e-mail, …): só o que existe no caso vira opção
        "conteudos": g["conteudos"],
        # Itens de acervo por conteúdo, contados pela CONVERSA: é o que o bloco "Também no caso" mostra.
        "acervos": g["acervos"],
        # Quantos itens por tipo de conversa e por situação da transcrição (só o que existe vira opção no filtro)
        "tipos_conversa": g["tipos_conversa"],
        "status": g["status"],
        **{k: v for k, v in n.items() if v or k not in opcionais},
        "voz_remetente": dict(
            conn.execute(
                "SELECT CASE confere_remetente WHEN 1 THEN 'confere' ELSE 'diverge' END, count(*) FROM voz_audios v "
                f"JOIN audios a ON a.id = v.audio_id WHERE confere_remetente IS NOT NULL AND {conta} GROUP BY 1"
            ).fetchall()
        ),
    }


_cache_meta = CacheBanco()


@router.get("/meta", **contrato(Meta))
def meta(conn: Conn, cc: CfgCaso, cfg: Cfg, caso: CasoAtual, _u: User) -> dict:
    # A interface só começa a busca no modo Híbrida onde há vetores do modelo configurado (com os de outro modelo a
    # busca responderia "sem índice"). Só pergunta se existe, pelo índice (modelo, audio_id): o /meta abre toda página.
    emb = cfg.llm.embeddings
    busca_significado = bool(
        emb and conn.execute("SELECT 1 FROM emb_trechos WHERE modelo = ? LIMIT 1", (emb.modelo,)).fetchone()
    )
    return {
        "busca_significado": busca_significado,
        "caso": cc.nome,
        "slug": caso.slug,
        "timezone": cc.timezone,
    } | _cache_meta.guardado(conn, (), _contagens)


@router.get("/conversas", **contrato(list[Conversa]))
def listar_conversas(
    conn: Conn,
    _u: User,
    conta: int | None = None,
    tipo: str | None = None,
    fonte: str | None = Query(default=None, max_length=500, description="IDs de fontes separados por vírgula"),
) -> list[dict]:
    """``fonte``: só as conversas com itens desses aparelhos (um ou vários), contando só os itens deles."""
    w, p = [sql_dialogo("c")], []  # e-mail e acervos têm página própria: ver query.sql_dialogo
    fontes = sorted({int(x) for x in (fonte or "").split(",") if x.strip().isdigit()})
    # o parâmetro da fonte vai no JOIN, antes dos do WHERE; o "+" impede o SQLite de usar o índice da fonte (percorria
    # todos os itens do aparelho para cada conversa: dezenas de segundos) e o faz seguir pelo da conversa
    juncao, pj = (f"AND +a.fonte_id IN ({','.join('?' * len(fontes))})", fontes) if fontes else (f"AND {ativa()}", [])
    if conta:
        w.append("c.conta_id = ?")
        p.append(conta)
    if tipo:
        w.append("c.tipo = ?")
        p.append(tipo)
    rows = conn.execute(
        f"""
        SELECT c.id, c.jid, c.tipo, c.numero, c.uf, c.rotulo, c.notas, c.conta_id, c.app,
               ct.numero AS conta_numero, ct.rotulo AS conta_rotulo, {_NOME},
               count(a.id) AS n, coalesce(sum(a.duracao),0) AS seg, min(a.ts_local) AS inicio,
               max(a.ts_local) AS fim, max(a.sessao) AS sessoes,
               (SELECT count(*) FROM revisoes r JOIN audios a2 ON a2.id = r.audio_id
                 WHERE a2.conversa_id = c.id AND r.relevancia >= 2 AND {ativa("a2.fonte_id")}) AS relevantes
        FROM conversas c LEFT JOIN contas ct ON ct.id = c.conta_id
        LEFT JOIN audios a ON a.conversa_id = c.id {juncao}
        LEFT JOIN nomes_fonte nfc ON nfc.chave = c.numero
        WHERE {" AND ".join(w)} GROUP BY c.id
        HAVING n > 0 {"" if fontes else "OR NOT EXISTS (SELECT 1 FROM audios x WHERE x.conversa_id = c.id)"}
        ORDER BY n DESC
    """,
        pj + p,
    ).fetchall()
    return [_conversa_publica(r) for r in rows]


@router.get("/conversas/busca", **contrato(BuscaConversas))
def buscar_conversas(conn: Conn, _u: User, q: str = Query(default="", max_length=200)) -> dict:
    """A busca da lista lateral pelo CONTEÚDO (a mesma gramática do Explorador e do leitor: aspas, OU, NÃO/-termo, sem
    acento). Devolve, por conversa, o melhor acerto com o trecho e a contagem; os nomes a tela filtra sozinha. Fica
    antes de ``/conversas/{conversa_id}``."""
    return {
        "achados": {str(k): v for k, v in lt.buscar(conn, q, so_dialogos=True).items()} if q.strip() else {},
        "ignorados": analisar(q).ignorados,
    }


@router.get("/conversas/{conversa_id}", **contrato(ConversaDetalhe))
def conversa(conversa_id: int, conn: Conn, _u: User, juntos: bool = False, duplicatas: bool = False) -> dict:
    """A conversa com os seus itens. ``juntos``: também os itens das conversas ligadas (a mesma conversa vista
    de outro aparelho), cada mensagem uma vez. ``duplicatas``: mostra também as cópias que outra fonte registrou
    da mesma mensagem (por padrão, cada mensagem aparece uma vez)."""
    c = conn.execute(
        f"""
        SELECT c.*, ct.numero AS conta_numero, ct.rotulo AS conta_rotulo, {_NOME} FROM conversas c
        LEFT JOIN contas ct ON ct.id = c.conta_id LEFT JOIN nomes_fonte nfc ON nfc.chave = c.numero
        WHERE c.id = ?""",
        (conversa_id,),
    ).fetchone()
    if c is None:
        raise HTTPException(404, "Conversa não encontrada.")
    dialogo = _dialogo(conn, c)
    ids = [d["id"] for d in dialogo] if juntos and dialogo else [conversa_id]
    marcas = ",".join("?" * len(ids))
    # Só os itens das fontes ativas; a conversa que só existe numa fonte fora do caso abre com os itens dela, avisando.
    fora_do_caso = not conn.execute(
        f"SELECT 1 FROM audios a WHERE a.conversa_id IN ({marcas}) AND {ativa()} LIMIT 1", ids
    ).fetchone() and bool(conn.execute(f"SELECT 1 FROM audios WHERE conversa_id IN ({marcas}) LIMIT 1", ids).fetchone())
    so_ativas = "" if fora_do_caso else f" AND {ativa()}"
    # Cada mensagem uma vez: esconde a duplicata cuja principal também está nas conversas mostradas.
    sem_dup = (
        ""
        if duplicatas
        else (
            f" AND (a.duplicata_de IS NULL OR NOT EXISTS (SELECT 1 FROM audios dp "
            f"WHERE dp.id = a.duplicata_de AND dp.conversa_id IN ({marcas})))"
        )
    )
    audios = conn.execute(
        f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.conversa_id IN ({marcas}){sem_dup}{so_ativas} "
        f"ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id",
        ids + ([] if duplicatas else ids),
    ).fetchall()
    # Mesma pessoa vista a partir da outra conta (conversa espelho).
    espelho = None
    if c["numero"]:
        espelho = [
            dict(r)
            for r in conn.execute(
                """
            SELECT c2.id, ct2.numero AS conta_numero FROM conversas c2 JOIN contas ct2 ON ct2.id = c2.conta_id
            WHERE c2.numero = ? AND c2.id != ?""",
                (c["numero"], conversa_id),
            )
        ]
    ocultas = (
        0
        if duplicatas
        else conn.execute(
            f"SELECT count(*) FROM audios a WHERE a.conversa_id IN ({marcas}) AND a.duplicata_de IN "
            f"(SELECT id FROM audios WHERE conversa_id IN ({marcas})){so_ativas}",
            ids + ids,
        ).fetchone()[0]
    )
    itens = [formatar(r) for r in audios]
    if len(ids) > 1:
        _do_ponto_de_vista(itens, c)
    return {
        **_conversa_publica(c),
        "audios": com_anexos(conn, itens),
        "dialogo": dialogo,
        "juntos": len(ids) > 1,
        "duplicatas_ocultas": ocultas,
        "fora_do_caso": fora_do_caso,
        "acervo": conteudo_do_acervo(c["app"]),
        "mesmo_numero_em": espelho,
        "compartilhados": _compartilhados(conn, c),
        "membros": mb.da_conversa(conn, ids) if c["tipo"] == "grupo" else [],
    }


def _do_ponto_de_vista(itens: list[dict], c) -> None:
    """Itens das conversas ligadas vistos do titular desta: "enviada" é a que ele mandou (pelo remetente)."""
    from kinsight.ingest.sobreposicao import chave_telefone, telefone_da_conta
    from kinsight.ingest.ufdr import telefone_do_id

    eu = chave_telefone(telefone_da_conta(c["conta_numero"]))
    for i in itens:
        if i["conversa_id"] == c["id"] or not eu:
            continue
        rem = chave_telefone(telefone_do_id(i.get("remetente")))
        if rem:
            i["de_titular"] = int(rem == eu)
        elif i.get("de_titular") == 1:
            i["de_titular"] = 0  # enviada pelo titular do outro aparelho


def _dialogo(conn, c) -> list[dict]:
    """As conversas ligadas a esta (ela inclusive), com a conta, as fontes e os itens de cada uma."""
    if c["dialogo_id"] is None:
        return []
    out = []
    for r in conn.execute(
        f"""
            SELECT c2.id, c2.jid, c2.tipo, coalesce(c2.rotulo, c2.nome) AS nome, ct.numero AS conta_numero,
                   coalesce(ct.rotulo, ct.nome) AS conta_nome, count(a.id) AS itens,
                   sum(a.duplicata_de IS NOT NULL) AS duplicatas, group_concat(DISTINCT a.fonte_id) AS fontes
            FROM conversas c2 LEFT JOIN contas ct ON ct.id = c2.conta_id
            LEFT JOIN audios a ON a.conversa_id = c2.id AND {ativa()}
            WHERE c2.dialogo_id = ? GROUP BY c2.id ORDER BY c2.id""",
        (c["dialogo_id"],),
    ):
        d = dict(r)
        d["conta_telefone"] = format_phone(telefone_da_conta(d["conta_numero"]))
        d["fontes"] = sorted(int(x) for x in str(d["fontes"]).split(",")) if d["fontes"] else []
        d["duplicatas"] = d["duplicatas"] or 0
        out.append(d)
    return out


@router.get("/colecoes", **contrato(list[Colecao]))
def listar_colecoes(conn: Conn, _u: User) -> list[dict]:
    """Todos os vídeos, todas as fotos e todos os documentos do aparelho (coleções virtuais; ver kinsight.colecoes)."""
    return col.listar(conn)


@router.get("/colecoes/{chave}", **contrato(ColecaoDetalhe))
def colecao(chave: str, conn: Conn, _u: User) -> dict:
    try:
        cab = col.cabecalho(conn, chave)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    itens = [formatar(r) for r in col.itens(conn, chave, CAMPOS_LISTA, BASE_FROM)]
    col.copias(itens)
    for i in itens:
        i.pop("colecao_sha")
    return {**cab, "audios": com_anexos(conn, itens)}


@router.get("/conversas/{conversa_id}/vozes", **contrato(VozesConversa))
def vozes_da_conversa(conversa_id: int, conn: Conn, _u: User) -> dict:
    """Falante provável de cada áudio pela voz (pista, não perícia de locutor) e o resumo por voz."""
    c = conn.execute(
        """SELECT c.*, ct.numero AS conta_numero FROM conversas c LEFT JOIN contas ct
                        ON ct.id = c.conta_id WHERE c.id = ?""",
        (conversa_id,),
    ).fetchone()
    if c is None:
        raise HTTPException(404, "Conversa não encontrada.")
    encaminhados = {a for g in _compartilhados(conn, c) if g["relacao"] == "encaminhamento" for a in g["audio_ids"]}
    return vz.na_conversa(conn, conversa_id, encaminhados)


def _compartilhados(conn, c) -> list[dict]:
    """Outras conversas que têm arquivos idênticos (sha256) aos desta, com os áudios desta envolvidos.

    ``relacao``: ``exportacao`` (conversa exportada pelo WhatsApp que é cópia da outra), ``espelho``
    (a mesma conversa vista do outro aparelho: mesmo interlocutor em outra conta, ou as duas contas
    apreendidas falando entre si) ou ``encaminhamento`` (o arquivo circulou para outra pessoa — o
    que não indica contato direto entre os interlocutores). Uma exportação é tratada como a conversa
    de que é cópia (``via_exportacao``), para não esconder encaminhamentos que ela contenha."""
    rows = conn.execute(
        f"""
        SELECT a1.id AS audio_id, c2.id, c2.jid, c2.tipo, c2.numero, c2.rotulo,
               ct2.numero AS conta_numero, ct2.rotulo AS conta_rotulo
        FROM audios a1 JOIN audios a2 ON a2.sha256 = a1.sha256 AND a2.conversa_id != a1.conversa_id
        JOIN conversas c2 ON c2.id = a2.conversa_id LEFT JOIN contas ct2 ON ct2.id = c2.conta_id
        WHERE a1.conversa_id = ? AND a1.n_ocorrencias > 1 AND {ativa("a1.fonte_id")} AND {ativa("a2.fonte_id")}
    """,
        (c["id"],),
    ).fetchall()
    if not rows:
        return []
    eu = _lado(conn, c)
    grupos: dict[int, dict] = {}
    for r in rows:
        g = grupos.get(r["id"])
        if g is None:
            g = grupos[r["id"]] = _conversa_publica(r)
            del g["audio_id"]
            outro = _lado(conn, r)
            if eu["id"] == outro["id"]:
                g["relacao"] = "exportacao"
            else:
                espelho = bool(outro["numero"]) and (
                    outro["numero"] == eu["numero"]
                    or (outro["numero"] == eu["conta_numero"] and outro["conta_numero"] == eu["numero"])
                )
                g["relacao"] = "espelho" if espelho else "encaminhamento"
            g["via_exportacao"] = g["relacao"] != "exportacao" and "export" in (r["tipo"], c["tipo"])
            g["audio_ids"] = set()
        g["audio_ids"].add(r["audio_id"])
    out = [g | {"audio_ids": sorted(g["audio_ids"]), "n": len(g["audio_ids"])} for g in grupos.values()]
    ordem = {"exportacao": 0, "espelho": 1, "encaminhamento": 2}
    return sorted(out, key=lambda g: (ordem[g["relacao"]], -g["n"]))


def _lado(conn, c) -> dict:
    """A conversa "de fato" por trás de ``c``: para uma exportação, a conversa de que ela é cópia
    (a que tem a maioria dos seus arquivos); nos demais casos, a própria."""
    base = {"id": c["id"], "numero": c["numero"], "conta_numero": c["conta_numero"]}
    if c["tipo"] != "export":
        return base
    r = conn.execute(
        """
        SELECT c2.id, c2.numero, ct2.numero AS conta_numero, count(DISTINCT a1.sha256) AS n,
               (SELECT count(DISTINCT sha256) FROM audios WHERE conversa_id = ?) AS total
        FROM audios a1 JOIN audios a2 ON a2.sha256 = a1.sha256 AND a2.conversa_id != a1.conversa_id
        JOIN conversas c2 ON c2.id = a2.conversa_id LEFT JOIN contas ct2 ON ct2.id = c2.conta_id
        WHERE a1.conversa_id = ? AND a1.n_ocorrencias > 1 AND c2.tipo != 'export'
        GROUP BY c2.id ORDER BY n DESC LIMIT 1
    """,
        (c["id"], c["id"]),
    ).fetchone()
    if r is None or r["n"] * 2 < r["total"]:
        return base
    return {"id": r["id"], "numero": r["numero"], "conta_numero": r["conta_numero"]}


@router.patch("/conversas/{conversa_id}", **contrato(Ok))
def rotular_conversa(conversa_id: int, body: Rotulo, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    campos = body.model_dump(exclude_unset=True)
    if campos:
        sets = ", ".join(f"{k} = ?" for k in campos)
        conn.execute(f"UPDATE conversas SET {sets} WHERE id = ?", [*campos.values(), conversa_id])
        if campos.get("rotulo"):
            numero = conn.execute("SELECT numero FROM conversas WHERE id = ?", (conversa_id,)).fetchone()
            if numero and numero[0]:
                ent.nomear_genericos(conn, usuario=u["login"], numero=numero[0])
        conn.commit()
        auditar("rotular_conversa", str(conversa_id), body.model_dump_json(exclude_unset=True))
    return {"ok": True}


@router.patch("/contas/{conta_id}", **contrato(Ok))
def rotular_conta(conta_id: int, body: Rotulo, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    campos = body.model_dump(exclude_unset=True)
    if campos:
        sets = ", ".join(f"{k} = ?" for k in campos)
        conn.execute(f"UPDATE contas SET {sets} WHERE id = ?", [*campos.values(), conta_id])
        if campos.get("rotulo"):
            numero = conn.execute("SELECT numero FROM contas WHERE id = ?", (conta_id,)).fetchone()
            if numero and numero[0]:
                ent.nomear_genericos(conn, usuario=u["login"], numero=numero[0])
        conn.commit()
        auditar("rotular_conta", str(conta_id), body.model_dump_json(exclude_unset=True))
    return {"ok": True}


@router.get("/participantes", **contrato(list[Participante]))
def participantes(conn: Conn, _u: User) -> list[dict]:
    ps = stats.participantes(conn)
    pix.anexar_participantes(conn, ps)
    return ps


class LoteNomes(BaseModel):
    numeros: list[str] = Field(min_length=1, max_length=50000)  # a agenda de um aparelho passa fácil de 5 mil
    pessoas: bool = True


@router.post("/participantes/usar-nomes", **contrato(NomesUsados))
def usar_nomes(body: LoteNomes, request: Request, conn: Conn, u=PodeEditar) -> dict:
    """Rótulo = nome informado pela fonte (agenda, contatos, perfil) nos números escolhidos."""
    from kinsight import nomes

    return nomes.usar_em_lote(conn, body.numeros, usuario=u["login"], pessoas=body.pessoas, ip=client_ip(request))


@router.patch("/participantes/{numero}", **contrato(Ok))
def rotular_participante(numero: str, body: Rotulo, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    """Aplica o rótulo ao número em todas as contas (e à conta, se for dono de backup)."""
    if body.rotulo is not None or "rotulo" in body.model_fields_set:
        conn.execute("UPDATE conversas SET rotulo = ? WHERE numero = ?", (body.rotulo, numero))
        conn.execute("UPDATE contas SET rotulo = ? WHERE numero = ?", (body.rotulo, numero))
        if body.rotulo:
            ent.nomear_genericos(conn, usuario=u["login"], numero=numero)
    if body.notas is not None:
        conn.execute("UPDATE contas SET notas = ? WHERE numero = ?", (body.notas, numero))
    conn.commit()
    auditar("rotular_participante", numero, body.model_dump_json(exclude_unset=True))
    return {"ok": True}
