"""E-mails do caso: caixas, lista de fios e fio aberto. Marcar usa ``/api/marcadores/aplicar``."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from kinsight.api.deps import COOKIE, Audit, Conn, Inst, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.emails import Caixas, FioAberto, FioLocalizado, FiosEmail, OriginalEmail
from kinsight.auth import inicio_sessao
from kinsight.emails import consulta, original

router = APIRouter(prefix="/api/emails", tags=["emails"])

Texto = Annotated[str | None, Query(max_length=300)]


@router.get("/caixas", **contrato(Caixas))
def caixas(conn: Conn, _u: User, conta: int | None = None, fonte: int | None = None) -> dict:
    return consulta.caixas(conn, conta, fonte)


@router.get("", **contrato(FiosEmail))
def listar(
    conn: Conn,
    _u: User,
    conta: int | None = None,
    fonte: int | None = None,
    pasta: Texto = None,
    rotulo: Texto = None,
    categoria: Texto = None,
    marcador: Texto = None,
    busca: Annotated[str | None, Query(max_length=500)] = None,
    inicio: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    return consulta.listar(
        conn,
        conta=conta,
        fonte=fonte,
        pasta=pasta,
        rotulo=rotulo,
        categoria=categoria,
        marcador=marcador,
        busca=busca,
        inicio=inicio,
        limite=limite,
    )


@router.get("/localizar", **contrato(FioLocalizado))
def localizar(conn: Conn, _u: User, item: int | None = None, conversa: int | None = None) -> dict:
    """Para onde vai um link de ``/conversas/<id>`` que é de e-mail: o fio do item (ou da mensagem mais recente)."""
    r = consulta.localizar(conn, item=item, conversa=conversa)
    if r is None:
        raise HTTPException(404, "E-mail não encontrado.")
    return r


@router.get("/fio/{fio}", **contrato(FioAberto))
def fio_aberto(fio: str, conn: Conn, _u: User, conta: int | None = None) -> dict:
    r = consulta.abrir(conn, fio, conta=conta)
    if r is None:
        raise HTTPException(404, "Fio de e-mail não encontrado.")
    return r


def _original_ou_erro(conn, item_id: int, auditar, acao: str):
    """Abre o original conferido; a tentativa que falha também fica na auditoria (é a abertura que se audita)."""
    try:
        return original.abrir(conn, item_id) if acao == "abrir_email_original" else original.ler_bytes(conn, item_id)
    except original.SemOriginal as e:
        auditar(acao, str(item_id), json.dumps({"falhou": str(e)}, ensure_ascii=False))
        raise HTTPException(404, str(e)) from e
    except original.OriginalDivergente as e:
        auditar(acao, str(item_id), json.dumps({"falhou": "sha256 divergente"}))
        raise HTTPException(409, str(e)) from e


@router.get("/{item_id}/original", **contrato(OriginalEmail))
def original_seguro(item_id: int, request: Request, conn: Conn, inst: Inst, u: User, auditar: Audit) -> dict:
    """O e-mail como veio: cabeçalhos completos e HTML higienizado (sem script, sem imagem remota, ``cid:`` como
    ``data:``), com o SHA-256 conferido. A página abre o HTML de toda mensagem que o analista expande, então só a
    primeira abertura de cada e-mail por sessão é auditada (a falha e o download são sempre)."""
    r = _original_ou_erro(conn, item_id, auditar, "abrir_email_original")
    inicio = inicio_sessao(inst, request.cookies.get(COOKIE))
    if not original.ja_aberto_na_sessao(conn, u["login"], item_id, inicio):
        auditar(
            "abrir_email_original",
            str(item_id),
            json.dumps({"sha256": r["sha256"], "html": r["tem_html"], "bloqueadas": r["imagens_bloqueadas"]}),
        )
    return r


@router.get("/{item_id}/eml")
def baixar_eml(item_id: int, conn: Conn, _u: User, auditar: Audit) -> Response:
    """O ``.eml`` byte a byte, depois de conferido o SHA-256 do item."""
    dados, sha = _original_ou_erro(conn, item_id, auditar, "baixar_eml")
    auditar("baixar_eml", str(item_id), json.dumps({"sha256": sha, "tamanho": len(dados)}))
    return Response(
        dados,
        media_type="message/rfc822",
        headers={
            "Content-Disposition": f'attachment; filename="email-{item_id}.eml"',
            "X-SHA256": sha,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
