"""As ferramentas do MCP (v1, só leitura), como funções comuns: ``(ctx, ...) -> dict``.

Sem depender do protocolo, para testar direto. O registro no servidor MCP está em ``servidor.py``.
Toda ferramenta com caso passa por ``SessaoCaso`` (token, escopo, acesso, barreira de envio externo e auditoria).
"""

from __future__ import annotations

import sqlite3

from kinsight import entidades, semantica
from kinsight.api.routes.audios import listar as listar_itens_api
from kinsight.casos import ler_config
from kinsight.casos import listar_casos as casos_da_instancia
from kinsight.export.markdown.formato import hora_local
from kinsight.export.markdown.pacote import _blocos
from kinsight.export.markdown.selecao import ParamsMarkdown, conversas_selecionaveis, itens_da_conversa
from kinsight.ingest.paths import format_phone
from kinsight.mcp.barreira import liberado
from kinsight.mcp.formato import (
    AVISO,
    AVISO_VOZ,
    TRECHO_COMPACTO,
    basicos,
    falante_voz,
    normalizar,
    referencias,
    trecho,
)
from kinsight.mcp.identificadores import centrar_trechos, leitura, normalizar_identificador
from kinsight.mcp.nucleo import Contexto, ErroFerramenta, SessaoCaso
from kinsight.mcp.nucleo import teto as _teto
from kinsight.pipeline.conteudo import Remetentes
from kinsight.query import BASE_FROM, Filtros, ativa, principal
from kinsight.stats.painel.faixa import cabecalho
from kinsight.vozes.falantes import falantes

LIM_BUSCA = 50
LIM_CONVERSAS = 200
LIM_ITENS_CONVERSA = 500
LIM_CONTEXTO = 10


