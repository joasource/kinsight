from __future__ import annotations

import json
from dataclasses import replace
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from kinsight import llm_ajustes, marcadores, midia
from kinsight.anexos_io import referencia, tem_arquivo_sql
from kinsight.api.deps import Audit, Cfg, CfgCaso, Conn, Filt, PodeEditar, User
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.itens import (
    AcertosCortados,
    AudioDetalhe,
    Contados,
    IdsItens,
    PaginaItens,
    Parecidos,
    PosicaoItem,
    TagsSalvas,
    Triado,
)
from kinsight.api.routes import audios_contagens as contagens
from kinsight.api.routes.anexos import _fatia
from kinsight.db import now_iso
from kinsight.ingest import conteudo_vazio
from kinsight.ingest.paths import format_phone
from kinsight.midia.corte import acertos_cortados, cortar
from kinsight.query import BASE_FROM, FONTES_FORA, ORDENACOES, SQL_TRANSCRICAO_MANUAL, ativa, fts_query
from kinsight.rostos import filtro as filtro_rostos

router = APIRouter(prefix="/api/audios", tags=["audios"])

LIMITE_RESPOSTAS = 200  # respostas a uma mesma mensagem no detalhe (grupo grande pode ter muitas)

MIME = {
    "opus": "audio/ogg",
    "ogg": "audio/ogg",
    "m4a": "audio/mp4",
    "mp3": "audio/mpeg",
    "aac": "audio/aac",
    "wav": "audio/wav",
}

CAMPOS_LISTA = f"""
    a.id, a.iped_id, a.app, a.ts_local, a.ts_fonte, a.duracao, a.transcricao, a.confianca, a.status_transcricao,
    {SQL_TRANSCRICAO_MANUAL} AS transcricao_manual,
    a.n_ocorrencias, a.sessao, a.origem, a.fonte_id, a.conversa_id, a.conta_id,
    {tem_arquivo_sql("a", "audios")} AS tem_arquivo, a.hash_ok, c.jid, c.tipo AS conversa_tipo,
    c.numero AS conversa_numero, c.rotulo AS conversa_rotulo,
    ct.numero AS conta_numero, ct.rotulo AS conta_rotulo, ct.nome AS conta_nome,
    coalesce(c.nome, nfc.nome_fonte) AS conversa_nome, CASE WHEN c.nome IS NOT NULL THEN 'conversa'
    ELSE nfc.origem_nome END AS conversa_nome_origem, a.tipo AS item_tipo, a.remetente, a.de_titular,
    coalesce(nfr.nome_fonte, a.remetente_nome) AS remetente_nome, a.texto, a.encaminhada, a.resposta_id,
    coalesce(
        a.resposta_id IS NULL AND (a.resposta_uid IS NOT NULL OR a.detalhes LIKE '%"resposta_sem_alvo"%'), 0
    ) AS resposta_sem_alvo,
    a.status_msg, a.estado_origem, a.deleted, (a.midia IS NOT NULL) AS tem_midia,
    CASE WHEN a.tipo = 'ligacao' THEN a.detalhes END AS ligacao,
    r.relevancia, coalesce(r.verificado, 0) AS verificado,
    r.nota, (SELECT group_concat(tag, '|') FROM audio_tags t WHERE t.audio_id = a.id) AS tags,
    l.relevancia AS llm_relevancia, l.resumo AS llm_resumo, l.categorias AS llm_categorias,
    l.triagem AS llm_triagem, l.trechos_ok AS llm_trechos_ok,
    a.duplicata_de, a.duplicata_criterio, a.fonte_id IN {FONTES_FORA} AS fonte_fora,
    (SELECT group_concat(d.fonte_id) FROM audios d WHERE d.duplicata_de = a.id
       AND d.fonte_id NOT IN {FONTES_FORA}) AS tambem_fontes
"""


