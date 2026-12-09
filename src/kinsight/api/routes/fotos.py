"""Fotos de perfil do WhatsApp em cache no aparelho (v16). Exibir não vai para a auditoria: a importação vai."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from kinsight.api.deps import Conn, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.arquivos import FotosPerfil
from kinsight.ingest import fotos_perfil

router = APIRouter(prefix="/api/fotos", tags=["fotos"])


@router.get("", **contrato(FotosPerfil))
def mapa(conn: Conn, _u: User) -> dict:
    """Identificador (jid e telefone) → id da foto, e os dados de cada foto para o título do avatar."""
    detalhes = {
        r["id"]: {"modificado_em": r["modificado_em"], "titular": bool(r["titular"]), "hash_ok": r["hash_ok"]}
        for r in conn.execute(
            "SELECT id, modificado_em, titular, hash_ok FROM fotos_perfil WHERE arquivo_local IS NOT NULL"
        )
    }
    return {"por_chave": fotos_perfil.mapa(conn), "fotos": detalhes}


@router.get("/{foto_id}")
def arquivo(foto_id: int, conn: Conn, _u: User) -> FileResponse:
    r = conn.execute("SELECT arquivo_local FROM fotos_perfil WHERE id = ?", (foto_id,)).fetchone()
    if r is None or not r[0] or not Path(r[0]).is_file():
        raise HTTPException(404, "Foto não encontrada.")
    return FileResponse(r[0], media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