def listar_casos(ctx: Contexto) -> dict:
    """Casos que este token alcança e que o MCP pode devolver. Os sem autorização para LLM externo ficam de fora."""
    from kinsight.auth import acessos_visiveis, casos_do_token
    from kinsight.casos import abrir_caso

    visiveis = acessos_visiveis(ctx.inst, ctx.usuario)
    escopo = casos_do_token(ctx.token)
    casos, ocultos = [], 0
    for caso in casos_da_instancia(ctx.inst, incluir_arquivados=False):
        if (escopo is not None and caso.slug not in escopo) or (visiveis is not None and caso.id not in visiveis):
            continue
        conn = abrir_caso(caso)
        try:
            cc = ler_config(conn, caso.nome)
            if not liberado(ctx.cfg, cc):
                ocultos += 1
                continue
            n = conn.execute(f"SELECT count(*) FROM audios a WHERE {principal()} AND {ativa()}").fetchone()[0]
        finally:
            conn.close()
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
    return {"aviso": AVISO, "casos": casos, "ocultos_sem_autorizacao": ocultos}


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
        return s.saida(resp)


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
) -> dict:
    if modo not in ("exata", "semantica", "hibrida"):
        raise ErroFerramenta("modo deve ser exata, semantica ou hibrida.")
    consulta = (consulta or "").strip()
    marcadores = [m.strip() for m in marcadores or [] if m and m.strip()]
    if relevancia_min is not None and not 0 <= int(relevancia_min) <= 3:
        raise ErroFerramenta("relevancia_min vai de 0 a 3 (a relevância que o analista deu ao item).")
    if not consulta and not (identificador or marcadores or relevancia_min is not None):
        raise ErroFerramenta(
            "Informe o que buscar (consulta), um identificador (tipo:valor), marcadores ou relevancia_min."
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
        f = Filtros(
            q=consulta,
            identificador=f"{tipo_id}:{valor_id}" if tipo_id else None,
            tag=marcadores,
            relevancia_min=None if relevancia_min is None else int(relevancia_min),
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
        itens = _itens_compactos(s, r["itens"], ids, modo) if compacto else _itens_completos(s, r["itens"], ids)
        resp = {"aviso": AVISO, "modo": modo, "total": r["total"], "offset": offset, "itens": itens}
        if tipo_id:
            centrar_trechos(s.conn, itens, tipo_id, valor_id, compacto)
            resp["identificador"] = f"{tipo_id}:{valor_id}"
            resp["leitura"] = leitura(s.conn)
        if any("falante_voz" in i for i in itens):
            resp["aviso_voz"] = AVISO_VOZ
        if agrupar_por_conversa:
            resp["por_conversa"] = _por_conversa(s, f)
        return s.saida(resp, ids)


def _remetente(i: dict) -> str | None:
    return "titular da conta" if i.get("de_titular") == 1 else i.get("remetente_nome") or i.get("remetente")


def _itens_completos(s, achados: list[dict], ids: list[int]) -> list[dict]:
    refs = referencias(s.conn, ids, s.cc.timezone)
    vozes = falantes(s.conn, ids)
    marcas = _marcadores_dos_itens(s.conn, ids)
    return [
        refs.get(i["id"], {"id": i["id"]})
        | {
            "conversa": i.get("conversa_nome"),
            "remetente": _remetente(i),
            "trecho": trecho(i.get("texto") or i.get("transcricao")),
            "similaridade": (i.get("busca") or {}).get("similaridade"),
        }
        | _campo_voz(vozes.get(i["id"]))
        | ({"marcadores": marcas[i["id"]]} if i["id"] in marcas else {})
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


def _campo_voz(f: dict | None) -> dict:
    """``falante_voz`` só no item que tem voz: sem a chave nos demais, que poupa espaço no modo compacto."""
    return {"falante_voz": falante_voz(f)} if f else {}


def _itens_compactos(s, achados: list[dict], ids: list[int], modo: str) -> list[dict]:
    """Só o que se precisa para contar e localizar: sem link, fonte, hashes, origem e anexos. Mensagem repetida na
    mesma página (a mesma lista reenviada a vários grupos) vira ``{"igual_a": <id da 1ª>}`` em vez do trecho."""
    base = basicos(s.conn, ids, s.cc.timezone)
    vozes = falantes(s.conn, ids)
    vistos: dict[str, int] = {}
    itens = []
    for i in achados:
        texto = normalizar(i.get("texto") or i.get("transcricao"))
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
            | _campo_voz(vozes.get(i["id"]))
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


def _markdown_itens(conn: sqlite3.Connection, cc, conversa_id: int, rows: list[sqlite3.Row], cabecalho_email: bool):
    """Os itens em markdown, no mesmo formato do Pacote para IA, e se algum traz a linha do falante (voz).

    A linha "Falante (voz)" é acrescentada aqui e não no formato do pacote: o Pacote para IA e seu manifesto não
    mudam. Vem logo depois do cabeçalho do item, separada do remetente (quem enviou pode não ser quem fala)."""
    p = ParamsMarkdown(conversas=[conversa_id])
    c = {"id": conversa_id, "categoria": "emails" if cabecalho_email else "conversa"}
    blocos, _, _ = _blocos(conn, p, cc.timezone, c, Remetentes(conn))
    por_id = {b.id: b for b in blocos}
    escolhidos = [por_id[r["id"]] for r in rows if r["id"] in por_id]
    vozes = falantes(conn, [b.id for b in escolhidos])
    for b in escolhidos:
        if b.id in vozes:
            cabeca, _, resto = b.texto.partition("\n")
            b.texto = "\n".join([cabeca, f"  Falante (voz): {falante_voz(vozes[b.id])}", *([resto] if resto else [])])
    return escolhidos, bool(vozes)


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
) -> dict:
    limite_itens, offset = _teto(limite_itens, LIM_ITENS_CONVERSA), max(0, int(offset))
    params = {"conversa_id": conversa_id, "de": de, "ate": ate, "offset": offset, "limite_itens": limite_itens}
    with SessaoCaso(ctx, caso, "ler_conversa", params) as s:
        p = ParamsMarkdown(conversas=[conversa_id], de=de, ate=ate)
        rows = itens_da_conversa(s.conn, p, s.cc.timezone, conversa_id)
        if not rows:
            raise ErroFerramenta(f"Conversa {conversa_id} sem itens (ou inexistente) no recorte.")
        conv = s.conn.execute(
            "SELECT nome, rotulo, numero, jid, tipo, app FROM conversas WHERE id = ?", (conversa_id,)
        ).fetchone()
        email = _tem_email(s.conn, conversa_id)
        blocos, tem_voz = _markdown_itens(s.conn, s.cc, conversa_id, rows, email)
        pagina, usados, truncado, proximo = [], 0, False, None
        for k, b in enumerate(blocos[offset : offset + limite_itens]):
            if pagina and usados + len(b.texto) > ctx.cfg.mcp.max_caracteres:
                truncado, proximo = True, offset + k
                break
            pagina.append(b)
            usados += len(b.texto) + 1
        if proximo is None and offset + len(pagina) < len(blocos):
            proximo = offset + len(pagina)
        resp = {
            "aviso": AVISO,
            "conversa": {
                "id": conversa_id,
                "nome": conv["rotulo"] or conv["nome"] or format_phone(conv["numero"]) or conv["jid"],
                "tipo": conv["tipo"],
                "app": conv["app"],
            },
            "total_itens": len(blocos),
            "offset": offset,
            "proximo_offset": proximo,
            "truncado": truncado,
            "markdown": "\n".join(b.texto for b in pagina),
        }
        if tem_voz and any("  Falante (voz): " in b.texto for b in pagina):
            resp["aviso_voz"] = AVISO_VOZ
        return s.saida(resp, [b.id for b in pagina], truncado)


def ler_item(ctx: Contexto, caso: str, item_id: int, contexto: int = 3) -> dict:
    contexto = _teto(contexto, LIM_CONTEXTO, 0)
    with SessaoCaso(ctx, caso, "ler_item", {"item_id": item_id, "contexto": contexto}) as s:
        r = s.conn.execute(
            f"SELECT a.conversa_id FROM audios a WHERE a.id = ? AND {ativa()} AND {principal()}", (item_id,)
        ).fetchone()
        if r is None or r[0] is None:
            raise ErroFerramenta(f"Item #{item_id} não encontrado (ou de fonte fora do caso, ou cópia de outro item).")
        cid = r[0]
        rows = itens_da_conversa(s.conn, ParamsMarkdown(conversas=[cid]), s.cc.timezone, cid)
        pos = next((k for k, x in enumerate(rows) if x["id"] == item_id), None)
        if pos is None:
            raise ErroFerramenta(f"Item #{item_id} fora do recorte padrão (por exemplo, atividade do aparelho).")
        janela = rows[max(0, pos - contexto) : pos + contexto + 1]
        blocos, tem_voz = _markdown_itens(s.conn, s.cc, cid, janela, _tem_email(s.conn, cid))
        ids = [b.id for b in blocos]
        refs = referencias(s.conn, [item_id], s.cc.timezone)
        resp = {
            "aviso": AVISO,
            "item": refs.get(item_id),
            "conversa_id": cid,
            "markdown": "\n".join(b.texto for b in blocos)[: ctx.cfg.mcp.max_caracteres],
            "marcado": f"#{item_id}",
        }
        if tem_voz:
            resp["aviso_voz"] = AVISO_VOZ
        return s.saida(resp, ids)


def listar_pessoas(
    ctx: Contexto, caso: str, busca: str | None = None, tipo: str | None = None, limite: int = 100
) -> dict:
    limite = _teto(limite, 500)
    with SessaoCaso(ctx, caso, "listar_pessoas", {"busca": busca, "tipo": tipo, "limite": limite}) as s:
        todas = entidades.listar(s.conn, tipo=tipo, busca=busca)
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
        return s.saida(resp)