def formatar(row) -> dict:
    d = dict(row)
    d["tags"] = d["tags"].split("|") if d.get("tags") else []
    d["conversa_telefone"] = format_phone(d.get("conversa_numero"))
    d["conta_telefone"] = format_phone(d.get("conta_numero"))
    d["verificado"] = bool(d.get("verificado"))
    d["transcricao_manual"] = bool(d.get("transcricao_manual"))
    d["tem_arquivo"] = bool(d.get("tem_arquivo"))
    d["llm_categorias"] = json.loads(d["llm_categorias"]) if d.get("llm_categorias") else []
    d["encaminhada"] = bool(d.get("encaminhada"))
    d["deleted"] = bool(d.get("deleted"))
    d["tem_midia"] = bool(d.get("tem_midia"))
    d["resposta_sem_alvo"] = bool(d.get("resposta_sem_alvo"))
    d["ligacao"] = json.loads(d["ligacao"]) if d.get("ligacao") else None
    tf = d.get("tambem_fontes")
    d["tambem_fontes"] = sorted({int(x) for x in str(tf).split(",")}) if tf else []
    return d


def com_anexos(conn, itens: list[dict]) -> list[dict]:
    """Acrescenta a cada item a lista resumida dos seus anexos (imagem, vídeo, documento, link…)."""
    por_item: dict[int, list[dict]] = {i["id"]: [] for i in itens}
    for lote in (list(por_item)[k : k + 900] for k in range(0, len(por_item), 900)):
        for r in conn.execute(
            f"""
            SELECT id, audio_id, tipo, nome, mime, tamanho, url, hash_ok, {tem_arquivo_sql("anexos")} AS tem_arquivo
            FROM anexos WHERE audio_id IN ({",".join("?" * len(lote))}) ORDER BY audio_id, seq""",
            lote,
        ):
            d = dict(r)
            d["tem_arquivo"] = bool(d["tem_arquivo"])
            por_item[d.pop("audio_id")].append(d)
    todos = [x for xs in por_item.values() for x in xs if x["tipo"] in midia.TIPOS_ANEXO]
    ext = midia.extracoes_de(conn, [x["id"] for x in todos]) if todos else {}
    for x in todos:
        x["extracoes"] = ext.get(x["id"], [])
        for e in x["extracoes"]:
            e["texto"], total = cortar(e["texto"])
            if total:
                e["texto_total"] = total
    for i in itens:
        i["anexos"] = por_item[i["id"]]
    return itens


# "similaridade" (rostos) não é coluna: só vale com o filtro por rosto, e é ordenada aqui fora do SQL
Ordem = Annotated[str, Query(pattern="^(" + "|".join([*ORDENACOES, "similaridade"]) + ")$")]


def _ordem_sql(ordem: str, direcao: str) -> str:
    """ORDER BY da listagem (o mesmo em /ids e /posicao, para as posições baterem com a tabela)."""
    col, d = ORDENACOES.get(ordem, ORDENACOES["ts"]), direcao.upper()
    return f"{col} IS NULL, {col} {d}, a.id {d}"


def _por_semelhanca(conn, f, tz: str, ordem: str, direcao: str) -> list[int] | None:
    """Os itens do filtro na ordem da semelhança com os rostos (empate: o número do item); None nas outras ordens."""
    if ordem != "similaridade" or not (f.rostos or f.e_rostos):
        return None
    where, p = f.sql(tz)
    ids = [r[0] for r in conn.execute(f"SELECT a.id {BASE_FROM} WHERE {where}", p)]
    n = filtro_rostos.notas(conn, f.rostos, f.e_rostos)
    return sorted(ids, key=lambda i: (n.get(i, 0.0), i), reverse=direcao == "desc")


def _com_semelhanca(conn, f, itens: list[dict]) -> list[dict]:
    """Acrescenta a semelhança de cada item quando há filtro por rosto."""
    if (f.rostos or f.e_rostos) and itens:
        n = filtro_rostos.notas(conn, f.rostos, f.e_rostos, [i["id"] for i in itens])
        for i in itens:
            i["semelhanca_rosto"] = n.get(i["id"])
    return itens


