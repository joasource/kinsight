from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query

from kinsight import momento
from kinsight.api.deps import CfgCaso, Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.momento import Momento, MomentosForaDoPadrao
from kinsight.api.routes.audios import CAMPOS_LISTA, com_anexos, formatar
from kinsight.ingest.google import acessos as acessos_google
from kinsight.query import BASE_FROM

router = APIRouter(prefix="/api/momento", tags=["momento"])

Minutos = Annotated[int, Query(ge=0, le=momento.MAXIMO_MIN)]


def _local(ts: int | None, tz: ZoneInfo) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, UTC).astimezone(tz).strftime("%Y-%m-%d %H:%M:%S")


@router.get("", **contrato(Momento))
def em_volta(
    conn: Conn,
    cfg_caso: CfgCaso,
    _u: User,
    item: int | None = None,
    ts: int | None = None,
    antes: Minutos = momento.PADRAO_MIN,
    depois: Minutos = momento.PADRAO_MIN,
    aproximados: bool = False,
) -> dict:
    """Tudo o que aconteceu, em todas as fontes ativas, entre ``antes`` minutos antes e ``depois`` minutos depois
    do item (``item``) ou do instante ``ts`` (epoch UTC)."""
    if (item is None) == (ts is None):
        raise HTTPException(422, "Informe o item ou o horário (só um dos dois).")
    try:
        m = momento.em_volta(conn, audio_id=item, ts=ts, antes_min=antes, depois_min=depois, aproximados=aproximados)
    except KeyError:
        raise HTTPException(404, "Item não encontrado.") from None
    linhas = {
        r["id"]: formatar(r)
        for r in conn.execute(
            f"SELECT {CAMPOS_LISTA} {BASE_FROM} WHERE a.id IN (SELECT value FROM json_each(?))",
            (str(m.ids),),
        )
    }
    itens = [linhas[i] | {"delta": m.deltas[i], "horario_aproximado": i in m.aproximados} for i in m.ids if i in linhas]
    tz = ZoneInfo(cfg_caso.timezone)
    total_acessos, acessos, logins = 0, [], []
    if m.de is not None:
        total_acessos, acessos = acessos_google.listar(conn, tz, de_epoch=m.de, ate_epoch=m.ate, limite=momento.LIMITE)
        logins = acessos_google.ultimos_logins(conn, tz, de_epoch=m.de, ate_epoch=m.ate)
    return {
        "centro_id": m.centro_id,
        "centro_ts": m.centro_ts,
        "centro_local": _local(m.centro_ts, tz),
        "centro_aproximado": m.centro_aproximado,
        "de_local": _local(m.de, tz),
        "ate_local": _local(m.ate, tz),
        "antes": antes,
        "depois": depois,
        "aproximados": aproximados,
        "total": m.total,
        "cortado": m.cortado,
        "resumo": m.resumo or {"itens": 0, "fontes": 0, "conversas": 0, "ligacoes": 0, "apagados": 0},
        "itens": com_anexos(conn, itens),
        "acessos": acessos,
        "total_acessos": total_acessos,
        "logins_google": logins,
    }


@router.get("/fora-do-padrao", **contrato(MomentosForaDoPadrao))
def fora_do_padrao(conn: Conn, cfg_caso: CfgCaso, _u: User) -> dict:
    """Picos e silêncios coordenados entre os aparelhos (num caso de uma fonte, entre as conversas maiores) e
    horas com muitas mensagens apagadas, cada um com o item de onde abrir "No mesmo momento"."""
    return momento.momentos(conn, cfg_caso.timezone)
