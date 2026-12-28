"""Cruzamento entre casos pelo MCP: ``cruzar_casos``, ``onde_aparece``, ``buscar_entre_casos`` e
``mensagens_em_comum``.

Que caso entra, nesta ordem: escopo do token → acesso do usuário → barreira de envio a LLM externo (vale também para o
token admin) → autorização de cruzamento (o token admin é dispensado). O caso fora do escopo ou sem acesso não existe,
nem em contagem. O que está no escopo e ficou de fora aparece em ``fora``, com o motivo, para o Claude não concluir
"não achei" sobre um caso que não consultou. Nenhum caso é migrado.
"""

from __future__ import annotations

import contextlib
import json
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from types import SimpleNamespace

from fastapi import HTTPException

from kinsight import entre_casos
from kinsight.api.routes.audios import listar as listar_itens_api
from kinsight.auth import casos_do_token, registrar_uso
from kinsight.casos import CasoErro, ConfigCaso, abrir_caso
from kinsight.db import SCHEMA_VERSION, audit
from kinsight.entre_casos import auditoria, elegiveis, mensagens
from kinsight.export.markdown.formato import hora_local
from kinsight.mcp.barreira import RECUSA_SEM_AUTORIZACAO, Recusa, conferir_instalacao, liberado
from kinsight.mcp.biometria import AVISO_ROSTO
from kinsight.mcp.ferramentas import _itens_completos
from kinsight.mcp.formato import AVISO, AVISO_VOZ
from kinsight.mcp.nucleo import Contexto, ErroFerramenta, conferir_permissao, teto
from kinsight.query import Filtros

log = logging.getLogger("kinsight.mcp")

LIM_CHAVES = 100
LIM_PROVAS = 10
LIM_POR_CASO = 20
LIM_MENSAGENS = 100

ROTULO_PAPEL = dict.fromkeys(
    ("titular", "aparelho", "grupo", "conversa", "membro", "agenda", "arquivo", "pix", "conta_google"),
    "observado no material",
) | {
    "citado": "achado por regra, não conferido",
    "pessoa": "confirmado pelo analista",
    "pessoa_sugerida": "sugestão não confirmada",
}
SINAIS = {
    "servico": "serviço ou banco",
    "circulacao": "arquivo em circulação",
    "grupo_grande": "grupo grande",
    "lista": "só em lista de CNPJs",
}
MOTIVOS = {
    "sem_llm_externo": RECUSA_SEM_AUTORIZACAO,
    "sem_autorizacao": "Sem autorização registrada para o cruzamento entre casos.",
    "sem_indice": "Sem índice para o cruzamento entre casos.",
    "indisponivel": "Caso indisponível (pasta movida, disco desconectado ou mudança de pasta em andamento).",
    "versao_antiga": "Banco de versão antiga.",
}
# motivo -> (nome na resposta, o que fazer). Os dois sem entrada só saem contados, como em listar_casos, que não diz
# quais casos do token estão sem autorização para LLM externo ou indisponíveis.
_NOMEADOS = {
    "sem_autorizacao": (
        "sem_autorizacao_de_cruzamento",
        "Registre a autorização para o cruzamento nas Configurações do caso.",
    ),
    "sem_indice": (
        "sem_indice",
        "Rode a operação Indexar para o cruzamento entre casos (kinsight entre-casos indexar).",
    ),
    "versao_antiga": ("banco_de_versao_antiga", "Banco de versão antiga: abra o caso uma vez."),
}
ATENCAO_FORA = "Há casos não consultados (campo fora): não achar aqui não quer dizer que não exista neles."


# ─── sessão ──────────────────────────────────────────────────────────────────


def _recusar(ctx: Contexto, ferramenta: str, motivo: str, caso: str | None = None) -> None:
    audit(ctx.inst, ctx.quem, "mcp_recusado", caso, ctx.detalhes(ferramenta=ferramenta, motivo=motivo), ctx.ip)
    registrar_uso(ctx.inst, ctx.token["id"], caso, ferramenta, motivo=motivo)


