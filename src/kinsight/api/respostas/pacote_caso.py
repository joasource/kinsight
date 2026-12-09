"""Pacote do caso (.zip): prévia, pacotes gerados e importação num caso novo."""

from __future__ import annotations

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.casos import Caso
from kinsight.api.respostas.tarefas import Tarefa


class PreviaPacoteCaso(Resposta):
    arquivos: int
    externos: int
    ausentes: int
    bytes: int
    zips: int  # retorno da Apple ou do Google lido no lugar: não entra no pacote
    zips_bytes: int
    indices: int  # índices de acesso aos zips do Google que existem no caso (entram se a opção estiver marcada)
    indices_bytes: int


class PacoteCaso(Resposta):
    nome: str
    tamanho: int
    sha256: str | None
    criado_em: str


class PacotesCaso(Resposta):
    itens: list[PacoteCaso]


class PacoteImportado(Resposta):
    caso: Caso
    tarefa: Tarefa


class PreviaMoverCaso(Resposta):
    origem: str
    destino: str
    arquivos: int
    bytes: int
    livre: int
    problemas: list[str]
