"""Análise por LLM: perfis disponíveis, panorama do caso, execuções e memória das conversas."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from kinsight.api.deps import CasoAtual, Cfg, CfgCaso, Conn, Inst, SoAdmin, User, client_ip
from kinsight.api.respostas import contrato
from kinsight.api.respostas.llm import (
    BlocoAnalise,
    ConsumoIa,
    ConversaSintese,
    DeteccaoJanela,
    JanelaAplicada,
    LlmResumo,
    MemoriaConversa,
    PerfilCriado,
    PerfisLlm,
    TestePerfil,
    VersaoClassificacao,
)
from kinsight.api.respostas.processamento import EtapaBusca
from kinsight.db import audit
from kinsight.llm.provedores import PREFIXO_DETECTADO, criar_provedor, listar_perfis, perfil_por_nome

router = APIRouter(prefix="/api/llm", tags=["llm"])


@router.get("/perfis", **contrato(PerfisLlm))
def perfis(cfg: Cfg, cc: CfgCaso, _u: User) -> dict:
    """Perfis do config.yaml (sem chaves), os modelos detectados no Ollama e o perfil que o caso usa por padrão."""
    return {
        "perfis": listar_perfis(cfg, cc.llm_perfil),
        "padrao": cc.llm_perfil or cfg.llm.perfil_ativo,
        "autorizacao_externo": bool((cc.autorizacao_llm_externo or "").strip()),
    }


def _perfil(cfg, nome: str):
    """(nome, PerfilLLM) do config.yaml ou detectado no Ollama; 404 se não existe (ou o modelo saiu do Ollama)."""
    try:
        return perfil_por_nome(cfg, nome)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


# {nome:path}: o perfil detectado tem barra no nome (ollama/gemma4:e4b)
@router.get("/perfis/{nome:path}/detectar", **contrato(DeteccaoJanela))
def detectar_perfil(nome: str, cfg: Cfg, inst: Inst, _u=SoAdmin) -> dict:
    """Janela máxima do modelo, situação na GPU e sugestão de janela (não carrega o modelo, não envia dado)."""
    from kinsight.llm.provedores import detectar

    prov = criar_provedor(*_perfil(cfg, nome))
    try:
        return detectar(prov, inst)
    finally:
        prov.fechar()


class Janela(BaseModel):
    context_window: int = Field(ge=4096, le=2_097_152)
    max_tokens_saida: int = Field(ge=256, le=1_048_576)
    forcar: bool = False  # aplicar janela maior mesmo sem comparação real aprovando (fica na auditoria)


@router.post("/perfis/{nome:path}/janela", **contrato(JanelaAplicada))
def aplicar_janela(nome: str, body: Janela, request: Request, cfg: Cfg, inst: Inst, u=SoAdmin) -> dict:
    """Grava janela e teto de resposta do perfil no config.yaml (com cópia de segurança e auditoria) e recarrega
    a configuração do servidor, sem reiniciar. Perfil detectado no Ollama: cria o perfil já com a janela."""
    from kinsight.llm.calibracao import exige_comparacao

    nome, p = _perfil(cfg, nome)
    aviso = exige_comparacao(inst, nome, p.modelo, p.context_window, body.context_window)
    if aviso and not body.forcar:
        raise HTTPException(409, aviso)
    extra = f" · APLICADO SEM COMPARAÇÃO APROVANDO ({aviso})" if aviso else ""
    return _gravar_janela(nome, p, body.context_window, body.max_tokens_saida, extra, cfg, inst, u, request)


class JanelaComparada(BaseModel):
    janela: int = Field(ge=4096, le=2_097_152)


@router.post("/perfis/{nome:path}/janela-comparada", **contrato(JanelaAplicada))
def aplicar_janela_comparada(
    nome: str, body: JanelaComparada, request: Request, cfg: Cfg, inst: Inst, u=SoAdmin
) -> dict:
    """Grava a janela que uma comparação em conversas do caso aprovou (o teto de resposta acompanha). Sem
    «forçar»: maior que a atual, só se a última calibração mostrou que cabe na GPU com folga."""
    from kinsight.llm.calibracao import assinatura_atual, impede_aplicar_comparada, saida_para, ultima_comparacao

    nome, p = _perfil(cfg, nome)
    prov = criar_provedor(nome, p)
    try:
        assinatura = assinatura_atual(prov)
    finally:
        prov.fechar()
    if motivo := impede_aplicar_comparada(
        inst, nome, p.modelo, p.context_window, body.janela, assinatura, gpu=p.tipo == "ollama"
    ):
        raise HTTPException(409, motivo)
    c = ultima_comparacao(inst, nome, p.modelo, body.janela)["tarefa"]
    return _gravar_janela(
        nome, p, body.janela, saida_para(body.janela), f" · pela comparação da tarefa #{c}", cfg, inst, u, request
    )


def _gravar_janela(nome: str, p, cw: int, saida: int, extra: str, cfg, inst, u, request: Request) -> dict:
    """Grava no config.yaml (perfil detectado no Ollama vira perfil novo antes) e audita."""
    from kinsight.llm.calibracao import aplicar_no_config

    if nome not in cfg.llm.perfis:
        nome = _criar(p, None, cfg, inst, u, request)["perfil"]
    try:
        r = aplicar_no_config(nome, cw, saida)
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    audit(
        inst,
        u["login"],
        "llm_janela_aplicar",
        nome,
        f"context_window {r['antes']['context_window']} → {cw} · max_tokens_saida "
        f"{r['antes']['max_tokens_saida']} → {saida} · cópia {r['copia']}" + extra,
        client_ip(request),
    )
    return r


class NovoPerfil(BaseModel):
    nome: str | None = Field(default=None, max_length=64)  # vazio: local-<modelo>


def _criar(p, nome: str | None, cfg, inst, u, request: Request) -> dict:
    from kinsight.llm.calibracao import criar_perfil_no_config, nome_para_perfil

    nome = nome or nome_para_perfil(p.modelo, cfg.llm.perfis)
    try:
        r = criar_perfil_no_config(nome, p)
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    audit(
        inst,
        u["login"],
        "llm_perfil_criar",
        nome,
        f"modelo {p.modelo} (detectado no Ollama) · cópia {r['copia']}",
        client_ip(request),
    )
    return r


@router.post("/perfis/{nome:path}/criar", **contrato(PerfilCriado))
def criar_perfil(nome: str, body: NovoPerfil, request: Request, cfg: Cfg, inst: Inst, u=SoAdmin) -> dict:
    """Fixa no config.yaml um modelo detectado no Ollama, com os ajustes herdados (cópia de segurança e
    auditoria; vale sem reiniciar)."""
    if not nome.startswith(PREFIXO_DETECTADO) or nome in cfg.llm.perfis:
        raise HTTPException(400, "Só um modelo detectado no Ollama vira perfil novo.")
    return _criar(_perfil(cfg, nome)[1], (body.nome or "").strip() or None, cfg, inst, u, request)


@router.post("/perfis/{nome:path}/testar", **contrato(TestePerfil))
def testar(nome: str, cfg: Cfg, _u=SoAdmin) -> dict:
    """Chamada curta com texto sintético (nenhum dado do caso) para conferir conexão e formato."""
    from kinsight.casos import CATEGORIAS_PADRAO
    from kinsight.llm.provedores import ErroLLM
    from kinsight.pipeline.prompt import MEMORIA_VAZIA, esquema_saida, mensagem_bloco, mensagem_sistema

    prov = criar_provedor(*_perfil(cfg, nome))
    itens = [
        {
            "ref": 1,
            "data": "2024-01-10 20:15",
            "duracao": 9,
            "duvidosa": False,
            "texto": "Separa os vinte mil em espécie que o rapaz busca amanhã no galpão.",
        },
        {"ref": 2, "data": "2024-01-10 20:16", "duracao": 3, "duvidosa": False, "texto": "Beleza, bom dia."},
    ]
    msgs = [
        {"role": "system", "content": mensagem_sistema("Teste sintético.", CATEGORIAS_PADRAO)},
        {"role": "user", "content": mensagem_bloco("Conversa fictícia de teste", MEMORIA_VAZIA, itens)},
    ]
    try:
        r = prov.gerar(msgs, esquema_saida(CATEGORIAS_PADRAO), "triagem")
    except ErroLLM as e:
        return {"ok": False, "erro": str(e)}
    finally:
        prov.fechar()
    refs = sorted(x.get("ref") for x in r.dados.get("itens", []))
    return {
        "ok": refs == [1, 2],
        "refs": refs,
        "segundos": round(r.duracao_s, 1),
        "modelo": r.modelo,
        "tokens_entrada": r.tokens_entrada,
        "tokens_saida": r.tokens_saida,
        "resposta": r.dados,
    }


@router.get("/conversas-sintese", **contrato(list[ConversaSintese]))
def conversas_sintese(conn: Conn, _u: User, limite: int = 60) -> list[dict]:
    """Conversas com itens relevantes para a síntese, das que têm mais itens para as que têm menos (para escolher a
    amostra de uma comparação de janelas)."""
    return [
        dict(r)
        for r in conn.execute(
            """
        SELECT a.conversa_id AS id, count(*) AS itens,
               coalesce(nullif(c.rotulo, ''), nullif(c.nome, ''), nullif(c.numero, ''), c.jid) AS nome, c.tipo
        FROM llm_itens l JOIN audios a ON a.id = l.audio_id JOIN conversas c ON c.id = a.conversa_id
        LEFT JOIN revisoes rv ON rv.audio_id = a.id
        WHERE coalesce(l.triagem, '') != 'descartado'
          AND coalesce(rv.relevancia, l.relevancia) >= 2
        GROUP BY a.conversa_id ORDER BY count(*) DESC LIMIT ?""",
            (min(max(limite, 1), 500),),
        )
    ]


@router.get("/resumo", **contrato(LlmResumo))
def resumo(conn: Conn, cc: CfgCaso, _u: User) -> dict:
    """Panorama da análise no caso: cobertura, relevância, categorias, triagem e execuções."""
    q = lambda sql, *p: conn.execute(sql, p).fetchone()[0]  # noqa: E731
    from kinsight.pipeline.conteudo import classificaveis, com_mensagens

    msgs = com_mensagens(conn)
    com_texto = (
        classificaveis(conn) if msgs else q("SELECT count(*) FROM audios WHERE trim(coalesce(transcricao,'')) != ''")
    )
    por_rel = {r[0]: r[1] for r in conn.execute("SELECT relevancia, count(*) FROM llm_itens GROUP BY 1")}
    triagem = {
        r[0] or "pendente": r[1]
        for r in conn.execute("SELECT triagem, count(*) FROM llm_itens WHERE relevancia >= 2 GROUP BY 1")
    }
    nomes = {c.chave: c.descricao for c in cc.categorias}
    cats = [
        {"chave": r[0], "descricao": nomes.get(r[0]), "n": r[1], "n_alta": r[2]}
        for r in conn.execute("""
        SELECT c.categoria, count(*), sum(l.relevancia >= 2) FROM llm_item_categorias c
        JOIN llm_itens l ON l.audio_id = c.audio_id GROUP BY 1 ORDER BY 3 DESC, 2 DESC""")
    ]
    mencoes = [
        dict(r)
        for r in conn.execute("""
        SELECT tipo, min(valor) AS valor, count(DISTINCT audio_id) AS n FROM mencoes
        GROUP BY tipo, valor_norm ORDER BY n DESC LIMIT 40""")
    ]
    analises = [
        dict(r) | {"remoto": bool(r["remoto"])}
        for r in conn.execute(
            "SELECT id, iniciado_em, finalizado_em, estado, perfil, provedor, modelo, remoto, prompt_versao, "
            "conversas, blocos, blocos_cache, blocos_falha, itens, itens_faltando, tokens_entrada, tokens_saida, "
            "custo_usd, usuario FROM analises ORDER BY id DESC LIMIT 50"
        )
    ]
    return {
        "com_texto": com_texto,
        "com_mensagens": msgs,
        "analisados": q("SELECT count(*) FROM llm_itens"),
        "herdados": q("SELECT count(*) FROM llm_itens WHERE herdado_de IS NOT NULL"),
        "relevancia": {str(k): por_rel.get(k, 0) for k in range(4)},
        "triagem": triagem,
        "trechos_divergentes": q("SELECT count(*) FROM llm_itens WHERE trechos_ok = 0"),
        "categorias": cats,
        "mencoes": mencoes,
        "analises": analises,
        "briefing": bool((cc.briefing or "").strip()),
    }


_DIAS = Query(None, ge=1, le=3650, description="Últimos N dias (sem: tudo)")


@router.get("/consumo", **contrato(ConsumoIa))
def consumo(caso: CasoAtual, conn: Conn, cc: CfgCaso, inst: Inst, _u=SoAdmin, dias: int | None = _DIAS) -> dict:
    """Consumo de IA do caso: tokens, custo e chamadas por dia, provedor, finalidade e tarefa (só o admin)."""
    from kinsight.stats.consumo_ia import consumo as calcular

    return calcular([caso], inst, dias=dias, fuso=cc.timezone, conn_atual=conn)


@router.get("/consumo/todos", **contrato(ConsumoIa))
def consumo_todos(cfg: Cfg, inst: Inst, _u=SoAdmin, dias: int | None = _DIAS) -> dict:
    """Consumo de IA somado em todos os casos da instalação, no fuso da instalação (só o admin)."""
    from kinsight.casos import fuso_instancia, listar_casos
    from kinsight.stats.consumo_ia import consumo as calcular

    return calcular(listar_casos(inst), inst, dias=dias, fuso=fuso_instancia(cfg, inst))


@router.get("/conversas/{conversa_id}/memoria", **contrato(MemoriaConversa | None))
def memoria(conversa_id: int, conn: Conn, _u: User) -> dict | None:
    r = conn.execute(
        "SELECT m.*, b.analise_id FROM memorias_conversa m "
        "LEFT JOIN analise_blocos b ON b.id = m.bloco_id WHERE m.conversa_id = ?",
        (conversa_id,),
    ).fetchone()
    if r is None:
        return None
    return {"memoria": json.loads(r["memoria"]), "atualizado_em": r["atualizado_em"], "analise_id": r["analise_id"]}


@router.get("/blocos/{bloco_id}", **contrato(BlocoAnalise))
def bloco(bloco_id: int, conn: Conn, _u: User) -> dict:
    """Pedido e resposta exatos de um bloco (auditoria/reprodutibilidade)."""
    r = conn.execute("SELECT * FROM analise_blocos WHERE id = ?", (bloco_id,)).fetchone()
    if r is None:
        raise HTTPException(404, "Bloco não encontrado.")
    d = dict(r)
    if d["reuso_de"] and not d["pedido"]:
        orig = conn.execute("SELECT pedido FROM analise_blocos WHERE id = ?", (d["reuso_de"],)).fetchone()
        d["pedido"] = orig["pedido"] if orig else None
    for k in ("audio_ids", "pedido", "resposta", "memoria"):
        d[k] = json.loads(d[k]) if d[k] else None
    return d


@router.get("/itens/{audio_id}/versoes", **contrato(list[VersaoClassificacao]))
def versoes_item(audio_id: int, conn: Conn, _u: User) -> list[dict]:
    """Classificações que o item já recebeu (a atual e as anteriores), lidas das respostas gravadas de cada
    bloco. Resultado herdado (mesmo conteúdo): as versões são as do item de origem."""
    atual = conn.execute("SELECT bloco_id, herdado_de FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone()
    alvo = atual["herdado_de"] if atual and atual["herdado_de"] else audio_id
    out: list[dict] = []
    vistos: set[str] = set()
    for r in conn.execute(
        """
            SELECT b.id, b.audio_ids, b.resposta, b.seq, b.estado, b.criado_em, an.id AS analise_id, an.modelo,
                   an.perfil, an.usuario
            FROM analise_blocos b JOIN analises an ON an.id = b.analise_id, json_each(b.audio_ids) j
            WHERE j.value = ? AND b.resposta IS NOT NULL ORDER BY b.id DESC LIMIT 200""",
        (alvo,),
    ):
        ids = json.loads(r["audio_ids"])
        ref = ids.index(alvo) + 1
        item = next(
            (x for x in json.loads(r["resposta"]).get("itens", []) if isinstance(x, dict) and x.get("ref") == ref), None
        )
        if item is None:
            continue
        rel = item.get("relevancia")
        cats = [c for c in item.get("categorias") or [] if isinstance(c, str)]
        resumo = item.get("resumo") or None
        e_atual = bool(atual and r["id"] == atual["bloco_id"])
        chave = json.dumps([r["modelo"], rel, sorted(cats), resumo], ensure_ascii=False)
        if chave in vistos and not e_atual:  # mesma resposta reaproveitada de outra execução
            continue
        vistos.add(chave)
        out.append(
            {
                "bloco_id": r["id"],
                "analise_id": r["analise_id"],
                "em": r["criado_em"],
                "modelo": r["modelo"],
                "perfil": r["perfil"],
                "usuario": r["usuario"],
                "avulso": r["seq"] < 0,
                "atual": e_atual,
                "relevancia": rel if isinstance(rel, int) else None,
                "categorias": cats,
                "resumo": resumo,
            }
        )
    return out


@router.get("/busca", **contrato(EtapaBusca))
def estado_busca(conn: Conn, cfg: Cfg, _u: User) -> dict:
    """Situação do índice da busca por significado (quantos áudios já têm vetores)."""
    from kinsight.semantica import situacao

    s = situacao(conn, cfg.llm.embeddings)
    s.pop("ids_pendentes")
    return s