@contextlib.contextmanager
def _sessao(ctx: Contexto, ferramenta: str, params: dict, casos: list[str] | None):
    """Permissões e instalação antes de tudo; dá o que as três ferramentas passam à escolha dos casos. A recusa
    (inclusive a do caso pedido pelo nome e fora do alcance) fica na instância."""
    try:
        conferir_permissao(ctx, ferramenta, params)
        conferir_instalacao(ctx.cfg)
    except Recusa as e:
        _recusar(ctx, ferramenta, str(e))
        raise
    escopo = None if ctx.admin else casos_do_token(ctx.token)
    try:
        yield {
            "casos": casos or None,
            "escopo": escopo,
            "barreira": lambda cc: liberado(ctx.cfg, cc),
            "dispensar_autorizacao": ctx.admin,
        }
    except auditoria.AuditoriaErro as e:
        raise ErroFerramenta(str(e)) from None
    except CasoErro as e:  # caso pedido que não existe, sem acesso ou fora do token: a mesma resposta
        # o slug vem do cliente: só entra no registro de uso se for de um caso que existe
        existentes = {r[0] for r in ctx.inst.execute("SELECT slug FROM casos")}
        _recusar(
            ctx,
            ferramenta,
            str(e),
            next((s for s in casos or () if s in existentes and str(e).endswith(f": {s}")), None),
        )
        raise Recusa(str(e)) from None
    except ValueError as e:
        raise ErroFerramenta(str(e)) from None


def _registrar_usos(ctx: Contexto, ferramenta: str, itens: dict[str, int], fora: dict[str, list[dict]]) -> None:
    """Um registro por caso consultado e um de recusa por caso do token que ficou de fora."""
    for slug, n in itens.items():
        registrar_uso(ctx.inst, ctx.token["id"], slug, ferramenta, n)
    for motivo, lista in fora.items():
        for c in lista:
            registrar_uso(ctx.inst, ctx.token["id"], c["slug"], ferramenta, motivo=MOTIVOS[motivo])
    if not itens and not any(fora.values()):
        registrar_uso(ctx.inst, ctx.token["id"], None, ferramenta)


# ─── formato ─────────────────────────────────────────────────────────────────


def _fora(fora: dict[str, list[dict]]) -> dict:
    saida: dict = {}
    if n := len(fora.get("sem_llm_externo") or ()):
        saida["sem_autorizacao_llm_externo"] = {
            "quantos": n,
            "o_que_fazer": "Registre a autorização para LLM externo nas Configurações do caso.",
        }
    if n := len(fora.get("indisponivel") or ()):
        saida["indisponiveis"] = {"quantos": n, "o_que_fazer": "Confira a pasta e o disco do caso."}
    for motivo, (nome, fazer) in _NOMEADOS.items():
        if lista := fora.get(motivo):
            saida[nome] = {"casos": [{"caso": c["slug"], "nome": c["nome"]} for c in lista], "o_que_fazer": fazer}
    return saida


def _cabecalho(r: dict, n: int, sozinho: str) -> dict:
    """Aviso, quem ficou de fora e o alerta quando não há dois casos."""
    saida: dict = {"aviso": AVISO, "aviso_cruzamento": entre_casos.consulta.AVISO}
    if fora := _fora(r["fora"]):
        saida |= {"fora": fora, "atencao": ATENCAO_FORA}
    if n == 0:
        saida["observacao"] = "Nenhum caso pôde ser consultado: não há o que cruzar."
    elif n == 1:
        saida["observacao"] = sozinho
    return saida


def _casos(r: dict) -> list[dict]:
    return [
        {
            "caso": c["slug"],
            "nome": c["nome"],
            "fuso": c["fuso"],
            "indexado_em": hora_local(c["atualizado_em"], c["fuso"]),
            "indice_desatualizado": c["desatualizado"],
        }
        for c in r["casos"]
    ]


