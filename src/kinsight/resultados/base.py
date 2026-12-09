"""O que o pacote de resultados todo usa: formato, domínios, a chave natural do item e o aviso de progresso."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from typing import Any

FORMATO = 1
PASTA = "resultados"
BLOCO = 1 << 20
MAX_EXEMPLOS = 20  # conflitos e não casados listados no resultado (o resto só é contado)

# Chave natural do item: o id na fonte; no IPED (sem origem_id) o iped_id.
_CHAVE_ITEM = "COALESCE(a.origem_id, CASE WHEN a.iped_id IS NOT NULL THEN 'iped:' || a.iped_id END)"

Etapa = Callable[..., None]
Progresso = Callable[[int, int], None]


def _nada(*_a: Any, **_k: Any) -> None:
    pass


class DominioInfo:
    def __init__(self, nome: str, titulo: str, padrao: bool, tabela: str):
        self.nome, self.titulo, self.padrao, self.tabela = nome, titulo, padrao, tabela


DOMINIOS: dict[str, DominioInfo] = {
    d.nome: d
    for d in (
        DominioInfo("transcricoes", "Transcrições (versões, sem adotar)", True, "transcricoes"),
        DominioInfo("extracoes", "Texto das mídias: OCR, fala, descrição por IA", True, "extracoes"),
        DominioInfo(
            "classificacoes",
            "Classificações da IA (triagem: relevância, categorias, resumo, menções)",
            True,
            "llm_itens",
        ),
        DominioInfo("fatos", "Fatos da síntese (sugeridos, sem decisão)", True, "fatos"),
        DominioInfo("temas", "Temas da síntese (só em caso sem temas)", True, "temas"),
        DominioInfo("dossies", "Dossiês das conversas (só em conversa sem dossiê, sem revisão)", True, "dossies"),
        DominioInfo("fios", "Fios abertos das conversas (pendentes, sem decisão)", True, "fios"),
        DominioInfo(
            "decisoes",
            "Decisões do analista (ajustes da IA, triagem, revisão de relevância, fatos, fios e marcadores)",
            False,
            "llm_ajustes",
        ),
        DominioInfo("vozes", "Vozes (vetores por áudio, sem agrupar)", True, "voz_vetores"),
        DominioInfo("rostos", "Rostos (detecções, vetores e recortes, sem agrupar)", True, "rosto_arquivos"),
        DominioInfo("embeddings", "Embeddings da busca semântica (pesado)", False, "emb_trechos"),
    )
}


def _colunas(conn: sqlite3.Connection, tabela: str, fora: tuple[str, ...]) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({tabela})") if r[1] not in fora]


_NOME_RECORTE = "rostos_arquivos/"


CADA = 500  # linhas entre dois avisos de progresso


def _contando(linhas, progresso) -> Iterator[dict]:
    """As linhas, avisando o progresso a cada ``CADA`` lidas. O aviso ficava no fim do laço de cada domínio, depois
    dos ``continue``: linha que já existia, em conflito ou sem correspondência não avisava, e num pacote reimportado
    (quase tudo "já existia") a barra ficava parada e o cancelamento, que é conferido no aviso, não era atendido."""
    i = 0
    for i, d in enumerate(linhas, 1):
        yield d
        if i % CADA == 0:
            progresso(i)
    if i % CADA:
        progresso(i)
