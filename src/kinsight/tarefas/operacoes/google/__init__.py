"""Retorno do Google: cadastro das duas camadas de zip, SHA-256/SHA-512 e índice de acesso.

Uma fonte por conta Google. O retorno de dados cadastrais (um ofício por subpasta, com a carta que traz os hashes) é
registrado também por ofício (``retornos_google``): os arquivos, conferidos com a carta do próprio ofício, e cada
identificador consultado, inclusive o IMEI, que não tem conta e por isso não vira fonte (docs/google-cadastrais.md).

Os zips ficam onde estão; cada externo é lido **uma vez**, e a mesma passada dá o SHA-256 dele, o SHA-256 e o SHA-512
de cada zip interno (conferido com o PDF do Google) e o índice que depois abre um arquivo no meio sem descomprimir o
resto. Os itens (e-mail, fotos, Drive…) vêm nas etapas seguintes.

Pacote: ``comum`` (parâmetros e ajudantes de fonte/ofício/arquivos), ``leitura`` (passada por zip e leitura dos itens),
``importar`` (importar_google) e ``dados`` (ler_dados_google). A ordem dos imports abaixo é a ordem de registro das
operações, que é a da lista na interface."""

# isort: off
from kinsight.tarefas.operacoes.google.comum import (
    _VAZAO_GMAIL,
    _VAZAO_MAXIMA,
    ParamsGoogle,
    _a_ler,
    retornos_indicios,
)
from kinsight.tarefas.operacoes.google.leitura import _ler_dados, _passada
from kinsight.tarefas.operacoes.google.importar import ImportarGoogle
from kinsight.tarefas.operacoes.google.dados import LerDadosGoogle, ParamsDadosGoogle

# isort: on

__all__ = [
    "_VAZAO_GMAIL",
    "_VAZAO_MAXIMA",
    "ImportarGoogle",
    "LerDadosGoogle",
    "ParamsDadosGoogle",
    "ParamsGoogle",
    "_a_ler",
    "_ler_dados",
    "_passada",
    "retornos_indicios",
]