def _linhas(conn, ids: list[int]) -> list[dict]:
    """Linhas da listagem dos itens dados, na ordem dada."""
    rows = {
        r["id"]: formatar(r)
        for r in conn.execute(
            f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.id IN (SELECT value FROM json_each(?))", (json.dumps(ids),)
        )
    }
    return [rows[i] for i in ids if i in rows]


@router.get("/acertos-cortados", **contrato(AcertosCortados))
def acertos_no_texto_cortado(conn: Conn, _u: User, q: str = Query(default="", max_length=200)) -> dict:
    """Itens cujo texto extraído foi cortado na tela e que casam com a busca (ver ``midia.corte``)."""
    return {"itens": acertos_cortados(conn, fts_query(q))}


@router.get("", **contrato(PaginaItens))
def listar(
    conn: Conn,
    cc: CfgCaso,
    cfg: Cfg,
    _u: User,
    f: Filt,
    ordem: Ordem = "ts",
    direcao: Literal["asc", "desc"] = "asc",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    modo: Annotated[
        Literal["exata", "semantica", "hibrida"],
        Query(description="Busca (q): exata = palavras; semantica = por significado; hibrida = as duas"),
    ] = "exata",
) -> dict:
    if f.q and f.q.strip() and modo != "exata":
        return _listar_por_significado(conn, cc, cfg, f, modo, offset, limit)
    if (ordenados := _por_semelhanca(conn, f, cc.timezone, ordem, direcao)) is not None:
        total, itens = len(ordenados), _linhas(conn, ordenados[offset : offset + limit])
    else:
        where, p = f.sql(cc.timezone)
        total = conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {where}", p).fetchone()[0]
        rows = conn.execute(
            f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE {where} ORDER BY {_ordem_sql(ordem, direcao)} LIMIT ? OFFSET ?",
            [*p, limit, offset],
        ).fetchall()
        itens = [formatar(r) for r in rows]
    return {"total": total, "offset": offset, "itens": com_anexos(conn, _com_semelhanca(conn, f, itens))}


@router.get("/ids", **contrato(IdsItens))
def listar_ids(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    modo: Literal["exata", "semantica", "hibrida"] = "exata",
    ordem: Ordem = "ts",
    direcao: Literal["asc", "desc"] = "asc",
) -> dict:
    """IDs de todos os itens do filtro, na ordem da listagem (selecionar todos, inclusive os ainda não carregados;
    Shift+clique num intervalo que passa por linhas não carregadas)."""
    if f.q and f.q.strip() and modo != "exata":
        raise HTTPException(400, "A busca por significado não forma uma seleção: use a busca exata.")
    if (ordenados := _por_semelhanca(conn, f, cc.timezone, ordem, direcao)) is not None:
        return {"ids": ordenados}
    where, p = f.sql(cc.timezone)
    sql = f"SELECT a.id {BASE_FROM} WHERE {where} ORDER BY {_ordem_sql(ordem, direcao)}"
    return {"ids": [r[0] for r in conn.execute(sql, p)]}


