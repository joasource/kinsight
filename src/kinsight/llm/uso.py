"""Consumo de IA: uma linha em ``uso_ia`` (banco do caso) por chamada feita ao modelo, de qualquer origem.

Cada parte do kinsight guarda os tokens do seu jeito (analises/analise_blocos, sintese_ia, resolucoes_ia, extracoes,
perguntas_ia) e várias nem sabem o perfil ou o provedor. O registro aqui é feito no próprio ``Provedor.gerar``, a cada
tentativa — inclusive as que falham ou voltam cortadas, que também gastam (e, na Azure, são cobradas) —, então
nenhuma origem nova escapa da conta.

Quem roda a chamada não tem o banco do caso à mão (provedor criado dentro da operação, chamadas em várias linhas de
execução). O ``Medidor`` vem por um ``ContextVar`` posto pelo executor da tarefa e capturado pelo provedor quando é
criado; as linhas ficam numa fila em memória e vão para o banco por uma conexão própria, que espera pouco: com a
conexão da tarefa no meio de uma gravação, a linha espera a próxima chamada (ou o fim da tarefa) em vez de travar.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from kinsight.db import connect, now_iso
from kinsight.log import logger

log = logger(__name__)

_COLUNAS = (
    "ts",
    "perfil",
    "tipo",
    "modelo",
    "remoto",
    "finalidade",
    "origem",
    "tarefa_id",
    "ref",
    "usuario",
    "estado",
    "tokens_entrada",
    "tokens_saida",
    "segundos",
    "custo_usd",
)


class Medidor:
    """Fila das chamadas de uma tarefa (ou pergunta) e gravação em ``uso_ia``."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        origem: str,
        tarefa_id: int | None = None,
        ref: str | None = None,
        usuario: str | None = None,
    ):
        self.db_path = Path(db_path)
        self.origem, self.tarefa_id, self.ref, self.usuario = origem, tarefa_id, ref, usuario
        self._fila: list[tuple] = []
        self._trava = threading.Lock()

    def registrar(
        self,
        prov,
        finalidade: str,
        estado: str,
        tokens_entrada: int = 0,
        tokens_saida: int = 0,
        segundos: float | None = None,
    ) -> None:
        p = prov.perfil
        linha = (
            now_iso(),
            prov.nome,
            p.tipo,
            p.modelo,
            int(bool(prov.remoto)),
            finalidade,
            self.origem,
            self.tarefa_id,
            self.ref,
            self.usuario,
            estado,
            tokens_entrada,
            tokens_saida,
            round(segundos, 2) if segundos is not None else None,
            prov.custo(tokens_entrada, tokens_saida),
        )
        with self._trava:
            self._fila.append(linha)
        self.descarregar(espera=0.2)

    def descarregar(self, espera: float = 30.0) -> bool:
        """Grava o que está na fila. False: banco ocupado (as linhas continuam na fila para a próxima vez)."""
        with self._trava:
            if not self._fila:
                return True
            linhas, self._fila = self._fila, []
        try:
            conn = connect(self.db_path)
        except sqlite3.Error as e:
            log.warning("Consumo de IA: banco do caso inacessível (%s); %s chamadas não registradas", e, len(linhas))
            return False
        try:
            conn.execute(f"PRAGMA busy_timeout = {int(espera * 1000)}")
            conn.executemany(
                f"INSERT INTO uso_ia({', '.join(_COLUNAS)}) VALUES ({', '.join('?' * len(_COLUNAS))})", linhas
            )
            conn.commit()
            return True
        except sqlite3.OperationalError as e:
            if "no such table" in str(e):  # caso aberto por um kinsight antigo: nada a fazer
                return True
            with self._trava:
                self._fila[:0] = linhas
            if espera >= 1:
                log.warning("Consumo de IA: %s chamadas não registradas (%s)", len(linhas), e)
            return False
        finally:
            conn.close()


_ATUAL: ContextVar[Medidor | None] = ContextVar("kinsight_medidor", default=None)


def atual() -> Medidor | None:
    """O medidor da tarefa em andamento nesta linha de execução (o provedor o captura ao ser criado)."""
    return _ATUAL.get()


@contextmanager
def medir(db_path: str | Path, **kw) -> Iterator[Medidor]:
    """Provedores criados dentro do bloco registram as chamadas no caso; no fim, grava o que ficou na fila."""
    m = Medidor(db_path, **kw)
    tok = _ATUAL.set(m)
    try:
        yield m
    finally:
        _ATUAL.reset(tok)
        m.descarregar()


