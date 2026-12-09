"""Pergunte à IA no leitor: perguntar sobre uma conversa ou coleção, acompanhar, cancelar, levar às notas e apagar."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from kinsight import perguntas as pg
from kinsight.api.deps import Acesso, Audit, CfgCaso, Conn, PodeEditar, SoAdmin, User
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.perguntas import ListaPerguntas, PerguntaIA, PreviaPergunta

router = APIRouter(prefix="/api/perguntas", tags=["perguntas"])

Alvo = Query(min_length=1, max_length=60, description="Id da conversa ou chave da coleção (todos-video…)")


class NovaPergunta(BaseModel):
    alvo: str = Field(min_length=1, max_length=60)
    pergunta: str = Field(min_length=1, max_length=pg.MAX_PERGUNTA)
    varrer: bool = Field(default=False, description="Lê a conversa toda em lotes (mais lento)")
    anterior_id: int | None = Field(default=None, description="Pergunta de seguimento")


class Apagar(BaseModel):
    motivo: str = Field(min_length=3, max_length=500)


def _perfil(cc):
    from kinsight.config import get_config
    from kinsight.llm.provedores import perfil_por_nome

    return perfil_por_nome(get_config(), cc.llm_perfil)


def _visivel(p: dict, u) -> dict:
    """Os tokens gastos só para o admin."""
    return p if u["papel"] == "admin" else pg.sem_tokens(p)


def _pergunta(conn, pid: int, u) -> dict:
    try:
        return _visivel(pg.obter(conn, pid), u)
    except KeyError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.args[0]) from None


@router.get("", **contrato(ListaPerguntas))
def listar(conn: Conn, acesso: Acesso, u: User, alvo: str = Alvo) -> dict:
    return {
        "perguntas": [_visivel(p, u) for p in pg.listar(conn, alvo)],
        "pode_perguntar": acesso == "escrita",
        "pode_apagar": u["papel"] == "admin",
    }


@router.get("/previa", **contrato(PreviaPergunta))
def previa(conn: Conn, cc: CfgCaso, _u: User, alvo: str = Alvo) -> dict:
    """Tamanho do material diante da janela do perfil do caso: inteira ou trechos, e as chamadas da varredura."""
    from kinsight.llm.provedores import endpoint_remoto

    try:
        nome, perfil = _perfil(cc)
    except ValueError as e:
        nome, perfil, erro = None, None, str(e)
    else:
        erro = None
    try:
        p = pg.previa(conn, alvo, perfil, cc.briefing)
    except KeyError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.args[0]) from None
    tem_indice = conn.execute("SELECT 1 FROM emb_trechos LIMIT 1").fetchone() is not None
    return p | {
        "perfil": nome,
        "modelo": perfil.modelo if perfil else None,
        "janela": perfil.context_window if perfil else None,
        "remoto": bool(perfil and endpoint_remoto(perfil.base_url)),
        "busca_significado": tem_indice,
        "erro": erro,
    }


@router.post("", **contrato(PerguntaIA))
def perguntar(body: NovaPergunta, conn: Conn, cc: CfgCaso, auditar: Audit, u=PodeEditar) -> dict:
    """Grava a pergunta e começa a responder em segundo plano (acompanhe por GET /api/perguntas/{id})."""
    from kinsight.config import get_config
    from kinsight.tarefas.operacoes.analise import ParamsAnalise, provedor_da_analise

    try:
        prov = provedor_da_analise(ParamsAnalise(), cc)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    try:
        pid = pg.criar(
            conn,
            body.alvo,
            body.pergunta,
            prov.perfil,
            autor=u["login"],
            perfil_nome=prov.nome,
            varrer=body.varrer,
            anterior_id=body.anterior_id,
            briefing=cc.briefing,
        )
    except KeyError as e:
        prov.fechar()
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.args[0]) from None
    except ValueError as e:
        prov.fechar()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from None
    p = pg.obter(conn, pid)
    auditar(
        "pergunta_ia",
        body.alvo,
        json.dumps(
            {"id": pid, "pergunta": p["pergunta"], "modo": p["modo"], "modelo": p["modelo"]}, ensure_ascii=False
        ),
    )
    pg.em_segundo_plano(conn, prov, pid, briefing=cc.briefing, cfg_embeddings=get_config().llm.embeddings)
    return _visivel(p, u)


@router.get("/{pid}", **contrato(PerguntaIA))
def obter(pid: int, conn: Conn, u: User) -> dict:
    return _pergunta(conn, pid, u)


@router.post("/{pid}/cancelar", **contrato(PerguntaIA))
def cancelar(pid: int, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    p = _pergunta(conn, pid, u)
    if p["estado"] == "pensando":
        pg.cancelar(conn, pid)
        auditar("pergunta_ia_cancelar", p["alvo"], json.dumps({"id": pid}))
    return _pergunta(conn, pid, u)


@router.post("/{pid}/nota", **contrato(Ok))
def para_nota(pid: int, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    """Acrescenta a pergunta e a resposta às notas do analista da conversa."""
    p = _pergunta(conn, pid, u)
    if p["estado"] != "pronta":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A resposta ainda não está pronta.")
    if not p["alvo"].isdigit():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Coleções não têm notas: copie a resposta.")
    r = conn.execute("SELECT notas FROM conversas WHERE id = ?", (int(p["alvo"]),)).fetchone()
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversa não encontrada.")
    notas = "\n\n".join(x for x in ((r["notas"] or "").rstrip(), pg.texto_para_nota(p)) if x)
    if len(notas) > MAX_NOTAS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"As notas da conversa passariam de {MAX_NOTAS} caracteres: resuma-as antes."
        )
    conn.execute("UPDATE conversas SET notas = ? WHERE id = ?", (notas, int(p["alvo"])))
    conn.commit()
    auditar("pergunta_ia_nota", p["alvo"], json.dumps({"id": pid}))
    return {"ok": True}


MAX_NOTAS = 20000


@router.post("/{pid}/apagar", **contrato(Ok))
def apagar(pid: int, body: Apagar, conn: Conn, auditar: Audit, u=SoAdmin) -> dict:
    """Só o admin: apaga a pergunta e a resposta (fica na auditoria, com o motivo)."""
    try:
        feito = pg.apagar(conn, pid)
    except KeyError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, e.args[0]) from None
    except ValueError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    auditar(
        "pergunta_ia_apagar",
        feito["alvo"],
        json.dumps({"id": pid, "motivo": body.motivo, **feito}, ensure_ascii=False),
    )
    return {"ok": True}
