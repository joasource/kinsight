"""O que o analista já decidiu, visto pelo MCP: marcadores, fatos, dossiês e fios (``resumo_analise``,
``listar_fatos`` e ``ler_dossie``).

Para o Claude não repetir trabalho e não tomar sugestão por fato. A regra é a do resto do kinsight: só o que o analista
**confirmou** sai por padrão; o que a IA extraiu e ninguém revisou só sai com ``incluir_sugestoes=true`` e sempre
rotulado. Nome de pessoa só aparece quando a associação nome → pessoa foi confirmada (a síntese também guarda a
**sugerida**, e esse nome nunca sai daqui). Fato descartado pelo analista nunca sai.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight import sintese as sint
from kinsight.mcp.formato import AVISO, ORIGEM
from kinsight.mcp.nucleo import Contexto, ErroFerramenta, SessaoCaso, teto
from kinsight.query import ativa, principal

LIM_FATOS = 100
SECOES_DOSSIE = ("sintese", "pessoas", "cronologia", "pontos_atencao")
ESTADO_FIO = {
    "acompanhar": "o analista marcou para acompanhar",
    "resolvido": "o analista marcou como resolvido",
    "pendente": "ainda não revisado pelo analista",
}

AVISO_SINTESE = (
    "Fatos, dossiês e fios foram extraídos pela IA e só valem como fato depois que o analista confirma. Aqui sai o "
    "que ele confirmou; com incluir_sugestoes=true vêm também as sugestões, rotuladas. Nomes de pessoas só aparecem "
    "quando o analista confirmou quem é; senão o nome vem como foi citado na conversa."
)


def _estados(incluir_sugestoes: bool) -> tuple[str, ...]:
    return ("confirmado", "sugerido") if incluir_sugestoes else ("confirmado",)


def _origem(estado: str) -> str:
    return ORIGEM["confirmado" if estado == "confirmado" else "ia"]


def _pessoa_confirmada(conn: sqlite3.Connection, nome: str, conversa_id: int | None) -> dict:
    """O nome como foi citado e, só se o analista **confirmou** a quem ele se refere (e a pessoa está ativa), a pessoa.
    ``sintese._identificar`` também devolve a associação sugerida: aqui ela não passa."""
    citado = {"citado_como": nome}
    r = sint._identificar(conn, nome, conversa_id)
    if r.get("estado") != "confirmado":
        return citado
    ativa_ = conn.execute("SELECT 1 FROM entidades WHERE id = ? AND estado = 'ativa'", (r["entidade_id"],)).fetchone()
    return citado | {"pessoa": r["entidade"], "entidade_id": r["entidade_id"]} if ativa_ else citado


def _itens_ativos(conn: sqlite3.Connection, ids: list[int]) -> set[int]:
    """Dos itens citados, os de fonte que continua no caso: a IA pode ter citado item de fonte tirada depois."""
    ids = sorted({i for i in ids if isinstance(i, int)})
    if not ids:
        return set()
    marcas = ",".join("?" * len(ids))
    return {r[0] for r in conn.execute(f"SELECT a.id FROM audios a WHERE a.id IN ({marcas}) AND {ativa()}", ids)}


def resumo_analise(ctx: Contexto, caso: str) -> dict:
    with SessaoCaso(ctx, caso, "resumo_analise", {}) as s:
        c = s.conn

        def contagem(sql: str) -> dict:
            return {k if k is not None else "": n for k, n in c.execute(sql)}

        comentarios = {r["nome"]: r["comentario"] for r in c.execute("SELECT nome, comentario FROM marcadores")}
        marcadores = [
            {"nome": tag, "itens": n, **({"comentario": comentarios[tag]} if comentarios.get(tag) else {})}
            for tag, n in c.execute(
                f"SELECT t.tag, count(*) AS n FROM audio_tags t JOIN audios a ON a.id = t.audio_id "
                f"WHERE {ativa()} AND {principal()} GROUP BY t.tag ORDER BY t.tag"
            )
        ]
        pan = sint.panorama(c)
        dossies = [
            dict(r)
            for r in c.execute(
                "SELECT d.conversa_id, coalesce(v.rotulo, v.nome, v.numero, v.jid) AS nome, "
                "d.revisado_em IS NOT NULL AS revisado FROM dossies d JOIN conversas v ON v.id = d.conversa_id "
                "ORDER BY d.conversa_id"
            )
        ]
        filtro_ia = f"JOIN audios a ON a.id = l.audio_id WHERE {ativa()} AND {principal()}"
        tot_ia = c.execute(
            f"SELECT count(*) AS analisados, "
            f"coalesce(sum(CASE WHEN l.herdado_de IS NOT NULL THEN 1 ELSE 0 END), 0) AS herdados, "
            f"coalesce(sum(CASE WHEN l.trechos_ok = 0 THEN 1 ELSE 0 END), 0) AS trechos_divergentes, "
            f"coalesce(sum(CASE WHEN l.relevancia >= 2 AND l.triagem IS NULL THEN 1 ELSE 0 END), 0) "
            f"AS pendentes_relevantes "
            f"FROM llm_itens l {filtro_ia}"
        ).fetchone()
        rel_ia = {str(n): 0 for n in range(4)}
        for rel, n in c.execute(
            f"SELECT l.relevancia, count(*) FROM llm_itens l {filtro_ia} GROUP BY l.relevancia ORDER BY l.relevancia"
        ):
            if rel is not None:
                rel_ia[str(rel)] = n
        estados_ia = {"pendente": 0, "confirmado": 0, "ajustado": 0, "descartado": 0}
        for est, n in c.execute(
            f"SELECT coalesce(l.triagem, 'pendente'), count(*) FROM llm_itens l {filtro_ia} GROUP BY 1"
        ):
            estados_ia[est] = n
        categorias_ia = [
            {"chave": r["categoria"], "itens": r["n"], "relevancia_alta": r["alta"]}
            for r in c.execute(
                f"SELECT lc.categoria, count(*) AS n, "
                f"coalesce(sum(CASE WHEN l.relevancia >= 2 THEN 1 ELSE 0 END), 0) AS alta "
                f"FROM llm_item_categorias lc JOIN llm_itens l ON l.audio_id = lc.audio_id "
                f"{filtro_ia} GROUP BY lc.categoria ORDER BY n DESC, lc.categoria"
            )
        ]
        resp = {
            "aviso": AVISO,
            "aviso_sintese": AVISO_SINTESE,
            "marcadores": marcadores,
            "relevancia_dada_pelo_analista": contagem(
                f"SELECT r.relevancia, count(*) FROM revisoes r JOIN audios a ON a.id = r.audio_id "
                f"WHERE {ativa()} AND {principal()} GROUP BY r.relevancia ORDER BY r.relevancia"
            ),
            "triagem_ia": {
                "analisados": tot_ia["analisados"],
                "herdados": tot_ia["herdados"],
                "trechos_divergentes": tot_ia["trechos_divergentes"],
                "pendentes_relevantes": tot_ia["pendentes_relevantes"],
                "por_relevancia": rel_ia,
                "por_estado_triagem": estados_ia,
                "por_categoria": categorias_ia,
            },
            "fatos": {
                "confirmados_por_tipo": contagem(
                    f"SELECT f.tipo, count(*) FROM fatos f WHERE f.estado = 'confirmado' AND {sint._FATO_ATIVO} "
                    "GROUP BY f.tipo ORDER BY f.tipo"
                ),
                "por_estado": pan["fatos"],  # sugerido = sugestão da IA ainda não revisada
            },
            "dossies": {
                "gerados": len(dossies),
                "revisados": sum(d["revisado"] for d in dossies),
                "conversas": [
                    {"conversa_id": d["conversa_id"], "nome": d["nome"], "revisado": bool(d["revisado"])}
                    for d in dossies
                ],
            },
            "fios_por_estado": pan["fios_estado"],
            "identificadores_decididos": contagem(
                "SELECT decisao, count(*) FROM identificadores_decisoes GROUP BY decisao ORDER BY decisao"
            ),
            "rede": {
                "relacoes_por_estado": contagem("SELECT estado, count(*) FROM rede_relacoes GROUP BY estado"),
                "papeis_por_estado": contagem("SELECT estado, count(*) FROM rede_papeis GROUP BY estado"),
                "intermediarios_confirmados": c.execute(
                    "SELECT count(*) FROM rede_intermediarios WHERE estado = 'confirmado'"
                ).fetchone()[0],
            },
            "vozes_confirmadas": c.execute("SELECT count(*) FROM vozes WHERE estado = 'confirmada'").fetchone()[0],
            "rostos_confirmados": c.execute("SELECT count(*) FROM rosto_grupos WHERE estado = 'confirmada'").fetchone()[
                0
            ],
        }
        return s.saida(resp, [])


def listar_fatos(
    ctx: Contexto,
    caso: str,
    estado: str | None = None,
    tipo: str | None = None,
    conversa_id: int | None = None,
    busca: str | None = None,
    incluir_sugestoes: bool = False,
    limite: int = 30,
    offset: int = 0,
) -> dict:
    limite, offset = teto(limite, LIM_FATOS), max(0, int(offset))
    if estado not in (None, "confirmado", "sugerido"):
        raise ErroFerramenta("estado deve ser confirmado ou sugerido (fato descartado pelo analista não sai).")
    if estado == "sugerido" and not incluir_sugestoes:
        raise ErroFerramenta("Fato sugerido é sugestão da IA ainda não revisada: peça incluir_sugestoes=true.")
    params = {
        "estado": estado, "tipo": tipo, "conversa_id": conversa_id, "busca": busca,
        "incluir_sugestoes": bool(incluir_sugestoes), "limite": limite, "offset": offset,
    }  # fmt: skip
    with SessaoCaso(ctx, caso, "listar_fatos", params) as s:
        estados = (estado,) if estado else _estados(incluir_sugestoes)
        w, p = [sint._FATO_ATIVO, f"f.estado IN ({','.join('?' * len(estados))})"], list(estados)
        if tipo:
            w.append("f.tipo = ?")
            p.append(tipo)
        if conversa_id:
            w.append("f.conversa_id = ?")
            p.append(conversa_id)
        if busca and busca.strip():
            w.append("(f.descricao LIKE ? OR f.partes LIKE ? OR f.valor LIKE ? OR f.trecho LIKE ?)")
            p += [f"%{busca.strip()}%"] * 4
        onde = " AND ".join(w)
        total = s.conn.execute(f"SELECT count(*) FROM fatos f WHERE {onde}", p).fetchone()[0]
        confirmados = s.conn.execute(
            f"SELECT sum(f.valor_num) FROM fatos f WHERE {onde} AND f.estado = 'confirmado'", p
        ).fetchone()[0]
        rows = s.conn.execute(
            f"""SELECT f.id, f.tipo, f.descricao, f.quando, f.valor, f.valor_num, f.partes, f.conversa_id, f.audio_id,
                       f.trecho, f.trecho_confere, f.estado, f.nota, a.ts_local AS data_item
                FROM fatos f JOIN audios a ON a.id = f.audio_id WHERE {onde}
                ORDER BY a.ts_epoch IS NULL, a.ts_epoch, f.id LIMIT ? OFFSET ?""",
            (*p, limite, offset),
        ).fetchall()
        conversas = sint._conversas(s.conn, {r["conversa_id"] for r in rows if r["conversa_id"]})
        fatos = []
        for r in rows:
            fatos.append(
                {
                    "id": r["id"],
                    "origem": _origem(r["estado"]),
                    "tipo": r["tipo"],
                    "descricao": r["descricao"],
                    **({"quando_dito": r["quando"]} if r["quando"] else {}),
                    **({"valor": r["valor"], "valor_reais": r["valor_num"]} if r["valor"] else {}),
                    "item": r["audio_id"],
                    "data_do_item": r["data_item"],
                    "conversa": conversas.get(r["conversa_id"]),
                    # a citação só sai se o texto confere com o item: senão é paráfrase da IA
                    **({"trecho": r["trecho"]} if r["trecho"] and r["trecho_confere"] else {}),
                    "partes": [
                        _pessoa_confirmada(s.conn, nome, r["conversa_id"])
                        for nome in json.loads(r["partes"] or "[]")
                        if isinstance(nome, str)
                    ],
                    **({"nota_do_analista": r["nota"]} if r["nota"] else {}),
                }
            )
        proximo = offset + len(fatos) if offset + len(fatos) < total else None
        resp = {
            "aviso": AVISO,
            "aviso_sintese": AVISO_SINTESE,
            "total": total,
            "offset": offset,
            "proximo_offset": proximo,
            "soma_valores_confirmados_reais": confirmados,
            "fatos": fatos,
        }
        return s.saida(resp, [f["item"] for f in fatos])


def ler_dossie(
    ctx: Contexto,
    caso: str,
    conversa_id: int,
    incluir_sugestoes: bool = False,
    limite_fios: int = 50,
    offset_fios: int = 0,
) -> dict:
    # a conversa grande chega a centenas de fios (a maior parte do tamanho da resposta): vão em páginas
    limite_fios = max(1, min(int(limite_fios), 200))
    offset_fios = max(0, int(offset_fios))
    params = {
        "conversa_id": conversa_id,
        "incluir_sugestoes": bool(incluir_sugestoes),
        "limite_fios": limite_fios,
        "offset_fios": offset_fios,
    }
    with SessaoCaso(ctx, caso, "ler_dossie", params) as s:
        c = s.conn
        if not c.execute(
            f"SELECT 1 FROM audios a WHERE a.conversa_id = ? AND {ativa()} AND {principal()} LIMIT 1", (conversa_id,)
        ).fetchone():
            raise ErroFerramenta(f"Conversa {conversa_id} não encontrada no caso (ou só de fonte fora do caso).")
        d = sint.ver_dossie(c, conversa_id, verificar=True)
        resp: dict = {"aviso": AVISO, "aviso_sintese": AVISO_SINTESE, "conversa": d["conversa"]}
        if d["dossie"] is None:
            return s.saida(resp | {"dossie": None, "status": "Esta conversa ainda não tem dossiê."}, [])
        revisado = bool(d["revisado_em"])
        if not revisado and not incluir_sugestoes:
            return s.saida(
                resp
                | {
                    "dossie": None,
                    "status": "Há dossiê gerado pela IA, ainda não revisado pelo analista. Use "
                    "incluir_sugestoes=true para lê-lo como sugestão da IA.",
                },
                [],
            )
        # itens de fonte que saiu do caso (o texto da IA ainda os cita) não saem nem vão para a auditoria
        validos = _itens_ativos(
            c, [i for sec in SECOES_DOSSIE for e in d["dossie"].get(sec) or [] for i in e.get("audios") or []]
        )
        removidos = 0

        def itens(entrada: dict) -> list[int]:
            nonlocal removidos
            todos = [i for i in entrada.get("audios") or [] if isinstance(i, int)]
            removidos += sum(i not in validos for i in todos)
            return [i for i in todos if i in validos]

        secoes: dict[str, list] = {}
        for sec in SECOES_DOSSIE:
            lista = []
            for e in d["dossie"].get(sec) or []:
                x = {"texto": e.get("texto"), "itens": itens(e)}
                if sec == "pessoas":
                    x = {"nome": e.get("nome"), "papel": e.get("papel"), "itens": x["itens"]} | _pessoa_confirmada(
                        c, e.get("nome") or "", conversa_id
                    )
                    x.pop("citado_como", None)
                elif e.get("data"):
                    x["data"] = e["data"]
                lista.append(x)
            secoes[sec] = lista
        fios = []
        visiveis = [
            f
            for f in d["fios"]
            if f["estado"] != "descartado" and not (f["estado"] == "pendente" and not incluir_sugestoes)
        ]
        total_fios = len(visiveis)
        for f in visiveis[offset_fios : offset_fios + limite_fios]:
            inicio = f["audio_inicio"] if f["audio_inicio"] in _itens_ativos(c, [f["audio_inicio"]]) else None
            fios.append(
                {
                    "texto": f["texto"],
                    "situacao": f["situacao"],
                    "estado": ESTADO_FIO.get(f["estado"], f["estado"]),
                    **({"item_inicial": inicio} if inicio else {}),
                    **({"nota_do_analista": f["nota"]} if f["nota"] else {}),
                }
            )
        resp |= {
            "status": "dossiê gerado pela IA e revisado pelo analista" if revisado else "sugestão da IA, não revisada",
            "origem": ORIGEM["ia_revisada" if revisado else "ia"],
            "gerado_em": d["gerado_em"],
            **({"revisado_em": d["revisado_em"]} if revisado else {}),
            **({"nota_do_analista": d["nota"]} if d["nota"] else {}),
            # o material da conversa mudou depois do dossiê: o texto pode não refletir o que há hoje
            "desatualizado": d["desatualizado"],
            "dossie": secoes,
            "total_fios": total_fios,
            "proximo_offset_fios": offset_fios + limite_fios if offset_fios + limite_fios < total_fios else None,
            "fios": fios,
            **({"itens_de_fonte_fora_do_caso_omitidos": removidos} if removidos else {}),
            "fatos": "use listar_fatos(conversa_id=…) para os fatos desta conversa",
        }
        ids = [i for lista in secoes.values() for e in lista for i in e["itens"]] + [
            f["item_inicial"] for f in fios if "item_inicial" in f
        ]
        return s.saida(resp, list(dict.fromkeys(ids)))
