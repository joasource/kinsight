"""As ferramentas do MCP (v1, só leitura), como funções comuns: ``(ctx, ...) -> dict``.

Sem depender do protocolo, para testar direto. O registro no servidor MCP está em ``servidor.py``.
Toda ferramenta com caso passa por ``SessaoCaso`` (token, escopo, acesso, barreira de envio externo e auditoria).
"""

from __future__ import annotations

import json
import sqlite3

from kinsight import entidades, semantica
from kinsight.api.routes.audios import listar as listar_itens_api
from kinsight.api.routes.audios import resultado_llm
from kinsight.casos import CasoErro, ler_config
from kinsight.casos import listar_casos as casos_da_instancia
from kinsight.export.markdown.formato import hora_local
from kinsight.export.markdown.pacote import _blocos
from kinsight.export.markdown.selecao import ParamsMarkdown, conversas_selecionaveis, ids_da_conversa
from kinsight.ingest.paths import format_phone
from kinsight.mcp.barreira import liberado
from kinsight.mcp.biometria import (
    AVISO_ROSTO,
    LIM_ROSTOS_POR_ITEM,
    aviso_fusao,
    frase_voz,
    ids_da_voz,
    ids_do_rosto,
    linha_rostos,
    resolver_grupo,
    rostos_dos_itens,
    vozes_dos_itens,
)
from kinsight.mcp.formato import (
    AVISO,
    AVISO_TRIAGEM_IA,
    AVISO_VOZ,
    TRECHO_COMPACTO,
    basicos,
    estado_triagem_ia,
    linha_triagem_ia,
    normalizar,
    referencias,
    trecho,
)
from kinsight.mcp.identificadores import centrar_trechos, leitura, normalizar_identificador
from kinsight.mcp.nucleo import Contexto, ErroFerramenta, SessaoCaso
from kinsight.mcp.nucleo import teto as _teto
from kinsight.midia import CATEGORIAS as CATEGORIAS_MIDIA
from kinsight.pipeline.conteudo import Remetentes
from kinsight.query import BASE_FROM, Filtros, ativa, principal
from kinsight.stats.painel.faixa import cabecalho

LIM_BUSCA = 50
LIM_CONVERSAS = 200
LIM_ITENS_CONVERSA = 500
LIM_CONTEXTO = 10


def listar_casos(ctx: Contexto) -> dict:
    """Casos que este token alcança e que o MCP pode devolver. Os sem autorização para LLM externo ficam de fora."""
    from kinsight.auth import acessos_visiveis, casos_do_token, registrar_uso
    from kinsight.casos import abrir_caso, abrir_caso_leitura

    visiveis = acessos_visiveis(ctx.inst, ctx.usuario)
    escopo = None if ctx.admin else casos_do_token(ctx.token)
    casos, ocultos, indisponiveis = [], 0, 0
    for caso in casos_da_instancia(ctx.inst, incluir_arquivados=False):
        if (escopo is not None and caso.slug not in escopo) or (visiveis is not None and caso.id not in visiveis):
            continue
        try:  # um caso em disco desligado não derruba a lista (o token admin alcança todos)
            # a autorização é lida sem abrir para escrita: caso não autorizado não é migrado por uma consulta
            conn = abrir_caso_leitura(caso)
            try:
                cc = ler_config(conn, caso.nome)
            finally:
                conn.close()
            if not liberado(ctx.cfg, cc):
                ocultos += 1
                continue
            conn = abrir_caso(caso)
            try:
                n = conn.execute(f"SELECT count(*) FROM audios a WHERE {principal()} AND {ativa()}").fetchone()[0]
            finally:
                conn.close()
        except (CasoErro, sqlite3.Error, OSError):
            indisponiveis += 1
            continue
        casos.append(
            {
                "slug": caso.slug,
                "nome": cc.nome,
                "acesso": "escrita" if visiveis is None else visiveis[caso.id],
                "itens": n,
            }
        )
    from kinsight.db import audit

    audit(
        ctx.inst,
        ctx.quem,
        "mcp_listar_casos",
        None,
        ctx.detalhes(casos=[c["slug"] for c in casos], ocultos=ocultos),
        ctx.ip,
    )
    registrar_uso(ctx.inst, ctx.token["id"], None, "listar_casos")
    return {"aviso": AVISO, "casos": casos, "ocultos_sem_autorizacao": ocultos, "indisponiveis": indisponiveis}


