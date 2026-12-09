"""Ingestão de relatório UFDR → banco do caso.

Cada mensagem vira um item (tabela ``audios``, coluna ``tipo``); ligações também. Os arquivos das
mensagens são copiados do UFDR para a pasta do caso (``midia/f<fonte>/…``) com o SHA-256 conferido
contra o do relatório; o UFDR nunca é alterado.

Regras de decodificador (ver a análise no módulo ``ufdr``):
- aplicativo com decodificador nativo: os modelos do "Genie" do mesmo aplicativo são ignorados
  (repetem o conteúdo, em geral sem horário nem conversa) e só contados;
- aplicativo só com Genie (ex.: Messenger): entra, e as mensagens repetidas entre os agrupamentos
  do Genie (por Thread Key, Thread Pk…) são descartadas pela chave (horário, remetente, texto, anexos).
"""

from __future__ import annotations

from .comum import (
    SISTEMA,
    TIPOS_MODELO,
    Progresso,
    ResultadoUfdr,
    _b,
    _ident,
    _iso,
    _j,
    _segundos,
    _texto_ligacao,
    tipo_anexo,
)
from .gravador import _Gravador
from .ingestao import _gravar_aparelho, ingerir_ufdr
from .resumo import estimar, resumo_ufdr, sugestao_capa, validar_ufdr
from .tars import Tars, _fechando, _membro_tar, conteudo_tars, copiar_do_zip
from .titular import _referencias, unificar_titular

__all__ = [
    "SISTEMA",
    "TIPOS_MODELO",
    "Progresso",
    "ResultadoUfdr",
    "Tars",
    "_Gravador",
    "_b",
    "_fechando",
    "_gravar_aparelho",
    "_ident",
    "_iso",
    "_j",
    "_membro_tar",
    "_referencias",
    "_segundos",
    "_texto_ligacao",
    "conteudo_tars",
    "copiar_do_zip",
    "estimar",
    "ingerir_ufdr",
    "resumo_ufdr",
    "sugestao_capa",
    "tipo_anexo",
    "unificar_titular",
    "validar_ufdr",
]