def _pares(pares: list[dict]) -> list[dict]:
    return [{k: v for k, v in p.items() if v is not None} for p in pares]


def _quando(epoch: int | None, fuso: str) -> str | None:
    return None if epoch is None else hora_local(datetime.fromtimestamp(epoch, UTC).isoformat(), fuso)


def _papel(p: dict, fuso: str) -> dict:
    saida = {
        "papel": p["papel"],
        "rotulo": ROTULO_PAPEL[p["papel"]],
        "itens": p["itens"],
        "conversas": p["conversas"],
        "primeira": _quando(p["primeira"], fuso),
        "ultima": _quando(p["ultima"], fuso),
        "sinal": SINAIS.get(p["sinal"], p["sinal"]),
    }
    return {k: v for k, v in saida.items() if v is not None}


def _tamanho(resposta: dict) -> int:
    return len(json.dumps(resposta, ensure_ascii=False))


def _aviso_corte(resposta: dict, o_que: str) -> None:
    resposta["truncado"] = True
    resposta["aviso_corte"] = f"Resposta cortada no limite de caracteres: {o_que}."


# ─── cruzar_casos ────────────────────────────────────────────────────────────


def cruzar_casos(
    ctx: Contexto,
    casos: list[str] | None = None,
    tipos: list[str] | None = None,
    forca_min: str = "media",
    incluir_circulacao: bool = False,
    incluir_sugestoes: bool = False,
    limite: int = 30,
    offset: int = 0,
) -> dict:
    limite, offset = teto(limite, LIM_CHAVES, 0), max(0, int(offset))
    final: dict = {}

    def formatar(r: dict, cortado: bool) -> dict:
        fusos = {c["slug"]: c["fuso"] for c in r["casos"]}
        saida = _cabecalho(r, len(r["casos"]), "Só um caso participa: não há o que cruzar.")
        saida |= {
            "casos": _casos(r),
            "mesma_extracao": r["pares_mesma_extracao"],
            "total_chaves": r["total"],
            "por_forca": r["totais"],
            "ocultas": r["ocultos"],
            "offset": offset,
            "chaves": [
                {
                    "tipo": c["tipo"],
                    "valor": c["exibir"],
                    "uso": c["uso"],
                    "forca": c["forca"],
                    "casos": [
                        {
                            "caso": k["slug"],
                            "gravado": k["gravado"],
                            "papeis": [_papel(p, fusos[k["slug"]]) for p in k["papeis"]],
                        }
                        for k in c["casos"]
                    ],
                    "pares": _pares(c["pares"]),
                }
                for c in r["chaves"]
            ],
        }
        proximo = offset + (len(r["chaves"]) if cortado else limite)
        saida["proximo_offset"] = proximo if limite and proximo < r["total"] else None
        if cortado:
            _aviso_corte(saida, "continue em proximo_offset")
        return saida

    def podar(r: dict) -> None:
        cortado = False
        while len(r["chaves"]) > 1 and _tamanho(formatar(r, cortado)) > ctx.cfg.mcp.max_caracteres:
            r["chaves"].pop()  # nunca parte uma chave: o que não couber fica para a próxima página
            cortado = True
        final.update(formatar(r, cortado))

    params = {"incluir_sugestoes": bool(incluir_sugestoes)}
    with _sessao(ctx, "cruzar_casos", params, casos) as escolha:
        r = entre_casos.cruzar(
            ctx.inst,
            ctx.usuario,
            tipos=tipos,
            forca_min=forca_min,
            incluir_circulacao=incluir_circulacao,
            incluir_sugestoes=incluir_sugestoes,
            limite=limite,
            offset=offset,
            podar=podar,
            acao="mcp_cruzar_casos",
            extra={"token": ctx.token["id"], "token_nome": ctx.token["nome"]},
            ip=ctx.ip,
            **escolha,
        )
    usos = {c["slug"]: sum(k["slug"] == c["slug"] for x in r["chaves"] for k in x["casos"]) for c in r["casos"]}
    _registrar_usos(ctx, "cruzar_casos", usos, r["fora"])
    return final


