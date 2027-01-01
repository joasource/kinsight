"""Busca semântica: índice de embeddings das transcrições e busca por significado.

- **Índice**: cada transcrição (e, nos casos com mensagens, cada mensagem de texto ou legenda não trivial) é
  dividida em trechos (janelas de palavras com sobreposição) e cada
  trecho recebe um vetor do modelo de embeddings (bge-m3 no Ollama, sempre local). É incremental:
  só recalcula os áudios cuja transcrição mudou (SHA-256 do texto) ou se o modelo/parâmetros mudarem.
- **Busca**: o texto pesquisado vira um vetor e é comparado com todos os trechos (produto escalar em
  memória, NumPy). O áudio vale pelo seu melhor trecho, que é devolvido para destaque.
- **Híbrida**: combina a ordem da busca por significado com a da busca por palavras (FTS5) pela
  fusão de rankings recíproca (RRF), que não depende da escala das duas pontuações.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal

import httpx
import numpy as np

from kinsight.config import Embeddings
from kinsight.db import caminho_do_banco, get_meta, set_meta
from kinsight.llm.provedores import endpoint_remoto
from kinsight.query import fts_query

Modo = Literal["exata", "semantica", "hibrida"]

RRF_K = 60  # constante usual da fusão recíproca de rankings
MAX_RESULTADOS = 300  # a busca por significado sempre "acha" algo: limita aos mais próximos
MAX_FTS = 2000
# Vetor de uma pergunta (busca, Pergunte à IA): o bge-m3 carrega em ~5–10 s. O Ollama carrega um modelo por vez, em
# fila: se outro modelo espera vaga na GPU, o pedido fica parado atrás dele; melhor seguir sem o significado do que
# esperar o tempo da indexação (300 s).
TEMPO_CONSULTA_S = 30
# Teto de um trecho em caracteres. "Palavras" podem ser enormes (código em base64, endereços, tabelas sem espaço) e um
# trecho assim passa do contexto do modelo: o Ollama recusa o lote inteiro com HTTP 413, mesmo pedindo para cortar.
MAX_CARACTERES_TRECHO = 4000


class ErroEmbeddings(RuntimeError):
    """Falha ao obter vetores do modelo de embeddings (mensagem pronta para o usuário)."""


class IndiceVazio(RuntimeError):
    """O caso ainda não tem índice de busca semântica para o modelo configurado."""


# ─── Cliente ─────────────────────────────────────────────────────────────────


class ClienteEmbeddings:
    def __init__(self, cfg: Embeddings, timeout_s: float | None = None):
        if endpoint_remoto(cfg.base_url):
            raise ValueError(
                f"O serviço de embeddings ({cfg.base_url}) está fora desta máquina/rede interna: "
                "a busca semântica só usa modelos locais."
            )
        self.cfg = cfg
        self._http = httpx.Client(timeout=httpx.Timeout(timeout_s or cfg.timeout_s, connect=15))

    def vetores(self, textos: list[str]) -> np.ndarray:
        """Matriz (n, d) float32 com norma 1 por linha. Lote recusado por tamanho é dividido até achar o texto que não
        cabe, e esse vai cortado: um item estranho não pode parar a indexação do caso."""
        try:
            r = self._http.post(
                f"{self.cfg.base_url.rstrip('/')}/api/embed",
                json={"model": self.cfg.modelo, "input": textos, "truncate": True},
            )
        except httpx.TimeoutException as e:
            raise ErroEmbeddings(
                f"O Ollama ({self.cfg.base_url}) não respondeu em {self._http.timeout.read:.0f} s "
                "(GPU ocupada por outro modelo?)"
            ) from e
        except httpx.HTTPError as e:
            raise ErroEmbeddings(f"Ollama indisponível em {self.cfg.base_url}: {e}") from e
        if r.status_code == 404:
            raise ErroEmbeddings(
                f"O modelo {self.cfg.modelo} não está instalado no Ollama (rode: ollama pull {self.cfg.modelo})."
            )
        if r.status_code == 413 or (r.status_code == 400 and "context length" in r.text):
            if len(textos) > 1:
                meio = len(textos) // 2
                return np.vstack([self.vetores(textos[:meio]), self.vetores(textos[meio:])])
            if len(textos[0]) > 200:
                return self.vetores([textos[0][: len(textos[0]) // 2]])
        if r.status_code >= 400:
            raise ErroEmbeddings(f"Ollama respondeu HTTP {r.status_code}: {r.text[:300]}")
        m = np.asarray(r.json().get("embeddings") or [], dtype=np.float32)
        if m.shape[0] != len(textos):
            raise ErroEmbeddings(f"O modelo devolveu {m.shape[0]} vetores para {len(textos)} textos.")
        normas = np.linalg.norm(m, axis=1, keepdims=True)
        normas[normas == 0] = 1
        return m / normas

    def fechar(self) -> None:
        self._http.close()


# ─── Indexação ───────────────────────────────────────────────────────────────


def sha_texto(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def dividir(texto: str, palavras: int, sobreposicao: int) -> list[tuple[int, int]]:
    """Trechos (início, fim) em caracteres: janelas de ``palavras`` palavras com sobreposição, nenhuma maior que
    ``MAX_CARACTERES_TRECHO`` (a que passa disso vira várias)."""
    ms = list(re.finditer(r"\S+", texto))
    if not ms:
        return []
    if len(ms) <= palavras:
        janelas = [(ms[0].start(), ms[-1].end())]
    else:
        passo = max(1, palavras - sobreposicao)
        janelas, i = [], 0
        while True:
            j = min(i + palavras, len(ms))
            janelas.append((ms[i].start(), ms[j - 1].end()))
            if j >= len(ms):
                break
            i += passo
    return [
        (a, min(a + MAX_CARACTERES_TRECHO, fim))
        for inicio, fim in janelas
        for a in range(inicio, fim, MAX_CARACTERES_TRECHO)
    ]


PARAMETROS_MUDARAM = (
    "O modelo ou os parâmetros da busca mudaram: o índice inteiro precisa ser refeito. Indexe o caso todo, sem "
    "escolher fontes."
)


def _assinatura(cfg: Embeddings) -> str:
    return json.dumps(
        {"modelo": cfg.modelo, "palavras": cfg.palavras_por_trecho, "sobreposicao": cfg.sobreposicao}, sort_keys=True
    )


def _marcar_alteracao(conn: sqlite3.Connection) -> None:
    set_meta(conn, "emb_versao", str(time.time_ns()))


# Texto indexado de cada item: a transcrição; sem ela, o texto da mensagem ou a legenda (ligações e avisos do
# sistema ficam de fora). Mensagens triviais ("ok", "kkk") também. Nas mídias vem depois o que a IA também lê delas:
# o texto extraído (OCR, transcrição do vídeo…) e a descrição por IA; o começo segue igual ao texto do item, então o
# trecho achado aponta para ele quando cai ali.
_TEXTO = (
    "CASE WHEN tipo IN ('ligacao', 'sistema') THEN NULL "
    "ELSE coalesce(nullif(trim(transcricao), ''), nullif(trim(texto), '')) END"
)


def textos_indexaveis(
    conn: sqlite3.Connection, ids: list[int] | None = None, fontes: list[int] | None = None, memo: dict | None = None
) -> Iterable[tuple[int, str]]:
    """(id, texto indexável) dos itens com texto (``ids``: só estes; ``fontes``: só os itens delas). ``memo``: os
    conteúdos já montados (``pipeline.conteudo.conteudos``)."""
    from kinsight.pipeline.conteudo import TIPOS_MIDIA, conteudos, trivial

    w, p = "", []
    if ids is not None:
        w, p = f" AND id IN ({','.join('?' * len(ids))})", list(ids)
    if fontes:
        w, p = w + f" AND fonte_id IN ({','.join('?' * len(fontes))})", p + list(fontes)
    midia = ",".join(f"'{t}'" for t in TIPOS_MIDIA)
    for aid, tipo, texto in conn.execute(
        f"SELECT id, tipo, {_TEXTO} FROM audios WHERE {_TEXTO} IS NOT NULL AND tipo NOT IN ({midia}){w}", p
    ):
        if tipo != "audio" and trivial(texto):
            continue
        yield aid, texto
    rows = conn.execute(
        f"SELECT id, tipo, transcricao, texto, {_TEXTO} AS base FROM audios WHERE tipo IN ({midia}){w}", p
    )
    while lote := rows.fetchmany(900):
        conts = conteudos(conn, lote, memo)
        for r in lote:
            c = conts[r["id"]]
            base = r["base"] or ""
            extras = [t for rotulo, t in c.partes if rotulo != "Legenda" and t and t != base]
            if c.descricao:
                extras.append(c.descricao)
            texto = "\n".join([base, *extras]).strip()
            if texto and not trivial(texto):
                yield r["id"], texto


def situacao(
    conn: sqlite3.Connection,
    cfg: Embeddings,
    *,
    reindexar: bool = False,
    com_ids: bool = False,
    fontes: list[int] | None = None,
    memo: dict | None = None,
) -> dict:
    """Quantos áudios têm transcrição, quantos estão indexados e quais faltam (ids). ``com_ids``: também os ids de
    todos os indexáveis (``ids_indexaveis``; a Central conta por fonte). ``fontes``: só os itens delas. ``memo``:
    conteúdos já montados por outra conta da mesma consulta (ver ``pipeline.conteudo.conteudos``)."""
    trocou = get_meta(conn, "emb_assinatura") not in (None, _assinatura(cfg))
    feitos = dict(
        conn.execute(
            "SELECT audio_id, texto_hash FROM emb_trechos WHERE modelo = ? AND seq = 0", (cfg.modelo,)
        ).fetchall()
    )
    com_texto, pendentes, indexaveis = 0, [], []
    for aid, texto in textos_indexaveis(conn, fontes=fontes, memo=memo):
        com_texto += 1
        indexaveis.append(aid)
        # sem vetor gravado o item já está pendente: o hash do texto só se calcula para comparar com o gravado
        if reindexar or trocou or aid not in feitos or feitos[aid] != sha_texto(texto):
            pendentes.append(aid)
    return {
        "modelo": cfg.modelo,
        "com_transcricao": com_texto,
        "indexados": com_texto - len(pendentes),
        "pendentes": len(pendentes),
        "ids_pendentes": pendentes,
        "parametros_mudaram": trocou,
    } | ({"ids_indexaveis": indexaveis} if com_ids else {})


def indexar(
    conn: sqlite3.Connection,
    cliente: ClienteEmbeddings,
    cfg: Embeddings,
    *,
    reindexar: bool = False,
    fontes: list[int] | None = None,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    """Calcula e grava os vetores dos áudios pendentes (``fontes``: só os itens delas). Grava a cada lote (pode ser
    interrompida)."""
    sit = situacao(conn, cfg, reindexar=reindexar, fontes=fontes)
    if fontes and sit["parametros_mudaram"]:
        # A assinatura dos parâmetros vale para o índice todo: gravá-la depois de indexar uma fonte só faria os
        # vetores antigos das outras passarem por atualizados.
        raise ValueError(PARAMETROS_MUDARAM)
    if sit["parametros_mudaram"] or reindexar:
        conn.execute("DELETE FROM emb_trechos WHERE modelo != ?", (cfg.modelo,))
    # textos que ficaram vazios ou itens removidos
    com_texto = {aid for aid, _ in textos_indexaveis(conn)}
    sem = [a for (a,) in conn.execute("SELECT DISTINCT audio_id FROM emb_trechos") if a not in com_texto]
    removidos = 0
    for i in range(0, len(sem), 500):
        lote = sem[i : i + 500]
        removidos += conn.execute(
            f"DELETE FROM emb_trechos WHERE audio_id IN ({','.join('?' * len(lote))})", lote
        ).rowcount
    set_meta(conn, "emb_assinatura", _assinatura(cfg))
    _marcar_alteracao(conn)
    conn.commit()

    ids = sit["ids_pendentes"]
    total, feitos, n_trechos, reaproveitados = len(ids), 0, 0, 0
    ja: dict[str, np.ndarray] = {}  # texto repetido (mesma transcrição) calcula uma vez
    if progresso:
        progresso(0, total)
    for lote_ids in _lotes_por_trechos(conn, ids, cfg):
        textos: list[str] = []
        pedidos = []  # (audio_id, hash, [(ini, fim)], índice inicial em textos | None)
        no_lote: dict[str, int] = {}
        for aid, texto in lote_ids:
            h = sha_texto(texto)
            partes = dividir(texto, cfg.palavras_por_trecho, cfg.sobreposicao)
            if h in ja or h in no_lote:
                pedidos.append((aid, h, partes, no_lote.get(h)))
                reaproveitados += 1
                continue
            no_lote[h] = len(textos)
            pedidos.append((aid, h, partes, len(textos)))
            textos.extend(texto[a:b] for a, b in partes)
        vet = cliente.vetores(textos) if textos else np.zeros((0, 0), np.float32)
        linhas = []
        for aid, h, partes, pos in pedidos:
            vs = ja[h] if pos is None else vet[pos : pos + len(partes)]
            ja.setdefault(h, vs)
            linhas += [
                (aid, cfg.modelo, seq, a, b, h, vs[seq].astype(np.float32).tobytes())
                for seq, (a, b) in enumerate(partes)
            ]
        conn.executemany(
            "DELETE FROM emb_trechos WHERE audio_id = ? AND modelo = ?", [(aid, cfg.modelo) for aid, *_ in pedidos]
        )
        conn.executemany(
            "INSERT INTO emb_trechos(audio_id, modelo, seq, inicio, fim, texto_hash, vetor) VALUES (?,?,?,?,?,?,?)",
            linhas,
        )
        _marcar_alteracao(conn)
        conn.commit()
        feitos += len(pedidos)
        n_trechos += len(linhas)
        if progresso:
            progresso(feitos, total)
    return {
        "modelo": cfg.modelo,
        "indexados": feitos,
        "trechos": n_trechos,
        "reaproveitados": reaproveitados,
        "removidos": removidos,
        # com fontes escolhidas, o índice tem também os itens das outras
        "total_indexado": sit["indexados"] + feitos
        if not fontes
        else conn.execute(
            "SELECT count(DISTINCT audio_id) FROM emb_trechos WHERE modelo = ? AND seq = 0", (cfg.modelo,)
        ).fetchone()[0],
    }


def _lotes_por_trechos(conn: sqlite3.Connection, ids: list[int], cfg: Embeddings) -> Iterable[list[tuple[int, str]]]:
    """Agrupa os áudios em lotes de até ``cfg.lote`` trechos (um áudio longo pode formar um lote sozinho)."""
    atual: list[tuple[int, str]] = []
    n = 0
    for i in range(0, len(ids), 500):
        parte = ids[i : i + 500]
        rows = list(textos_indexaveis(conn, parte))
        ordem = {a: i for i, a in enumerate(parte)}
        for aid, texto in sorted(rows, key=lambda r: ordem[r[0]]):
            k = len(dividir(texto, cfg.palavras_por_trecho, cfg.sobreposicao))
            if atual and n + k > cfg.lote:
                yield atual
                atual, n = [], 0
            atual.append((aid, texto))
            n += k
    if atual:
        yield atual


# ─── Índice em memória ───────────────────────────────────────────────────────


@dataclass
class Indice:
    versao: str | None
    audio_ids: np.ndarray  # (n,) int64 — áudio de cada trecho
    inicios: np.ndarray  # (n,) int32
    fins: np.ndarray  # (n,) int32
    matriz: np.ndarray  # (n, d) float32


_CACHE: dict[tuple[str, str], Indice] = {}
_TRAVA = threading.Lock()


def carregar_indice(conn: sqlite3.Connection, modelo: str) -> Indice:
    """Índice do caso em memória, recarregado quando a indexação grava algo (meta ``emb_versao``)."""
    chave = (str(caminho_do_banco(conn) or id(conn)), modelo)
    versao = get_meta(conn, "emb_versao")
    with _TRAVA:
        idx = _CACHE.get(chave)
        if idx is not None and idx.versao == versao:
            return idx
        rows = conn.execute(
            "SELECT audio_id, inicio, fim, vetor FROM emb_trechos WHERE modelo = ? ORDER BY audio_id, seq", (modelo,)
        ).fetchall()
        if not rows:
            raise IndiceVazio(
                "A busca por significado ainda não foi preparada neste caso: rode a indexação "
                "(Tarefas → Indexar busca semântica, ou kinsight indexar)."
            )
        d = len(rows[0][3]) // 4
        idx = Indice(
            versao=versao,
            audio_ids=np.fromiter((r[0] for r in rows), np.int64, len(rows)),
            inicios=np.fromiter((r[1] for r in rows), np.int32, len(rows)),
            fins=np.fromiter((r[2] for r in rows), np.int32, len(rows)),
            matriz=np.frombuffer(b"".join(r[3] for r in rows), np.float32).reshape(len(rows), d),
        )
        _CACHE[chave] = idx
        return idx


# ─── Busca ───────────────────────────────────────────────────────────────────


@dataclass
class Acerto:
    audio_id: int
    similaridade: float | None = None  # cosseno do melhor trecho (0–1)
    inicio: int | None = None  # melhor trecho na transcrição
    fim: int | None = None
    por_palavras: bool = False  # também encontrado pela busca por palavras

    def publico(self) -> dict:
        return {
            "similaridade": None if self.similaridade is None else round(self.similaridade, 4),
            "inicio": self.inicio,
            "fim": self.fim,
            "por_palavras": self.por_palavras,
            "por_significado": self.similaridade is not None,
        }


def _melhores_por_audio(
    idx: Indice, sims: np.ndarray, mascara: np.ndarray | None, limite: int, excluir: set[int] | None = None
) -> list[Acerto]:
    pos = np.flatnonzero(mascara) if mascara is not None else np.arange(len(sims))
    if pos.size == 0:
        return []
    ordem = pos[np.argsort(-sims[pos], kind="stable")]
    vistos: set[int] = set()
    out: list[Acerto] = []
    for p in ordem:
        aid = int(idx.audio_ids[p])
        if aid in vistos or (excluir and aid in excluir):
            continue
        vistos.add(aid)
        out.append(Acerto(aid, float(sims[p]), int(idx.inicios[p]), int(idx.fins[p])))
        if len(out) >= limite:
            break
    return out


def _mascara(idx: Indice, permitidos: set[int] | None) -> np.ndarray | None:
    if permitidos is None:
        return None
    return np.isin(idx.audio_ids, np.fromiter(permitidos, np.int64, len(permitidos)))


def por_palavras(conn: sqlite3.Connection, texto: str, permitidos: set[int] | None, limite: int = MAX_FTS) -> list[int]:
    fq = fts_query(texto)
    if not fq:
        return []
    # O filtro dos demais critérios vem ANTES do corte: cortar em MAX_FTS e só então filtrar perdia acertos de
    # quem tem filtro estreito (os 2000 melhores do caso inteiro podiam não incluir nenhum dos permitidos).
    cur = conn.execute("SELECT rowid FROM audios_fts WHERE audios_fts MATCH ? ORDER BY rank", (fq,))
    out: list[int] = []
    for (rid,) in cur:
        if permitidos is None or rid in permitidos:
            out.append(rid)
            if len(out) >= min(limite, MAX_FTS):
                break
    return out


def buscar(
    conn: sqlite3.Connection,
    cliente: ClienteEmbeddings,
    texto: str,
    modo: Modo,
    permitidos: set[int] | None = None,
    limite: int = MAX_RESULTADOS,
) -> list[Acerto]:
    """Áudios em ordem de pertinência. ``permitidos``: ids que passam nos demais filtros (None = todos)."""
    idx = carregar_indice(conn, cliente.cfg.modelo)
    q = cliente.vetores([texto])[0]
    if q.shape[0] != idx.matriz.shape[1]:
        raise ErroEmbeddings("O índice foi feito com outro modelo de embeddings: rode a indexação de novo.")
    sims = idx.matriz @ q
    semant = _melhores_por_audio(idx, sims, _mascara(idx, permitidos), limite)
    if modo == "semantica":
        return semant
    palavras = por_palavras(conn, texto, permitidos)
    pontos: dict[int, float] = {}
    por_id = {a.audio_id: a for a in semant}
    for i, a in enumerate(semant):
        pontos[a.audio_id] = pontos.get(a.audio_id, 0) + 1 / (RRF_K + i + 1)
    for i, aid in enumerate(palavras):
        pontos[aid] = pontos.get(aid, 0) + 1 / (RRF_K + i + 1)
        por_id.setdefault(aid, Acerto(aid)).por_palavras = True
    ordem = sorted(pontos, key=lambda a: -pontos[a])
    return [por_id[a] for a in ordem[: max(limite, len(palavras))]]


def parecidos(
    conn: sqlite3.Connection, audio_id: int, modelo: str, limite: int = 20, excluir: set[int] | None = None
) -> list[Acerto]:
    """Áudios de conteúdo mais próximo (melhor par de trechos), exceto o próprio e ``excluir``."""
    idx = carregar_indice(conn, modelo)
    meus = np.flatnonzero(idx.audio_ids == audio_id)
    if meus.size == 0:
        return []
    sims = (idx.matriz @ idx.matriz[meus].T).max(axis=1)
    return _melhores_por_audio(idx, sims, None, limite, excluir=(excluir or set()) | {audio_id})
