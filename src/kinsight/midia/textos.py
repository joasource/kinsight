"""OCR de imagens e texto de documentos."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

from kinsight.midia import motores
from kinsight.midia.registro import (
    EXTRACAO_DO_ANEXO,
    Estatisticas,
    Heranca,
    Registro,
    _falha,
    _sha,
    _versao_do_tipo,
    atualizar_busca,
    feitos,
    gravar,
)


def _ler_texto(anexo: sqlite3.Row, tipo_ext: str, idiomas: str, paralelo: bool, max_paginas_ocr: int) -> Registro:
    """Imagem ou documento (CPU). Roda em thread: não toca no banco."""
    origem = anexo["origem"]
    pilha = ExitStack()  # a cópia temporária (arquivo dentro de zip) some ao sair
    sha = sonda = None
    try:
        if not origem or not origem.disponivel():
            return Registro(tipo_ext, _versao_do_tipo(tipo_ext), "sem_arquivo")
        caminho = str(pilha.enter_context(origem.caminho_real(legivel=True)))
        sha = _sha(anexo)
        sonda = motores.sondar(caminho)
        versao = _versao_do_tipo(tipo_ext, sonda)
        base = {"arquivo_sha256": sha, "parametros": {"idiomas": idiomas}}
        if sonda.tipo == "pdf":
            lido = motores.texto_pdf(caminho, idiomas, max_paginas_ocr=max_paginas_ocr, threads_unica=paralelo)
            base["parametros"] |= {
                "layout": True,
                "ocr_paginas_sem_texto": motores.versao_tesseract(),
                "dpi": motores.PDF_DPI,
            }
        elif sonda.tipo == "imagem":
            if sonda.miniatura:
                return Registro(tipo_ext, versao, "miniatura", dados=sonda.publico(), **base)
            lido = motores.ocr(caminho, sonda, idiomas, threads_unica=paralelo)
            lido.dados |= {"conteudo": "imagem"} if tipo_ext != "ocr" else {}
        else:
            return Registro(tipo_ext, versao, "nao_suportado", dados=sonda.publico() | {"mime": anexo["mime"]}, **base)
        return Registro(
            tipo_ext,
            versao,
            "ok" if lido.texto else "vazia",
            lido.texto or None,
            lido.confianca,
            lido.dados,
            duracao_proc=lido.duracao_proc,
            **base,
        )
    except motores.FaltaPrograma:
        raise
    except Exception as e:  # arquivo corrompido, formato não suportado…
        return _falha(
            f"Anexo %s: falha ao extrair {tipo_ext}", tipo_ext, _versao_do_tipo(tipo_ext, sonda), anexo, sonda, sha, e
        )
    finally:
        pilha.close()


def extrair_textos(
    conn: sqlite3.Connection,
    anexos: list[sqlite3.Row],
    *,
    refazer: bool = False,
    idiomas: str = "por+eng",
    workers: int = 4,
    max_paginas_ocr: int = 20,
    usuario: str | None = None,
    progresso: Callable[[int, int], None] | None = None,
    cancelado: Callable[[], None] | None = None,
) -> Estatisticas:
    """OCR das imagens e texto dos documentos (em paralelo). Vídeos que são só miniatura também passam aqui."""
    st = Estatisticas()
    idiomas = motores.idiomas_ocr(idiomas)
    heranca = {t: Heranca(conn, t, refazer=refazer) for t in ("ocr", "documento")}
    ja = {t: set() if refazer else feitos(conn, t) for t in ("ocr", "documento")}
    fila = [(a, EXTRACAO_DO_ANEXO[a["tipo"]]) for a in anexos if a["tipo"] in ("imagem", "documento")]
    fila = [(a, t) for a, t in fila if a["id"] not in ja[t]]
    tocados: set[int] = set()
    workers = max(1, workers)
    total = len(fila)
    feito = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i in range(0, total, workers * 2):
            if cancelado:
                cancelado()
            lote = fila[i : i + workers * 2]
            a_ler, adiados, lendo = [], [], set()
            for a, t in lote:
                sha = a["sha256"].lower() if a["sha256"] else None
                h = heranca[t].copia(sha, a["id"])
                if h is not None:  # mesmo conteúdo já lido: não precisa abrir o arquivo de novo
                    gravar(conn, a["id"], h, usuario)
                    st.contar(h)
                    tocados.add(a["audio_id"])
                elif sha and (t, sha) in lendo:
                    adiados.append((a, t))
                else:
                    lendo.add((t, sha))
                    a_ler.append((a, t))
            lidos = list(ex.map(lambda at: _ler_texto(at[0], at[1], idiomas, workers > 1, max_paginas_ocr), a_ler))
            for (a, t), reg in zip(a_ler, lidos, strict=True):
                st.contar(reg)
                if reg.status == "sem_arquivo":  # nada a gravar: o arquivo não veio na extração
                    continue
                gravar(conn, a["id"], reg, usuario)
                tocados.add(a["audio_id"])
                if reg.status in ("ok", "vazia", "miniatura", "ilegivel"):
                    heranca[t].registrar(reg.arquivo_sha256, a["id"])
            for a, t in adiados:
                reg = heranca[t].copia(a["sha256"].lower(), a["id"]) or _ler_texto(
                    a, t, idiomas, False, max_paginas_ocr
                )
                st.contar(reg)
                if reg.status != "sem_arquivo":
                    gravar(conn, a["id"], reg, usuario)
                    tocados.add(a["audio_id"])
            feito += len(lote)
            atualizar_busca(conn, tocados)
            tocados.clear()
            conn.commit()
            if progresso:
                progresso(feito, total)
    conn.commit()
    return st
