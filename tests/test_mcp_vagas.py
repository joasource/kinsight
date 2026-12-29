"""Poucas ferramentas do MCP rodam ao mesmo tempo: quem espera demais recebe erro claro, e a vaga só volta quando a
thread termina, mesmo que o cliente desista."""

from __future__ import annotations

import threading
from functools import partial

import anyio
import pytest
from mcp.server.fastmcp.exceptions import ToolError

from kinsight.config import MCP, Config
from kinsight.mcp import servidor


@pytest.fixture
def uma_vaga(monkeypatch):
    """Uma vaga, um segundo de espera, e a chamada à ferramenta sem banco nem token."""
    cfg = Config(mcp=MCP(max_simultaneas=1, espera_maxima_s=1))
    monkeypatch.setattr(servidor, "get_config", lambda: cfg)
    monkeypatch.setattr(servidor, "_sincrono", lambda cfg, fn, ident, kw: fn(**kw))


def test_quem_espera_demais_recebe_erro_claro_e_quem_cancela_nao_libera_a_vaga(uma_vaga):
    solta, entrou = threading.Event(), threading.Event()

    def presa():
        entrou.set()
        solta.wait(10)
        return "presa"

    def rapida():
        return "rapida"

    async def roteiro():
        async with anyio.create_task_group() as tg:
            primeira = anyio.CancelScope()

            async def chamar_presa():
                with primeira:
                    await servidor._na_thread(presa, {}, {})

            tg.start_soon(chamar_presa)
            await anyio.to_thread.run_sync(partial(entrou.wait, 5))
            with pytest.raises(ToolError, match="Servidor ocupado"):
                await servidor._na_thread(rapida, {}, {})
            primeira.cancel()  # o cliente desistiu, mas a thread segue ocupando a vaga
            with pytest.raises(ToolError, match="Servidor ocupado"):
                await servidor._na_thread(rapida, {}, {})
            solta.set()
        assert await servidor._na_thread(rapida, {}, {}) == "rapida"

    anyio.run(roteiro)


def test_erro_na_ferramenta_libera_a_vaga(uma_vaga):
    def quebra():
        raise ValueError("falha sintética")

    def rapida():
        return "rapida"

    async def roteiro():
        with pytest.raises(ValueError):
            await servidor._na_thread(quebra, {}, {})
        assert await servidor._na_thread(rapida, {}, {}) == "rapida"

    anyio.run(roteiro)