def painel_caso(ctx: Contexto, caso: str) -> dict:
    with SessaoCaso(ctx, caso, "painel_caso", {}) as s:
        cab = cabecalho(s.conn, s.cc)
        por_tipo = {
            r[0]: r[1]
            for r in s.conn.execute(
                f"SELECT coalesce(a.tipo, 'audio'), count(*) FROM audios a "
                f"WHERE {principal()} AND {ativa()} GROUP BY 1 ORDER BY 1"
            )
        }
        n_conv = len(conversas_selecionaveis(s.conn))
        resp = {
            "aviso": AVISO,
            "nome": cab["nome"],
            "periodo": {"inicio": cab["inicio"], "fim": cab["fim"], "fuso": cab["timezone"]},
            "itens": cab["itens"],
            "itens_por_tipo": por_tipo,
            "conversas": n_conv,
            "fontes": [
                {"id": f["id"], "tipo": f["tipo"], "rotulo": f["rotulo"], "itens": f["itens"]} for f in cab["fontes"]
            ],
            "alvos": [{"id": a["id"], "nome": a["nome"], "tipo": a["tipo"]} for a in cab["alvos"]],
            "aparelhos": [
                {"fonte_id": a["fonte_id"], "nome": a["nome"], "fabricante": a["fabricante"], "modelo": a["modelo"]}
                for a in cab["aparelhos"]
            ],
            "autorizacao_llm_externo": s.cc.autorizacao_llm_externo,
        }
        return s.saida(resp)


def listar_conversas(
    ctx: Contexto, caso: str, busca: str | None = None, tipo: str | None = None, limite: int = 50, offset: int = 0
) -> dict:
    limite, offset = _teto(limite, LIM_CONVERSAS), max(0, int(offset))
    params = {"busca": busca, "tipo": tipo, "limite": limite, "offset": offset}
    with SessaoCaso(ctx, caso, "listar_conversas", params) as s:
        todas = conversas_selecionaveis(s.conn)
        if tipo:
            todas = [c for c in todas if c["tipo"] == tipo or c["categoria"] == tipo]
        if busca and busca.strip():
            b = busca.strip().lower()
            todas = [c for c in todas if b in (c["nome"] or "").lower() or b in (c["conta"] or "").lower()]
        pagina = todas[offset : offset + limite]
        resp = {
            "aviso": AVISO,
            "total": len(todas),
            "offset": offset,
            "conversas": [
                {
                    "id": c["id"],
                    "nome": c["nome"],
                    "tipo": c["tipo"],
                    "categoria": c["categoria"],
                    "conta": c["conta"],
                    "itens": c["itens"],
                    "relevantes": c["relevantes"],
                    "inicio": hora_local(c["inicio"], s.cc.timezone),
                    "fim": hora_local(c["fim"], s.cc.timezone),
                }
                for c in pagina
            ],
        }
        n = _cabem(resp["conversas"], ctx.cfg.mcp.max_caracteres)
        truncado = n < len(resp["conversas"])
        resp["conversas"] = resp["conversas"][:n]
        resp["truncado"] = truncado
        resp["proximo_offset"] = offset + n if offset + n < len(todas) else None
        resp["aviso_relevantes"] = "“relevantes” conta também a triagem da IA ainda não revisada pelo analista."
        return s.saida(resp, truncado=truncado)


