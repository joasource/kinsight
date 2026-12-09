"""Pacote de resultados: levar só o que a análise produziu de um computador para o outro.

Caso típico: a transcrição roda no computador com GPU e o restante da análise no outro. Copiar o ``caso.db`` inteiro
sobrescreveria o que foi feito do lado de cá; este pacote leva **só** transcrições, texto das mídias (OCR, fala,
descrição por IA), classificações da IA (triagem: relevância, categorias, resumo, trechos, menções), vozes e rostos
(vetores e detecções, sem os grupos) e, se pedido, embeddings, e se **mescla** no caso do destino sem apagar nada.

Como os registros se casam: os ids (``audios.id``, ``anexos.id``) valem só dentro de um banco. A chave natural de um
item é o SHA-256 da fonte (``fontes.sha256``, o do UFDR) + o id do item na fonte (``audios.origem_id``; no IPED,
``iped_id``). A de um anexo é a do item + ``seq``, e o SHA-256 do arquivo confere que é o mesmo arquivo. O que não casa
é pulado e contado, nunca gravado no lugar errado.

Regras da mescla (aditiva): só entra o que o destino não tem; versão que já existe com texto diferente é conflito e
**fica a do destino**; transcrição chega como versão **não adotada** (``audios.transcricao`` não muda: adotar é uma
decisão do analista, na Central de processamento); versão de extração nova só vira "em uso" se o anexo não tinha outra;
classificação só entra em item que o destino ainda não classificou, chega **sem** a revisão do analista (``triagem``)
e com o ``texto_hash`` de origem: texto diferente aqui aparece como "desatualizado" pelo mecanismo de sempre.
Vozes e rostos chegam **sem agrupar** e sem marcas do analista: o agrupamento (e o que o analista decide sobre ele) é
refeito no destino, de graça, sobre os vetores; os recortes dos rostos viajam no pacote (nomeados pelo SHA-256).
As **decisões do analista** (ajustes da análise, triagem e revisão de relevância) só viajam se pedidas, mesclam só onde
o destino ainda não decidiu e nunca sobrescrevem; descartar recalcula no destino o que o descarte esconde.
``midia_itens`` não viaja: é derivada de ``extracoes`` e refeita na mescla por ``atualizar_busca``.

Onde está cada parte: ``base`` (formato, domínios, chave natural, progresso), ``exportacao`` (linhas de cada domínio e
o .zip), ``manifesto`` (ler e conferir o pacote), ``mapas`` (chave natural → id do destino), ``mescla/`` (um módulo por
família de domínio: textos, classificacoes, decisoes, sintese, biometria) e ``mesclar`` (o savepoint e as pendências).
"""

from kinsight.resultados.base import (
    _CHAVE_ITEM,
    _NOME_RECORTE,
    BLOCO,
    CADA,
    DOMINIOS,
    FORMATO,
    MAX_EXEMPLOS,
    PASTA,
    DominioInfo,
    Etapa,
    Progresso,
    _colunas,
    _contando,
    _nada,
)
from kinsight.resultados.exportacao import (
    _CAUSA_FORA,
    _CONVERSA_JOIN,
    _CONVERSA_SQL,
    _DECISOES_SQL,
    _EXPORTADORES,
    _MARCADORES_SQL,
    _SEM_CHAVE,
    _SO_O_QUE_VIAJA,
    _chaves_itens,
    _fontes_do_caso,
    _gravar_jsonl,
    _ids_para_chaves,
    _linhas_classificacoes,
    _linhas_decisoes,
    _linhas_dossies,
    _linhas_embeddings,
    _linhas_extracoes,
    _linhas_fatos,
    _linhas_fios,
    _linhas_rostos,
    _linhas_temas,
    _linhas_transcricoes,
    _linhas_vozes,
    _slug,
    _total_decisoes,
    aviso_fora_do_pacote,
    exportar,
)
from kinsight.resultados.manifesto import _ler_jsonl, ler_manifesto
from kinsight.resultados.mapas import _Mapas
from kinsight.resultados.mescla.biometria import _mesclar_rostos, _mesclar_vozes
from kinsight.resultados.mescla.classificacoes import _analise_importada, _mesclar_classificacoes
from kinsight.resultados.mescla.decisoes import _mesclar_decisoes
from kinsight.resultados.mescla.sintese import _mesclar_dossies, _mesclar_fatos, _mesclar_fios, _mesclar_temas
from kinsight.resultados.mescla.textos import _mesclar_embeddings, _mesclar_extracoes, _mesclar_transcricoes
from kinsight.resultados.mesclar import _MESCLADORES, _vazio, mesclar, pendencias

__all__ = [
    "BLOCO",
    "CADA",
    "DOMINIOS",
    "FORMATO",
    "MAX_EXEMPLOS",
    "PASTA",
    "_CAUSA_FORA",
    "_CHAVE_ITEM",
    "_CONVERSA_JOIN",
    "_CONVERSA_SQL",
    "_DECISOES_SQL",
    "_EXPORTADORES",
    "_MARCADORES_SQL",
    "_MESCLADORES",
    "_NOME_RECORTE",
    "_SEM_CHAVE",
    "_SO_O_QUE_VIAJA",
    "DominioInfo",
    "Etapa",
    "Progresso",
    "_Mapas",
    "_analise_importada",
    "_chaves_itens",
    "_colunas",
    "_contando",
    "_fontes_do_caso",
    "_gravar_jsonl",
    "_ids_para_chaves",
    "_ler_jsonl",
    "_linhas_classificacoes",
    "_linhas_decisoes",
    "_linhas_dossies",
    "_linhas_embeddings",
    "_linhas_extracoes",
    "_linhas_fatos",
    "_linhas_fios",
    "_linhas_rostos",
    "_linhas_temas",
    "_linhas_transcricoes",
    "_linhas_vozes",
    "_mesclar_classificacoes",
    "_mesclar_decisoes",
    "_mesclar_dossies",
    "_mesclar_embeddings",
    "_mesclar_extracoes",
    "_mesclar_fatos",
    "_mesclar_fios",
    "_mesclar_rostos",
    "_mesclar_temas",
    "_mesclar_transcricoes",
    "_mesclar_vozes",
    "_nada",
    "_slug",
    "_total_decisoes",
    "_vazio",
    "aviso_fora_do_pacote",
    "exportar",
    "ler_manifesto",
    "mesclar",
    "pendencias",
]
