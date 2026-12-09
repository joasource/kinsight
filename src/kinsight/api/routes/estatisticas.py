from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response

from kinsight.api.deps import Audit, CasoAtual, Cfg, CfgCaso, Conn, Filt, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.painel import OcorrenciasRepetido, PainelAba, PainelCaso, Repetidos
from kinsight.export import csv_bytes
from kinsight.stats import painel as pn
from kinsight.stats import repetidos

router = APIRouter(prefix="/api/stats", tags=["estatísticas"])


Aba = Literal["visao", "pessoas", "conteudo", "tempo", "dinheiro", "comunicacao", "andamento", "custodia"]


@router.get("/painel/caso", **contrato(PainelCaso))
def painel_caso(conn: Conn, cc: CfgCaso, _u: User) -> dict:
    """Faixa do caso, no topo de todas as abas (não depende dos filtros)."""
    return pn.cabecalho(conn, cc)


@router.get("/painel/{aba}", **contrato(PainelAba))
def painel_aba(aba: Aba, conn: Conn, caso: CasoAtual, cfg: Cfg, cc: CfgCaso, u: User, f: Filt) -> dict:
    """Uma aba do painel. Auditoria e produção por analista só vão para administradores."""
    tz, admin = cc.timezone, u["papel"] == "admin"
    if aba == "visao":
        return pn.visao_geral(conn, tz, f)
    if aba == "pessoas":
        return pn.pessoas(conn, tz, f)
    if aba == "conteudo":
        return pn.conteudo(conn, tz, f, cc)
    if aba == "tempo":
        return pn.tempo(conn, tz, f)
    if aba == "dinheiro":
        return pn.dinheiro(conn, tz, f)
    if aba == "comunicacao":
        return pn.comunicacao(conn, tz, f)
    if aba == "andamento":
        return pn.andamento(conn, tz, f, cfg, admin)
    from kinsight.casos import pastas_saida
    from kinsight.export import listar_em
    from kinsight.export import relatorio as rel

    return pn.custodia(conn, listar_em(pastas_saida(caso, cc), rel.listar), admin)


Padrao = Annotated[str | None, Query(pattern="^(" + "|".join(repetidos.PADROES) + ")$")]
Ordem = Annotated[str, Query(pattern="^(" + "|".join(repetidos.ORDENS) + ")$")]
Busca = Annotated[str | None, Query(max_length=200)]
Sha = Annotated[str, Path(pattern=r"^[0-9A-Fa-f]{64}$")]


@router.get("/espelhos", **contrato(Repetidos))
def espelhos(
    conn: Conn,
    _u: User,
    padrao: Padrao = None,
    tipo: Annotated[str | None, Query(max_length=20)] = None,
    q: Busca = None,
    ocultar_miudos: bool = True,
    ordem: Ordem = "n",
    inicio: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    """Conteúdos (SHA-256) que se repetem, com os padrões de circulação."""
    grupos, contagens = repetidos.filtrar(
        conn, padrao=padrao, tipo=tipo, q=q, ocultar_miudos=ocultar_miudos, ordem=ordem
    )
    pagina = repetidos.completar(conn, grupos[inicio : inicio + limite])
    return {"total": len(grupos), "contagens": contagens, "grupos": pagina}


@router.get("/espelhos.csv")
def espelhos_csv(
    conn: Conn,
    _u: User,
    audit: Audit,
    padrao: Padrao = None,
    tipo: Annotated[str | None, Query(max_length=20)] = None,
    q: Busca = None,
    ocultar_miudos: bool = True,
    ordem: Ordem = "n",
) -> Response:
    grupos, _ = repetidos.filtrar(conn, padrao=padrao, tipo=tipo, q=q, ocultar_miudos=ocultar_miudos, ordem=ordem)
    audit("exportar", "conteudo_repetido.csv", f"{len(grupos)} conteúdos repetidos")
    return Response(
        csv_bytes(iter(repetidos.linhas_planilha(grupos))),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="conteudo_repetido.csv"'},
    )


@router.get("/espelhos/{sha256}", **contrato(OcorrenciasRepetido))
def espelho(sha256: Sha, conn: Conn, _u: User) -> dict:
    if not (d := repetidos.ocorrencias(conn, sha256)):
        raise HTTPException(404, "Conteúdo repetido não encontrado.")
    return d
