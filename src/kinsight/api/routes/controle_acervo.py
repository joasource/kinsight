"""Controle total do administrador sobre o acervo (exige o modo administrador).

Seleção de áudios: ``ids`` explícitos ou ``usar_filtro`` = todos os áudios do filtro atual do Explorador
(os mesmos parâmetros de consulta de ``GET /api/audios``, busca exata).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import Field

from kinsight import controle
from kinsight.api.deps import CasoAtual, CfgCaso, Conn, Filt, Inst, SoAdmin
from kinsight.api.respostas import contrato
from kinsight.api.respostas.controle import (
    AudiosApagados,
    AudiosMovidos,
    MarcacoesRemovidas,
    RegistroAcervo,
    ResultadoAcao,
    VersaoApagada,
)
from kinsight.api.routes.controle import _ERROS, Acao, Modo, _erro
from kinsight.controle import acervo
from kinsight.query import BASE_FROM

router = APIRouter(prefix="/api/admin/acervo", tags=["controle do admin: acervo"])


def _executar(fn, conn, inst, caso, m: Modo, body: Acao, *args, **kw) -> dict:
    try:
        forcada = controle.exigir_sem_tarefas(inst, caso.id, body.forcar)
        return fn(
            conn,
            *args,
            usuario=m.login,
            motivo=m.motivo(body.motivo),
            ip=m.ip,
            sem_rastro=body.sem_rastro,
            forcada=forcada,
            **kw,
        )
    except (*_ERROS, FileExistsError) as e:
        raise _erro(e) from e


class Selecao(Acao):
    ids: list[int] | None = Field(default=None, max_length=100_000)
    usar_filtro: bool = Field(default=False, description="Todos os áudios do filtro atual (parâmetros da URL).")


def _selecao(body: Selecao, f, tz: str) -> dict:
    if body.usar_filtro:
        where, p = f.sql(tz)
        return {"sql": f"SELECT a.id {BASE_FROM} WHERE {where}", "params": tuple(p)}
    if not body.ids:
        raise HTTPException(400, "Nenhum áudio selecionado.")
    return {"ids": body.ids}


# ─── Áudios ──────────────────────────────────────────────────────────────────


class ApagarAudios(Selecao):
    limpar_orfaos: bool = Field(default=True, description="Apaga conversas/contas que ficarem sem áudios.")


@router.post("/audios/apagar", **contrato(AudiosApagados))
def apagar_audios(body: ApagarAudios, conn: Conn, inst: Inst, caso: CasoAtual, cc: CfgCaso, f: Filt, m: Modo) -> dict:
    return _executar(
        acervo.apagar_audios,
        conn,
        inst,
        caso,
        m,
        body,
        limpar_orfaos=body.limpar_orfaos,
        **_selecao(body, f, cc.timezone),
    )


class MoverAudios(Selecao):
    conversa_id: int


@router.post("/audios/mover", **contrato(AudiosMovidos))
def mover_audios(body: MoverAudios, conn: Conn, inst: Inst, caso: CasoAtual, cc: CfgCaso, f: Filt, m: Modo) -> dict:
    return _executar(
        acervo.mover_audios, conn, inst, caso, m, body, conversa_id=body.conversa_id, **_selecao(body, f, cc.timezone)
    )


class Marcacoes(Selecao):
    revisoes: bool = False
    etiquetas: bool = False
    etiqueta: str | None = Field(default=None, max_length=60, description="Só este marcador (vazio = todos).")
    triagem: bool = False


@router.post("/audios/marcacoes", **contrato(MarcacoesRemovidas))
def limpar_marcacoes(body: Marcacoes, conn: Conn, inst: Inst, caso: CasoAtual, cc: CfgCaso, f: Filt, m: Modo) -> dict:
    return _executar(
        acervo.limpar_marcacoes,
        conn,
        inst,
        caso,
        m,
        body,
        revisoes=body.revisoes,
        etiquetas=body.etiquetas,
        etiqueta=body.etiqueta or None,
        triagem=body.triagem,
        **_selecao(body, f, cc.timezone),
    )


class Edicao(Acao):
    campos: dict[str, Any] = Field(min_length=1)
    mesmo_conteudo: bool = Field(default=True, description="Transcrição: vale para as cópias do mesmo arquivo.")


@router.patch("/audios/{audio_id}", **contrato(ResultadoAcao))
def editar_audio(audio_id: int, body: Edicao, conn: Conn, inst: Inst, caso: CasoAtual, cc: CfgCaso, m: Modo) -> dict:
    return _executar(
        acervo.editar_audio,
        conn,
        inst,
        caso,
        m,
        body,
        audio_id,
        body.campos,
        tz=cc.timezone,
        mesmo_conteudo=body.mesmo_conteudo,
    )


# ─── Registros inteiros (fontes, evidências, contas, conversas, áudios) ──────

Tabela = Literal["fontes", "evidencias", "contas", "conversas", "audios"]


@router.get("/{tabela}/{id_}", **contrato(RegistroAcervo))
def registro(tabela: Tabela, id_: int, conn: Conn, _u=SoAdmin) -> dict:
    """Todos os campos do registro, como estão no banco (para o formulário de edição)."""
    r = conn.execute(f'SELECT * FROM "{tabela}" WHERE id=?', (id_,)).fetchone()
    if r is None:
        raise HTTPException(404, "Registro não encontrado.")
    return {k: (None if isinstance(r[k], bytes) else r[k]) for k in r.keys()}  # noqa: SIM118 (sqlite3.Row)


@router.patch("/{tabela}/{id_}", **contrato(ResultadoAcao))
def editar(
    tabela: Literal["fontes", "evidencias", "contas", "conversas"],
    id_: int,
    body: Edicao,
    conn: Conn,
    inst: Inst,
    caso: CasoAtual,
    m: Modo,
) -> dict:
    return _executar(acervo.editar_linha, conn, inst, caso, m, body, tabela, id_, body.campos)


@router.post("/fontes/{fonte_id}/apagar", **contrato(AudiosApagados))
def apagar_fonte(fonte_id: int, body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(acervo.apagar_fonte, conn, inst, caso, m, body, fonte_id)


@router.post("/contas/{conta_id}/apagar", **contrato(AudiosApagados))
def apagar_conta(conta_id: int, body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(acervo.apagar_conta, conn, inst, caso, m, body, conta_id)


@router.post("/conversas/{conversa_id}/apagar", **contrato(AudiosApagados))
def apagar_conversa(conversa_id: int, body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(acervo.apagar_conversa, conn, inst, caso, m, body, conversa_id)


class Fusao(Acao):
    destino: int


@router.post("/conversas/{conversa_id}/fundir", **contrato(AudiosMovidos))
def fundir(conversa_id: int, body: Fusao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(acervo.fundir_conversas, conn, inst, caso, m, body, conversa_id, body.destino)


class NovoNumero(Acao):
    novo: str = Field(min_length=3, max_length=40)


@router.post("/participantes/{numero}/numero", **contrato(ResultadoAcao))
def alterar_numero(numero: str, body: NovoNumero, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(acervo.alterar_numero, conn, inst, caso, m, body, numero, body.novo)


@router.post("/participantes/{numero}/apagar", **contrato(AudiosApagados))
def apagar_participante(numero: str, body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(acervo.apagar_participante, conn, inst, caso, m, body, numero)


# ─── Transcrições ────────────────────────────────────────────────────────────


class ApagarVersao(Acao):
    audio_ids: list[int] | None = Field(default=None, description="Só nestes áudios (vazio = em todos).")


@router.post("/transcricoes/versoes/{versao}/apagar", **contrato(VersaoApagada))
def apagar_versao(versao: str, body: ApagarVersao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(acervo.apagar_versao, conn, inst, caso, m, body, versao, audio_ids=body.audio_ids)


@router.post("/transcricoes/avaliacoes/{nome}/apagar", **contrato(ResultadoAcao))
def apagar_avaliacao(nome: str, body: Acao, conn: Conn, inst: Inst, caso: CasoAtual, m: Modo) -> dict:
    return _executar(acervo.apagar_avaliacao, conn, inst, caso, m, body, nome)
