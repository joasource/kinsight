"""Que casos entram num cruzamento. Só os não arquivados que o usuário acessa, com autorização registrada e índice.
Os bancos são abertos só para leitura e nunca migrados."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass

from kinsight.auth import nivel_acesso
from kinsight.casos import Caso, CasoErro, ConfigCaso, abrir_caso_leitura, ler_config, listar_casos
from kinsight.db import get_meta
from kinsight.entre_casos import indice

ESQUEMA_MINIMO = 48  # primeira versão do banco do caso com cruz_chaves
MOTIVOS_FORA = ("sem_autorizacao", "sem_indice", "indisponivel")


@dataclass
class Situacao:
    caso: Caso
    nivel: str
    situacao: str = "indisponivel"  # sem_indice | atualizado | desatualizado | indisponivel
    autorizado: bool | None = None
    atualizado_em: str | None = None
    chaves: int | None = None
    fuso: str | None = None
    versao_indice: tuple = ()
    conn: sqlite3.Connection | None = None
    config: ConfigCaso | None = None
    esquema: int = 0

    def motivo_fora(
        self,
        dispensar_autorizacao: bool = False,
        barreira: Callable[[ConfigCaso], bool] | None = None,
        precisa_indice: bool = True,
    ) -> str | None:
        if self.situacao == "indisponivel":
            return "indisponivel"
        if barreira is not None and not barreira(self.config):
            return "sem_llm_externo"
        if not self.autorizado and not dispensar_autorizacao:
            return "sem_autorizacao"
        return "sem_indice" if precisa_indice and self.situacao == "sem_indice" else None

    def publico(self) -> dict:
        return {
            "slug": self.caso.slug,
            "nome": self.caso.nome,
            "fuso": self.fuso,
            "desatualizado": self.situacao == "desatualizado",
            "atualizado_em": self.atualizado_em,
            "chaves": self.chaves,
        }


def casos_visiveis(
    inst: sqlite3.Connection,
    usuario: Mapping,
    slugs: list[str] | None = None,
    escopo: Collection[str] | None = None,
) -> list[tuple]:
    """``(caso, nível)`` dos casos ativos que o usuário enxerga, por slug. Pedido pelo nome, o caso sem acesso
    responde o mesmo que o inexistente. ``escopo`` restringe mais (os casos de um token): fora dele, idem."""
    todos = {}
    for c in listar_casos(inst, incluir_arquivados=False):
        if (escopo is None or c.slug in escopo) and (nivel := nivel_acesso(inst, usuario, c.id)):
            todos[c.slug] = (c, nivel)
    for slug in slugs or ():
        if slug not in todos:
            raise CasoErro(f"Caso não encontrado: {slug}")
    return [todos[s] for s in sorted(set(slugs) if slugs else todos)]


def examinar(caso: Caso, nivel: str) -> Situacao:
    """Abre o caso só para leitura (``conn`` fica aberta, num retrato único do banco) e diz a situação dele."""
    s = Situacao(caso, nivel)
    try:
        conn = abrir_caso_leitura(caso)
        s.conn = conn
        conn.execute("BEGIN")
        versao = conn.execute("PRAGMA user_version").fetchone()[0]
        s.config, s.esquema = ler_config(conn, caso.nome), versao
        cc = s.config
        s.fuso = cc.timezone
        s.autorizado = bool((cc.autorizacao_entre_casos or "").strip())
        estado = json.loads(get_meta(conn, indice.META) or "null") if versao >= ESQUEMA_MINIMO else None
        if not estado:
            s.situacao = "sem_indice"
            return s
        s.situacao = indice.situacao(conn)["situacao"]
        s.atualizado_em = estado.get("atualizado_em")
        s.chaves = (estado.get("totais") or {}).get("chaves")
        s.versao_indice = (estado.get("uid"), estado.get("atualizado_em"), estado.get("assinatura"))
        indice._funcoes(conn)
    except (CasoErro, sqlite3.Error, ValueError, OSError):  # disco desligado não derruba os outros
        s.situacao = "indisponivel"
    return s


def situacao_dos_casos(
    inst: sqlite3.Connection, usuario: Mapping, *, dispensar_autorizacao: bool = False
) -> list[dict]:
    """Os casos do usuário e se cada um participa do cruzamento."""
    saida = []
    for caso, nivel in casos_visiveis(inst, usuario):
        s = examinar(caso, nivel)
        if s.conn is not None:
            s.conn.close()
        saida.append(
            {
                "slug": caso.slug,
                "nome": caso.nome,
                "nivel": nivel,
                "autorizado": s.autorizado,
                "situacao": s.situacao,
                "atualizado_em": s.atualizado_em,
                "chaves": s.chaves,
                "participa": s.motivo_fora(dispensar_autorizacao) is None,
            }
        )
    return saida


@contextlib.contextmanager
def participantes(
    inst: sqlite3.Connection,
    usuario: Mapping,
    slugs: list[str] | None = None,
    *,
    dispensar_autorizacao: bool = False,
    escopo: Collection[str] | None = None,
    barreira: Callable[[ConfigCaso], bool] | None = None,
    precisa_indice: bool = True,
) -> Iterator[tuple[list[Situacao], dict[str, list[dict]]]]:
    """``(casos que participam, fora)``: ``fora`` lista, por motivo, os casos do próprio usuário que não entraram.

    O resto é do MCP; API e CLI não usam: ``dispensar_autorizacao`` (token admin), ``escopo`` (casos do token),
    ``barreira`` (envio a LLM externo; quem não passa sai em ``fora["sem_llm_externo"]``) e ``precisa_indice``."""
    visiveis = casos_visiveis(inst, usuario, slugs, escopo)
    abertos: list[Situacao] = []
    try:
        dentro, fora = [], {m: [] for m in MOTIVOS_FORA}
        if barreira is not None:
            fora["sem_llm_externo"] = []
        for caso, nivel in visiveis:
            abertos.append(s := examinar(caso, nivel))
            if motivo := s.motivo_fora(dispensar_autorizacao, barreira, precisa_indice):
                fora[motivo].append({"slug": caso.slug, "nome": caso.nome})
            else:
                dentro.append(s)
        yield dentro, fora
    finally:
        for s in abertos:
            if s.conn is not None:
                s.conn.close()
