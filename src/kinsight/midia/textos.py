"""OCR de imagens e texto de documentos."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

from kinsight.midia import motores, protecao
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


def _ler_texto(
    anexo: sqlite3.Row,
    tipo_ext: str,
    idiomas: str,
    paralelo: bool,
    max_paginas_ocr: int,
    senhas_conhecidas: tuple[str, ...] = (),
) -> Registro:
    """Imagem ou documento (CPU). Roda em thread: não toca no banco (``senhas_conhecidas`` é só dados, lidos antes
    da thread começar — nenhuma consulta é feita aqui; quem grava o resultado decide o que fazer com a senha)."""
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
            senha_usada = None
            if protecao.detectar(caminho) == "pdf":  # pikepdf, nunca a mensagem (em inglês) do poppler
                senha_usada = protecao.tentar_lista(caminho, "pdf", senhas_conhecidas)
                if senha_usada is None:  # protegido e nenhuma senha do catálogo abriu: não há texto a extrair
                    return Registro(tipo_ext, versao, "protegido", dados={"formato": "pdf"} | sonda.publico(), **base)
            lido = motores.texto_pdf(
                caminho, idiomas, max_paginas_ocr=max_paginas_ocr, threads_unica=paralelo, senha=senha_usada
            )
            base["parametros"] |= {
                "layout": True,
                "ocr_paginas_sem_texto": motores.versao_tesseract(),
                "dpi": motores.PDF_DPI,
            }
            if senha_usada:  # quem grava o resultado tira isto do "dados" antes de ir para o banco (midia.protecao)
                lido.dados = (lido.dados or {}) | {"senha_usada": senha_usada}
        elif sonda.tipo == "imagem":
            if sonda.miniatura:
                return Registro(tipo_ext, versao, "miniatura", dados=sonda.publico(), **base)
            lido = motores.ocr(caminho, sonda, idiomas, threads_unica=paralelo)
            lido.dados |= {"conteudo": "imagem"} if tipo_ext != "ocr" else {}
        else:
            # Office (Word/Excel/PowerPoint) e outros não reconhecidos pelo conteúdo: ainda sem leitor de texto
            # próprio (só PDF tem), mas dá para saber se está protegido por senha (midia.protecao).
            formato = protecao.detectar(caminho)
            if formato:
                dados = sonda.publico() | {"formato": formato}
                senha_usada = protecao.tentar_lista(caminho, formato, senhas_conhecidas)
                if senha_usada:
                    dados["senha_usada"] = senha_usada
                return Registro(tipo_ext, versao, "protegido", dados=dados, **base)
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


def _registrar_protecao(conn: sqlite3.Connection, a: sqlite3.Row, reg: Registro, usuario: str | None) -> None:
    """Põe o resultado de ``_ler_texto`` no catálogo de senhas e no estado por conteúdo (midia.protecao), e tira a
    senha, se houver, de ``reg.dados`` antes de ``reg`` ir para ``extracoes`` (a senha em claro só fica em
    ``senhas``, nunca solta num JSON de extração). PDF com uma senha do catálogo que abriu de verdade sai daqui
    com status "ok"/"vazia" (o texto já foi lido), não "protegido" — por isso a senha em ``reg.dados`` é o sinal
    de que há algo a registrar, não o status."""
    from kinsight.midia.arquivos import chave_do_arquivo

    senha = (reg.dados or {}).pop("senha_usada", None)
    if reg.status != "protegido" and senha is None:
        return
    chave = chave_do_arquivo(reg.arquivo_sha256, a["id"])
    formato = (reg.dados or {}).get("formato", "pdf")
    if senha:
        senha_id = protecao.registrar_senha(conn, senha, "reuso", usuario)
        protecao.marcar_aberto(conn, chave, formato, senha_id)
        if reg.status == "protegido" and reg.dados is not None:
            # Office/zip: sem leitor de texto, o status fica "protegido" mesmo já aberto (midia.protecao diz que
            # está "aberto"); sinaliza aqui, sem a senha, para a interface não pedir senha de novo (TextoMidia.tsx).
            reg.dados["aberto"] = True
    elif protecao.senhas_conhecidas(conn):  # catálogo não vazio e nenhuma senha dele abriu: tentativa de verdade
        protecao.marcar_sem_sucesso(conn, chave, formato)
    else:
        protecao.marcar_protegido(conn, chave, formato)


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
            senhas = tuple(protecao.senhas_conhecidas(conn))  # relido a cada lote: pode ter crescido no caminho
            lidos = list(
                ex.map(
                    lambda at, senhas=senhas: _ler_texto(at[0], at[1], idiomas, workers > 1, max_paginas_ocr, senhas),
                    a_ler,
                )
            )
            for (a, t), reg in zip(a_ler, lidos, strict=True):
                st.contar(reg)
                if reg.status == "sem_arquivo":  # nada a gravar: o arquivo não veio na extração
                    continue
                _registrar_protecao(conn, a, reg, usuario)  # antes de gravar: tira a senha de reg.dados
                gravar(conn, a["id"], reg, usuario)
                tocados.add(a["audio_id"])
                if reg.status in ("ok", "vazia", "miniatura", "ilegivel", "protegido"):
                    heranca[t].registrar(reg.arquivo_sha256, a["id"])
            for a, t in adiados:
                reg = heranca[t].copia(a["sha256"].lower(), a["id"]) or _ler_texto(
                    a, t, idiomas, False, max_paginas_ocr, senhas
                )
                st.contar(reg)
                if reg.status != "sem_arquivo":
                    _registrar_protecao(conn, a, reg, usuario)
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