def buscar_itens(
    ctx: Contexto,
    caso: str,
    consulta: str | None = None,
    modo: str = "exata",
    conversa_id: int | None = None,
    fonte_id: int | None = None,
    tipos: list[str] | None = None,
    de: str | None = None,
    ate: str | None = None,
    limite: int = 20,
    offset: int = 0,
    compacto: bool = False,
    agrupar_por_conversa: bool = False,
    identificador: str | None = None,
    marcadores: list[str] | None = None,
    relevancia_min: int | None = None,
    incluir_sugestoes: bool = False,
    llm_relevancia: list[int] | None = None,
    llm_rel_min: int | None = None,
    categorias_ia: list[str] | None = None,
    triagem_ia: list[str] | None = None,
    analisado: bool | None = None,
    na_imagem: list[str] | None = None,
    com_midia: bool | None = None,
    voz: int | None = None,
    rosto: int | None = None,
) -> dict:
    estados_validos = ("pendente", "confirmado", "ajustado", "descartado")
    if modo not in ("exata", "semantica", "hibrida"):
        raise ErroFerramenta("modo deve ser exata, semantica ou hibrida.")
    consulta = (consulta or "").strip()
    marcadores = [m.strip() for m in marcadores or [] if m and m.strip()]
    categorias_ia = [c.strip() for c in categorias_ia or [] if c and c.strip()]
    triagem_ia = [t.strip() for t in triagem_ia or [] if t and t.strip()]
    na_imagem = [c.strip() for c in na_imagem or [] if c and c.strip()]
    for cat in na_imagem:
        if cat not in CATEGORIAS_MIDIA:
            raise ErroFerramenta(f"na_imagem inválida ({cat}): use {', '.join(CATEGORIAS_MIDIA)}.")
    if relevancia_min is not None and not 0 <= int(relevancia_min) <= 3:
        raise ErroFerramenta("relevancia_min vai de 0 a 3 (a relevância que o analista deu ao item).")
    if llm_rel_min is not None and not 0 <= int(llm_rel_min) <= 3:
        raise ErroFerramenta("llm_rel_min vai de 0 a 3 (a relevância da triagem pela IA).")
    niveis_ia: list[int] = []
    if llm_relevancia is not None:
        for v in llm_relevancia:
            iv = int(v)
            if not 0 <= iv <= 3:
                raise ErroFerramenta("llm_relevancia aceita apenas valores inteiros de 0 a 3.")
            if iv not in niveis_ia:
                niveis_ia.append(iv)
        niveis_ia.sort()
    for t in triagem_ia:
        if t not in estados_validos:
            raise ErroFerramenta(f"triagem_ia inválida ({t}): use pendente, confirmado, ajustado ou descartado.")
    precisa_sugestoes = bool(
        niveis_ia or llm_rel_min is not None or categorias_ia or analisado is True or "pendente" in triagem_ia
    )
    if precisa_sugestoes and not incluir_sugestoes:
        raise ErroFerramenta(
            "Os filtros de triagem da IA incluem classificações não revisadas: peça incluir_sugestoes=true."
        )
    tem_filtro_ia = bool(niveis_ia or llm_rel_min is not None or categorias_ia or triagem_ia or analisado is not None)
    tem_filtro_midia = bool(na_imagem or com_midia is not None)
    tem_grupo = voz is not None or rosto is not None
    if not consulta and not (
        identificador or marcadores or relevancia_min is not None or tem_filtro_ia or tem_filtro_midia or tem_grupo
    ):
        raise ErroFerramenta(
            "Informe o que buscar (consulta), um identificador (tipo:valor), marcadores, relevancia_min, um filtro "
            "de mídia (na_imagem, com_midia), um grupo de voz ou de rosto (voz, rosto) ou de triagem da IA "
            "(llm_relevancia, llm_rel_min, categorias_ia, triagem_ia, analisado)."
        )
    if not consulta and modo != "exata":
        raise ErroFerramenta("Sem consulta de texto só vale o modo exata (a busca por significado precisa do texto).")
    if agrupar_por_conversa and modo != "exata":
        # A busca por significado ordena por proximidade e corta num número de acertos calculado na hora: não há
        # GROUP BY no banco que dê o total por conversa sem trazer todos os acertos.
        raise ErroFerramenta(
            "agrupar_por_conversa só funciona no modo exata: a busca por significado não tem total por conversa "
            "calculável no banco. Use modo=exata ou busque sem agrupar."
        )
    # limite 0 só vale com agrupar_por_conversa (pegar a contagem sem itens); sem ele, ao menos 1.
    limite = _teto(limite, LIM_BUSCA, 0 if agrupar_por_conversa else 1)
    offset = max(0, int(offset))
    params = {
        "consulta": consulta, "modo": modo, "conversa_id": conversa_id, "fonte_id": fonte_id,
        "tipos": tipos, "de": de, "ate": ate, "limite": limite, "offset": offset,
        "compacto": bool(compacto), "agrupar_por_conversa": bool(agrupar_por_conversa),
        "identificador": identificador, "marcadores": marcadores, "relevancia_min": relevancia_min,
        "incluir_sugestoes": bool(incluir_sugestoes), "llm_relevancia": niveis_ia or None,
        "llm_rel_min": llm_rel_min, "categorias_ia": categorias_ia or None,
        "triagem_ia": triagem_ia or None, "analisado": analisado,
        "na_imagem": na_imagem or None, "com_midia": com_midia, "voz": voz, "rosto": rosto,
    }  # fmt: skip
    with SessaoCaso(ctx, caso, "buscar_itens", params) as s:
        if (
            fonte_id
            and s.conn.execute("SELECT 1 FROM fontes WHERE id = ? AND fora_em IS NOT NULL", (fonte_id,)).fetchone()
        ):
            # Com um filtro de fonte, o Filtros não aplica ativa(): sem esta recusa, a fonte que o analista tirou do
            # caso voltaria pela busca.
            raise ErroFerramenta(f"A fonte {fonte_id} está fora do caso.")
        tipo_id, valor_id = normalizar_identificador(s.conn, identificador) if identificador else (None, None)
        do_grupo, fundidos = _itens_dos_grupos(s, voz, rosto)
        f = Filtros(
            ids=do_grupo,
            q=consulta,
            identificador=f"{tipo_id}:{valor_id}" if tipo_id else None,
            tag=marcadores,
            relevancia_min=None if relevancia_min is None else int(relevancia_min),
            llm_rel_min=None if llm_rel_min is None else int(llm_rel_min),
            llm_relevancia=niveis_ia,
            categoria=categorias_ia,
            triagem=triagem_ia,
            analisado=analisado,
            na_imagem=na_imagem,
            com_midia=com_midia,
            conversas=[conversa_id] if conversa_id else [],
            fontes=[fonte_id] if fonte_id else [],
            tipos_item=list(tipos or []),
            de=de,
            ate=ate,
        )
        from fastapi import HTTPException

        try:
            if limite == 0:  # só a contagem (com agrupar_por_conversa): sem buscar nenhum item
                where, p = f.sql(s.cc.timezone)
                r = {
                    "total": s.conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {where}", p).fetchone()[0],
                    "itens": [],
                }
            else:
                r = listar_itens_api(s.conn, s.cc, ctx.cfg, ctx.usuario, f, "ts", "asc", offset, limite, modo)
        except HTTPException as e:  # índice vazio (409), Ollama fora (503), consulta inválida
            raise ErroFerramenta(str(e.detail)) from None
        except (semantica.IndiceVazio, semantica.ErroEmbeddings) as e:
            raise ErroFerramenta(str(e)) from None
        ids = [i["id"] for i in r["itens"]]
        itens = (
            _itens_compactos(s, r["itens"], ids, modo, bool(incluir_sugestoes))
            if compacto
            else _itens_completos(s, r["itens"], ids, bool(incluir_sugestoes))
        )
        resp = {"aviso": AVISO, "modo": modo, "total": r["total"], "offset": offset, "itens": itens}
        if tipo_id:
            centrar_trechos(s.conn, itens, tipo_id, valor_id, compacto)
            resp["identificador"] = f"{tipo_id}:{valor_id}"
            resp["leitura"] = leitura(s.conn)
        n = _cabem(itens, ctx.cfg.mcp.max_caracteres)
        truncado = n < len(itens)
        if truncado:
            itens, ids = itens[:n], ids[:n]
            resp["itens"] = itens
            resp["truncado"], resp["proximo_offset"] = True, offset + n
        if fundidos:
            resp["grupo"] = fundidos
        if any("falante_voz" in i for i in itens):
            resp["aviso_voz"] = AVISO_VOZ
        if any("rostos" in i for i in itens):
            resp["aviso_rosto"] = AVISO_ROSTO
        if any("triagem_ia" in i for i in itens):
            resp["aviso_triagem_ia"] = AVISO_TRIAGEM_IA
        if agrupar_por_conversa:
            resp["por_conversa"] = _por_conversa(s, f)
        return s.saida(resp, ids, truncado)