# ─── onde_aparece ────────────────────────────────────────────────────────────


def _prova(p: dict) -> dict:
    # ``visuais`` é das miniaturas da tela
    saida = {k: v for k, v in p.items() if k != "visuais" and v not in (None, [], "")}
    if fonte := saida.get("fonte"):
        saida["fonte"] = {k: v for k, v in fonte.items() if v is not None}
    return saida


def onde_aparece(
    ctx: Contexto,
    chave: str,
    casos: list[str] | None = None,
    provas: int = 3,
    incluir_sugestoes: bool = False,
) -> dict:
    provas = teto(provas, LIM_PROVAS, 0)
    final: dict = {}

    def formatar(r: dict, cortado: bool) -> dict:
        fusos = {c["slug"]: c["fuso"] for c in r["casos"]}
        saida = _cabecalho(r, len(r["casos"]), "Só um caso foi consultado: não há com o que cruzar.")
        saida |= {
            "consultadas": r["consultadas"],
            "casos": _casos(r),
            "mesma_extracao": r["pares_mesma_extracao"],
            "chaves": [
                {
                    "tipo": c["tipo"],
                    "valor": c["exibir"],
                    "uso": c["uso"],
                    "forca": c["forca"],
                    "ignorada_na_instalacao": c["ignorado"],
                    "casos": [
                        {
                            "caso": k["slug"],
                            "gravado": k["gravado"],
                            "papeis": [
                                _papel(p, fusos[k["slug"]]) | {"provas": [_prova(v) for v in p["provas"]]}
                                for p in k["papeis"]
                            ],
                        }
                        | ({"aviso_indice": k["aviso"]} if k["aviso"] else {})
                        for k in c["casos"]
                    ],
                    "pares": _pares(c["pares"]),
                }
                for c in r["chaves"]
            ],
        }
        if cortado:
            _aviso_corte(saida, "há menos provas que o pedido; restrinja os casos para ver mais")
        return saida

    def grande(r: dict) -> bool:
        return _tamanho(formatar(r, True)) > ctx.cfg.mcp.max_caracteres

    def podar(r: dict) -> None:
        cortado = _tamanho(formatar(r, False)) > ctx.cfg.mcp.max_caracteres
        if cortado:
            papeis = [p for c in r["chaves"] for k in c["casos"] for p in k["papeis"]]
            for n in range(provas - 1, -1, -1):
                for p in papeis:
                    del p["provas"][n:]
                if not grande(r):
                    break
            for c in reversed(r["chaves"]):
                while len(c["casos"]) > 1 and grande(r):
                    c["casos"].pop()
        final.update(formatar(r, cortado))

    params = {"incluir_sugestoes": bool(incluir_sugestoes)}
    with _sessao(ctx, "onde_aparece", params, casos) as escolha:
        r = entre_casos.onde_aparece(
            ctx.inst,
            ctx.usuario,
            chave,
            provas=provas,
            incluir_sugestoes=incluir_sugestoes,
            podar=podar,
            acao="mcp_onde_aparece",
            extra={"token": ctx.token["id"], "token_nome": ctx.token["nome"]},
            ip=ctx.ip,
            **escolha,
        )
    usos = {
        c["slug"]: len(
            {
                v["item"]
                for x in r["chaves"]
                for k in x["casos"]
                if k["slug"] == c["slug"]
                for p in k["papeis"]
                for v in p["provas"]
                if v["item"]
            }
        )
        for c in r["casos"]
    }
    _registrar_usos(ctx, "onde_aparece", usos, r["fora"])
    return final


# ─── buscar_entre_casos ──────────────────────────────────────────────────────


