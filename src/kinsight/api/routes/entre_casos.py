"""Cruzamento entre casos. Não usa o caso do cabeçalho: vale para os casos que o usuário acessa."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from kinsight import entre_casos, tarefas
from kinsight.api.deps import Inst, SoAdmin, User, client_ip
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas import entre_casos as resp
from kinsight.casos import CasoErro, abrir_caso
from kinsight.entre_casos import decisoes, elegiveis, mensagens, planilha
from kinsight.entre_casos.auditoria import AuditoriaErro

router = APIRouter(prefix="/api/entre-casos", tags=["entre-casos"])

Forca = Literal["fraca", "media", "forte"]


def _lista(v: str | None) -> list[str] | None:
    return [x.strip() for x in (v or "").split(",") if x.strip()] or None


def _executar(f: Callable):
    try:
        return f()
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except AuditoriaErro as e:
        raise HTTPException(503, str(e)) from e
    except CasoErro as e:
        raise HTTPException(404, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/casos", **contrato(list[resp.CasoDoCruzamento]))
def casos(inst: Inst, u: User) -> list[dict]:
    """Os casos do usuário e se cada um participa do cruzamento."""
    return entre_casos.situacao_dos_casos(inst, u)


@router.get("", **contrato(resp.CruzamentoEntreCasos))
def cruzar(
    request: Request,
    inst: Inst,
    u: User,
    casos: Annotated[str | None, Query(description="Slugs separados por vírgula (vazio: todos)")] = None,
    tipos: Annotated[str | None, Query(description="telefone,cpf,grupo,arquivo,…")] = None,
    forca_min: Forca = "media",
    incluir_circulacao: Annotated[bool, Query(description="Também serviço, bancos e arquivos em circulação")] = False,
    incluir_sugestoes: bool = False,
    limite: Annotated[int, Query(ge=0, le=500)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    forcas: Annotated[str | None, Query(description="forte,media,fraca: só estas (substitui forca_min)")] = None,
    papeis: Annotated[str | None, Query(description="titular,conversa,agenda,citado,…")] = None,
    decisao: Annotated[str | None, Query(description="sem_decisao ou confirmado")] = None,
    foco: Annotated[str | None, Query(description="Só o que este caso tem em comum com outros")] = None,
    ordenar: Annotated[str, Query(description="forca, dado, tipo, itens, casos, primeira ou ultima")] = "forca",
    direcao: Annotated[str | None, Query(description="asc ou desc")] = None,
    facetas: Annotated[
        bool, Query(description="Também quantas chaves cada filtro daria, a matriz e o período")
    ] = False,
) -> dict:
    """O que os casos têm em comum, da coincidência mais forte para a mais fraca."""
    return _executar(
        lambda: entre_casos.cruzar(
            inst,
            u,
            casos=_lista(casos),
            tipos=_lista(tipos),
            forca_min=forca_min,
            incluir_circulacao=incluir_circulacao,
            incluir_sugestoes=incluir_sugestoes,
            limite=limite,
            offset=offset,
            forcas=_lista(forcas),
            papeis=_lista(papeis),
            decisao=decisao or None,
            foco=foco or None,
            ordenar=ordenar,
            direcao=direcao or None,
            facetas=facetas,
            ip=client_ip(request),
        )
    )


@router.get("/chave", **contrato(resp.OndeAparece))
def chave(
    request: Request,
    inst: Inst,
    u: User,
    chave: Annotated[str, Query(max_length=600, description="tipo:valor, ou só o valor")],
    casos: str | None = None,
    provas: Annotated[int, Query(ge=0, le=10)] = 3,
    incluir_sugestoes: bool = False,
) -> dict:
    """Em que casos está a chave, com que papel, e as provas lidas ao vivo."""
    return _executar(
        lambda: entre_casos.onde_aparece(
            inst,
            u,
            chave,
            casos=_lista(casos),
            provas=provas,
            incluir_sugestoes=incluir_sugestoes,
            ip=client_ip(request),
        )
    )


@router.get("/mensagens", **contrato(resp.MensagensEmComum))
def mensagens_em_comum(
    request: Request,
    inst: Inst,
    u: User,
    caso_a: str,
    caso_b: str,
    diferenca: resp.FiltroDeDiferenca | None = None,
) -> dict:
    """As mensagens que existem nos dois casos, resumidas por par de conversas."""
    return _executar(lambda: mensagens.resumo(inst, u, caso_a, caso_b, diferenca=diferenca, ip=client_ip(request)))


@router.get("/mensagens/itens", **contrato(resp.ListaDeMensagensEmComum))
def mensagens_lado_a_lado(
    request: Request,
    inst: Inst,
    u: User,
    caso_a: str,
    caso_b: str,
    conversa_a: int | None = None,
    conversa_b: int | None = None,
    diferenca: resp.FiltroDeDiferenca | None = None,
    limite: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    """As mensagens casadas, lado a lado, em ordem de tempo."""
    return _executar(
        lambda: mensagens.listar(
            inst,
            u,
            caso_a,
            caso_b,
            conversa_a=conversa_a,
            conversa_b=conversa_b,
            diferenca=diferenca,
            limite=limite,
            offset=offset,
            ip=client_ip(request),
        )
    )


@router.get("/planilha")
def baixar_planilha(
    request: Request,
    inst: Inst,
    u: User,
    casos: Annotated[str | None, Query(description="Slugs separados por vírgula (vazio: todos)")] = None,
    incluir_nao_decididas: bool = False,
    incluir_mensagens: bool = False,
    forca_min: Annotated[Forca, Query(description="Vale para as não decididas")] = "media",
) -> Response:
    """XLSX à parte com o confirmado e as provas. Não é gravado em caso nenhum."""
    conteudo = _executar(
        lambda: planilha.gerar(
            inst,
            u,
            casos=_lista(casos),
            incluir_nao_decididas=incluir_nao_decididas,
            com_mensagens=incluir_mensagens,
            forca_min=forca_min,
            ip=client_ip(request),
        )
    )
    return Response(
        conteudo,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{planilha.NOME_ARQUIVO}"'},
    )


class PedidoIndexar(BaseModel):
    casos: list[str] = Field(min_length=1)


@router.post("/indexar", **contrato(resp.IndexacaoPedida))
def indexar(body: PedidoIndexar, request: Request, inst: Inst, u: User) -> dict:
    """Uma tarefa de indexação por caso. Exige escrita em todos (senão nenhuma é criada)."""
    visiveis = _executar(lambda: elegiveis.casos_visiveis(inst, u, body.casos))
    if any(nivel != "escrita" for _, nivel in visiveis):
        raise HTTPException(403, "Indexar exige acesso de escrita em cada caso.")
    feitas, erros = [], []
    for caso, _ in visiveis:
        try:
            conn = abrir_caso(caso)
            try:
                feitas.append(
                    tarefas.criar(
                        inst,
                        caso,
                        conn,
                        "indexar_cruzamento",
                        {},
                        usuario=u["login"],
                        origem="web",
                        ip=client_ip(request),
                    )
                )
            finally:
                conn.close()
        except (CasoErro, ValueError, OSError) as e:  # um caso com disco desligado não impede os outros
            erros.append({"caso": caso.slug, "erro": str(e)})
    desp = getattr(request.app.state, "despachante", None)
    if desp:
        desp.acordar()
    return {"tarefas": feitas, "erros": erros}


class PedidoDecisao(BaseModel):
    casos: list[str] = Field(min_length=2, max_length=2)
    chave: str = Field(max_length=600)
    decisao: Literal["confirmado", "descartado"] | None = None  # nulo: desfaz
    nota: str | None = Field(default=None, max_length=2000)


@router.post("/decisao", **contrato(Ok))
def decidir(body: PedidoDecisao, request: Request, inst: Inst, u: User) -> dict:
    """Confirma, descarta ou desfaz a decisão sobre a chave entre dois casos (exige escrita nos dois)."""
    _executar(lambda: decisoes.decidir(inst, u, body.casos, body.chave, body.decisao, body.nota, ip=client_ip(request)))
    return {"ok": True}


@router.get("/descartados", **contrato(list[resp.ChaveDescartada]))
def descartados(inst: Inst, u: User) -> list[dict]:
    """O que foi descartado entre dois casos que o usuário acessa."""
    return decisoes.descartados(inst, u)


@router.get("/ignorados", dependencies=[SoAdmin], **contrato(list[resp.ChaveIgnorada]))
def ignorados(inst: Inst) -> list[dict]:
    return decisoes.ignorados(inst)


class PedidoIgnorar(BaseModel):
    chave: str = Field(max_length=600)
    motivo: str = Field(min_length=1, max_length=500)


@router.post("/ignorados", dependencies=[SoAdmin], **contrato(Ok))
def ignorar(body: PedidoIgnorar, request: Request, inst: Inst, u: User) -> dict:
    """Tira a chave do cruzamento na instalação inteira (número do órgão, do analista, de comércio)."""
    _executar(lambda: decisoes.ignorar(inst, body.chave, body.motivo, u["login"], client_ip(request)))
    return {"ok": True}


@router.delete("/ignorados", dependencies=[SoAdmin], **contrato(Ok))
def deixar_de_ignorar(request: Request, inst: Inst, u: User, chave: Annotated[str, Query(max_length=600)]) -> dict:
    _executar(lambda: decisoes.deixar_de_ignorar(inst, chave, u["login"], client_ip(request)))
    return {"ok": True}