def _itens_dos_grupos(s, voz: int | None, rosto: int | None) -> tuple[list[int] | None, dict]:
    """Os itens dos grupos pedidos (voz e rosto juntos: os dois no mesmo item) e o aviso dos grupos fundidos.

    ``None`` é "sem filtro de grupo"; lista vazia é "nenhum item" e não pode virar ``None``."""
    ids: set[int] | None = None
    fundidos, usados = {}, {}
    for especie, pedido, itens_de in (("voz", voz, ids_da_voz), ("rosto", rosto, ids_do_rosto)):
        if pedido is None:
            continue
        usados[especie] = resolver_grupo(s.conn, especie, pedido)[0]
        if usados[especie] != pedido:
            fundidos[especie] = aviso_fusao(especie, pedido, usados[especie])
        do_grupo = set(itens_de(s.conn, usados[especie]))
        ids = do_grupo if ids is None else ids & do_grupo
    if usados:
        s.params["grupos"] = usados
    return None if ids is None else sorted(ids), fundidos


def _remetente(i: dict) -> str | None:
    return "titular da conta" if i.get("de_titular") == 1 else i.get("remetente_nome") or i.get("remetente")


def _herdados_dos_itens(conn: sqlite3.Connection, ids: list[int]) -> dict[int, int]:
    """``audio_id -> herdado_de`` para itens cuja triagem foi herdada de outro item idêntico. Em lote."""
    out: dict[int, int] = {}
    for k in range(0, len(ids), 500):
        lote = ids[k : k + 500]
        for r in conn.execute(
            f"SELECT audio_id, herdado_de FROM llm_itens "
            f"WHERE herdado_de IS NOT NULL AND audio_id IN ({','.join('?' * len(lote))})",
            lote,
        ):
            out[r["audio_id"]] = r["herdado_de"]
    return out


def _triagem_ia_item(i: dict, herdado_de: int | None = None, compacto: bool = False) -> dict:
    """Bloco ``triagem_ia`` de um item já analisado (vazio se ``llm_relevancia`` é None)."""
    if i.get("llm_relevancia") is None:
        return {}
    estado, origem = estado_triagem_ia(i.get("llm_triagem"))
    cats = i.get("llm_categorias") or []
    if compacto:
        bloco = {"relevancia": i["llm_relevancia"], "estado": estado, "categorias": cats}
        if i.get("relevancia") is not None:
            bloco["relevancia_analista"] = i["relevancia"]
        return {"triagem_ia": bloco}
    bloco = {
        "relevancia": i["llm_relevancia"],
        "estado": estado,
        "origem": origem,
        "categorias": cats,
        "trechos_ok": bool(i["llm_trechos_ok"]) if i.get("llm_trechos_ok") is not None else None,
    }
    resumo = (i.get("llm_resumo") or "").strip()
    if resumo:
        bloco["resumo"] = resumo
    if i.get("relevancia") is not None:
        bloco["relevancia_analista"] = i["relevancia"]
    if herdado_de is not None:
        bloco["herdado_de"] = herdado_de
    return {"triagem_ia": bloco}


