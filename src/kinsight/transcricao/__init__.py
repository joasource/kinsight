"""Novas transcrições com faster-whisper (Etapa 4b), sempre locais.

- A transcrição do IPED nunca é apagada: cada nova transcrição é uma **versão** (tabela
  ``transcricoes``); adotar uma versão (``adotar``) troca o texto em uso e guarda antes a do IPED.
- Conteúdo repetido (mesmo SHA-256) é transcrito uma vez; as demais ocorrências herdam.
- O Whisper às vezes "escreve" em áudio sem fala (ex.: "Legendas pela comunidade Amara.org").
  Segmentos assim são descartados, e a transcrição que ainda parecer inventada fica marcada como
  ``suspeita`` (e, por padrão, não é adotada).
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from math import exp
from pathlib import Path

from kinsight.anexos_io import referencia, tem_arquivo_sql
from kinsight.config import Transcricao
from kinsight.db import now_iso
from kinsight.log import falha_item, logger
from kinsight.pipeline.analise import normalizar
from kinsight.transcricao.manual import (  # a manual só importa este pacote dentro das funções: sem ciclo
    VERSAO_MANUAL as VERSAO_MANUAL,
)
from kinsight.transcricao.manual import (
    descartar_manual as descartar_manual,
)
from kinsight.transcricao.manual import (
    dividir_texto as dividir_texto,
)
from kinsight.transcricao.manual import (
    eh_manual,
    ids_com_manual_em_uso,
)
from kinsight.transcricao.manual import (
    salvar_manual as salvar_manual,
)

log = logger(__name__)

VERSAO_IPED = "iped"
LOTE_COMMIT = 20

# Frases que o Whisper costuma inventar em trechos sem fala (normalizadas).
ALUCINACOES = [
    normalizar(x)
    for x in (
        "Legendas pela comunidade Amara.org",
        "Legenda Adriana Zanotto",
        "Obrigado por assistir",
        "Obrigada por assistir",
        "Inscreva-se no canal",
        "Se inscreva no canal",
        "Ative o sininho",
        "Deixe seu like",
        "Tchau, tchau",
        "Sous-titres réalisés par la communauté d'Amara.org",
        "Subtitles by the Amara.org community",
        "Legendas em português",
        "E aí, galera, tudo bem?",
    )
]
SEM_FALA = 0.6  # prob. de "sem fala" acima disso, com logprob baixo, descarta o segmento
LOGPROB_MIN = -1.0
COMPRESSAO_MAX = 2.4  # texto muito repetitivo


PRECISAO_ANTIGA = "int8_float16"  # transcrições feitas antes da precisão entrar no nome da versão
SUFIXO_PRECISAO = {"float16": "fp16", "int8_float16": "int8", "int8": "int8cpu", "float32": "fp32"}
MAX_TOKENS_VOCABULARIO = 120  # o faster-whisper aceita 223; com listas longas o Whisper passa a copiá-las
COPIA_MIN_TERMOS = 3  # trecho com tantos termos do vocabulário, quase só eles: é a lista copiada

# Assinaturas de arquivos que não são áudio. No Messenger (com.facebook.katana) a Cellebrite liga o
# áudio a um arquivo do cache image_scoped que é JPEG/WebP; o faster-whisper só dizia
# "IndexError: tuple index out of range".
NAO_AUDIO = ((b"\xff\xd8\xff", "imagem JPEG"), (b"\x89PNG", "imagem PNG"), (b"GIF8", "imagem GIF"))


def versao_whisper(cfg: Transcricao, glossario: bool = False) -> str:
    """``whisper:large-v3:fp16`` (``:glossario`` quando usa o vocabulário do caso). A precisão antiga
    (int8_float16) fica sem sufixo, como nas versões já gravadas."""
    v = f"whisper:{cfg.modelo}"
    if cfg.compute_type != PRECISAO_ANTIGA:
        v += ":" + SUFIXO_PRECISAO.get(cfg.compute_type, cfg.compute_type)
    return v + (":glossario" if glossario else "")


def vocabulario(conn: sqlite3.Connection) -> list[str]:
    """Grafias para o Whisper reconhecer (``hotwords``): nomes dos investigados, termos confirmados do glossário,
    nomes e apelidos confirmados em Pessoas. Só as palavras, nunca o significado nem o briefing."""
    out: list[str] = []
    vistos: set[str] = set()

    def por(t: str | None) -> None:
        n = normalizar(t or "")
        if len(n) >= 3 and n not in vistos:
            vistos.add(n)
            out.append(t.strip())

    for r in conn.execute("SELECT nome FROM entidades WHERE estado = 'ativa' AND alvo = 1 ORDER BY id"):
        por(r[0])
    for r in conn.execute("SELECT termo FROM glossario WHERE estado = 'confirmado' ORDER BY tipo = 'pessoa' DESC, id"):
        por(r[0])
    for r in conn.execute("""
            SELECT i.valor FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id
            WHERE e.estado = 'ativa' AND i.estado = 'confirmado' AND i.tipo IN ('apelido', 'nome')
            ORDER BY e.alvo DESC, e.id, i.id"""):
        por(r[0])
    for r in conn.execute(
        "SELECT nome FROM entidades WHERE estado = 'ativa' AND alvo = 0 AND tipo = 'pessoa' ORDER BY id"
    ):
        por(r[0])
    return out


@dataclass
class Resultado:
    texto: str
    segmentos: list[dict]
    idioma: str | None
    prob_idioma: float | None
    confianca: float | None
    suspeita: str | None
    duracao_proc: float
    aviso: str | None = None


def copiou_vocabulario(segmentos: list[dict], hotwords: str | None) -> bool:
    """O Whisper às vezes escreve a lista de hotwords em vez da fala: trecho com vários termos dela e pouco mais."""
    if not hotwords:
        return False
    termos = [n for n in (normalizar(t) for t in hotwords.split(", ")) if n]
    palavras = {p for t in termos for p in t.split()}
    for s in segmentos:
        alvo = f" {normalizar(s['texto'])} "
        achados = [t for t in termos if f" {t} " in alvo]
        if len(achados) >= COPIA_MIN_TERMOS and sum(len(t.split()) for t in achados) * 2 > len(alvo.split()):
            return True
        ditas = alvo.split()  # pedaços ou continuação da lista ("Nome Exemplo 20, Nome Exemplo 21…")
        if len(ditas) >= 4 and sum(p in palavras for p in ditas) >= 0.6 * len(ditas):
            return True
    return False


def _alucinacao(texto_norm: str) -> bool:
    return bool(texto_norm) and any(a == texto_norm or (len(a) > 12 and a in texto_norm) for a in ALUCINACOES)


def consolidar(segmentos: list[dict]) -> tuple[str, list[dict], float | None, str | None]:
    """Filtra segmentos inventados; devolve texto, segmentos mantidos, confiança e motivo de suspeita."""
    mantidos, descartados = [], 0
    repetitivo = False
    for s in segmentos:
        norm = normalizar(s["texto"])
        if not norm or _alucinacao(norm) or (s["sem_fala"] > SEM_FALA and s["logprob"] < LOGPROB_MIN):
            descartados += 1
            continue
        repetitivo |= s.get("compressao", 0) > COMPRESSAO_MAX
        mantidos.append(s)
    texto = " ".join(s["texto"].strip() for s in mantidos).strip()
    peso = sum(max(s["fim"] - s["inicio"], 0.1) for s in mantidos)
    conf = (sum(exp(s["logprob"]) * max(s["fim"] - s["inicio"], 0.1) for s in mantidos) / peso) if mantidos else None
    suspeita = None
    if repetitivo:
        suspeita = "texto repetitivo (possível alucinação)"
    elif mantidos and all(s["sem_fala"] > SEM_FALA for s in mantidos):
        suspeita = "o modelo indica provável ausência de fala"
    elif descartados and not mantidos:
        suspeita = None  # só havia texto inventado: fica vazia
    return texto, mantidos, (round(conf, 4) if conf is not None else None), suspeita


class Transcritor:
    """faster-whisper carregado uma vez; ``transcrever`` recebe o caminho do arquivo de áudio."""

    def __init__(self, cfg: Transcricao, dir_modelos: Path, vocabulario: list[str] | None = None):
        from faster_whisper import WhisperModel

        self.cfg = cfg
        dir_modelos.mkdir(parents=True, exist_ok=True)
        self.modelo = WhisperModel(
            cfg.modelo, device=cfg.device, compute_type=cfg.compute_type, download_root=str(dir_modelos)
        )
        self.hotwords = self._hotwords(vocabulario or [])
        self.versao = versao_whisper(cfg, glossario=self.hotwords is not None)

    def _hotwords(self, termos: list[str]) -> str | None:
        """Termos na ordem de prioridade até ~200 tokens (o que passar disso o Whisper cortaria no meio)."""
        tok = getattr(self.modelo, "hf_tokenizer", None)
        usados: list[str] = []
        for t in termos:
            prova = ", ".join([*usados, t])
            n = len(tok.encode(" " + prova).ids) if tok is not None else len(prova) // 3
            if n > MAX_TOKENS_VOCABULARIO:
                break
            usados.append(t)
        return ", ".join(usados) or None

    @property
    def parametros(self) -> dict:
        c = self.cfg
        p = {
            "modelo": c.modelo,
            "compute_type": c.compute_type,
            "beam_size": c.beam_size,
            "idioma": c.idioma,
            "vad": c.vad,
            "condition_on_previous_text": False,
        }
        return p | ({"hotwords": self.hotwords} if self.hotwords else {})

    def _segmentos(self, caminho: str, hotwords: str | None):
        segs, info = self.modelo.transcribe(
            caminho,
            language=self.cfg.idioma,
            beam_size=self.cfg.beam_size,
            vad_filter=self.cfg.vad,
            condition_on_previous_text=False,
            hotwords=hotwords,
        )
        return [
            {
                "inicio": round(s.start, 2),
                "fim": round(s.end, 2),
                "texto": s.text.strip(),
                "sem_fala": round(s.no_speech_prob, 3),
                "logprob": round(s.avg_logprob, 3),
                "compressao": round(s.compression_ratio, 2),
            }
            for s in segs
        ], info

    def transcrever(self, caminho: str) -> Resultado:
        t0 = time.monotonic()
        brutos, info = self._segmentos(caminho, self.hotwords)
        aviso = None
        if copiou_vocabulario(brutos, self.hotwords):
            brutos, info = self._segmentos(caminho, None)
            aviso = "o Whisper copiou o vocabulário do caso no lugar da fala; transcrito de novo sem ele"
        texto, mantidos, conf, suspeita = consolidar(brutos)
        return Resultado(
            texto,
            mantidos,
            info.language,
            round(info.language_probability, 3),
            conf,
            suspeita,
            round(time.monotonic() - t0, 2),
            aviso,
        )

    def fechar(self) -> None:
        del self.modelo


def nao_e_audio(caminho: str) -> str | None:
    """O que o arquivo é, quando o cabeçalho mostra que não é áudio (senão None)."""
    with open(caminho, "rb") as f:
        cab = f.read(16)
    if not cab:
        return "arquivo vazio"
    if cab[:4] == b"RIFF" and cab[8:12] == b"WEBP":
        return "imagem WebP"
    for assinatura, nome in NAO_AUDIO:
        if cab.startswith(assinatura):
            return nome
    if cab == b"\0" * len(cab):
        return "arquivo zerado (só bytes nulos no início)"
    return None


# ─── Seleção ─────────────────────────────────────────────────────────────────

ESCOPOS = ("relevantes", "duvidosas", "todos")


def selecionar(
    conn: sqlite3.Connection,
    escopo: str = "todos",
    *,
    audios: list[int] | None = None,
    conversas: list[int] | None = None,
    limite: int | None = None,
) -> list[int]:
    """Áudios com arquivo localizado, dos mais relevantes aos menos (os importantes ficam prontos antes)."""
    w, p = [tem_arquivo_sql("a", "audios"), "a.tipo = 'audio'"], []
    # O SQLite limita as variáveis de uma consulta (999 nas versões antigas, 32766 nas atuais): um caso pode
    # ter dezenas de milhares de áudios e "processar itens" passa todos os ids de uma vez. Lista grande é filtrada
    # aqui, não no SQL.
    so_estes: set[int] | None = None
    if audios:
        if len(audios) <= 500:
            w.append(f"a.id IN ({','.join('?' * len(audios))})")
            p += audios
        else:
            so_estes = set(audios)
    so_conversas: set[int] | None = None
    if conversas:
        if len(conversas) <= 500:
            w.append(f"a.conversa_id IN ({','.join('?' * len(conversas))})")
            p += conversas
        else:
            so_conversas = set(conversas)
    if escopo == "relevantes":
        w.append("coalesce(rv.relevancia, l.relevancia) >= 2")
    elif escopo == "duvidosas":
        w.append("a.status_transcricao IN ('baixa_confianca', 'sem_confianca', 'vazia', 'pendente')")
    rows = conn.execute(
        f"""
        SELECT a.id, a.conversa_id FROM audios a LEFT JOIN llm_itens l ON l.audio_id = a.id
        LEFT JOIN revisoes rv ON rv.audio_id = a.id
        WHERE {" AND ".join(w)}
        ORDER BY coalesce(rv.relevancia, l.relevancia, -1) DESC, a.ts_epoch, a.id""",
        p,
    ).fetchall()
    ids = [
        r[0] for r in rows if (so_estes is None or r[0] in so_estes) and (so_conversas is None or r[1] in so_conversas)
    ]
    return ids[:limite] if limite else ids


def pendentes(conn: sqlite3.Connection, ids: list[int], versao: str) -> list[int]:
    feitos = {r[0] for r in conn.execute("SELECT audio_id FROM transcricoes WHERE versao = ?", (versao,))}
    return [i for i in ids if i not in feitos]


# ─── Execução ────────────────────────────────────────────────────────────────


@dataclass
class Estatisticas:
    transcritos: int = 0
    herdados: int = 0
    sem_arquivo: int = 0
    falhas: int = 0
    suspeitas: int = 0
    vazias: int = 0
    sem_vocabulario: int = 0  # refeitos sem o vocabulário do caso (o Whisper o copiou)
    segundos_audio: float = 0.0
    segundos_proc: float = 0.0
    erros: list[str] = field(default_factory=list)


def _gravar(
    conn: sqlite3.Connection, audio_id: int, versao: str, r: Resultado, parametros: dict, herdado_de: int | None
) -> None:
    conn.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, segmentos, idioma, prob_idioma, confianca, suspeita, "
        "parametros, duracao_proc, herdado_de, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(audio_id, versao) DO UPDATE SET texto=excluded.texto, segmentos=excluded.segmentos, "
        "idioma=excluded.idioma, prob_idioma=excluded.prob_idioma, confianca=excluded.confianca, "
        "suspeita=excluded.suspeita, parametros=excluded.parametros, duracao_proc=excluded.duracao_proc, "
        "herdado_de=excluded.herdado_de, criado_em=excluded.criado_em",
        (
            audio_id,
            versao,
            r.texto,
            json.dumps(r.segmentos, ensure_ascii=False),
            r.idioma,
            r.prob_idioma,
            r.confianca,
            r.suspeita,
            json.dumps(parametros),
            r.duracao_proc,
            herdado_de,
            now_iso(),
        ),
    )


def transcrever(
    conn: sqlite3.Connection,
    tr,
    ids: list[int],
    *,
    refazer: bool = False,
    progresso: Callable[[int, int], None] | None = None,
    cancelado: Callable[[], None] | None = None,
    ao_gravar: Callable[[list[int]], None] | None = None,
) -> Estatisticas:
    """Transcreve os áudios (``tr``: Transcritor ou um simulado com ``versao``, ``parametros`` e
    ``transcrever(caminho)``). Grava a cada poucos áudios: pode ser interrompido e retomado.

    ``ao_gravar(ids)``: chamado depois de cada gravação em lote com os áudios que acabaram de ganhar a versão (é por
    aí que a tarefa já os adota). Também roda no que sobrou do lote quando a transcrição termina por cancelamento
    ou erro: uma tarefa que caía depois de dezenas de milhares de áudios deixava o texto, gravado só como versão,
    fora de uso."""
    st = Estatisticas()
    novos: list[int] = []  # gravados desde a última entrega a ``ao_gravar``

    def entregar() -> None:
        conn.commit()
        if ao_gravar and novos:
            lote = novos.copy()
            novos.clear()
            ao_gravar(lote)

    manuais = ids_com_manual_em_uso(conn, ids)  # o analista já transcreveu: refazer pela máquina não serviria a nada
    ids = [i for i in ids if i not in manuais]
    if not refazer:
        ids = pendentes(conn, ids, tr.versao)
    info = {}  # em lotes: o SQLite limita as variáveis de uma consulta e o caso pode ter dezenas de milhares
    for i in range(0, len(ids), 500):
        lote = ids[i : i + 500]
        info |= {
            r["id"]: r
            for r in conn.execute(
                f"SELECT id, sha256, duracao FROM audios WHERE id IN ({','.join('?' * len(lote))})", lote
            )
        }
    ja: dict[str, int] = {}  # sha256 → audio_id já transcrito nesta versão
    if ids:
        for r in conn.execute(
            "SELECT a.sha256, t.audio_id FROM transcricoes t JOIN audios a ON a.id = t.audio_id "
            "WHERE t.versao = ? AND t.herdado_de IS NULL AND a.sha256 IS NOT NULL",
            (tr.versao,),
        ):
            ja.setdefault(r[0], r[1])
    try:
        for n, aid in enumerate(ids):
            if cancelado:
                cancelado()
            if progresso:
                progresso(n, len(ids))
            a = info.get(aid)
            if a is None:
                continue
            origem = ja.get(a["sha256"]) if a["sha256"] and not refazer else None
            if origem is not None and origem != aid:
                t = conn.execute(
                    "SELECT * FROM transcricoes WHERE audio_id = ? AND versao = ?", (origem, tr.versao)
                ).fetchone()
                r = Resultado(
                    t["texto"] or "",
                    json.loads(t["segmentos"] or "[]"),
                    t["idioma"],
                    t["prob_idioma"],
                    t["confianca"],
                    t["suspeita"],
                    0.0,
                )
                _gravar(conn, aid, tr.versao, r, json.loads(t["parametros"] or "{}"), origem)
                novos.append(aid)
                st.herdados += 1
            elif not (ref := referencia(conn, aid, "audios")) or not ref.disponivel():
                st.sem_arquivo += 1
                continue
            else:
                try:
                    with ref.caminho_real() as arquivo:
                        if (oque := nao_e_audio(str(arquivo))) is not None:
                            raise ValueError(f"o arquivo ligado ao áudio não é áudio: {oque}")
                        r = tr.transcrever(str(arquivo))
                except Exception as e:  # arquivo corrompido, formato não suportado…
                    falha_item(log, e, "Áudio %s: falha na transcrição", aid)
                    st.falhas += 1
                    if len(st.erros) < 20:
                        st.erros.append(f"áudio {aid}: {type(e).__name__}: {e}")
                    continue
                _gravar(conn, aid, tr.versao, r, tr.parametros | ({"aviso": r.aviso} if r.aviso else {}), None)
                novos.append(aid)
                if a["sha256"]:
                    ja.setdefault(a["sha256"], aid)
                st.transcritos += 1
                st.suspeitas += r.suspeita is not None
                st.vazias += not r.texto
                st.sem_vocabulario += r.aviso is not None
                st.segundos_audio += a["duracao"] or 0
                st.segundos_proc += r.duracao_proc
            if (n + 1) % LOTE_COMMIT == 0:
                entregar()
    finally:
        entregar()
    if progresso:
        progresso(len(ids), len(ids))
    return st


# ─── Versões e adoção ────────────────────────────────────────────────────────


def texto_versao(conn: sqlite3.Connection, audio_id: int, versao: str) -> str | None:
    """Texto de uma versão. A do IPED está em ``audios`` enquanto nenhuma outra foi adotada."""
    if versao == VERSAO_IPED:
        a = conn.execute("SELECT transcricao, transcricao_versao FROM audios WHERE id = ?", (audio_id,)).fetchone()
        if a is not None and a["transcricao_versao"] is None:
            return a["transcricao"]
    r = conn.execute("SELECT texto FROM transcricoes WHERE audio_id = ? AND versao = ?", (audio_id, versao)).fetchone()
    return r[0] if r else None


def versoes(conn: sqlite3.Connection, audio_id: int) -> list[dict]:
    a = conn.execute(
        "SELECT transcricao, confianca, status_transcricao, transcricao_versao FROM audios WHERE id = ?", (audio_id,)
    ).fetchone()
    if a is None:
        raise KeyError("Áudio não encontrado.")
    em_uso = a["transcricao_versao"] or VERSAO_IPED
    out = [
        dict(r) | {"segmentos": json.loads(r["segmentos"] or "[]"), "em_uso": r["versao"] == em_uso}
        for r in conn.execute(
            "SELECT versao, texto, segmentos, confianca, suspeita, criado_em, herdado_de "
            "FROM transcricoes WHERE audio_id = ? ORDER BY versao = 'iped' DESC, versao",
            (audio_id,),
        )
    ]
    if em_uso == VERSAO_IPED and not any(v["versao"] == VERSAO_IPED for v in out):
        out.insert(
            0,
            {
                "versao": VERSAO_IPED,
                "texto": a["transcricao"],
                "segmentos": [],
                "confianca": a["confianca"],
                "suspeita": None,
                "criado_em": None,
                "herdado_de": None,
                "em_uso": True,
            },
        )
    return out


def adotar(
    conn: sqlite3.Connection,
    versao: str,
    *,
    limiar_confianca: float,
    audios: list[int] | None = None,
    incluir_suspeitas: bool = False,
) -> dict:
    """Passa a usar ``versao`` como texto dos áudios (``iped`` = voltar ao original). A versão do IPED é
    guardada antes da primeira troca. Busca, índice semântico e análise se atualizam pelo texto novo."""
    from kinsight.ingest import status_transcricao

    w, p = ["t.versao = ?"], [versao]
    so_estes = set(audios) if audios and len(audios) > 500 else None  # lista grande: filtra aqui, não no SQL
    if audios and so_estes is None:
        w.append(f"t.audio_id IN ({','.join('?' * len(audios))})")
        p += audios
    if not incluir_suspeitas and versao != VERSAO_IPED:
        w.append("t.suspeita IS NULL")
    alvo = conn.execute(
        f"""
        SELECT t.audio_id, t.texto, t.confianca, t.parametros, a.transcricao, a.confianca AS conf_atual,
               a.status_transcricao, a.transcricao_versao
        FROM transcricoes t JOIN audios a ON a.id = t.audio_id WHERE {" AND ".join(w)}""",
        p,
    ).fetchall()
    trocados = 0
    for r in alvo:
        if so_estes is not None and r["audio_id"] not in so_estes:
            continue
        # A transcrição manual do analista vale mais que qualquer automática (inclusive "voltar ao IPED"): só
        # ``descartar_manual`` a tira. Adotar a própria manual não passa por aqui (ela já entra em uso ao salvar).
        if eh_manual(r["transcricao_versao"]) and not eh_manual(versao):
            continue
        # Mesma versão em uso: só se o texto mudou (refeita com o mesmo modelo, gravada por cima).
        if (r["transcricao_versao"] or VERSAO_IPED) == versao and (r["transcricao"], r["conf_atual"]) == (
            r["texto"],
            r["confianca"],
        ):
            continue
        if r["transcricao_versao"] is None:  # guarda o original do IPED antes da primeira troca
            conn.execute(
                "INSERT OR IGNORE INTO transcricoes(audio_id, versao, texto, confianca, parametros, criado_em) "
                "VALUES (?,?,?,?,?,?)",
                (
                    r["audio_id"],
                    VERSAO_IPED,
                    r["transcricao"],
                    r["conf_atual"],
                    json.dumps({"status_transcricao": r["status_transcricao"]}),
                    now_iso(),
                ),
            )
        if versao == VERSAO_IPED:
            status = json.loads(r["parametros"] or "{}").get("status_transcricao") or status_transcricao(
                r["texto"] or "", r["confianca"], limiar_confianca
            )
        else:
            status = status_transcricao(r["texto"] or "", r["confianca"], limiar_confianca)
        conn.execute(
            "UPDATE audios SET transcricao = ?, confianca = ?, status_transcricao = ?, "
            "transcricao_versao = ? WHERE id = ?",
            (r["texto"], r["confianca"], status, None if versao == VERSAO_IPED else versao, r["audio_id"]),
        )
        trocados += 1
    conn.commit()
    return {"versao": versao, "candidatos": len(alvo), "trocados": trocados}


def apagar_anteriores(conn: sqlite3.Connection, audios: list[int], desde: str) -> int:
    """Refazer sobrescreve: apaga as transcrições do kinsight gravadas antes de ``desde`` nos ``audios`` que ganharam
    uma nova a partir de ``desde``. Ficam o original da fonte (``iped``), a versão em uso (a nova pode não ter sido
    adotada, por suspeita de texto inventado) e as versões de uma avaliação às cegas."""
    n = 0
    for i in range(0, len(audios), 900):
        lote = audios[i : i + 900]
        n += conn.execute(
            f"""
            DELETE FROM transcricoes WHERE audio_id IN ({",".join("?" * len(lote))}) AND versao != ? AND criado_em < ?
              AND versao != 'manual' AND versao NOT LIKE 'manual:%'
              AND versao != (SELECT coalesce(a.transcricao_versao, ?) FROM audios a WHERE a.id = transcricoes.audio_id)
              AND EXISTS (SELECT 1 FROM transcricoes n WHERE n.audio_id = transcricoes.audio_id AND n.criado_em >= ?)
              AND NOT EXISTS (SELECT 1 FROM avaliacoes_transcricao v WHERE v.audio_id = transcricoes.audio_id
                                AND transcricoes.versao IN (v.versao_1, v.versao_2))""",
            [*lote, VERSAO_IPED, desde, VERSAO_IPED, desde],
        ).rowcount
    conn.commit()
    return n


def situacao(conn: sqlite3.Connection) -> dict:
    return {
        "audios": conn.execute("SELECT count(*) FROM audios WHERE tipo = 'audio'").fetchone()[0],
        "com_arquivo": conn.execute(
            f"SELECT count(*) FROM audios WHERE tipo = 'audio' AND {tem_arquivo_sql('audios', 'audios')}"
        ).fetchone()[0],
        "versoes": [
            dict(r)
            for r in conn.execute(
                "SELECT versao, count(*) AS audios, sum(suspeita IS NOT NULL) AS suspeitas, "
                "sum(coalesce(texto, '') = '') AS vazias, max(criado_em) AS atualizado_em "
                "FROM transcricoes WHERE versao != 'iped' GROUP BY versao ORDER BY versao"
            )
        ],
        "em_uso": {
            (k or VERSAO_IPED): n
            for k, n in conn.execute(
                "SELECT transcricao_versao, count(*) FROM audios WHERE tipo = 'audio' GROUP BY transcricao_versao"
            )
        },
    }