def _buscar_no_caso(ctx: Contexto, s: elegiveis.Situacao, filtros: Callable[[], Filtros], limite: int) -> dict:
    cc: ConfigCaso = s.config
    # só chega aqui banco no esquema atual, então abrir não migra
    conn = abrir_caso(s.caso)
    try:
        r = listar_itens_api(conn, cc, ctx.cfg, ctx.usuario, filtros(), "ts", "asc", 0, limite, "exata")
        sessao = SimpleNamespace(conn=conn, cc=cc, biometria=ctx.pode("biometria"))
        itens = _itens_completos(sessao, r["itens"], [i["id"] for i in r["itens"]])
        for i in itens:
            if i.get("link"):  # o mesmo #N existe em cada caso: o link diz em qual abrir
                i["link"] += f"&caso={s.caso.slug}"
    finally:
        conn.close()
    return {"caso": s.caso.slug, "nome": s.caso.nome, "total": r["total"], "itens": itens}


def buscar_entre_casos(
    ctx: Contexto,
    consulta: str,
    casos: list[str] | None = None,
    de: str | None = None,
    ate: str | None = None,
    limite_por_caso: int = 10,
) -> dict:
    consulta = (consulta or "").strip()
    limite = teto(limite_por_caso, LIM_POR_CASO)
    with _sessao(ctx, "buscar_entre_casos", {}, casos) as escolha:
        if not consulta:
            raise ErroFerramenta("Informe o que buscar (consulta).")
        try:
            for d in (de, ate):
                if d:
                    date.fromisoformat(d)
        except ValueError:
            raise ErroFerramenta("de e ate são datas AAAA-MM-DD.") from None
        pedidos = escolha.pop("casos")
        with elegiveis.participantes(ctx.inst, ctx.usuario, pedidos, precisa_indice=False, **escolha) as (dentro, fora):
            fora["versao_antiga"] = [
                {"slug": s.caso.slug, "nome": s.caso.nome} for s in dentro if s.esquema != SCHEMA_VERSION
            ]
            dentro = [s for s in dentro if s.esquema == SCHEMA_VERSION]
            blocos, consultados = [], []
            for s in dentro:
                try:
                    blocos.append(_buscar_no_caso(ctx, s, lambda: Filtros(q=consulta, de=de, ate=ate), limite))
                    consultados.append(s)
                except HTTPException as e:
                    blocos.append({"caso": s.caso.slug, "nome": s.caso.nome, "erro": str(e.detail)})
                except Exception:  # um caso com o banco ruim não derruba a busca nos outros
                    log.exception("Busca entre casos falhou no caso %s", s.caso.slug)
                    blocos.append(
                        {"caso": s.caso.slug, "nome": s.caso.nome, "erro": "Não foi possível buscar neste caso."}
                    )
        resp = _cabecalho({"fora": fora}, len(dentro), "Só um caso foi consultado: não há com o que cruzar.")
        resp |= {"consulta": consulta, "de": de, "ate": ate, "casos": blocos}
        if any("falante_voz" in i for b in blocos for i in b.get("itens", ())):
            resp["aviso_voz"] = AVISO_VOZ
        if any("rostos" in i for b in blocos for i in b.get("itens", ())):
            resp["aviso_rosto"] = AVISO_ROSTO
        while _tamanho(resp) > ctx.cfg.mcp.max_caracteres:
            maior = max(reversed(blocos), key=lambda b: len(b.get("itens", ())), default=None)
            if not maior or not maior.get("itens"):
                break
            maior["itens"].pop()
            _aviso_corte(resp, "há menos itens por caso que o total; use buscar_itens no caso")
        _auditar_busca(ctx, consultados, blocos, {"pesquisa": consulta, "de": de, "ate": ate})
    usos = {b["caso"]: len(b["itens"]) for b in blocos if "itens" in b}
    _registrar_usos(ctx, "buscar_entre_casos", usos, fora)
    for b in blocos:
        if "erro" in b:
            registrar_uso(ctx.inst, ctx.token["id"], b["caso"], "buscar_entre_casos", motivo="Falha na busca.")
    return resp