def _triagem_ia_lote(conn: sqlite3.Connection, ids: list[int]) -> dict[int, dict]:
    """Triagem da IA em lote (para as linhas de ``_markdown_itens`` em ``ler_conversa``/``ler_item``)."""
    out: dict[int, dict] = {}
    for k in range(0, len(ids), 500):
        lote = ids[k : k + 500]
        for r in conn.execute(
            f"SELECT l.audio_id, l.relevancia, l.categorias, l.resumo, l.triagem, r.relevancia AS relevancia_analista "
            f"FROM llm_itens l LEFT JOIN revisoes r ON r.audio_id = l.audio_id "
            f"WHERE l.audio_id IN ({','.join('?' * len(lote))})",
            lote,
        ):
            out[r["audio_id"]] = {
                "relevancia": r["relevancia"],
                "categorias": json.loads(r["categorias"] or "[]"),
                "resumo": r["resumo"],
                "triagem": r["triagem"],
                "relevancia_analista": r["relevancia_analista"],
            }
    return out


def _midia_dos_itens(conn: sqlite3.Connection, achados: list[dict]) -> dict[int, str]:
    """Texto extraído de mídia (OCR, fala do vídeo, descrição por IA) só para itens sem texto/transcrição."""
    sem_texto = [i["id"] for i in achados if not (i.get("texto") or i.get("transcricao"))]
    out: dict[int, str] = {}
    for k in range(0, len(sem_texto), 500):
        lote = sem_texto[k : k + 500]
        for r in conn.execute(
            f"SELECT id, midia FROM audios WHERE midia IS NOT NULL AND id IN ({','.join('?' * len(lote))})", lote
        ):
            out[r["id"]] = r["midia"]
    return out


def _origem_trecho(item: dict, midias: dict[int, str]) -> dict:
    """Marca o trecho que não foi escrito por ninguém da conversa: veio da leitura da mídia."""
    if item["id"] not in midias:
        return {}
    return {"origem_trecho": "lido da mídia por OCR ou IA (pode ser a descrição da imagem); não é texto da mensagem"}


def _itens_completos(s, achados: list[dict], ids: list[int], incluir_sugestoes: bool = False) -> list[dict]:
    refs = referencias(s.conn, ids, s.cc.timezone)
    vozes, rostos = _biometria_dos_itens(s.conn, ids, s.biometria)
    marcas = _marcadores_dos_itens(s.conn, ids)
    herdados = _herdados_dos_itens(s.conn, ids) if incluir_sugestoes else {}
    midias = _midia_dos_itens(s.conn, achados)
    return [
        refs.get(i["id"], {"id": i["id"]})
        | {
            "conversa": i.get("conversa_nome"),
            "remetente": _remetente(i),
            "trecho": trecho(i.get("texto") or i.get("transcricao") or midias.get(i["id"])),
            "similaridade": (i.get("busca") or {}).get("similaridade"),
        }
        | _origem_trecho(i, midias)
        | _campo_voz(vozes.get(i["id"]))
        | _campo_rostos(rostos.get(i["id"]))
        | ({"marcadores": marcas[i["id"]]} if i["id"] in marcas else {})
        | (_triagem_ia_item(i, herdados.get(i["id"])) if incluir_sugestoes else {})
        for i in achados
    ]


def _marcadores_dos_itens(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[str]]:
    """Marcadores que o analista pôs em cada item, em ordem alfabética (só quem tem). Em lote, sem N+1."""
    out: dict[int, list[str]] = {}
    for k in range(0, len(ids), 500):
        lote = ids[k : k + 500]
        for r in conn.execute(
            f"SELECT audio_id, tag FROM audio_tags WHERE audio_id IN ({','.join('?' * len(lote))}) ORDER BY 1, 2", lote
        ):
            out.setdefault(r["audio_id"], []).append(r["tag"])
    return out


def _biometria_dos_itens(conn: sqlite3.Connection, ids: list[int], permitida: bool) -> tuple[dict, dict]:
    """(vozes, rostos) dos itens; vazios para o token sem a permissão “Vozes e rostos”."""
    if not permitida:
        return {}, {}
    return vozes_dos_itens(conn, ids), rostos_dos_itens(conn, ids)


def _campo_voz(f: dict | None) -> dict:
    """``falante_voz`` só no item que tem voz: sem a chave nos demais, que poupa espaço no modo compacto."""
    return {"falante_voz": frase_voz(f)} if f else {}


def _campo_rostos(lista: list[dict] | None, compacto: bool = False) -> dict:
    """``rostos`` só no item que tem rosto agrupado; no modo compacto, uma frase."""
    if not lista:
        return {}
    if compacto:
        return {"rostos": linha_rostos(lista)}
    out: dict = {"rostos": lista[:LIM_ROSTOS_POR_ITEM]}
    if len(lista) > LIM_ROSTOS_POR_ITEM:
        out["rostos_omitidos"] = len(lista) - LIM_ROSTOS_POR_ITEM
    return out


