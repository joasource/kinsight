"""Operações disponíveis na CLI e na interface, uma por módulo de domínio.

Importar este pacote registra todas (o decorador @registrar de cada módulo). A ordem dos imports é a
ordem do registro, que é a ordem da lista de operações na interface.
"""

# isort: off
from kinsight.tarefas.operacoes.importacao import ImportarUfdr
from kinsight.tarefas.operacoes.apple import ImportarApple, LerItensApple
from kinsight.tarefas.operacoes.grupos import ImportarGrupoApple, MoverGrupo
from kinsight.tarefas.operacoes.google import ImportarGoogle, LerDadosGoogle
from kinsight.tarefas.operacoes.google_grupos import ImportarGrupoGoogle
from kinsight.tarefas.operacoes.emails import CompletarAnexosEmail, MontarFiosEmail
from kinsight.tarefas.operacoes.complementos import ImportarTranscricoes, ImportarFotos, ImportarArquivosAparelho
from kinsight.tarefas.operacoes.manutencao import (
    Reprocessar,
    LerFormatos,
    CalcularHashes,
    Exportar,
    ExportarContasBrutas,
    RemoverFonte,
    ReapontarCaminhos,
)
from kinsight.tarefas.operacoes.analise import (
    AnaliseLLM,
    IndexarBusca,
    ExtrairIdentificadores,
    IndexarCruzamento,
    IdentificarPessoas,
    Sintetizar,
    RedeIA,
)
from kinsight.tarefas.operacoes.entregas import (
    GerarRelatorio,
    RascunharConclusao,
    GerarLeitor,
    EmpacotarCaso,
    ImportarPacoteCaso,
)
from kinsight.tarefas.operacoes.resultados import ExportarResultados, ImportarResultados
from kinsight.tarefas.operacoes.transcricao import TranscreverWhisper, AdotarTranscricao, AgruparVozes
from kinsight.tarefas.operacoes.rostos import DetectarRostos, AgruparRostos
from kinsight.tarefas.operacoes.midia import ExtrairMidia, ProcessarItens
from kinsight.tarefas.operacoes.senhas import AcharSenha, AplicarSenha, ForcarSenha, SenhaFatura
from kinsight.tarefas.operacoes.calibracao import (
    CalibrarJanela,
    CompararJanela,
    ExperimentoCalibracao,
    LevantarGlossario,
)
# isort: on

__all__ = [
    "AcharSenha",
    "AdotarTranscricao",
    "AgruparRostos",
    "AgruparVozes",
    "AnaliseLLM",
    "AplicarSenha",
    "CalcularHashes",
    "CalibrarJanela",
    "CompararJanela",
    "CompletarAnexosEmail",
    "DetectarRostos",
    "EmpacotarCaso",
    "ExperimentoCalibracao",
    "Exportar",
    "ExportarContasBrutas",
    "ExportarResultados",
    "ExtrairIdentificadores",
    "ExtrairMidia",
    "ForcarSenha",
    "GerarLeitor",
    "GerarRelatorio",
    "IdentificarPessoas",
    "ImportarApple",
    "ImportarArquivosAparelho",
    "ImportarFotos",
    "ImportarGoogle",
    "ImportarGrupoApple",
    "ImportarGrupoGoogle",
    "ImportarPacoteCaso",
    "ImportarResultados",
    "ImportarTranscricoes",
    "ImportarUfdr",
    "IndexarBusca",
    "IndexarCruzamento",
    "LerDadosGoogle",
    "LerFormatos",
    "LerItensApple",
    "LevantarGlossario",
    "MontarFiosEmail",
    "MoverGrupo",
    "ProcessarItens",
    "RascunharConclusao",
    "ReapontarCaminhos",
    "RedeIA",
    "RemoverFonte",
    "Reprocessar",
    "SenhaFatura",
    "Sintetizar",
    "TranscreverWhisper",
]
