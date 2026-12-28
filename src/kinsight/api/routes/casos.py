from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from kinsight.api.deps import Acesso, AuditGlobal, CasoAtual, Cfg, Conn, Inst, SoAdmin, User, client_ip
from kinsight.api.respostas import contrato
from kinsight.api.respostas.casos import Caso, CasoSelecionado, ConfigSalva
from kinsight.auth import acessos_visiveis
from kinsight.casos import (
    CasoErro,
    ConfigCaso,
    anexar_caso,
    arquivar_caso,
    atualizar_config,
    criar_caso,
    ler_config,
    listar_casos,
    obter_caso,
    slugify,
)
from kinsight.db import connect
from kinsight.log import logger

log = logger(__name__)

router = APIRouter(prefix="/api", tags=["casos"])


def _resumo(caso) -> dict:
    d = caso.publico() | {"disponivel": caso.db_path.is_file(), "itens": None, "fontes": None}
    if d["disponivel"]:
        conn = connect(caso.db_path)
        try:
            d["itens"] = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
            d["fontes"] = conn.execute("SELECT count(*) FROM fontes").fetchone()[0]
            d["config"] = ler_config(conn, caso.nome).model_dump()
        except Exception:  # banco de versão antiga: migra ao abrir
            log.warning("Caso %s: resumo indisponível (banco ainda não migrado?)", caso.slug, exc_info=True)
        finally:
            conn.close()
    return d


@router.get("/casos", **contrato(list[Caso]))
def casos(inst: Inst, u: User) -> list[dict]:
    """Casos que o usuário enxerga, cada um com o nível de acesso dele ("leitura" ou "escrita")."""
    acessos = acessos_visiveis(inst, u)
    return [
        _resumo(c) | {"acesso": "escrita" if acessos is None else acessos[c.id]}
        for c in listar_casos(inst)
        if acessos is None or c.id in acessos
    ]


class NovoCaso(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    descricao: str | None = Field(default=None, max_length=2000)
    timezone: str | None = None
    pasta_mae: str | None = Field(default=None, description="Pasta onde criar a pasta do caso (padrão: data/casos).")


@router.post("/casos", **contrato(Caso))
def novo_caso(body: NovoCaso, request: Request, cfg: Cfg, inst: Inst, u=SoAdmin) -> dict:
    pasta = None
    if body.pasta_mae:
        mae = Path(body.pasta_mae).expanduser()
        if not mae.is_absolute() or not mae.is_dir():
            raise HTTPException(400, f"Pasta inexistente: {body.pasta_mae}")
        pasta = mae / slugify(body.nome)
    try:
        caso = criar_caso(
            cfg,
            inst,
            body.nome,
            pasta=pasta,
            descricao=body.descricao,
            timezone=body.timezone,
            usuario=u["login"],
            ip=client_ip(request),
        )
    except (CasoErro, ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    return _resumo(caso) | {"acesso": "escrita"}


class Anexar(BaseModel):
    pasta: str


@router.post("/casos/anexar", **contrato(Caso))
def anexar(body: Anexar, request: Request, inst: Inst, u=SoAdmin) -> dict:
    try:
        caso = anexar_caso(inst, Path(body.pasta), usuario=u["login"], ip=client_ip(request))
    except (CasoErro, ValueError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    return _resumo(caso) | {"acesso": "escrita"}


class Arquivar(BaseModel):
    arquivado: bool


@router.post("/casos/{slug}/arquivar", **contrato(Caso))
def arquivar(slug: str, body: Arquivar, inst: Inst, auditar: AuditGlobal, _u=SoAdmin) -> dict:
    try:
        arquivar_caso(inst, slug, body.arquivado)
    except CasoErro as e:
        raise HTTPException(404, str(e)) from e
    auditar("caso_arquivar" if body.arquivado else "caso_reativar", slug)
    return _resumo(obter_caso(inst, slug)) | {"acesso": "escrita"}


# ─── Configuração do caso selecionado ────────────────────────────────────────


@router.get("/caso", **contrato(CasoSelecionado))
def caso_atual(caso: CasoAtual, conn: Conn, acesso: Acesso) -> dict:
    return caso.publico() | {
        "acesso": acesso,
        "config": ler_config(conn, caso.nome).model_dump(),
        "schema": ConfigCaso.model_json_schema(),
    }


class MudancaConfig(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=120)
    descricao: str | None = Field(default=None, max_length=2000)
    timezone: str | None = None
    sessao_gap_minutos: int | None = Field(default=None, ge=1, le=24 * 60)
    confianca_baixa: float | None = Field(default=None, ge=0, le=1)
    briefing: str | None = Field(default=None, max_length=20000)
    categorias: list[dict] | None = Field(default=None, max_length=40)
    llm_perfil: str | None = Field(default=None, max_length=60)
    glossario_na_analise: bool | None = None
    glossario_na_transcricao: bool | None = None
    autorizacao_llm_externo: str | None = Field(default=None, max_length=2000)
    autorizacao_entre_casos: str | None = Field(default=None, max_length=2000)
    orgao: str | None = Field(default=None, max_length=200)
    procedimento: str | None = Field(default=None, max_length=200)
    responsavel: str | None = Field(default=None, max_length=200)
    numero_relatorio: str | None = Field(default=None, max_length=60)
    operacao: str | None = Field(default=None, max_length=200)
    autos: str | None = Field(default=None, max_length=300)
    destinatario: str | None = Field(default=None, max_length=300)
    cabecalho_relatorio: str | None = Field(default=None, max_length=600)
    introducao: str | None = Field(default=None, max_length=10000)
    conclusao: str | None = Field(default=None, max_length=10000)
    pasta_saida: str | None = Field(default=None, max_length=1000)


@router.put("/caso/config", **contrato(ConfigSalva))
def configurar(
    body: MudancaConfig, request: Request, caso: CasoAtual, conn: Conn, inst: Inst, cfg: Cfg, u=SoAdmin
) -> dict:
    if body.llm_perfil:
        from kinsight.llm.provedores import perfil_por_nome

        try:
            perfil_por_nome(cfg, body.llm_perfil)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    try:
        nova, reprocessar = atualizar_config(
            inst, caso, conn, body.model_dump(exclude_unset=True), u["login"], client_ip(request)
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"config": nova.model_dump(), "reprocessar": reprocessar}
