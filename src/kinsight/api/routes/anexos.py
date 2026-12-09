"""Arquivos anexados às mensagens (UFDR): imagem, vídeo, documento, figurinha."""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from kinsight import midia
from kinsight.anexos_io import Origem, referencia
from kinsight.api.deps import Audit, Conn, PodeEditar, User
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.itens import EstadoVideo, Extracoes, ItemDoAnexo, SituacaoMidia
from kinsight.midia import exibicao, legivel

router = APIRouter(prefix="/api/anexos", tags=["anexos"])

# Tipos que o navegador pode exibir sem risco (sem HTML/SVG, que executariam script na origem do kinsight).
_EXIBIVEIS = (
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/bmp",
    "video/",
    "audio/",
    "application/pdf",
    "text/plain",
)


def _conteudo(origem: Origem) -> str | None:
    """Tipo pelo conteúdo (assinatura do arquivo). Ex.: a extração pode trazer só a miniatura JPEG de um vídeo."""
    with origem.abrir() as f:
        ini = f.read(16)
    if ini.startswith(b"\xff\xd8"):  # marcador SOI do JPEG
        return "image/jpeg"
    if ini.startswith(b"\x89PNG"):
        return "image/png"
    if ini.startswith(b"GIF8"):
        return "image/gif"
    if ini[:4] == b"RIFF" and ini[8:12] == b"WEBP":
        return "image/webp"
    if ini.startswith(b"%PDF"):
        return "application/pdf"
    return None


def _mime(mime: str | None, nome: str | None, caminho: str, origem: Origem) -> str:
    m = (mime or "").split(";")[0].strip().lower()
    if "/" not in m:
        m = mimetypes.guess_type(nome or "")[0] or mimetypes.guess_type(caminho)[0] or "application/octet-stream"
    real = _conteudo(origem)
    return real if real and real != m else m


