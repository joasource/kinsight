"""Leitor de conversas: a conversa como num aplicativo de mensagens, com as observações da análise em cada balão.

Uma só página (``leitor.html`` + ``leitor.css`` + ``leitor.js``) funciona de dois jeitos:

- **ao vivo** (``/leitor`` no kinsight): busca os dados em ``/api/leitor/…`` com a sessão do usuário; as mídias vêm
  pelas rotas de sempre (auditadas) e o analista pode fazer a triagem dos itens e decidir os fatos;
- **pacote** (``exports/leitor-AAAAMMDD-HHMMSS/``): ``index.html`` com os dados embutidos, cópias das mídias e das
  fotos de perfil (hash reconferido), ``SHA256SUMS`` e ``manifesto.json``. Abre em qualquer navegador, sem servidor.

Os dados das duas formas saem das mesmas funções (``lista`` e ``conversa``).
"""

from __future__ import annotations

from .consulta import (
    _REL,
    _nome_conta,
    _nome_conversa,
    _por_ids,
    _previa,
    _privadas,
    buscar,
    info,
    itens_dos_marcadores,
    lista,
    lista_colecoes,
)
from .itens import _CAMPOS_ITEM, _FROM_ITEM, _cabecalho_vazio, _itens, _texto_extracao, colecao, conversa
from .pacote import (
    PREFIXO,
    _copia_navegador,
    _copiar,
    _grande,
    _marcadores_do_pacote,
    _nomes_rem,
    conversas_do_pacote,
    conversas_padrao,
    gerar,
    listar,
    pasta_pacote,
    previa,
    previa_com_midia,
    zipar,
)
from .pagina import ARQUIVOS_PAGINA, PASTA, pagina, texto_arquivo

__all__ = [
    "ARQUIVOS_PAGINA",
    "PASTA",
    "PREFIXO",
    "_CAMPOS_ITEM",
    "_FROM_ITEM",
    "_REL",
    "_cabecalho_vazio",
    "_copia_navegador",
    "_copiar",
    "_grande",
    "_itens",
    "_marcadores_do_pacote",
    "_nome_conta",
    "_nome_conversa",
    "_nomes_rem",
    "_por_ids",
    "_previa",
    "_privadas",
    "_texto_extracao",
    "buscar",
    "colecao",
    "conversa",
    "conversas_do_pacote",
    "conversas_padrao",
    "gerar",
    "info",
    "itens_dos_marcadores",
    "lista",
    "lista_colecoes",
    "listar",
    "pagina",
    "pasta_pacote",
    "previa",
    "previa_com_midia",
    "texto_arquivo",
    "zipar",
]
