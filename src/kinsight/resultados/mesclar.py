"""Mesclar o pacote no caso: os domínios pedidos, dentro de um savepoint (a prévia desfaz), e o que fica pendente."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from kinsight.resultados.base import DOMINIOS, Etapa, Progresso, _nada
from kinsight.resultados.manifesto import _ler_jsonl, ler_manifesto
from kinsight.resultados.mapas import _Mapas
from kinsight.resultados.mescla.biometria import _mesclar_rostos, _mesclar_vozes
from kinsight.resultados.mescla.classificacoes import _mesclar_classificacoes
from kinsight.resultados.mescla.decisoes import _mesclar_decisoes
from kinsight.resultados.mescla.sintese import _mesclar_dossies, _mesclar_fatos, _mesclar_fios, _mesclar_temas
from kinsight.resultados.mescla.textos import _mesclar_embeddings, _mesclar_extracoes, _mesclar_transcricoes


def _vazio() -> dict:
    return {"lidos": 0, "novos": 0, "iguais": 0, "conflitos": 0, "sem_correspondencia": 0, "arquivo_diferente": 0}


_MESCLADORES = {
    "transcricoes": _mesclar_transcricoes,
    "extracoes": _mesclar_extracoes,
    "classificacoes": _mesclar_classificacoes,
    "vozes": _mesclar_vozes,
    "rostos": _mesclar_rostos,
    "embeddings": _mesclar_embeddings,
    "fatos": _mesclar_fatos,
    "temas": _mesclar_temas,
    "dossies": _mesclar_dossies,
    "fios": _mesclar_fios,
    "decisoes": _mesclar_decisoes,
}


def pendencias(por_dominio: dict[str, dict]) -> list[str]:
    """O que o analista ainda precisa rodar depois de uma mescla: vozes e rostos chegam sem grupos."""
    out = []
    if por_dominio.get("vozes", {}).get("novos"):
        out.append(
            f"{por_dominio['vozes']['novos']} vetor(es) de voz chegaram sem agrupar: "
            "rode 'Agrupar vozes' na Central de processamento."
        )
    if por_dominio.get("rostos", {}).get("novos"):
        out.append(
            f"{por_dominio['rostos']['novos']} arquivo(s) com rostos chegaram sem agrupar: "
            "rode 'Agrupar rostos' na Central de processamento."
        )
    return out


def mesclar(
    conn: sqlite3.Connection,
    arquivo: str | Path,
    dominios: list[str],
    *,
    gravar: bool,
    etapa: Etapa = _nada,
    progresso: Progresso = _nada,
) -> dict:
    """Mescla o pacote no caso. ``gravar=False`` (prévia) faz tudo dentro de um savepoint e desfaz: os números são
    exatamente os da execução. O commit é de quem chama. Devolve contagens por domínio, fontes e exemplos de
    conflito."""
    m = ler_manifesto(arquivo, conferir=False)
    pedidos = [d for d in DOMINIOS if d in dominios and f"{d}.jsonl" in m["arquivos"]]
    mapas = _Mapas(conn)
    mine = {r[0] for r in conn.execute("SELECT sha256 FROM fontes WHERE sha256 IS NOT NULL")}
    fontes = [{**f, "no_caso": f["sha256"] in mine} for f in m["fontes"]]
    por_dominio: dict[str, dict] = {}
    exemplos: list[dict] = []
    tocados: set[int] = set()
    conn.execute("SAVEPOINT resultados")
    try:
        for d in pedidos:
            etapa(f"Mesclando {DOMINIOS[d].titulo.lower()}")
            total = m["arquivos"][f"{d}.jsonl"]["linhas"]
            progresso(0, total)
            st = _vazio()
            args = (conn, _ler_jsonl(arquivo, f"{d}.jsonl"), mapas, st, exemplos, lambda n, t=total: progresso(n, t))
            tocados |= _MESCLADORES[d](*args, {"manifesto": m, "arquivo": arquivo, "gravar": gravar})
            por_dominio[d] = st
        if gravar and "extracoes" in pedidos and tocados:
            etapa("Atualizando a busca com o texto das mídias")
            from kinsight.midia import atualizar_busca

            atualizar_busca(conn, tocados)
    except BaseException:
        conn.execute("ROLLBACK TO resultados")
        conn.execute("RELEASE resultados")
        raise
    if gravar:
        conn.execute("RELEASE resultados")
    else:
        conn.execute("ROLLBACK TO resultados")
        conn.execute("RELEASE resultados")
    return {
        "pacote": {k: m.get(k) for k in ("gerado_em", "gerado_por", "kinsight", "caso", "computador")}
        | {"esquema": m.get("schema")},
        "fontes": fontes,
        "por_dominio": por_dominio,
        "conflitos_exemplos": exemplos,
        "itens_tocados": len(tocados),
    }
