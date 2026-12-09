"""Fila do modelo de visão com vários pedidos ao mesmo tempo (até ``max_concorrencia`` do perfil).

A visão nasceu para o Ollama (a GPU atende um pedido por vez) e chamava a IA item a item. Com um provedor remoto (cota
de centenas de milhares de tokens/min) isso usava no máximo 1/4 da cota: cada imagem esperava a resposta da anterior.
Agora só a parte lenta (sondar, ler o arquivo, ffmpeg/OCR dos quadros, chamar a IA) roda em paralelo; o banco é
tocado só na thread de quem chama (a conexão SQLite não pode ir para outra thread) e a gravação segue a ordem da
fila, então ids das extrações, herança por SHA-256 e estatísticas saem iguais às da execução de um em um."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any

from kinsight.midia.registro import Registro

# preparar(anexo), na thread de quem chama: o registro já resolvido (herança, sem arquivo: None = nada a gravar)
# ou o trabalho a fazer numa thread à parte, sem tocar no banco.
Trabalho = Callable[[], "Registro | None"]
Preparar = Callable[[Any], "Registro | Trabalho | None"]

_ADIADO = object()


def concorrencia(provedor, n: int) -> int:
    """Pedidos ao mesmo tempo: o ``max_concorrencia`` do perfil (Ollama: 1), nunca mais que a fila."""
    return max(1, min(getattr(provedor.perfil, "max_concorrencia", 1) or 1, n))


def executar(
    fila: list,
    preparar: Preparar,
    concluir: Callable[[int, Any, Registro | None], None],
    *,
    conc: int,
    chave: Callable[[Any], str | None] | None = None,
    progresso: Callable[[int, int], None] | None = None,
    cancelado: Callable[[], None] | None = None,
) -> None:
    """Roda a fila e chama ``concluir(n, anexo, registro)`` na ordem dela. Anexo com a mesma ``chave`` (SHA-256)
    de outro ainda em andamento espera a vez dele e é preparado de novo na hora de gravar: herda dele em vez de ir
    à IA uma segunda vez (e, no vídeo, de disputar a mesma pasta de quadros). Exceção de um trabalho (ex.: falta
    o ffmpeg, perfil sem chave) para a fila; cancelar não manda pedido novo, e os que estão no ar terminam."""
    total = len(fila)
    if conc <= 1:  # Ollama: exatamente como antes, um de cada vez
        for n, a in enumerate(fila):
            if cancelado:
                cancelado()
            if progresso:
                progresso(n, total)
            p = preparar(a)
            concluir(n, a, p() if callable(p) else p)
        if progresso:
            progresso(total, total)
        return

    vagas: dict[int, Any] = {}  # posição na fila → Future, registro pronto ou _ADIADO
    em_voo: dict[str, int] = {}  # chave → posição do trabalho que ainda não foi gravado
    prox = gravados = 0
    if progresso:
        progresso(0, total)
    with ThreadPoolExecutor(max_workers=conc, thread_name_prefix="kinsight-visao") as ex:
        try:
            while gravados < total:
                # Até 2× a concorrência adiantados: a fila não para entre um pedido e outro, e milhares de
                # imagens em base64 não ficam na memória de uma vez.
                while prox < total and prox - gravados < 2 * conc:
                    if cancelado:
                        cancelado()
                    a = fila[prox]
                    k = chave(a) if chave else None
                    if k is not None and k in em_voo:
                        vagas[prox] = _ADIADO
                    else:
                        p = preparar(a)
                        if callable(p):
                            vagas[prox] = ex.submit(p)
                            if k is not None:
                                em_voo[k] = prox
                        else:
                            vagas[prox] = p
                    prox += 1
                v = vagas[gravados]
                if isinstance(v, Future) and not v.done():
                    wait([v], timeout=1.0, return_when=FIRST_COMPLETED)
                    if cancelado:
                        cancelado()
                    continue
                a = fila[gravados]
                if isinstance(v, Future):
                    reg = v.result()
                elif v is _ADIADO:  # o anterior com o mesmo SHA já foi gravado: em geral herda; se falhou, vai aqui
                    p = preparar(a)
                    reg = p() if callable(p) else p
                else:
                    reg = v
                concluir(gravados, a, reg)
                k = chave(a) if chave else None
                if k is not None and em_voo.get(k) == gravados:
                    del em_voo[k]
                del vagas[gravados]
                gravados += 1
                if progresso:
                    progresso(gravados, total)
        except BaseException:
            for v in vagas.values():
                if isinstance(v, Future):
                    v.cancel()
            raise
