"""Sessão de uma chamada de ferramenta: confere token, escopo, acesso e barreira; audita o que saiu."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from dataclasses import dataclass

from kinsight.auth import (
    PERMISSOES_TOKEN,
    casos_do_token,
    nivel_acesso,
    permissoes_do_token,
    registrar_uso,
    token_e_admin,
)
from kinsight.casos import Caso, CasoErro, ConfigCaso, abrir_caso, abrir_caso_leitura, ler_config, obter_caso
from kinsight.config import Config
from kinsight.db import audit, connect
from kinsight.mcp.barreira import Recusa, conferir_envio_externo, liberado
from kinsight.rede.montagem import impressao_atual, reancorar

LIMITE_IDS_AUDITADOS = 500

# Que permissão cada ferramenta pede do token limitado (None: nenhuma). Ferramenta fora do mapa é recusada: uma
# nova só passa a valer para token limitado quando alguém disser a que permissão pertence.
PERMISSAO_DA_FERRAMENTA: dict[str, str | None] = {
    "listar_casos": None,
    "painel_caso": "ler",
    "listar_conversas": "ler",
    "buscar_itens": "ler",
    "ler_conversa": "ler",
    "ler_item": "ler",
    "listar_pessoas": "ler",
    "listar_fotos_perfil": "imagens",
    "ler_foto_perfil": "imagens",
    "listar_quadros_video": "imagens",
    "ler_imagem": "imagens",
    "rede_vinculos": "rede",
    "rede_caminho": "rede",
    "listar_identificadores": "rede",
    "resumo_analise": "rede",
    "listar_fatos": "rede",
    "ler_dossie": "rede",
    "listar_vozes": "biometria",
    "listar_rostos": "biometria",
    "cruzar_casos": "cruzar",
    "onde_aparece": "cruzar",
    "buscar_entre_casos": "cruzar",
    "mensagens_em_comum": "cruzar",
}
# Ferramentas que pedem mais de uma: as que trazem trechos das mensagens pedem também a leitura.
PERMISSOES_ADICIONAIS: dict[str, tuple[str, ...]] = {
    "onde_aparece": ("ler",),
    "buscar_entre_casos": ("ler",),
    "mensagens_em_comum": ("ler",),
}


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

    @property
    def admin(self) -> bool:
        return token_e_admin(self.usuario, self.token)

    def pode(self, permissao: str) -> bool:
        return self.admin or permissao in permissoes_do_token(self.token)

    def detalhes(self, **extra) -> str:
        return json.dumps({"token": self.token["id"], "token_nome": self.token["nome"], **extra}, ensure_ascii=False)


def caso_do_token(ctx: Contexto, slug: str) -> Caso:
    """O caso, se o token o alcança e o usuário o enxerga; senão "não encontrado" (não revela que ele existe)."""
    escopo = None if ctx.admin else casos_do_token(ctx.token)
    try:
        caso = obter_caso(ctx.inst, slug)
    except CasoErro:
        raise Recusa(f"Caso não encontrado: {slug}") from None
    if (escopo is not None and slug not in escopo) or nivel_acesso(ctx.inst, ctx.usuario, caso.id) is None:
        raise Recusa(f"Caso não encontrado: {slug}")
    return caso


def conferir_permissao(ctx: Contexto, ferramenta: str, params: dict) -> None:
    """O token limitado tem a permissão da ferramenta e das opções pedidas? (o admin pode tudo)."""
    if ctx.admin:
        return
    if ferramenta not in PERMISSAO_DA_FERRAMENTA:
        raise Recusa(f"Este token não tem permissão para usar {ferramenta}.")
    pedidas = [PERMISSAO_DA_FERRAMENTA[ferramenta], *PERMISSOES_ADICIONAIS.get(ferramenta, ())]
    if params.get("incluir_sugestoes"):
        pedidas.append("sugestoes")
    if params.get("voz") is not None or params.get("rosto") is not None:
        pedidas.append("biometria")  # filtrar por grupo já revela quem tem a voz ou o rosto
    for p in pedidas:
        if p is not None and not ctx.pode(p):
            raise Recusa(f"Este token não tem a permissão “{PERMISSOES_TOKEN[p]}”.")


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

    @property
    def biometria(self) -> bool:
        """O token vê vozes e rostos? Sem isso as saídas de itens não os trazem."""
        return self.ctx.pode("biometria")

    def _recusar(self, conn: sqlite3.Connection, motivo_audit: str, motivo_uso: str, caso: str | None) -> None:
        audit(
            conn,
            self.ctx.quem,
            "mcp_recusado",
            self.slug,
            self.ctx.detalhes(ferramenta=self.ferramenta, motivo=motivo_audit),
            self.ctx.ip,
        )
        registrar_uso(self.ctx.inst, self.ctx.token["id"], caso, self.ferramenta, motivo=motivo_uso)

    def __enter__(self) -> SessaoCaso:
        try:
            self.caso = caso_do_token(self.ctx, self.slug)
        except Recusa as e:
            # o slug vem do cliente: só entra no registro de uso se for de um caso que existe
            existe = self.ctx.inst.execute("SELECT 1 FROM casos WHERE slug=?", (self.slug,)).fetchone()
            self._recusar(self.ctx.inst, str(e), "Caso fora do alcance do token", self.slug if existe else None)
            raise
        try:
            conferir_permissao(self.ctx, self.ferramenta, self.params)
        except Recusa as e:
            self._recusar(self.ctx.inst, str(e), str(e), self.slug)
            raise
        try:
            # Primeiro só leitura: chamada a caso sem autorização não pode migrar o banco dele.
            leitura = abrir_caso_leitura(self.caso)
            try:
                cc = ler_config(leitura, self.caso.nome)
            finally:
                leitura.close()
            self.conn = abrir_caso(self.caso) if liberado(self.ctx.cfg, cc) else connect(self.caso.db_path)
        except (CasoErro, sqlite3.Error):
            motivo = "Caso indisponível (pasta movida, disco desconectado ou mudança de pasta em andamento)."
            registrar_uso(self.ctx.inst, self.ctx.token["id"], self.slug, self.ferramenta, motivo=motivo)
            raise Recusa(motivo) from None
        self.cc = ler_config(self.conn, self.caso.nome)
        try:
            conferir_envio_externo(self.ctx.cfg, self.cc)
        except Recusa as e:
            self._recusar(self.conn, str(e), str(e), self.slug)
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
            if tipo is not None:
                # chamada que falhou também fica registrada; a falha do registro não pode esconder o erro original
                with contextlib.suppress(sqlite3.Error):
                    detalhes = self.ctx.detalhes(parametros=self.params, erro=tipo.__name__)
                    antes = impressao_atual(self.conn)
                    audit(self.conn, self.ctx.quem, "mcp_erro", self.slug, detalhes, self.ctx.ip)
                    reancorar(self.conn, antes)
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
                registrar_uso(self.ctx.inst, self.ctx.token["id"], self.slug, self.ferramenta, len(self._ids))
        finally:
            if self.conn is not None:
                self.conn.close()
        return False