@router.get("/posicao", **contrato(PosicaoItem))
def posicao(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    id: Annotated[int, Query(ge=1, description="Item procurado")],
    modo: Literal["exata", "semantica", "hibrida"] = "exata",
    ordem: Ordem = "ts",
    direcao: Literal["asc", "desc"] = "asc",
) -> dict:
    """Posição (a partir de 0) do item na listagem com estes filtros e esta ordem, para a tabela rolar até ele sem
    carregar o que vem antes; null se ele não está no resultado ou na busca por significado (a ordem é a da
    proximidade, calculada na hora)."""
    if f.q and f.q.strip() and modo != "exata":
        return {"posicao": None, "total": None}
    if (ordenados := _por_semelhanca(conn, f, cc.timezone, ordem, direcao)) is not None:
        return {"posicao": ordenados.index(id) if id in ordenados else None, "total": len(ordenados)}
    where, p = f.sql(cc.timezone)
    r = conn.execute(
        f"SELECT pos, total FROM (SELECT a.id, ROW_NUMBER() OVER (ORDER BY {_ordem_sql(ordem, direcao)}) - 1 AS pos, "
        f"count(*) OVER () AS total {BASE_FROM} WHERE {where}) WHERE id = ?",
        [*p, id],
    ).fetchone()
    if r:
        return {"posicao": r[0], "total": r[1]}
    total = conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {where}", p).fetchone()[0]
    return {"posicao": None, "total": total}


def _cliente(cfg):
    from kinsight import semantica

    try:
        return semantica.ClienteEmbeddings(cfg.llm.embeddings, semantica.TEMPO_CONSULTA_S)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


def _com_acertos(conn, acertos: list) -> list[dict]:
    """Linhas da listagem na ordem dos acertos, com o bloco "busca" (similaridade e trecho)."""
    if not acertos:
        return []
    rows = {r["id"]: r for r in _linhas(conn, [a.audio_id for a in acertos])}
    return com_anexos(
        conn, [rows[a.audio_id] | {"busca": _busca(a, rows[a.audio_id])} for a in acertos if a.audio_id in rows]
    )


def _busca(a, row: dict) -> dict:
    """O bloco "busca"; sem trecho quando o achado caiu no que a IA leu da mídia (texto extraído, descrição), que
    não é o texto do item que a tela recorta."""
    b = a.publico()
    texto = (row.get("transcricao") or "").strip() or (row.get("texto") or "").strip()
    if b["inicio"] is not None and b["inicio"] >= len(texto):
        b["inicio"] = b["fim"] = None
    elif b["fim"] is not None:
        b["fim"] = min(b["fim"], len(texto))
    return b


def _listar_por_significado(conn, cc, cfg, f, modo, offset: int, limit: int) -> dict:
    from kinsight import semantica

    resto = replace(f, q=None)
    where, p = resto.sql(cc.timezone)
    permitidos = None if where == "1=1" else {r[0] for r in conn.execute(f"SELECT a.id {BASE_FROM} WHERE {where}", p)}
    cliente = _cliente(cfg)
    try:
        acertos = semantica.buscar(conn, cliente, f.q.strip(), modo, permitidos)
    except semantica.IndiceVazio as e:
        raise HTTPException(409, str(e)) from e
    except semantica.ErroEmbeddings as e:
        raise HTTPException(503, str(e)) from e
    finally:
        cliente.fechar()
    return {
        "total": len(acertos),
        "offset": offset,
        "modo": modo,
        "itens": _com_semelhanca(conn, f, _com_acertos(conn, acertos[offset : offset + limit])),
    }


# Contagens, linha do tempo e rotina (audios_contagens): aqui, antes das rotas com /{audio_id}.
router.include_router(contagens.router)


@router.get("/{audio_id}/parecidos", **contrato(Parecidos))
def listar_parecidos(
    audio_id: int, conn: Conn, cfg: Cfg, _u: User, limit: Annotated[int, Query(ge=1, le=100)] = 15
) -> dict:
    """Áudios de conteúdo mais próximo (exceto cópias do mesmo arquivo, que já aparecem como ocorrências)."""
    from kinsight import semantica

    a = conn.execute("SELECT sha256, tamanho FROM audios WHERE id = ?", (audio_id,)).fetchone()
    if a is None:
        raise HTTPException(404, "Áudio não encontrado.")
    copias = (
        {r[0] for r in conn.execute("SELECT id FROM audios WHERE sha256 = ?", (a[0],))}
        if a[0] and not conteudo_vazio(a[0], a[1])
        else {audio_id}
    )
    try:
        acertos = semantica.parecidos(conn, audio_id, cfg.llm.embeddings.modelo, limit, excluir=copias)
    except semantica.IndiceVazio as e:
        return {"indice": False, "mensagem": str(e), "itens": []}
    return {"indice": True, "itens": _com_acertos(conn, acertos)}


