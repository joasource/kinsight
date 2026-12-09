"""Pergunte à IA no leitor (``kinsight.perguntas``)."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta


class DataConferir(Resposta):
    datas: list[str]  # como a IA escreveu
    itens: list[str]  # dias dos itens citados (DD/MM/AAAA)


class ParagrafoResposta(Resposta):
    texto: str
    itens: list[int]
    sem_fonte: bool | None = None
    divergencia: bool | None = None
    data_conferir: DataConferir | None = None


class RespostaIA(Resposta):
    encontrou: bool
    paragrafos: list[ParagrafoResposta]


class PerguntaIA(Resposta):
    id: int
    alvo: str
    pergunta: str
    anterior_id: int | None
    modo: Literal["inteira", "trechos", "varredura"]
    estado: Literal["pensando", "pronta", "falhou", "cancelada"]
    resposta: RespostaIA | None
    itens_lidos: int | None
    itens_total: int | None
    refs_invalidas: int | None
    chamadas: int | None
    tokens_entrada: int | None = None  # só para o admin
    tokens_saida: int | None = None
    segundos: float | None
    busca: Literal["ambas", "palavras", "significado_falhou"] | None  # modo trechos
    feito: int | None
    total: int | None
    cancelar: bool
    erro: str | None
    modelo: str | None
    perfil: str | None
    prompt_versao: str | None
    autor: str | None
    criada_em: str
    respondida_em: str | None


class ListaPerguntas(Resposta):
    perguntas: list[PerguntaIA]
    pode_perguntar: bool  # escrita no caso
    pode_apagar: bool  # admin


class PreviaPergunta(Resposta):
    itens: int
    tokens: int
    cabe_inteira: bool
    lotes_varredura: int
    chamadas_varredura: int
    segundos_chamada: float  # mediana de uma chamada neste caso (estimativa do tempo da varredura)
    perfil: str | None
    modelo: str | None
    janela: int | None
    remoto: bool
    busca_significado: bool  # o caso tem o índice da busca por significado
    erro: str | None = None  # perfil de IA inválido
