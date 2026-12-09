"""Versões da transcrição (Whisper) e avaliação às cegas."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from kinsight import transcricao as tc
from kinsight import transcricoes_importar as imp
from kinsight.api.deps import Audit, Cfg, CfgCaso, Conn, PodeEditar, User
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.transcricao import (
    Avaliacao,
    AvaliacaoCriada,
    ManualDescartada,
    ManualDoItem,
    ManualSalva,
    PreviaImportarTranscricoes,
    SituacaoTranscricao,
    TextoDividido,
    TranscricoesImportadas,
    VersoesAudio,
)
from kinsight.transcricao import avaliacao as av

router = APIRouter(prefix="/api/transcricao", tags=["transcricao"])


@router.get("", **contrato(SituacaoTranscricao))
def situacao(conn: Conn, cfg: Cfg, cc: CfgCaso, _u: User) -> dict:
    return tc.situacao(conn) | {
        "modelo_padrao": cfg.transcricao.modelo,
        "versao_padrao": tc.versao_whisper(cfg.transcricao, cc.glossario_na_transcricao),
        "avaliacoes": av.listar(conn),
    }


@router.get("/audios/{audio_id}", **contrato(VersoesAudio))
def versoes(audio_id: int, conn: Conn, _u: User) -> dict:
    try:
        return {"versoes": tc.versoes(conn, audio_id)}
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e


class SegmentoEntrada(BaseModel):
    inicio: float | None = Field(default=None, ge=0)
    fim: float | None = Field(default=None, ge=0)
    texto: str = Field(max_length=20000)


class ManualEntrada(BaseModel):
    segmentos: list[SegmentoEntrada] = Field(max_length=tc.manual.MAX_SEGMENTOS)
    anexo_id: int | None = None  # vídeo com mais de um anexo de vídeo; sem ele, o primeiro


class DividirEntrada(BaseModel):
    texto: str = Field(max_length=200000)
    duracao: float | None = Field(default=None, gt=0)
    distribuir: bool = True


@router.get("/audios/{audio_id}/manual", **contrato(ManualDoItem))
def manual_do_item(audio_id: int, conn: Conn, _u: User, anexo_id: int | None = None) -> dict:
    """Transcrição manual do áudio ou vídeo (se houver) e a automática em uso, para o editor."""
    try:
        return tc.manual.ler(conn, audio_id, anexo_id)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.put("/audios/{audio_id}/manual", **contrato(ManualSalva))
def salvar_manual(audio_id: int, body: ManualEntrada, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    """Grava a transcrição manual (segmentos com tempo opcional) e a põe em uso."""
    try:
        r = tc.manual.salvar_manual(
            conn, audio_id, [s.model_dump() for s in body.segmentos], u["login"], anexo_id=body.anexo_id
        )
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    auditar(
        "transcricao_manual",
        str(audio_id),
        json.dumps({"antes": r["antes_versao"], "segmentos": len(r["segmentos"]), "anexo_id": r["anexo_id"]}),
    )
    return r


@router.delete("/audios/{audio_id}/manual", **contrato(ManualDescartada))
def descartar_manual(
    audio_id: int, conn: Conn, cc: CfgCaso, auditar: Audit, u=PodeEditar, anexo_id: int | None = None
) -> dict:
    """Tira a transcrição manual e volta à automática."""
    try:
        r = tc.manual.descartar_manual(conn, audio_id, limiar_confianca=cc.confianca_baixa, anexo_id=anexo_id)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    auditar("transcricao_manual_descartar", str(audio_id), json.dumps({"volta_para": r["versao_em_uso"]}))
    return r


@router.post("/manual/dividir", **contrato(TextoDividido))
def dividir(body: DividirEntrada, _u: User) -> dict:
    """Parte um texto corrido em segmentos (por frase), com os tempos distribuídos pela duração se pedido."""
    return {"segmentos": tc.manual.dividir_texto(body.texto, body.duracao, body.distribuir)}


class NovaAvaliacao(BaseModel):
    n: int = Field(default=100, ge=10, le=500)
    versao: str | None = Field(default=None, max_length=60)


@router.post("/avaliacoes", **contrato(AvaliacaoCriada))
def criar_avaliacao(body: NovaAvaliacao, conn: Conn, cfg: Cfg, cc: CfgCaso, auditar: Audit, u=PodeEditar) -> dict:
    versao = body.versao or tc.versao_whisper(cfg.transcricao, cc.glossario_na_transcricao)
    r = av.criar(conn, versao, body.n)
    if not r["audios"]:
        raise HTTPException(400, "Nenhum áudio com arquivo e transcrição do IPED para sortear.")
    auditar("avaliacao_criar", r["nome"], f"{versao} · {len(r['audios'])} áudios")
    return r


@router.get("/avaliacoes/{nome}", **contrato(Avaliacao))
def ver_avaliacao(nome: str, conn: Conn, _u: User) -> dict:
    try:
        itens = av.itens(conn, nome)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    completa = all(i["escolha"] or i["iguais"] for i in itens)
    # Às cegas: o resultado (quem é quem) só aparece quando todos os itens foram avaliados.
    return {
        "nome": nome,
        "itens": itens,
        "completa": completa,
        "resultado": av.resultado(conn, nome) if completa else None,
    }


class Voto(BaseModel):
    escolha: Literal["1", "2", "empate", "ambas_ruins"] | None


@router.post("/avaliacoes/{nome}/{audio_id}", **contrato(Ok))
def votar(nome: str, audio_id: int, body: Voto, conn: Conn, auditar: Audit, u=PodeEditar) -> dict:
    try:
        av.votar(conn, nome, audio_id, body.escolha, u["login"])
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    auditar("avaliacao_voto", f"{nome}/{audio_id}", body.escolha)
    return {"ok": True}


class ImportarPrevia(BaseModel):
    arquivo: dict


class ImportarTranscricoes(ImportarPrevia):
    decisoes: dict[int, Literal["aplicar", "pular"]]
    exigir_sha: bool = False


@router.post("/importar/previa", **contrato(PreviaImportarTranscricoes))
def importar_previa(body: ImportarPrevia, conn: Conn, _u=PodeEditar) -> dict:
    """Prévia do arquivo "Levar todas" do leitor/portátil: nada é gravado."""
    try:
        return imp.previa(conn, body.arquivo)
    except imp.ArquivoInvalido as e:
        raise HTTPException(400, str(e)) from None


@router.post("/importar", **contrato(TranscricoesImportadas))
def importar(body: ImportarTranscricoes, conn: Conn, u=PodeEditar) -> dict:
    """Grava as transcrições decididas (a auditoria sai do próprio módulo)."""
    try:
        return imp.aplicar(conn, body.arquivo, body.decisoes, u["login"], exigir_sha=body.exigir_sha)
    except imp.ArquivoInvalido as e:
        raise HTTPException(400, str(e)) from None
