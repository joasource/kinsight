"""Aplicação FastAPI: API + interface web (SPA compilada em api/static)."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.routing import Route

from kinsight import DESENVOLVEDOR, EMAIL_DESENVOLVEDOR, __version__
from kinsight.api.respostas import contrato
from kinsight.api.respostas.admin import Saude, Sobre
from kinsight.api.routes import (
    admin,
    anexos,
    arquivos,
    atividade,
    atividade_aparelho,
    audios,
    auth,
    calendario,
    calibracao,
    casos,
    controle,
    controle_acervo,
    controle_dados,
    controle_registros,
    conversas,
    cruzamento,
    emails,
    entidades,
    entre_casos,
    estatisticas,
    fontes,
    fotos,
    fotos_acervo,
    fs,
    google,
    identificadores,
    leitor,
    llm,
    marcadores,
    markdown,
    momento,
    notas,
    pacote_caso,
    perguntas,
    pix,
    portatil,
    preferencias,
    processamento,
    rede,
    rostos,
    sintese,
    tarefas,
    tokens,
    transcricao,
    vozes,
)
from kinsight.casos import abrir_instancia
from kinsight.config import get_config
from kinsight.log import configurar as configurar_log
from kinsight.log import logger
from kinsight.tarefas import Despachante
from kinsight.versao import COMMIT, VERSAO_COMPLETA

log = logger(__name__)

STATIC = Path(__file__).with_name("static")
CSRF_HEADER = "x-kinsight"

SEGURANCA = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
        "worker-src 'self' blob:; frame-ancestors 'none'"
    ),
}


def _openapi(app: FastAPI) -> dict:
    """O OpenAPI do FastAPI, com o modelo de resposta das rotas puro.

    A rota ``-> dict`` com ``**contrato(X)`` sai como ``{"$ref": X, "type": "object", "additionalProperties": true}``
    (o dict inferido do retorno misturado ao modelo), o que afrouxaria os tipos gerados; fica só o ``$ref``.
    """
    if app.openapi_schema is None:
        esquema = get_openapi(title=app.title, version=app.version, routes=app.routes)
        for operacoes in esquema["paths"].values():
            for op in operacoes.values():
                conteudo = op.get("responses", {}).get("200", {}).get("content", {}).get("application/json", {})
                s = conteudo.get("schema", {})
                if "$ref" in s:
                    conteudo["schema"] = {"$ref": s["$ref"]}
                elif s.get("type") == "array" and "$ref" in s.get("items", {}):
                    conteudo["schema"] = {"type": "array", "items": {"$ref": s["items"]["$ref"]}}
                elif "anyOf" in s:
                    conteudo["schema"] = {"anyOf": s["anyOf"]}
        _mapas_das_operacoes(esquema["components"]["schemas"])
        app.openapi_schema = esquema
    return app.openapi_schema


def _mapas_das_operacoes(schemas: dict) -> None:
    """Põe no contrato a prévia e o resultado de cada operação pelo nome dela (MapaPrevias, MapaResultados), que
    nenhuma rota devolve diretamente: a interface tipa por eles a prévia e ``Tarefa.resultado``."""
    from pydantic.json_schema import models_json_schema

    from kinsight.api.respostas.operacoes import mapas

    _, extra = models_json_schema([(m, "serialization") for m in mapas()], ref_template="#/components/schemas/{model}")

    def sem_padrao_nulo(o):  # como o FastAPI publica os modelos das rotas
        if isinstance(o, dict):
            return {k: sem_padrao_nulo(v) for k, v in o.items() if not (k == "default" and v is None)}
        return [sem_padrao_nulo(v) for v in o] if isinstance(o, list) else o

    for nome, s in extra["$defs"].items():
        s = sem_padrao_nulo(s)
        if nome in schemas and schemas[nome] != s:
            raise RuntimeError(f"Dois modelos de resposta chamados {nome}: renomeie um deles")
        schemas[nome] = s


def create_app(despachar: bool = True) -> FastAPI:
    cfg = get_config()
    configurar_log(cfg)
    abrir_instancia(cfg).close()  # cria o banco da instância e migra a instalação de caso único, se houver

    mcp_app, mcp_srv = None, None
    if cfg.mcp.habilitado:
        from kinsight.mcp.servidor import montar

        mcp_app, mcp_srv = montar(cfg)

    @asynccontextmanager
    async def mcp_ciclo():
        if mcp_srv is None:
            yield
        else:
            async with mcp_srv.session_manager.run():
                yield

    @asynccontextmanager
    async def ciclo(app: FastAPI):
        desp = Despachante(cfg) if despachar else None
        if desp:
            desp.iniciar()
        app.state.despachante = desp
        log.info("Servidor iniciado: kinsight %s, dados em %s", VERSAO_COMPLETA, cfg.dir_dados)
        # O ciclo de vida de um sub-app montado não roda sozinho: o gerenciador de sessões do MCP precisa dele.
        async with mcp_ciclo():
            yield
        if desp:
            desp.parar()
        log.info("Servidor encerrado.")

    app = FastAPI(
        title="kinsight",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
        lifespan=ciclo,
    )
    app.add_middleware(GZipMiddleware, minimum_size=2048)

    @app.middleware("http")
    async def seguranca(request: Request, call_next):
        # CSRF: toda requisição que altera estado precisa do cabeçalho customizado,
        # que navegadores não enviam em requisições cross-site sem CORS.
        if (
            request.url.path.startswith("/api/")
            and request.method not in ("GET", "HEAD", "OPTIONS")
            and request.headers.get(CSRF_HEADER) != "1"
        ):
            return JSONResponse({"detail": "Requisição recusada (CSRF)."}, status_code=403)
        inicio = time.monotonic()
        try:
            resp = await call_next(request)
        except Exception:
            # Erro não tratado: rastro no log (rota, usuário, tempo), resposta genérica ao cliente.
            log.exception(
                "Erro interno em %s %s (usuário %s, %.1f s)",
                request.method,
                request.url.path,
                getattr(request.state, "usuario", None) or "-",
                time.monotonic() - inicio,
            )
            resp = JSONResponse(
                {"detail": "Erro interno do servidor. O detalhe ficou no log da instância."}, status_code=500
            )
        for k, v in SEGURANCA.items():
            resp.headers.setdefault(k, v)
        if request.url.path.startswith("/api/") and "cache-control" not in resp.headers:
            resp.headers["Cache-Control"] = "no-store"
        return resp

    for r in (
        auth,
        casos,
        audios,
        anexos,
        conversas,
        estatisticas,
        admin,
        fontes,
        tarefas,
        fs,
        llm,
        entidades,
        sintese,
        transcricao,
        vozes,
        pix,
        fotos,
        leitor,
        portatil,
        controle,
        controle_acervo,
        controle_dados,
        controle_registros,
        pacote_caso,
        processamento,
        calibracao,
        cruzamento,
        entre_casos,
        rede,
        rostos,
        preferencias,
        perguntas,
        marcadores,
        markdown,
        momento,
        identificadores,
        google,
        emails,
        arquivos,
        notas,
        calendario,
        fotos_acervo,
        atividade,
        atividade_aparelho,
        tokens,
    ):
        app.include_router(r.router)
    app.openapi = lambda: _openapi(app)

    @app.get("/api/saude", tags=["sistema"], **contrato(Saude))
    def saude() -> dict:
        return {"ok": True, "versao": __version__, "commit": COMMIT}

    @app.get("/api/sobre", tags=["sistema"], **contrato(Sobre))
    def sobre() -> dict:
        # Público: a tela de login mostra a versão e o desenvolvedor.
        return {
            "versao": __version__,
            "commit": COMMIT,
            "desenvolvedor": DESENVOLVEDOR,
            "email": EMAIL_DESENVOLVEDOR,
        }

    if mcp_app is not None:
        # Antes da rota da interface (/{caminho:path}), que responderia o index.html. Só Bearer: não usa cookie.
        app.mount("/mcp", mcp_app)

        class _McpSemBarra:  # "/mcp" (sem a barra final) é o endereço que os clientes usam: o Mount só pega "/mcp/…"
            async def __call__(self, scope, receive, send):
                await mcp_app({**scope, "root_path": "/mcp", "path": "/mcp/", "raw_path": b"/mcp/"}, receive, send)

        app.router.routes.insert(0, Route("/mcp", _McpSemBarra()))

    if (STATIC / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

        @app.get("/{caminho:path}", include_in_schema=False)
        def spa(caminho: str):
            if caminho.startswith("api/"):
                return JSONResponse({"detail": "Não encontrado."}, status_code=404)
            alvo = (STATIC / caminho).resolve()
            if caminho and alvo.is_file() and STATIC.resolve() in alvo.parents:
                if caminho in ("sw.js", "manifest.webmanifest"):
                    # App instalado: o navegador precisa ver a versão nova destes dois logo (sem cache no Cloudflare).
                    tipo = "application/manifest+json" if caminho.endswith(".webmanifest") else None
                    return FileResponse(alvo, media_type=tipo, headers={"Cache-Control": "no-store"})
                return FileResponse(alvo)
            # no-store: o Cloudflare chegou a servir versão velha com no-cache, e o index.html
            # aponta para os assets do build atual (estes têm hash no nome e podem ficar em cache).
            return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})
    else:

        @app.get("/", include_in_schema=False)
        def sem_interface():
            return JSONResponse({"detail": "Interface não compilada. Rode: kinsight build-web"}, status_code=503)

    return app
