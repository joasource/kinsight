"""Barreira do MCP: o conteúdo devolvido ao Claude sai da máquina, então vale a regra da triagem por LLM externo
(``llm.provedores.verificar_envio``): permissão na instalação (``mcp.allow_remote``) E autorização no caso."""

from __future__ import annotations

from kinsight.casos import ConfigCaso
from kinsight.config import Config
from kinsight.llm.provedores import RECUSA_SEM_AUTORIZACAO


class Recusa(Exception):
    """A chamada não pode seguir; a mensagem vai ao Claude (e ao analista) como está."""


def conferir_instalacao(cfg: Config) -> None:
    if not cfg.mcp.allow_remote:
        raise Recusa("O MCP não tem allow_remote: true na seção mcp do config.yaml; nada do caso é devolvido.")


def conferir_envio_externo(cfg: Config, cc: ConfigCaso) -> None:
    conferir_instalacao(cfg)
    if not (cc.autorizacao_llm_externo or "").strip():
        raise Recusa(RECUSA_SEM_AUTORIZACAO)


def liberado(cfg: Config, cc: ConfigCaso) -> bool:
    try:
        conferir_envio_externo(cfg, cc)
    except Recusa:
        return False
    return True
