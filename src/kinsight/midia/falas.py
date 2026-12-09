"""Fala dos vídeos (Whisper)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from contextlib import ExitStack

from kinsight.midia import motores
from kinsight.midia.registro import (
    Estatisticas,
    Heranca,
    Registro,
    _falha,
    _sha,
    atualizar_busca,
    feitos,
    gravar,
)
from kinsight.midia.textos import _ler_texto


def videos_pendentes(conn: sqlite3.Connection, anexos: list[sqlite3.Row], refazer: bool = False) -> list[sqlite3.Row]:
    ja = set() if refazer else feitos(conn, "fala")
    return [a for a in anexos if a["tipo"] == "video" and a["id"] not in ja]


def extrair_falas(
    conn: sqlite3.Connection,
    tr,
    anexos: list[sqlite3.Row],
    *,
    refazer: bool = False,
    idiomas: str = "por+eng",
    usuario: str | None = None,
    progresso: Callable[[int, int], None] | None = None,
    cancelado: Callable[[], None] | None = None,
) -> Estatisticas:
    """Fala dos vídeos com o Whisper (``tr``: Transcritor ou simulado). Vídeo que é só uma imagem (miniatura
    ou quadro único) é tratado como imagem: miniatura fica marcada, quadro legível passa pelo OCR."""
    st = Estatisticas()
    fila = videos_pendentes(conn, anexos, refazer)
    heranca = Heranca(conn, "fala", refazer=refazer)
    for n, a in enumerate(fila):
        if cancelado:
            cancelado()
        if progresso:
            progresso(n, len(fila))
        versao = tr.versao if tr is not None else "whisper"
        origem = a["origem"]
        h = heranca.copia(a["sha256"].lower() if a["sha256"] else None, a["id"])
        if h is not None:
            reg = h
        elif not origem or not origem.disponivel():
            reg = Registro("fala", versao, "sem_arquivo")
        else:
            sha = sonda = None
            pilha = ExitStack()  # a cópia temporária (arquivo dentro de zip) some ao fim do item
            try:
                caminho = str(pilha.enter_context(origem.caminho_real()))
                sha = _sha(a)
                sonda = motores.sondar(caminho)
                if sonda.tipo == "imagem":
                    if sonda.miniatura:
                        reg = Registro("fala", versao, "miniatura", dados=sonda.publico(), arquivo_sha256=sha)
                    else:  # quadro único: o texto dele vai como OCR
                        reg = Registro(
                            "fala",
                            versao,
                            "nao_suportado",
                            dados=sonda.publico() | {"quadro_unico": True},
                            arquivo_sha256=sha,
                        )
                        lido = _ler_texto(a, "ocr", motores.idiomas_ocr(idiomas), False, 0)
                        gravar(conn, a["id"], lido, usuario)
                elif sonda.tipo != "video":
                    reg = Registro("fala", versao, "nao_suportado", dados=sonda.publico(), arquivo_sha256=sha)
                elif not sonda.tem_audio:
                    reg = Registro(
                        "fala",
                        versao,
                        "vazia",
                        dados=sonda.publico() | {"sem_trilha_de_audio": True},
                        arquivo_sha256=sha,
                    )
                else:
                    r = tr.transcrever(caminho)
                    dados = sonda.publico() | {"segmentos": r.segmentos, "idioma": r.idioma}
                    if r.suspeita:
                        dados["suspeita"] = r.suspeita
                    if getattr(r, "aviso", None):
                        dados["aviso"] = r.aviso
                    reg = Registro(
                        "fala",
                        tr.versao,
                        "ok" if r.texto else "vazia",
                        r.texto or None,
                        r.confianca,
                        dados,
                        tr.parametros,
                        sha,
                        r.duracao_proc,
                    )
                    st.segundos_video += sonda.duracao or 0
            except Exception as e:
                reg = _falha("Anexo %s: falha na fala do vídeo", "fala", versao, a, sonda, sha, e)
            finally:
                pilha.close()
        st.contar(reg)
        if reg.status != "sem_arquivo":
            gravar(conn, a["id"], reg, usuario)
            if reg.herdado_de is None and reg.status in ("ok", "vazia", "miniatura", "ilegivel"):
                heranca.registrar(reg.arquivo_sha256, a["id"])
            atualizar_busca(conn, [a["audio_id"]])
        # Commit a cada item: fala de vídeo (ffmpeg + Whisper) é lenta e não pode segurar o trava de escrita do caso.
        conn.commit()
    conn.commit()
    if progresso:
        progresso(len(fila), len(fila))
    return st


def _fala_do_anexo(conn: sqlite3.Connection, anexo_id: int, sonda: motores.Sonda) -> tuple[str, dict]:
    """A fala em uso (a do analista, se corrigida) e de onde veio."""
    return _texto_da_fala(_fala_em_uso(conn, anexo_id), sonda)


def _fala_em_uso(conn: sqlite3.Connection, anexo_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT versao, status, texto, dados FROM extracoes WHERE anexo_id = ? AND tipo = 'fala' AND em_uso = 1",
        (anexo_id,),
    ).fetchone()


def _texto_da_fala(e: sqlite3.Row | None, sonda: motores.Sonda) -> tuple[str, dict]:
    """Sem banco: a análise de vídeo lê a fala antes e monta o texto na thread que chama a IA."""
    if not sonda.tem_audio:
        return "(vídeo sem trilha de áudio)", {"situacao": "sem_audio"}
    if e is None:
        return "(fala ainda não transcrita)", {"situacao": "nao_transcrita"}
    if e["status"] != "ok" or not (e["texto"] or "").strip():
        return "(nenhuma fala detectada)", {"situacao": "sem_fala", "versao": e["versao"]}
    d = json.loads(e["dados"] or "{}") or {}
    aviso = f" [aviso da transcrição: {d['suspeita']}]" if d.get("suspeita") else ""
    return e["texto"].strip() + aviso, {"situacao": "ok", "versao": e["versao"]}
