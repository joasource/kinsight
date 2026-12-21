"""Sessão de uma chamada de ferramenta: confere token, escopo, acesso e barreira; audita o que saiu."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from kinsight.auth import casos_do_token, nivel_acesso
from kinsight.casos import Caso, CasoErro, ConfigCaso, abrir_caso, ler_config, obter_caso
from kinsight.config import Config
from kinsight.db import audit
from kinsight.mcp.barreira import Recusa, conferir_envio_externo
from kinsight.rede.montagem import impressao_atual, reancorar

LIMITE_IDS_AUDITADOS = 500


class ErroFerramenta(Exception):
    """Falha que o Claude deve ver como mensagem (índice vazio, parâmetro inválido…)."""


def teto(valor: int, maximo: int, minimo: int = 1) -> int:
    """O número pedido, preso entre ``minimo`` e ``maximo`` (o Claude pode pedir qualquer valor)."""
    return max(minimo, min(int(valor), maximo))


@dataclass
class Contexto:
    """Quem está chamando: a instalação, o banco da instância, o usuário dono do token e o próprio token."""

    cfg: Config
    inst: sqlite3.Connection
    usuario: sqlite3.Row
    token: sqlite3.Row
    ip: str | None = None

    @property
    def quem(self) -> str:
        return self.usuario["login"]

    def detalhes(self, **extra) -> str:
        return json.dumps({"token": self.token["id"], "token_nome": self.token["nome"], **extra}, ensure_ascii=False)


def caso_do_token(ctx: Contexto, slug: str) -> Caso:
    """O caso, se o token o alcança e o usuário o enxerga; senão "não encontrado" (não revela que ele existe)."""
    escopo = casos_do_token(ctx.token)
    try:
        caso = obter_caso(ctx.inst, slug)
    except CasoErro:
        raise Recusa(f"Caso não encontrado: {slug}") from None
    if (escopo is not None and slug not in escopo) or nivel_acesso(ctx.inst, ctx.usuario, caso.id) is None:
        raise Recusa(f"Caso não encontrado: {slug}")
    return caso


class SessaoCaso:
    """``with SessaoCaso(ctx, slug, "buscar_itens", params) as s:`` dá ``s.conn``, ``s.cc`` e ``s.caso``; ao sair
    sem erro grava na auditoria do caso o que a ferramenta devolveu (``s.saida``)."""

    def __init__(self, ctx: Contexto, slug: str, ferramenta: str, params: dict):
        self.ctx, self.slug, self.ferramenta, self.params = ctx, slug, ferramenta, params
        self.conn: sqlite3.Connection | None = None
        self.caso: Caso | None = None
        self.cc: ConfigCaso | None = None
        self._ids: list[int] = []
        self._caracteres = 0
        self._truncado = False
        self._bytes_imagem: int | None = None

    def __enter__(self) -> SessaoCaso:
        try:
            self.caso = caso_do_token(self.ctx, self.slug)
        except Recusa as e:
            audit(
                self.ctx.inst,
                self.ctx.quem,
                "mcp_recusado",
                self.slug,
                self.ctx.detalhes(ferramenta=self.ferramenta, motivo=str(e)),
                self.ctx.ip,
            )
            raise
        try:
            self.conn = abrir_caso(self.caso)
        except CasoErro as e:
            raise Recusa(str(e)) from None
        self.cc = ler_config(self.conn, self.caso.nome)
        try:
            conferir_envio_externo(self.ctx.cfg, self.cc)
        except Recusa as e:
            audit(
                self.conn,
                self.ctx.quem,
                "mcp_recusado",
                self.slug,
                self.ctx.detalhes(ferramenta=self.ferramenta, motivo=str(e)),
                self.ctx.ip,
            )
            self.conn.close()
            raise
        return self

    def saida(
        self,
        resposta: dict,
        ids: list[int] | None = None,
        truncado: bool = False,
        bytes_imagem: int | None = None,
    ) -> dict:
        """Registra o que vai sair (ids dos itens e tamanho) e devolve a resposta."""
        self._ids = list(ids or [])
        self._caracteres = len(json.dumps(resposta, ensure_ascii=False))
        self._truncado = truncado
        self._bytes_imagem = bytes_imagem
        return resposta

    def __exit__(self, tipo, valor, tb) -> bool:
        try:
            if tipo is None:
                antes = impressao_atual(self.conn)
                detalhes = {
                    "parametros": self.params,
                    "itens": self._ids[:LIMITE_IDS_AUDITADOS],
                    "n_itens": len(self._ids),
                    "caracteres": self._caracteres,
                    "truncado": self._truncado,
                }
                if self._bytes_imagem is not None:
                    detalhes["bytes_imagem"] = self._bytes_imagem
                audit(
                    self.conn,
                    self.ctx.quem,
                    f"mcp_{self.ferramenta}",
                    self.slug,
                    self.ctx.detalhes(**detalhes),
                    self.ctx.ip,
                )
                # a auditoria muda o banco sem mudar a rede: sem isto toda chamada remontava a rede (dezenas de s)
                reancorar(self.conn, antes)
        finally:
            if self.conn is not None:
                self.conn.close()
        return False
