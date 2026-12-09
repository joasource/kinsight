"""Tipos de parâmetro e ajudantes usados por operações de mais de um domínio."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Annotated

from pydantic import Field

from kinsight.tarefas.base import Cancelada, Contexto

Diretorio = Annotated[str, Field(json_schema_extra={"formato": "diretorio"})]


def _caminho(v: str | None, *, diretorio: bool) -> str | None:
    if v is None or not str(v).strip():
        return None
    p = Path(str(v).strip()).expanduser()
    if not p.is_absolute():
        p = Path.cwd() / p
    p = p.resolve()
    if diretorio and not p.is_dir():
        raise ValueError(f"Pasta não encontrada: {p}")
    if not diretorio and not p.is_file():
        raise ValueError(f"Arquivo não encontrado: {p}")
    return str(p)


def _fonte(conn: sqlite3.Connection, fonte_id: int) -> sqlite3.Row:
    f = conn.execute("SELECT * FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
    if f is None:
        raise ValueError(f"Fonte #{fonte_id} não existe neste caso.")
    return f


OPERACOES_GPU = ("analise_llm", "sintese", "identificar_pessoas", "indexar_busca", "rede_ia")
# Também carregam modelos na GPU (Whisper, visão, vozes): enquanto rodam, os modelos do Ollama ficam onde estão.
_USAM_GPU = (
    *OPERACOES_GPU,
    "transcrever",
    "extrair_midia",
    "agrupar_vozes",
    "processar_itens",
    "calibrar_janela",
    "comparar_janela",
    "experimento_calibracao",
    "levantar_glossario",
    "detectar_rostos",
)


def _avisar_gpu(ctx: Contexto, motor: str = "o Whisper") -> None:
    """Antes de carregar um modelo na GPU (Whisper, modelos de rosto): avisa se outra tarefa usa a GPU; se nenhuma
    usa, descarrega os modelos do Ollama (evita falta de memória na GPU, como no CUDA OOM com o modelo de visão ainda
    carregado)."""
    from kinsight.config import get_config
    from kinsight.llm.provedores import liberar_ollama

    ativas = ctx.inst.execute(
        f"SELECT titulo, operacao FROM tarefas WHERE estado = 'executando' AND id != ? AND operacao IN "
        f"({','.join('?' * len(_USAM_GPU))})",
        (ctx.tarefa_id, *_USAM_GPU),
    ).fetchall()
    for a in ativas:
        if a["operacao"] in OPERACOES_GPU:
            ctx.log(f"Também usa a GPU e está em execução: {a['titulo']} (as duas ficam mais lentas).", "aviso")
    if not ativas and (n := liberar_ollama(get_config())):
        ctx.log(f"{n} modelo(s) do Ollama descarregado(s) da GPU antes de carregar {motor}.")


def ler_identificadores(ctx: Contexto) -> None:
    """Lê os identificadores citados nos itens novos ou com texto mudado (regras, rápido: segundos para centenas
    de milhares de itens). Roda no fim da importação e de toda tarefa que muda o texto em uso (transcrição adotada,
    texto das mídias); falhar aqui não desfaz a tarefa: a leitura fica pendente e aparece na Central de
    processamento."""
    from kinsight import identificadores
    from kinsight.log import logger

    log = logger(__name__)
    ctx.etapa("Lendo identificadores citados (telefones, CPF, chaves PIX…)")
    try:
        r = identificadores.atualizar(ctx.conn, lambda feito, total: ctx.progresso(feito, total, f"{feito} de {total}"))
    except Cancelada:
        raise
    except Exception as e:
        log.exception("leitura dos identificadores falhou")
        ctx.log(f"Leitura dos identificadores ficou pendente ({e}); rode a tarefa Ler identificadores citados.")
        return
    if r["lidos_agora"]:
        ctx.log(f"Identificadores citados: {r['lidos_agora']} itens lidos, {r['ocorrencias_agora']} ocorrências.")