def _itens_compactos(s, achados: list[dict], ids: list[int], modo: str, incluir_sugestoes: bool = False) -> list[dict]:
    """Só o que se precisa para contar e localizar: sem link, fonte, hashes, origem e anexos. Mensagem repetida na
    mesma página (a mesma lista reenviada a vários grupos) vira ``{"igual_a": <id da 1ª>}`` em vez do trecho."""
    base = basicos(s.conn, ids, s.cc.timezone)
    vozes, rostos = _biometria_dos_itens(s.conn, ids, s.biometria)
    midias = _midia_dos_itens(s.conn, achados)
    vistos: dict[str, int] = {}
    itens = []
    for i in achados:
        texto = normalizar(i.get("texto") or i.get("transcricao") or midias.get(i["id"]))
        if not texto:
            t = None
        elif texto in vistos:
            t = {"igual_a": vistos[texto]}
        else:
            vistos[texto] = i["id"]
            t = trecho(texto, TRECHO_COMPACTO)
        item = (
            base.get(i["id"], {"id": i["id"]})
            | {
                "conversa": i.get("conversa_nome"),
                "remetente": _remetente(i),
                "trecho": t,
            }
            | _origem_trecho(i, midias)
            | _campo_voz(vozes.get(i["id"]))
            | _campo_rostos(rostos.get(i["id"]), compacto=True)
            | (_triagem_ia_item(i, compacto=True) if incluir_sugestoes else {})
        )
        if modo != "exata":
            item["similaridade"] = (i.get("busca") or {}).get("similaridade")
        itens.append(item)
    return itens


def _por_conversa(s, f: Filtros) -> list[dict]:
    """Ocorrências da consulta INTEIRA por conversa (não só da página), contadas no banco com o mesmo filtro do
    total: a soma bate com ``total``. Ordem: mais ocorrências primeiro, empate pelo número da conversa."""
    where, p = f.sql(s.cc.timezone)
    rows = s.conn.execute(
        f"SELECT a.conversa_id AS conversa_id, coalesce(c.nome, nfc.nome_fonte) AS conversa, count(*) AS n, "
        f"min(a.ts_utc) AS primeira, max(a.ts_utc) AS ultima {BASE_FROM} WHERE {where} "
        f"GROUP BY a.conversa_id ORDER BY n DESC, a.conversa_id",
        p,
    ).fetchall()
    tz = s.cc.timezone
    return [
        {
            "conversa_id": r["conversa_id"],
            "conversa": r["conversa"],
            "ocorrencias": r["n"],
            "primeira": hora_local(r["primeira"], tz),
            "ultima": hora_local(r["ultima"], tz),
        }
        for r in rows
    ]


def _markdown_itens(
    conn: sqlite3.Connection,
    cc,
    conversa_id: int,
    ids: list[int],
    cabecalho_email: bool,
    incluir_triagem_ia: bool = False,
    biometria: bool = True,
):
    """Os itens ``ids`` (na ordem da conversa) em markdown, no mesmo formato do Pacote para IA, e se algum traz voz,
    rosto ou triagem da IA. Só eles são carregados e montados: a conversa pode ter centenas de milhares de itens.

    As linhas "Falante (voz)", "Rostos" e "Triagem IA" são acrescentadas aqui e não no formato do pacote: o Pacote
    para IA e seu manifesto não mudam. Vêm logo depois do cabeçalho do item."""
    p = ParamsMarkdown(conversas=[conversa_id])
    c = {"id": conversa_id, "categoria": "emails" if cabecalho_email else "conversa"}
    escolhidos, _, _ = _blocos(conn, p, cc.timezone, c, Remetentes(conn), ids=ids)
    if [b.id for b in escolhidos] != ids:  # gravação no caso entre a consulta dos ids e a dos itens
        raise ErroFerramenta("O caso mudou durante a leitura; repita a chamada.")
    vozes, rostos = _biometria_dos_itens(conn, ids, biometria)
    triagens = _triagem_ia_lote(conn, ids) if incluir_triagem_ia else {}
    for b in escolhidos:
        extras = []
        if b.id in vozes:
            extras.append(f"  Falante (voz): {frase_voz(vozes[b.id])}")
        if b.id in rostos:
            extras.append(f"  Rostos: {linha_rostos(rostos[b.id])}")
        if b.id in triagens:
            extras.append(linha_triagem_ia(triagens[b.id]))
        if extras:
            cabeca, _, resto = b.texto.partition("\n")
            b.texto = "\n".join([cabeca, *extras, *([resto] if resto else [])])
    return escolhidos, bool(vozes), bool(rostos), bool(triagens)


def _tem_email(conn: sqlite3.Connection, conversa_id: int) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM emails e JOIN audios a ON a.id = e.item_id WHERE a.conversa_id = ? LIMIT 1", (conversa_id,)
        ).fetchone()
    )