# ─── Histórico (antes do registro por chamada) ───────────────────────────────


def preencher_historico(conn: sqlite3.Connection) -> int:
    """v31: o consumo que já estava gravado vira linhas de ``uso_ia`` com ``historico = 1``. É uma reconstituição:
    a triagem tem perfil e provedor (analises), o resto só o modelo; falhas e pedidos refeitos (que apagam o
    anterior) não aparecem. Só roda com a tabela vazia."""
    if conn.execute("SELECT 1 FROM uso_ia LIMIT 1").fetchone():
        return 0
    antes = conn.total_changes
    cols = "ts, perfil, tipo, modelo, remoto, finalidade, origem, tarefa_id, usuario, estado, tokens_entrada, " + (
        "tokens_saida, segundos, custo_usd, historico"
    )
    # Triagem: um bloco por chamada; o custo da execução é repartido pelos tokens de cada bloco.
    conn.execute(
        f"INSERT INTO uso_ia({cols}) "
        "SELECT b.criado_em, a.perfil, a.provedor, a.modelo, coalesce(a.remoto, 0), 'triagem', 'analise_llm', NULL, "
        "a.usuario, CASE b.estado WHEN 'falha' THEN 'falha' ELSE 'ok' END, coalesce(b.tokens_entrada, 0), "
        "coalesce(b.tokens_saida, 0), b.duracao_s, "
        "CASE WHEN a.custo_usd IS NULL OR coalesce(a.tokens_entrada, 0) + coalesce(a.tokens_saida, 0) = 0 THEN NULL "
        "ELSE a.custo_usd * (coalesce(b.tokens_entrada, 0) + coalesce(b.tokens_saida, 0)) "
        "/ (a.tokens_entrada + a.tokens_saida) END, 1 "
        "FROM analise_blocos b JOIN analises a ON a.id = b.analise_id WHERE b.estado <> 'cache'"
    )
    # Síntese, perguntas, rede, glossário (sintese_ia) e pessoas (resolucoes_ia): a finalidade é o começo da chave.
    origem_sintese = (
        "CASE substr(chave, 1, instr(chave || '|', '|') - 1) WHEN 'pergunta' THEN 'pergunta' "
        "WHEN 'relacao' THEN 'rede_ia' WHEN 'papel' THEN 'rede_ia' WHEN 'glossario' THEN 'levantar_glossario' "
        "ELSE 'sintese' END"
    )
    for tabela, origem in (("sintese_ia", origem_sintese), ("resolucoes_ia", "'identificar_pessoas'")):
        conn.execute(
            f"INSERT INTO uso_ia({cols}) "
            f"SELECT criado_em, NULL, NULL, modelo, NULL, substr(chave, 1, instr(chave || '|', '|') - 1), {origem}, "
            "NULL, NULL, 'ok', coalesce(tokens_entrada, 0), coalesce(tokens_saida, 0), duracao_s, NULL, 1 "
            f"FROM {tabela}"
        )
    # Visão e vídeo: versão "tipo:modelo" e os tokens em dados.tokens; cópias de outro anexo (herdado_de) não chamaram.
    conn.execute(
        f"INSERT INTO uso_ia({cols}) "
        "SELECT criado_em, NULL, CASE WHEN tipo_prov IN ('ollama', 'openai_compat', 'azure') THEN tipo_prov END, "
        "substr(versao, instr(versao, ':') + 1), NULL, "
        "CASE WHEN json_extract(dados, '$.video') THEN 'analise_video' ELSE 'descricao_imagem' END, 'extrair_midia', "
        "NULL, criado_por, CASE status WHEN 'erro' THEN 'falha' ELSE 'ok' END, "
        "coalesce(json_extract(dados, '$.tokens[0]'), 0), coalesce(json_extract(dados, '$.tokens[1]'), 0), "
        "duracao_proc, NULL, 1 "
        "FROM (SELECT *, substr(versao, 1, instr(versao, ':') - 1) AS tipo_prov FROM extracoes "
        "WHERE tipo = 'descricao' AND herdado_de IS NULL AND versao <> 'analista' AND json_valid(dados) "
        "AND json_extract(dados, '$.tokens') IS NOT NULL)"
    )
    return conn.total_changes - antes
