"""Navegação somente leitura nas pastas do servidor, para escolher arquivos de entrada.

Restrita a administradores e a quem tem escrita em algum caso. Nada é criado, alterado ou apagado; o caminho
efetivamente usado fica registrado nos parâmetros da tarefa e na auditoria do caso.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException

from kinsight.api.deps import Cfg, EscreveEmAlgum, Inst
from kinsight.api.respostas import contrato
from kinsight.api.respostas.arquivos import ListagemFs
from kinsight.auth import acessos_visiveis
from kinsight.casos import listar_casos
from kinsight.db import connect
from kinsight.log import logger

log = logger(__name__)

router = APIRouter(prefix="/api/fs", tags=["arquivos"])

LIMITE = 3000
EXT_AUDIO = {".opus", ".ogg", ".m4a", ".mp3", ".aac", ".wav", ".amr"}


def _atalhos(cfg, inst, u) -> list[dict]:
    home = Path.home()
    cand: list[tuple[str, Path]] = [
        ("Pasta pessoal", home),
        ("Instalação do kinsight", cfg.base_dir.resolve()),
    ]
    for raiz in (Path("/media") / home.name, Path("/mnt"), Path("/media")):
        cand.append((f"Discos em {raiz}", raiz))
    # Locais usados nas fontes dos casos em que o usuário escreve.
    acessos = acessos_visiveis(inst, u)
    for caso in listar_casos(inst, incluir_arquivados=False):
        if acessos is not None and acessos.get(caso.id) != "escrita":
            continue
        if not caso.db_path.is_file():
            continue
        conn = connect(caso.db_path)
        try:
            for f in conn.execute("SELECT caminho, pasta_audios FROM fontes ORDER BY id DESC LIMIT 3"):
                cand.append((f"{caso.nome}: fontes", Path(f["caminho"]).parent))
                if f["pasta_audios"]:
                    cand.append((f"{caso.nome}: áudios", Path(f["pasta_audios"])))
        except Exception:
            log.warning("Caso %s: fontes indisponíveis para sugerir pastas", caso.slug, exc_info=True)
        finally:
            conn.close()
    vistos, out = set(), []
    for rotulo, p in cand:
        if p.is_dir() and str(p) not in vistos:
            vistos.add(str(p))
            out.append({"rotulo": rotulo, "caminho": str(p)})
    return out


@router.get("", **contrato(ListagemFs))
def listar(
    cfg: Cfg,
    inst: Inst,
    u=EscreveEmAlgum,
    caminho: str | None = None,
    mostrar: Literal["diretorios", "todos"] = "todos",
    ocultos: bool = False,
) -> dict:
    alvo = Path(caminho).expanduser() if caminho else Path.home()
    if not alvo.is_absolute():
        raise HTTPException(400, "Informe um caminho absoluto.")
    alvo = alvo.resolve()
    if alvo.is_file():
        alvo = alvo.parent
    if not alvo.is_dir():
        raise HTTPException(404, f"Pasta não encontrada: {alvo}")
    itens, n_arquivos, n_audios = [], 0, 0
    try:
        with os.scandir(alvo) as it:
            entradas = list(it)
    except PermissionError as e:
        raise HTTPException(403, f"Sem permissão de leitura em {alvo}") from e
    for e in entradas:
        if not ocultos and e.name.startswith("."):
            continue
        try:
            eh_dir = e.is_dir()
            st = e.stat()
        except OSError:
            continue
        ext = os.path.splitext(e.name)[1].lower()
        if not eh_dir:
            n_arquivos += 1
            n_audios += ext in EXT_AUDIO
        if eh_dir or mostrar == "todos":
            itens.append(
                {
                    "nome": e.name,
                    "tipo": "dir" if eh_dir else "arquivo",
                    "ext": ext,
                    "tamanho": None if eh_dir else st.st_size,
                    "modificado": int(st.st_mtime),
                }
            )
    itens.sort(key=lambda i: (i["tipo"] != "dir", i["nome"].lower()))
    return {
        "caminho": str(alvo),
        "pai": str(alvo.parent) if alvo.parent != alvo else None,
        "itens": itens[:LIMITE],
        "truncado": len(itens) > LIMITE,
        "arquivos": n_arquivos,
        "audios": n_audios,
        "atalhos": _atalhos(cfg, inst, u),
    }