def ler_conversa(
    ctx: Contexto,
    caso: str,
    conversa_id: int,
    de: str | None = None,
    ate: str | None = None,
    offset: int = 0,
    limite_itens: int = 200,
    incluir_sugestoes: bool = False,
) -> dict:
    limite_itens, offset = _teto(limite_itens, LIM_ITENS_CONVERSA), max(0, int(offset))
    params = {
        "conversa_id": conversa_id,
        "de": de,
        "ate": ate,
        "offset": offset,
        "limite_itens": limite_itens,
        "incluir_sugestoes": bool(incluir_sugestoes),
    }
    with SessaoCaso(ctx, caso, "ler_conversa", params) as s:
        p = ParamsMarkdown(conversas=[conversa_id], de=de, ate=ate)
        ids = ids_da_conversa(s.conn, p, s.cc.timezone, conversa_id)
        if not ids:
            raise ErroFerramenta(f"Conversa {conversa_id} sem itens (ou inexistente) no recorte.")
        conv = s.conn.execute(
            "SELECT nome, rotulo, numero, jid, tipo, app FROM conversas WHERE id = ?", (conversa_id,)
        ).fetchone()
        email = _tem_email(s.conn, conversa_id)
        blocos, tem_voz, tem_rosto, tem_triagem = _markdown_itens(
            s.conn,
            s.cc,
            conversa_id,
            ids[offset : offset + limite_itens],
            email,
            incluir_triagem_ia=bool(incluir_sugestoes),
            biometria=s.biometria,
        )
        pagina, usados, truncado, proximo = [], 0, False, None
        for k, b in enumerate(blocos):
            if pagina and usados + len(b.texto) > ctx.cfg.mcp.max_caracteres:
                truncado, proximo = True, offset + k
                break
            pagina.append(b)
            usados += len(b.texto) + 1
        if proximo is None and offset + len(pagina) < len(ids):
            proximo = offset + len(pagina)
        resp = {
            "aviso": AVISO,
            "conversa": {
                "id": conversa_id,
                "nome": conv["rotulo"] or conv["nome"] or format_phone(conv["numero"]) or conv["jid"],
                "tipo": conv["tipo"],
                "app": conv["app"],
            },
            "total_itens": len(ids),
            "offset": offset,
            "proximo_offset": proximo,
            "truncado": truncado,
            "markdown": "\n".join(b.texto for b in pagina)[: ctx.cfg.mcp.max_caracteres],
        }
        resp["truncado"] = truncado = truncado or len("\n".join(b.texto for b in pagina)) > ctx.cfg.mcp.max_caracteres

        # O aviso sai quando a página traz a marca e a CONVERSA (no recorte) tem o dado. Quase sempre os itens
        # carregados já bastam; a consulta pela conversa inteira só ocorre se uma mensagem imitar a marca.
        def na_pagina(marca: str) -> bool:
            return any(marca in b.texto for b in pagina)

        if na_pagina("  Falante (voz): ") and (tem_voz or _biometria_dos_itens(s.conn, ids, s.biometria)[0]):
            resp["aviso_voz"] = AVISO_VOZ
        if na_pagina("  Rostos: ") and (tem_rosto or _biometria_dos_itens(s.conn, ids, s.biometria)[1]):
            resp["aviso_rosto"] = AVISO_ROSTO
        if na_pagina("  Triagem IA (") and (tem_triagem or (incluir_sugestoes and _triagem_ia_lote(s.conn, ids))):
            resp["aviso_triagem_ia"] = AVISO_TRIAGEM_IA
        return s.saida(resp, [b.id for b in pagina], truncado)


def _triagem_ia_detalhe(conn: sqlite3.Connection, item_id: int) -> dict | None:
    """Detalhe completo da triagem da IA de um item (só com ``incluir_sugestoes=true``)."""
    d = resultado_llm(conn, item_id)
    if d is None:
        return None
    estado, origem = estado_triagem_ia(d.get("triagem"))
    rev = conn.execute("SELECT relevancia FROM revisoes WHERE audio_id = ?", (item_id,)).fetchone()
    trechos = [t["texto"] for t in d.get("trechos") or [] if isinstance(t, dict) and t.get("confere")]
    mencoes = []
    for m in d.get("mencoes") or []:
        item = {"tipo": m["tipo"], "valor": m["valor"], "confere": bool(m["confere"])}
        if m.get("entidade_id") is not None:
            item["entidade_id"] = m["entidade_id"]
            item["entidade_nome"] = m["entidade_nome"]
            item["entidade_alvo"] = bool(m["entidade_alvo"])
        mencoes.append(item)
    out = {
        "relevancia": d["relevancia"],
        "estado": estado,
        "origem": origem,
        "categorias": d["categorias"],
        "resumo": (d.get("resumo") or "").strip() or None,
        "trechos": trechos,
        "trechos_ok": bool(d["trechos_ok"]) if d.get("trechos_ok") is not None else None,
        "mencoes": mencoes,
        "herdado_de": d.get("herdado_de"),
        "modelo": d.get("modelo"),
        "prompt_versao": d.get("prompt_versao"),
        "atualizado_em": d.get("atualizado_em"),
    }
    if rev is not None and rev["relevancia"] is not None:
        out["relevancia_analista"] = rev["relevancia"]
    if d.get("triagem_por"):
        out["triagem_por"] = d["triagem_por"]
    if d.get("triagem_em"):
        out["triagem_em"] = d["triagem_em"]
    return out