@router.get("/{anexo_id}/arquivo")
def arquivo(anexo_id: int, request: Request, conn: Conn, auditar: Audit) -> FileResponse:
    row = conn.execute("SELECT audio_id, nome, mime, arquivo_local FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
    origem = referencia(conn, anexo_id)
    if row is None or not origem or not origem.disponivel():
        raise HTTPException(404, "Arquivo do anexo indisponível.")
    rng = request.headers.get("range", "")
    if not rng or rng.startswith("bytes=0-"):
        auditar("abrir_anexo", str(row["audio_id"]), f"anexo {anexo_id}")
    mime = _mime(row["mime"], row["nome"], row["arquivo_local"] or row["nome"] or "", origem)
    exibe = any(mime == t or (t.endswith("/") and mime.startswith(t)) for t in _EXIBIVEIS)
    nome = Path(row["nome"] or row["arquivo_local"] or f"anexo-{anexo_id}").name
    tipo = mime if exibe else "application/octet-stream"
    disposicao = "inline" if exibe else "attachment"
    cabecalhos = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
    if origem.arquivo:
        return FileResponse(
            origem.arquivo, media_type=tipo, filename=nome, content_disposition_type=disposicao, headers=cabecalhos
        )
    return _fatia(origem, request, tipo, nome, disposicao, cabecalhos)


@router.get("/{anexo_id}/imagem")
def imagem(anexo_id: int, conn: Conn) -> Response:
    """JPEG de um HEIC/HEIF (o navegador não abre HEIC). 404 se o anexo não é HEIC: o original segue em /arquivo."""
    origem = referencia(conn, anexo_id)
    if not origem or not origem.disponivel():
        raise HTTPException(404, "Arquivo do anexo indisponível.")
    try:
        with origem.abrir() as f:
            r = legivel.converter(f, origem.cache)
    except legivel.HeicIlegivel as e:
        raise HTTPException(422, str(e)) from e
    if r is None:
        raise HTTPException(404, "O anexo não é HEIC; use /arquivo.")
    return Response(
        r[0],
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


def _fatia(origem: Origem, request: Request, tipo: str, nome: str, disposicao: str, cabecalhos: dict) -> Response:
    """Anexo dentro de um zip: serve o intervalo de bytes direto do zip, com Range (avanço de vídeo e áudio)."""
    total = origem.tamanho
    if origem.parte is not None:  # anexo de e-mail: ``tamanho`` é o do e-mail; o que se serve é a parte decodificada
        with origem.abrir() as f:
            total = f.seek(0, 2)
    cab = cabecalhos | {
        "Accept-Ranges": "bytes",
        "Content-Disposition": f"{disposicao}; filename*=UTF-8''{quote(nome)}",
    }
    ini, fim, status = 0, total - 1, 200
    if (rng := request.headers.get("range", "")).startswith("bytes=") and "," not in rng:
        a, _, b = rng[6:].partition("-")
        try:
            if a == "":  # últimos N bytes
                ini = max(0, total - int(b))
            else:
                ini = int(a)
                fim = min(int(b), total - 1) if b else total - 1
        except ValueError:
            ini, fim = 0, total - 1
        else:
            if ini > fim or ini >= total:
                return Response(status_code=416, headers=cab | {"Content-Range": f"bytes */{total}"})
            status = 206
            cab["Content-Range"] = f"bytes {ini}-{fim}/{total}"
    cab["Content-Length"] = str(fim - ini + 1)

    def blocos():
        with origem.abrir() as f:
            f.seek(ini)
            restante = fim - ini + 1
            while restante > 0 and (b := f.read(min(1 << 20, restante))):
                restante -= len(b)
                yield b

    return StreamingResponse(blocos(), status_code=status, media_type=tipo, headers=cab)


# ─── Vídeo para o navegador (cópia H.264 dos que ele não toca; o original fica) ─


@router.get("/{anexo_id}/video", **contrato(EstadoVideo))
def video(anexo_id: int, conn: Conn, _u: User) -> dict:
    """Se o navegador toca o vídeo como está ou precisa da cópia (e se ela já existe)."""
    return exibicao.estado(conn, anexo_id)


@router.post("/{anexo_id}/video/preparar", **contrato(EstadoVideo))
def preparar_video(anexo_id: int, conn: Conn, _u: User) -> dict:
    """Começa a cópia H.264 (ao fundo); a tela acompanha por GET …/video. Só leitura basta: o original não muda."""
    return exibicao.preparar_ao_fundo(conn, anexo_id)


@router.get("/{anexo_id}/video/arquivo")
def arquivo_video(anexo_id: int, request: Request, conn: Conn, auditar: Audit) -> FileResponse:
    """O que tocar: a cópia H.264, ou o original se o navegador o toca. Sem a cópia, faz agora (o leitor ao vivo
    chama direto, sem acompanhar)."""
    st = exibicao.estado(conn, anexo_id)
    if st["situacao"] in ("original", "sem_arquivo"):
        return arquivo(anexo_id, request, conn, auditar)
    p = exibicao.copia(conn, anexo_id)
    if p is None and exibicao.preparar(conn, anexo_id, refazer=True)["situacao"] == "pronto":
        p = exibicao.copia(conn, anexo_id)
    if p is None:
        raise HTTPException(422, "Não foi possível preparar o vídeo para o navegador; baixe o original.")
    rng = request.headers.get("range", "")
    if not rng or rng.startswith("bytes=0-"):
        row = conn.execute("SELECT audio_id FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
        auditar("abrir_anexo", str(row["audio_id"]), f"anexo {anexo_id} (cópia para o navegador)")
    return FileResponse(
        p,
        media_type="video/mp4",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/{anexo_id}/capa")
def capa(anexo_id: int, conn: Conn, _u: User) -> FileResponse:
    """Miniatura da primeira página (PDF)."""
    p = midia.capa_pdf(conn, anexo_id)
    if p is None:
        raise HTTPException(404, "Sem miniatura para este anexo.")
    return FileResponse(
        p,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/{anexo_id}/miniatura")
def miniatura(anexo_id: int, conn: Conn, _u: User) -> FileResponse:
    """Miniatura da galeria (foto reduzida, quadro do vídeo ou capa do PDF)."""
    p = midia.miniatura(conn, anexo_id)
    if p is None:
        raise HTTPException(404, "Sem miniatura para este anexo.")
    return FileResponse(
        p,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/{anexo_id}/quadros/{n}")
def quadro(anexo_id: int, n: int, conn: Conn, _u: User) -> FileResponse:
    """Quadro ``n`` (0…) escolhido na análise do vídeo pela IA (JPEG guardado em midia/quadros do caso)."""
    qs = midia.quadros_do_anexo(conn, anexo_id)
    if not 0 <= n < len(qs):
        raise HTTPException(404, "Quadro não encontrado.")
    p = midia.caminho_quadro(conn, qs[n]["arquivo"])
    if p is None:
        raise HTTPException(404, "Arquivo do quadro indisponível.")
    return FileResponse(
        p,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


# ─── Texto extraído (OCR, PDF, fala do vídeo, descrição por IA) ──────────────

TipoExtracao = Literal["ocr", "documento", "fala", "descricao"]


@router.get("/situacao", **contrato(SituacaoMidia))
def situacao(conn: Conn, _u: User) -> dict:
    return midia.situacao(conn)


@router.get("/{anexo_id}/item", **contrato(ItemDoAnexo))
def item_do_anexo(anexo_id: int, conn: Conn, _u: User) -> dict:
    """O item (mensagem) a que o anexo pertence: "Ir para item" aceita o número de um anexo."""
    r = conn.execute("SELECT audio_id FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
    if r is None:
        raise HTTPException(404, f"Anexo {anexo_id} não existe neste caso.")
    return {"item": r[0]}


@router.get("/{anexo_id}/extracoes", **contrato(Extracoes))
def extracoes(anexo_id: int, conn: Conn, _u: User) -> dict:
    """Todas as versões (motores e analista), com a proveniência."""
    if conn.execute("SELECT 1 FROM anexos WHERE id = ?", (anexo_id,)).fetchone() is None:
        raise HTTPException(404, "Anexo não encontrado.")
    return {"extracoes": midia.extracoes_de(conn, [anexo_id], todas=True)[anexo_id]}


@router.get("/{anexo_id}/texto")
def texto_completo(anexo_id: int, tipo: TipoExtracao, conn: Conn, auditar: Audit) -> Response:
    """O texto inteiro da extração em uso, em texto puro: as telas só recebem o começo dos textos enormes."""
    r = conn.execute("SELECT audio_id FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
    ext = midia.extracoes_de(conn, [anexo_id])[anexo_id] if r else []
    e = next((e for e in ext if e["tipo"] == tipo and e["texto"]), None)
    if e is None:
        raise HTTPException(404, "Texto não encontrado.")
    auditar("abrir_texto", str(r["audio_id"]), f"anexo {anexo_id} {tipo}")
    return Response(e["texto"], media_type="text/plain; charset=utf-8")


class Correcao(BaseModel):
    texto: str = Field(max_length=200_000)


@router.put("/{anexo_id}/extracoes/{tipo}", **contrato(Ok))
def corrigir(anexo_id: int, tipo: TipoExtracao, body: Correcao, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        r = midia.corrigir(conn, anexo_id, tipo, body.texto, u["login"])
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    auditar(
        "corrigir_extracao",
        str(r["audio_id"]),
        json.dumps(
            {"anexo": anexo_id, "tipo": tipo, "antes": r["antes"], "depois": body.texto.strip()}, ensure_ascii=False
        ),
    )
    return {"ok": True}


class Escolha(BaseModel):
    versao: str = Field(min_length=1, max_length=80)


@router.post("/{anexo_id}/extracoes/{tipo}/usar", **contrato(Ok))
def usar(anexo_id: int, tipo: TipoExtracao, body: Escolha, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        r = midia.usar_versao(conn, anexo_id, tipo, body.versao)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    auditar("usar_extracao", str(r["audio_id"]), json.dumps({"anexo": anexo_id, "tipo": tipo, "versao": body.versao}))
    return {"ok": True}
