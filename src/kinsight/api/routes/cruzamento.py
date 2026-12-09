from __future__ import annotations

from fastapi import APIRouter

from kinsight.api.deps import Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.cruzamento import Cruzamento
from kinsight.cruzamento import cruzamento

router = APIRouter(prefix="/api/cruzamento", tags=["cruzamento"])


@router.get("", **contrato(Cruzamento))
def obter(conn: Conn, _u: User) -> dict:
    """O que as fontes do caso têm em comum: entre os aparelhos, grupos, números e arquivos."""
    return cruzamento(conn)