def ler_item(ctx: Contexto, caso: str, item_id: int, contexto: int = 3, incluir_sugestoes: bool = False) -> dict:
    contexto = _teto(contexto, LIM_CONTEXTO, 0)
    params = {"item_id": item_id, "contexto": contexto, "incluir_sugestoes": bool(incluir_sugestoes)}
    with SessaoCaso(ctx, caso, "ler_item", params) as s:
        r = s.conn.execute(
            f"SELECT a.conversa_id FROM audios a WHERE a.id = ? AND {ativa()} AND {principal()}", (item_id,)
        ).fetchone()
        if r is None or r[0] is None:
            raise ErroFerramenta(f"Item #{item_id} não encontrado (ou de fonte fora do caso, ou cópia de outro item).")
        cid = r[0]
        ordem = ids_da_conversa(s.conn, ParamsMarkdown(conversas=[cid]), s.cc.timezone, cid)
        if item_id not in ordem:
            raise ErroFerramenta(f"Item #{item_id} fora do recorte padrão (por exemplo, atividade do aparelho).")
        pos = ordem.index(item_id)
        janela = ordem[max(0, pos - contexto) : pos + contexto + 1]
        blocos, tem_voz, tem_rosto, tem_triagem = _markdown_itens(
            s.conn,
            s.cc,
            cid,
            janela,
            _tem_email(s.conn, cid),
            incluir_triagem_ia=bool(incluir_sugestoes),
            biometria=s.biometria,
        )
        texto, ids, truncado = _janela_no_teto(blocos, item_id, ctx.cfg.mcp.max_caracteres)
        refs = referencias(s.conn, [item_id], s.cc.timezone)
        resp = {
            "aviso": AVISO,
            "item": refs.get(item_id),
            "conversa_id": cid,
            "markdown": texto,
            "truncado": truncado,
            "marcado": f"#{item_id}",
        }
        if incluir_sugestoes:
            resp["triagem_ia"] = _triagem_ia_detalhe(s.conn, item_id)
            if resp["triagem_ia"] is not None or tem_triagem:
                resp["aviso_triagem_ia"] = AVISO_TRIAGEM_IA
        if tem_voz:
            resp["aviso_voz"] = AVISO_VOZ
        if tem_rosto:
            resp["aviso_rosto"] = AVISO_ROSTO
        return s.saida(resp, ids, truncado)


def _janela_no_teto(blocos: list, alvo: int, teto: int) -> tuple[str, list[int], bool]:
    """O item pedido e os vizinhos que cabem no teto, do mais próximo ao mais distante. O pedido sempre vai (cortado
    só se sozinho passar do teto); devolve o texto, os ids que de fato saíram e se algo ficou de fora."""
    pos = next((i for i, b in enumerate(blocos) if b.id == alvo), None)
    if pos is None:
        return "", [], False
    ini = fim = pos
    usados = len(blocos[pos].texto)
    abertos = [True, True]
    while any(abertos):
        for lado, k in ((0, ini - 1), (1, fim + 1)):
            if not abertos[lado]:
                continue
            if not 0 <= k < len(blocos) or usados + len(blocos[k].texto) + 1 > teto:
                abertos[lado] = False
                continue
            usados += len(blocos[k].texto) + 1
            ini, fim = (k, fim) if lado == 0 else (ini, k)
    saida = blocos[ini : fim + 1]
    texto = "\n".join(b.texto for b in saida)
    return texto[:teto], [b.id for b in saida], len(saida) < len(blocos) or len(texto) > teto


def _cabem(linhas: list[dict], teto: int) -> int:
    """Quantas linhas cabem no teto de caracteres da resposta (pelo menos uma)."""
    usados = 0
    for n, linha in enumerate(linhas):
        usados += len(json.dumps(linha, ensure_ascii=False))
        if usados > teto and n:
            return n
    return len(linhas)


def listar_pessoas(
    ctx: Contexto, caso: str, busca: str | None = None, tipo: str | None = None, limite: int = 100
) -> dict:
    limite = _teto(limite, 500)
    with SessaoCaso(ctx, caso, "listar_pessoas", {"busca": busca, "tipo": tipo, "limite": limite}) as s:
        todas = entidades.listar(s.conn, tipo=tipo, busca=busca, so_confirmados=True)
        resp = {
            "aviso": AVISO,
            "total": len(todas),
            "pessoas": [
                {
                    "id": e["id"],
                    "nome": e["nome"],
                    "tipo": e["tipo"],
                    "alvo": bool(e["alvo"]),
                    "apelidos": e.get("apelidos"),
                    "telefones": e.get("telefones"),
                    "citacoes": e.get("n_citacoes"),
                    "conversas": e.get("n_conversas"),
                }
                for e in todas[:limite]
            ],
        }
        n = _cabem(resp["pessoas"], ctx.cfg.mcp.max_caracteres)
        resp["truncado"] = n < len(resp["pessoas"])
        resp["pessoas"] = resp["pessoas"][:n]
        return s.saida(resp, truncado=resp["truncado"])
