"""Aba Pessoas e alvos."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.entidades import TipoEntidade
from kinsight.api.respostas.itens import (
    TipoConversa,
)

from .comum import Numero, _ColunasConversa


class CategoriaContada(Resposta):
    categoria: str
    n: int


class VozAlvo(Resposta):
    id: int
    rotulo: str
    n_audios: int


class RostoAlvo(Resposta):
    id: int
    rotulo: str
    n_rostos: int
    n_arquivos: int
    capa_id: int | None


class PixAlvo(Resposta):
    numero: str
    cpf_cnpj: str
    nome: str | None


class AlvoPainel(Resposta):
    id: int
    nome: str
    tipo: TipoEntidade
    descricao: str | None
    n: int
    conversas: int
    inicio: str | None
    fim: str | None
    relevantes: int | None
    categorias: list[CategoriaContada]  # as 3 mais frequentes
    vozes: list[VozAlvo]
    rostos: list[RostoAlvo]
    pix: list[PixAlvo]
    telefones: list[str]


class Interlocutor(_ColunasConversa):
    id: int
    tipo: TipoConversa
    uf: str | None
    nome_fonte: str | None
    n: int
    relevantes: int | None
    graves: int | None
    rel_media: Numero | None
    inicio: str | None
    fim: str | None
    telefone: str | None


class Citado(Resposta):
    valor: str
    n: int


class FilaIdentificacao(Resposta):
    pessoas_sugeridas: int
    resolucoes_sugeridas: int
    vozes_sem_identidade: int
    sugestoes_voz: int
    rostos_sem_identidade: int
    sugestoes_rosto: int


class NoMiniRede(Resposta):
    id: str
    label: str
    tipo: Literal["alvo", "conta", "contato"]


class ArestaMiniRede(Resposta):
    source: str
    target: str
    n: int
    conversa_id: int


class MiniRede(Resposta):
    nos: list[NoMiniRede]
    arestas: list[ArestaMiniRede]


class EntidadeVinculos(Resposta):
    id: int
    nome: str
    tipo: TipoEntidade
    alvo: bool
    n_citacoes: int
    n_conversas: int


class PainelPessoas(Resposta):
    alvos: list[AlvoPainel]
    por_volume: list[Interlocutor]
    por_relevancia: list[Interlocutor]
    citados: dict[Literal["pessoa", "empresa", "veiculo", "local"], list[Citado]]
    fila: FilaIdentificacao
    rede: MiniRede
    entidades: list[EntidadeVinculos]  # as de mais vínculos


# ─── Conteúdo e achados ──────────────────────────────────────────────────────
