"""Ponte stdio → HTTP: para clientes que só falam stdio (Claude Desktop). Repassa tudo ao ``/mcp`` do servidor com o
token; nunca abre um banco (com o contêiner no ar, os bancos são só dele)."""

from __future__ import annotations

import anyio
import mcp.types as tipos
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server


async def rodar_ponte(url: str, token: str) -> None:
    cab = {"Authorization": f"Bearer {token}"}
    async with streamablehttp_client(url, headers=cab) as (leitura, escrita, _), ClientSession(leitura, escrita) as c:
        await c.initialize()
        srv = Server("kinsight-ponte")

        @srv.list_tools()
        async def _listar() -> list[tipos.Tool]:
            # Sem o esquema de saída: a ponte devolve só o texto, e o servidor da ponte validaria contra ele.
            return [t.model_copy(update={"outputSchema": None}) for t in (await c.list_tools()).tools]

        @srv.call_tool(validate_input=False)
        async def _chamar(nome: str, argumentos: dict):
            r = await c.call_tool(nome, argumentos)
            if r.isError:
                raise RuntimeError(
                    "".join(x.text for x in r.content if getattr(x, "text", None)) or "Erro no servidor."
                )
            return r.content

        async with stdio_server() as (le, es):
            await srv.run(le, es, srv.create_initialization_options())


def ponte(url: str, token: str) -> None:
    anyio.run(rodar_ponte, url, token)
