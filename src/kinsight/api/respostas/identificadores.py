"""Respostas de /api/identificadores (identificadores citados no texto, cruzados entre conversas e aparelhos)."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import AudioItem
from kinsight.api.respostas.operacoes.analise import SituacaoIdentificadores

TipoIdentificador = Literal["telefone", "cpf", "cnpj", "chave_aleatoria", "email", "placa", "rastreio", "link", "imei"]
Decisao = Literal["confirmado", "descartado"]


class LigacaoIdentificador(Resposta):
    tipo: Literal["conta", "aparelho", "conversa", "membro", "agenda", "pix", "google", "pessoa"]
    rotulo: str
    fonte_id: int | None
    conversa_id: int | None
    entidade_id: int | None


class IdentificadorCitado(Resposta):
    tipo: TipoIdentificador
    valor_norm: str
    exibir: str
    exemplo: str  # como aparece num dos itens
    itens: int
    conversas: int
    fontes: int
    fontes_ids: list[int]
    so_servico: bool  # só aparece em mensagens de serviço (canal do WhatsApp, SMS de operadora/banco)
    primeira: str | None
    ultima: str | None
    decisao: Decisao | None
    nota: str | None
    ligacoes: list[LigacaoIdentificador]  # as primeiras (na ordem de identificadores.ORDEM_LIGACOES)
    ligacoes_total: int


class ListaIdentificadores(Resposta):
    total: int
    cortado: bool
    ocultos_servico: int  # só em mensagens de serviço, fora da lista (``servico=true`` mostra)
    por_tipo: dict[str, int]
    identificadores: list[IdentificadorCitado]
    situacao: SituacaoIdentificadores
    rotulos: dict[str, str]


class IdentificadorDoItem(Resposta):
    tipo: TipoIdentificador
    valor: str
    valor_norm: str
    exibir: str
    campo: Literal["texto", "transcricao", "midia"]
    inicio: int
    fim: int
    itens: int
    conversas: int
    fontes: int
    decisao: Decisao | None
    ligacoes: list[LigacaoIdentificador]


class ItemComMarca(AudioItem):
    marca: str  # quais identificadores ele tem em comum com o item


class IdentificadoresDoItem(Resposta):
    lido: bool  # o item já foi lido (sem isso, "nenhum" pode ser só "ainda não lido")
    identificadores: list[IdentificadorDoItem]
    itens: list[ItemComMarca]
    cortado: bool