def _auditar_busca(ctx: Contexto, consultados: list, blocos: list[dict], pesquisa: dict) -> None:
    por_slug = {b["caso"]: b for b in blocos}
    por_caso = []
    for s in consultados:
        b = por_slug[s.caso.slug]
        ids = [i["id"] for i in b["itens"]]
        # o texto pesquisado só vai para o caso em que achou alguma coisa
        detalhes = {"itens": ids, "n_itens": len(ids), "total": b["total"]} | (pesquisa if b["total"] else {})
        por_caso.append((s.caso, detalhes))
    auditoria.registrar(
        ctx.inst,
        ctx.quem,
        "mcp_buscar_entre_casos",
        por_caso,
        pesquisa,
        extra={"token": ctx.token["id"], "token_nome": ctx.token["nome"]},
        ip=ctx.ip,
    )


# ─── mensagens_em_comum ──────────────────────────────────────────────────────


def mensagens_em_comum(
    ctx: Contexto,
    caso_a: str,
    caso_b: str,
    conversa_a: int | None = None,
    conversa_b: int | None = None,
    diferenca: str | None = None,
    listar: bool = False,
    limite: int = 30,
    offset: int = 0,
) -> dict:
    limite, offset = teto(limite, LIM_MENSAGENS), max(0, int(offset))
    listar = listar or conversa_a is not None or conversa_b is not None
    lista = "mensagens" if listar else "conversas"
    final: dict = {}

    def formatar(r: dict, cortado: bool) -> dict:
        saida = _cabecalho(r, len(r["casos"]), "Só um dos dois casos foi consultado: nada foi comparado.")
        saida |= {
            "aviso_cruzamento": mensagens.AVISO,
            "casos": _casos(r),
            "comparado": r["comparado"],
            "mesma_extracao": r["pares_mesma_extracao"],
            "total": r["total"],
            "offset": offset,
        }
        if listar:
            saida["mensagens"] = [
                {"diferencas": m["diferencas"]} | {x: _prova(m[x]) for x in ("a", "b")} for m in r["mensagens"]
            ]
            fim, total = offset + len(r["mensagens"]), r["total"]
        else:
            # o resumo vem inteiro do núcleo; a página é feita em ``podar``
            saida |= {k: r[k] for k in ("casadas", "descartadas", "diferencas", "total_conversas")}
            fuso = r["casos"][0]["fuso"] if r["casos"] else None
            saida["conversas"] = [c | {k: _quando(c[k], fuso) for k in ("primeira", "ultima")} for c in r["conversas"]]
            fim, total = offset + len(r["conversas"]), r["total_conversas"]
        saida["proximo_offset"] = fim if r[lista] and fim < total else None
        if cortado:
            _aviso_corte(saida, "continue em proximo_offset")
        return saida

    def podar(r: dict) -> None:
        if not listar:
            r["conversas"] = r["conversas"][offset : offset + limite]
        cortado = False
        while len(r[lista]) > 1 and _tamanho(formatar(r, cortado)) > ctx.cfg.mcp.max_caracteres:
            r[lista].pop()
            cortado = True
        final.update(formatar(r, cortado))

    with _sessao(ctx, "mensagens_em_comum", {}, [caso_a, caso_b]) as escolha:
        pedidos = escolha.pop("casos")
        comum = {
            "diferenca": diferenca,
            "podar": podar,
            "acao": "mcp_mensagens_em_comum",
            "extra": {"token": ctx.token["id"], "token_nome": ctx.token["nome"]},
            "ip": ctx.ip,
        } | escolha
        if listar:
            r = mensagens.listar(
                ctx.inst,
                ctx.usuario,
                *pedidos,
                conversa_a=conversa_a,
                conversa_b=conversa_b,
                limite=limite,
                offset=offset,
                **comum,
            )
        else:
            r = mensagens.resumo(ctx.inst, ctx.usuario, *pedidos, **comum)
    n = len(r.get("mensagens", ()))
    _registrar_usos(ctx, "mensagens_em_comum", {c["slug"]: n for c in r["casos"]}, r["fora"])
    return final