@router.get("/{audio_id}", **contrato(AudioDetalhe))
def detalhe(audio_id: int, conn: Conn, _u: User) -> dict:
    row = conn.execute(
        f"SELECT {CAMPOS_LISTA}, a.nome, a.ext, a.sha256, a.md5, a.tamanho, a.path, a.ts_utc, "
        f"a.regex_json, a.container, a.ts_epoch, a.msg_uid, a.decodificador, a.detalhes, "
        f"r.usuario AS revisado_por, "
        f"r.atualizado_em AS revisado_em {BASE_FROM} WHERE a.id = ?",
        (audio_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Áudio não encontrado.")
    d = com_anexos(conn, [formatar(row)])[0]
    # Hashes e caminho de cada anexo só no detalhe (o painel de informações da mídia aberta); nas listagens pesariam.
    sql = "SELECT id, sha256, md5, caminho_origem, vinculo FROM anexos WHERE audio_id = ?"
    extra = {r["id"]: r for r in conn.execute(sql, (audio_id,))}
    for n in d["anexos"]:
        r = extra[n["id"]]
        n.update(sha256=r["sha256"], md5=r["md5"], caminho=r["caminho_origem"], vinculo=r["vinculo"])
    d["regex"] = json.loads(d.pop("regex_json") or "{}")
    d["detalhes"] = json.loads(d["detalhes"]) if d.get("detalhes") else None
    d["ocorrencias"] = (
        [
            formatar(r)
            for r in conn.execute(
                f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.sha256 = ? AND a.id != ? ORDER BY a.ts_epoch",
                (d["sha256"], audio_id),
            )
        ]
        if d["sha256"] and not conteudo_vazio(d["sha256"], d["tamanho"])
        else []
    )
    ts = d["ts_epoch"] or 0
    antes = conn.execute(
        f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.conversa_id = ? AND (a.ts_epoch < ? OR "
        f"(a.ts_epoch = ? AND a.id < ?)) ORDER BY a.ts_epoch DESC, a.id DESC LIMIT 4",
        (d["conversa_id"], ts, ts, audio_id),
    ).fetchall()
    depois = conn.execute(
        f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.conversa_id = ? AND (a.ts_epoch > ? OR "
        f"(a.ts_epoch = ? AND a.id > ?)) ORDER BY a.ts_epoch, a.id LIMIT 4",
        (d["conversa_id"], ts, ts, audio_id),
    ).fetchall()
    d["contexto_antes"] = [formatar(r) for r in reversed(antes)]
    d["contexto_depois"] = [formatar(r) for r in depois]

    def lista(onde: str, ps: tuple) -> list[dict]:
        return [formatar(r) for r in conn.execute(f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE {onde}", ps)]

    d["resposta_a"] = next(iter(lista("a.id = ?", (d["resposta_id"],))), None) if d["resposta_id"] else None
    d["respondido_por"] = lista(
        f"a.resposta_id = ? AND {ativa()} ORDER BY a.ts_epoch, a.id LIMIT {LIMITE_RESPOSTAS}", (audio_id,)
    )
    # Mesma mensagem em outra fonte: a principal e todas as cópias dela (inclusive quando este item é a principal).
    raiz = d["duplicata_de"] or audio_id
    d["outras_fontes"] = lista(
        f"(a.id = ? OR a.duplicata_de = ?) AND a.id != ? AND {ativa()} ORDER BY a.fonte_id, a.id",
        (raiz, raiz, audio_id),
    )
    # Os relacionados vêm com os anexos, para a Análise abrir a mídia deles (menu dos relacionamentos).
    com_anexos(
        conn,
        [
            *d["ocorrencias"],
            *d["contexto_antes"],
            *d["contexto_depois"],
            *([d["resposta_a"]] if d["resposta_a"] else []),
            *d["respondido_por"],
            *d["outras_fontes"],
        ],
    )
    d["llm"] = resultado_llm(conn, audio_id)
    from kinsight.vozes import falante

    d["falante"] = falante(conn, audio_id)
    d["transcricao_versao"] = conn.execute(
        "SELECT transcricao_versao FROM audios WHERE id = ?", (audio_id,)
    ).fetchone()[0]
    return d


def resultado_llm(conn, audio_id: int) -> dict | None:
    r = conn.execute(
        """
        SELECT l.*, an.modelo, an.perfil, an.remoto, an.iniciado_em AS analise_em, an.prompt_versao
        FROM llm_itens l LEFT JOIN analises an ON an.id = l.analise_id WHERE l.audio_id = ?""",
        (audio_id,),
    ).fetchone()
    if r is None:
        return None
    d = dict(r)
    d["categorias"] = json.loads(d["categorias"] or "[]")
    d["trechos"] = json.loads(d["trechos"] or "[]")
    d["remoto"] = bool(d["remoto"])
    d["mencoes"] = [
        dict(m)
        for m in conn.execute(
            """
        SELECT m.tipo, m.valor, m.confere, e.id AS entidade_id, e.nome AS entidade_nome, e.alvo AS entidade_alvo
        FROM mencoes m JOIN audios a ON a.id = m.audio_id
        LEFT JOIN resolucoes r ON r.mencao_tipo = m.tipo AND r.mencao_norm = m.valor_norm AND r.estado = 'confirmado'
             AND (r.conversa_id = 0 OR r.conversa_id = a.conversa_id)
        LEFT JOIN entidades e ON e.id = r.entidade_id AND e.estado = 'ativa'
        WHERE m.audio_id = ? GROUP BY m.id ORDER BY m.id""",
            (audio_id,),
        )
    ]
    d["ajustes"] = llm_ajustes.listar(conn, audio_id)
    return d


@router.get("/{audio_id}/arquivo")
def arquivo(audio_id: int, request: Request, conn: Conn, auditar: Audit) -> FileResponse:
    row = conn.execute("SELECT ext, nome FROM audios WHERE id = ?", (audio_id,)).fetchone()
    origem = referencia(conn, audio_id, "audios")
    if row is None or not origem or not origem.disponivel():
        raise HTTPException(404, "Arquivo de áudio indisponível.")
    rng = request.headers.get("range", "")
    if not rng or rng.startswith("bytes=0-"):
        auditar("ouvir", str(audio_id))
    mime = MIME.get((row["ext"] or "").lower(), "application/octet-stream")
    cabecalhos = {"Cache-Control": "private, max-age=3600"}
    if origem.arquivo:
        return FileResponse(origem.arquivo, media_type=mime, headers=cabecalhos)
    # dentro de um zip (Media.tar do WhatsApp no iCloud Drive): o intervalo é servido do zip, com Range
    return _fatia(origem, request, mime, row["nome"] or f"audio-{audio_id}", "inline", cabecalhos)


class Revisao(BaseModel):
    relevancia: int | None = Field(default=None, ge=0, le=3)
    verificado: bool | None = None
    nota: str | None = Field(default=None, max_length=5000)


def _salvar_revisao(conn, audio_id: int, body: Revisao, login: str) -> None:
    atual = conn.execute("SELECT * FROM revisoes WHERE audio_id = ?", (audio_id,)).fetchone()
    campos = body.model_dump(exclude_unset=True)
    novo = {"relevancia": None, "verificado": 0, "nota": None} | (dict(atual) if atual else {}) | campos
    conn.execute(
        """
        INSERT INTO revisoes(audio_id, relevancia, verificado, nota, usuario, atualizado_em) VALUES (?,?,?,?,?,?)
        ON CONFLICT(audio_id) DO UPDATE SET relevancia=excluded.relevancia, verificado=excluded.verificado,
            nota=excluded.nota, usuario=excluded.usuario, atualizado_em=excluded.atualizado_em
    """,
        (audio_id, novo["relevancia"], int(bool(novo["verificado"])), novo["nota"], login, now_iso()),
    )


@router.put("/{audio_id}/revisao", **contrato(Ok))
def revisar(audio_id: int, body: Revisao, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    if not conn.execute("SELECT 1 FROM audios WHERE id = ?", (audio_id,)).fetchone():
        raise HTTPException(404, "Áudio não encontrado.")
    detalhes = body.model_dump(exclude_unset=True)
    if "nota" in detalhes:  # o comentário do analista é sobrescrito: a trilha guarda o texto anterior
        ant = conn.execute("SELECT nota FROM revisoes WHERE audio_id = ?", (audio_id,)).fetchone()
        detalhes["nota_anterior"] = ant["nota"] if ant else None
    _salvar_revisao(conn, audio_id, body, u["login"])
    conn.commit()
    auditar("revisar", str(audio_id), json.dumps(detalhes, ensure_ascii=False))
    return {"ok": True}


class Tags(BaseModel):
    tags: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(max_length=50)


@router.put("/{audio_id}/tags", **contrato(TagsSalvas))
def definir_tags(audio_id: int, body: Tags, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        tags = sorted({marcadores.normalizar(t) for t in body.tags if t.strip()})
    except marcadores.MarcadorInvalido as e:
        raise HTTPException(400, str(e)) from None
    marcadores.garantir(conn, tags, u["login"])
    conn.execute("DELETE FROM audio_tags WHERE audio_id = ?", (audio_id,))
    conn.executemany("INSERT INTO audio_tags(audio_id, tag) VALUES (?,?)", [(audio_id, t) for t in tags])
    conn.commit()
    auditar("tags", str(audio_id), ",".join(tags))
    return {"tags": tags}


class Lote(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5000)
    relevancia: int | None = Field(default=None, ge=0, le=3)
    verificado: bool | None = None
    adicionar_tag: str | None = Field(default=None, max_length=60)
    remover_tag: str | None = Field(default=None, max_length=60)


@router.post("/lote", **contrato(Contados))
def lote(body: Lote, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    rev = Revisao(**body.model_dump(include={"relevancia", "verificado"}, exclude_unset=True))
    for i in body.ids:
        if rev.model_fields_set:
            _salvar_revisao(conn, i, rev, u["login"])
    try:
        for tag, remover in ((body.adicionar_tag, False), (body.remover_tag, True)):
            if tag and tag.strip():
                marcadores.aplicar(conn, body.ids, [tag], remover, u["login"])
    except marcadores.MarcadorInvalido as e:
        raise HTTPException(400, str(e)) from None
    conn.commit()
    auditar("revisar_lote", f"{len(body.ids)} itens", body.model_dump_json(exclude={"ids"}))
    return {"ok": True, "n": len(body.ids)}


# ─── Triagem do resultado da análise por LLM ────────────────────────────────


class Triagem(BaseModel):
    acao: Literal["confirmar", "ajustar", "descartar", "desfazer"]
    relevancia: int | None = Field(default=None, ge=0, le=3, description="Obrigatória para 'ajustar'.")


class TriagemLote(Triagem):
    ids: list[int] = Field(min_length=1, max_length=5000)


def _triar(conn, audio_id: int, body: Triagem, login: str) -> bool:
    """Aplica a decisão do analista. A relevância final vai para "revisoes" (sempre prevalece)."""
    llm = conn.execute("SELECT relevancia FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone()
    if llm is None:
        return False
    if body.acao == "desfazer":
        llm_ajustes.desfazer(conn, audio_id, origem="descarte")
        conn.execute(
            "UPDATE llm_itens SET triagem=NULL, triagem_por=NULL, triagem_em=NULL WHERE audio_id=?", (audio_id,)
        )
        return True
    if body.acao == "ajustar" and body.relevancia is None:
        raise HTTPException(400, "Informe a relevância para ajustar.")
    rel = {"confirmar": llm["relevancia"], "descartar": 0, "ajustar": body.relevancia}[body.acao]
    estado = {"confirmar": "confirmado", "descartar": "descartado", "ajustar": "ajustado"}[body.acao]
    if body.acao == "ajustar" and rel == llm["relevancia"]:
        estado = "confirmado"
    conn.execute(
        "UPDATE llm_itens SET triagem=?, triagem_por=?, triagem_em=? WHERE audio_id=?",
        (estado, login, now_iso(), audio_id),
    )
    _salvar_revisao(conn, audio_id, Revisao(relevancia=rel, verificado=True), login)
    if body.acao == "descartar":
        llm_ajustes.esconder_do_descarte(conn, audio_id, login)  # falso positivo: categorias e menções saem junto
    else:
        llm_ajustes.desfazer(conn, audio_id, origem="descarte")
    return True


class AjusteLlm(BaseModel):
    campo: Literal["categoria", "mencao", "resumo"]
    acao: Literal["remover", "adicionar", "substituir", "desfazer"]
    tipo: str = Field(default="", max_length=60, description="Tipo da menção (só para campo=mencao).")
    valor: str = Field(default="", max_length=2000, description="Categoria, valor da menção ou novo resumo.")


@router.put("/{audio_id}/llm/ajustes", **contrato(Triado))
def ajustar_llm(audio_id: int, body: AjusteLlm, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    """Tira, põe ou troca categoria, menção ou resumo da análise por IA. Sobrevive à reanálise; ``desfazer`` devolve
    tudo o que o analista ajustou neste item."""
    if body.acao == "desfazer":
        if conn.execute("SELECT 1 FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone() is None:
            raise HTTPException(404, "Este áudio não tem resultado da análise por LLM.")
        llm_ajustes.desfazer(conn, audio_id)
    else:
        if body.campo == "resumo":
            if body.acao != "substituir":
                raise HTTPException(400, "O resumo só pode ser trocado (texto vazio oculta) ou desfeito.")
        elif body.acao == "substituir":
            raise HTTPException(400, "Só o resumo pode ser trocado.")
        elif not body.valor.strip():
            raise HTTPException(400, "Informe o valor.")
        elif body.campo == "mencao" and not body.tipo.strip():
            raise HTTPException(400, "Informe o tipo da menção.")
        if not llm_ajustes.ajustar(conn, audio_id, body.campo, body.acao, body.valor, u["login"], tipo=body.tipo):
            raise HTTPException(404, "Este áudio não tem resultado da análise por LLM.")
    conn.commit()
    auditar("llm_ajuste", str(audio_id), body.model_dump_json())
    return {"ok": True, "llm": resultado_llm(conn, audio_id)}


@router.post("/triagem", **contrato(Contados))
def triagem_lote(body: TriagemLote, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    n = sum(_triar(conn, i, body, u["login"]) for i in body.ids)
    conn.commit()
    auditar("triagem_lote", f"{n} itens", body.model_dump_json(exclude={"ids"}))
    return {"ok": True, "n": n}


@router.post("/{audio_id}/triagem", **contrato(Triado))
def triagem(audio_id: int, body: Triagem, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    if not _triar(conn, audio_id, body, u["login"]):
        raise HTTPException(404, "Este áudio não tem resultado da análise por LLM.")
    conn.commit()
    auditar("triagem", str(audio_id), body.model_dump_json(exclude_unset=True))
    return {"ok": True, "llm": resultado_llm(conn, audio_id)}
