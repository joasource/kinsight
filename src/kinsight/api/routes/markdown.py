"""Pacote de markdown para IA: o que a tela de seleção mostra, os modelos salvos e os pacotes gerados (a geração é a
operação ``exportar_markdown``, com prévia, na fila de tarefas)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException
from fastapi import Path as CaminhoUrl
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from kinsight import marcadores as mk
from kinsight.api.deps import Audit, CasoAtual, CfgCaso, Conn, PodeEditar, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.markdown import (
    ListaConversasMarkdown,
    ListaModelosMarkdown,
    ListaParticipantesMarkdown,
    ModeloMarkdown,
    OpcoesMarkdown,
    PacotesMarkdown,
)
from kinsight.casos import pastas_saida
from kinsight.export import achar_em, listar_em
from kinsight.export import markdown as md
from kinsight.export.leitor.recorte import remetentes
from kinsight.export.markdown import modelos
from kinsight.export.markdown.formato import ROTULO_TIPO

router = APIRouter(prefix="/api/markdown", tags=["markdown"])

Nome = Annotated[str, CaminhoUrl(min_length=1, max_length=modelos.MAX_NOME)]

_ROTULO_ACERVO = {
    "emails": "E-mails",
    "arquivos": "Arquivos (Drive, backup, pastas do aparelho)",
    "fotos": "Fotos",
    "notas": "Notas",
    "calendario": "Calendário",
    "atividade": "Atividade (Google)",
}
_ROTULO_CONTEUDO = {
    "texto": "Texto das mensagens e legendas",
    "transcricao": "Transcrição de áudios",
    "ocr": "Texto lido em imagens (OCR)",
    "pdf": "Texto de documentos e PDFs",
    "fala": "Fala transcrita dos vídeos",
    "descricao": "Descrição da imagem por IA (sugestão)",
}
_ROTULO_RECORTE = {
    "tudo": "Tudo o que passa nos filtros",
    "marcados": "Só itens com marcador",
    "relevancia": "Só itens de relevância mínima (triagem)",
    "fatos_confirmados": "Só itens citados por fato confirmado",
}


@router.get("/opcoes", **contrato(OpcoesMarkdown))
def opcoes(conn: Conn, cc: CfgCaso, _u: User) -> dict:
    contas = conn.execute("SELECT id, coalesce(rotulo, numero) AS rotulo FROM contas ORDER BY id").fetchall()
    fontes = conn.execute(
        "SELECT id, coalesce(rotulo, caminho) AS rotulo FROM fontes WHERE fora_em IS NULL ORDER BY id"
    ).fetchall()
    return {
        "tipos_item": [{"valor": k, "rotulo": v.capitalize()} for k, v in ROTULO_TIPO.items()],
        "acervos": [{"valor": k, "rotulo": _ROTULO_ACERVO[k]} for k in md.ACERVOS],
        "conteudos": [{"valor": k, "rotulo": _ROTULO_CONTEUDO[k]} for k in md.CONTEUDOS],
        "recortes": [{"valor": k, "rotulo": v} for k, v in _ROTULO_RECORTE.items()],
        "contas": [{"id": r["id"], "rotulo": r["rotulo"]} for r in contas],
        "fontes": [{"id": r["id"], "rotulo": Path(r["rotulo"]).name or r["rotulo"]} for r in fontes],
        "marcadores": [{"nome": m["nome"], "cor": m["cor"], "itens": m["n"]} for m in mk.listar(conn)],
        "fuso": cc.timezone,
        "max_tokens_padrao": md.ParamsMarkdown().max_tokens_arquivo,
        "autorizacao_registrada": bool((cc.autorizacao_llm_externo or "").strip()),
    }


@router.get("/conversas", **contrato(ListaConversasMarkdown))
def conversas(conn: Conn, _u: User) -> dict:
    return {"itens": md.conversas_selecionaveis(conn)}


@router.get("/participantes", **contrato(ListaParticipantesMarkdown))
def participantes(conn: Conn, _u: User) -> dict:
    ids = [c["id"] for c in md.conversas_selecionaveis(conn) if c["categoria"] == "conversa"]
    return {"itens": remetentes(conn, ids)}


@router.get("/modelos", **contrato(ListaModelosMarkdown))
def listar_modelos(conn: Conn, _u: User) -> dict:
    return {"itens": md.listar_modelos(conn)}


@router.put("/modelos/{nome}", **contrato(ModeloMarkdown))
def salvar_modelo(nome: Nome, body: md.ParamsMarkdown, conn: Conn, auditar: Audit, _u=PodeEditar) -> dict:
    try:
        md.salvar_modelo(conn, nome, body)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    nome = " ".join(nome.split())
    auditar("exportar_markdown_modelo", nome, json.dumps({"acao": "salvar"}, ensure_ascii=False))
    return next(m for m in md.listar_modelos(conn) if m["nome"] == nome)


@router.delete("/modelos/{nome}", **contrato(ListaModelosMarkdown))
def apagar_modelo(nome: Nome, conn: Conn, auditar: Audit, _u=PodeEditar) -> dict:
    try:
        md.apagar_modelo(conn, nome)
    except KeyError as e:
        raise HTTPException(404, str(e.args[0])) from e
    auditar("exportar_markdown_modelo", nome, json.dumps({"acao": "apagar"}, ensure_ascii=False))
    return {"itens": md.listar_modelos(conn)}


@router.get("/pacotes", **contrato(PacotesMarkdown))
def pacotes(caso: CasoAtual, cc: CfgCaso, _u: User) -> dict:
    return {"itens": listar_em(pastas_saida(caso, cc), md.listar)}


@router.get("/pacotes/{nome}.zip")
def baixar(nome: str, caso: CasoAtual, cc: CfgCaso, auditar: Audit, _u: User) -> FileResponse:
    try:
        pasta = achar_em(pastas_saida(caso, cc), lambda base: md.pasta_pacote(base, nome))
    except KeyError as e:
        raise HTTPException(404, str(e.args[0])) from e
    tmp = Path(tempfile.mkstemp(suffix=".zip", prefix="kinsight-markdown-")[1])
    md.zipar(pasta, tmp)
    auditar("baixar_markdown", nome)
    return FileResponse(
        tmp,
        filename=f"{nome}.zip",
        media_type="application/zip",
        background=BackgroundTask(tmp.unlink, missing_ok=True),
    )
