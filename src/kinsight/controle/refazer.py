"""Zerar o que as tarefas sabem refazer: transcrições, texto das mídias, índices, sugestões da IA e cópias de vídeo.

Vale o mesmo de ``produtos`` (instantâneo, desfazer, auditoria, backup nas grandes). O critério do que sai: uma
tarefa refaz. O que veio com a fonte, o que o analista escreveu ou decidiu e os registros de uso ficam.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from kinsight.controle import Operacao, anexar
from kinsight.controle.acervo import _Alvo, _op, _pendencia, _resultado
from kinsight.db import caminho_do_banco
from kinsight.midia.registro import TIPOS_EXTRACAO, busca_calculada

# Versões de transcrição que não vêm de motor: a da fonte e as do analista.
_DE_MOTOR = "transcricoes.versao NOT IN ('iped', 'manual') AND transcricoes.versao NOT LIKE 'manual:%'"
# As duas versões comparadas numa avaliação às cegas ficam, senão a avaliação perde o sentido.
_EM_AVALIACAO = (
    "EXISTS (SELECT 1 FROM avaliacoes_transcricao v WHERE v.audio_id = transcricoes.audio_id"
    " AND transcricoes.versao IN (v.versao_1, v.versao_2))"
)


def _escopo(conversa_id: int | None) -> str:
    return "caso" if conversa_id is None else f"conversa:{conversa_id}"


def _onde(conversa_id: int | None) -> str:
    return "de todo o caso" if conversa_id is None else f"da conversa #{conversa_id}"


def _itens(conversa_id: int | None, coluna: str = "audio_id") -> tuple[str, tuple]:
    """Condição sobre ``coluna`` (id do item) para o caso inteiro (None) ou uma conversa."""
    if conversa_id is None:
        return "1=1", ()
    return f"{coluna} IN (SELECT id FROM audios WHERE conversa_id=?)", (conversa_id,)


def _contar(conn: sqlite3.Connection, tabela: str, cond: str = "1=1", p: tuple = ()) -> int:
    return conn.execute(f'SELECT count(*) FROM "{tabela}" WHERE {cond}', p).fetchone()[0]


def _esquecer_identificadores(op: Operacao, alvo: str, campo: str) -> None:
    """Antes de mexer no texto de um item: o gatilho de ``audios`` apaga ``identificadores_lidos`` fora do
    instantâneo, então a linha tem de sair por aqui para o desfazer trazê-la de volta."""
    op.apagar("identificadores_lidos", f"audio_id IN ({alvo})")
    op.apagar("identificadores", f"audio_id IN ({alvo}) AND campo=?", (campo,))


def _texto_mudou(op: Operacao, conversa_id: int | None, motivo: str) -> None:
    escopo = _escopo(conversa_id)
    _pendencia(op, "busca", "caso", f"Índice de busca desatualizado ({motivo}).")
    _pendencia(op, "analise", escopo, f"Análise por IA desatualizada ({motivo}).")
    _pendencia(op, "sintese", escopo, f"Síntese desatualizada ({motivo}).")
    _pendencia(op, "identificadores", escopo, f"Identificadores citados a reler ({motivo}).")


# ─── Transcrições ────────────────────────────────────────────────────────────


def zerar_transcricoes(conn: sqlite3.Connection, conversa_id: int | None = None, **ctx) -> dict:
    """Apaga as transcrições feitas por motor (Whisper). Onde uma delas está em uso, o áudio volta ao texto da fonte
    (ou a pendente). A da fonte, as do analista e as de avaliações às cegas ficam."""
    anexar(conn)
    cond, p = _itens(conversa_id, "transcricoes.audio_id")
    alvo = f"{_DE_MOTOR} AND NOT {_EM_AVALIACAO} AND {cond}"
    n = _contar(conn, "transcricoes", alvo, p)
    mantidas = _contar(conn, "transcricoes", f"{_DE_MOTOR} AND {_EM_AVALIACAO} AND {cond}", p)
    voltar = conn.execute(
        "SELECT a.id, f.texto, f.confianca, f.parametros, f.id AS fonte_id FROM audios a "
        "LEFT JOIN transcricoes f ON f.audio_id = a.id AND f.versao = 'iped' WHERE EXISTS "
        f"(SELECT 1 FROM transcricoes WHERE transcricoes.audio_id = a.id AND "
        f"transcricoes.versao = a.transcricao_versao AND {alvo}) ORDER BY a.id",
        p,
    ).fetchall()
    with _op(
        conn,
        "apagar",
        f"Zerou as transcrições por IA {_onde(conversa_id)} ({n})",
        alvo=_onde(conversa_id),
        estimativa=n + len(voltar),
        **ctx,
    ) as op:
        ids = _Alvo(conn, [r["id"] for r in voltar])
        _esquecer_identificadores(op, ids.sub, "transcricao")
        for r in voltar:
            status = json.loads(r["parametros"] or "{}").get("status_transcricao")
            if not status:
                status = "pendente" if r["fonte_id"] is None else ("vazia" if not r["texto"] else "sem_confianca")
            op.alterar(
                "audios",
                "id=?",
                (r["id"],),
                {
                    "transcricao": r["texto"],
                    "confianca": r["confianca"],
                    "status_transcricao": status,
                    "transcricao_versao": None,
                },
            )
        ids.fechar()
        op.apagar("transcricoes", alvo, p)
        if voltar:
            _texto_mudou(op, conversa_id, "transcrições apagadas")
    return _resultado(op, versoes=n, voltaram=len(voltar), mantidas_avaliacao=mantidas)


# ─── Texto das mídias ────────────────────────────────────────────────────────


def zerar_midia(conn: sqlite3.Connection, tipos: list[str], conversa_id: int | None = None, **ctx) -> dict:
    """Apaga o que os motores leram das mídias (``tipos`` de ``extracoes``), inclusive as falhas, e refaz o texto
    de busca dos itens com o que sobrar. As correções do analista ficam."""
    tipos = sorted(set(tipos))
    if not tipos or set(tipos) - set(TIPOS_EXTRACAO):
        raise ValueError(f"Informe os tipos a zerar: {', '.join(TIPOS_EXTRACAO)}.")
    anexar(conn)
    cond, p = _itens(conversa_id)
    marcas = ",".join("?" * len(tipos))
    alvo = (
        f"extracoes.versao != 'analista' AND extracoes.tipo IN ({marcas}) AND "
        f"extracoes.anexo_id IN (SELECT id FROM anexos WHERE {cond})"
    )
    params = (*tipos, *p)
    n = _contar(conn, "extracoes", alvo, params)
    afetados = [
        r[0]
        for r in conn.execute(
            f"SELECT DISTINCT x.audio_id FROM extracoes JOIN anexos x ON x.id = extracoes.anexo_id "
            f"WHERE {alvo} ORDER BY x.audio_id",
            params,
        )
    ]
    with _op(
        conn,
        "apagar",
        f"Zerou o texto das mídias ({', '.join(tipos)}) {_onde(conversa_id)} ({n})",
        alvo=_onde(conversa_id),
        estimativa=n + len(afetados) * 2,
        **ctx,
    ) as op:
        op.apagar("extracoes", alvo, params)
        ids = _Alvo(conn, afetados)
        # Onde só sobrou a correção do analista, ela é a versão em uso.
        op.alterar(
            "extracoes",
            f"versao='analista' AND em_uso=0 AND tipo IN ({marcas}) AND "
            f"anexo_id IN (SELECT id FROM anexos WHERE audio_id IN ({ids.sub}))",
            tuple(tipos),
            {"em_uso": 1},
        )
        textos, itens = busca_calculada(conn, afetados)
        atual = dict(conn.execute(f"SELECT id, midia FROM audios WHERE id IN ({ids.sub})").fetchall())
        mudam = _Alvo(conn, [i for i in afetados if atual.get(i) != textos.get(i)])
        _esquecer_identificadores(op, mudam.sub, "midia")
        op.apagar("midia_itens", f"audio_id IN ({ids.sub})")
        for audio_id, anexo_id, categoria, detalhe, instantes in itens:
            op.inserir(
                "midia_itens",
                {
                    "audio_id": audio_id,
                    "anexo_id": anexo_id,
                    "categoria": categoria,
                    "detalhe": detalhe,
                    "instantes": instantes,
                },
            )
        vazios = _Alvo(conn, [i for i in afetados if textos.get(i) is None])
        op.alterar("audios", f"id IN ({vazios.sub}) AND midia IS NOT NULL", (), {"midia": None})
        for audio_id in afetados:
            if textos.get(audio_id) is not None and textos[audio_id] != atual.get(audio_id):
                op.alterar("audios", "id=?", (audio_id,), {"midia": textos[audio_id]})
        for a in (ids, mudam, vazios):
            a.fechar()
        if n:
            _texto_mudou(op, conversa_id, "texto das mídias apagado")
    return _resultado(op, extracoes=n, itens=len(afetados))


# ─── Índices ─────────────────────────────────────────────────────────────────


def zerar_busca(conn: sqlite3.Connection, conversa_id: int | None = None, **ctx) -> dict:
    """Apaga o índice da busca por significado (vetores) do caso ou de uma conversa."""
    anexar(conn)
    cond, p = _itens(conversa_id)
    itens = conn.execute(f"SELECT count(DISTINCT audio_id) FROM emb_trechos WHERE {cond}", p).fetchone()[0]
    n = _contar(conn, "emb_trechos", cond, p)
    with _op(
        conn,
        "apagar",
        f"Zerou o índice de busca por significado {_onde(conversa_id)} ({itens} itens)",
        alvo=_onde(conversa_id),
        estimativa=n,
        registra_ajustes=False,
        **ctx,
    ) as op:
        op.apagar("emb_trechos", cond, p)
        # O índice em memória é reconhecido por esta marca: sem mudá-la, a busca devolveria o que saiu.
        op.alterar("meta", "chave='emb_versao'", (), {"valor": str(time.time_ns())})
        _pendencia(op, "busca", "caso", "Índice de busca apagado: rode “Indexar busca”.")
    return _resultado(op, itens=itens)


def zerar_identificadores(conn: sqlite3.Connection, conversa_id: int | None = None, **ctx) -> dict:
    """Apaga os identificadores citados (telefone, CPF, placa…). As decisões do analista sobre eles ficam."""
    anexar(conn)
    cond, p = _itens(conversa_id)
    n = _contar(conn, "identificadores", cond, p)
    with _op(
        conn,
        "apagar",
        f"Zerou os identificadores citados {_onde(conversa_id)} ({n})",
        alvo=_onde(conversa_id),
        estimativa=n,
        registra_ajustes=False,
        **ctx,
    ) as op:
        op.apagar("identificadores", cond, p)
        op.apagar("identificadores_lidos", cond, p)
        _pendencia(
            op, "identificadores", _escopo(conversa_id), "Identificadores apagados: rode “Extrair identificadores”."
        )
    return _resultado(op, itens=n)


# ─── Sugestões da IA ─────────────────────────────────────────────────────────


def zerar_identificacao(conn: sqlite3.Connection, **ctx) -> dict:
    """Apaga as sugestões de pessoas (regra e IA) ainda não decididas e o cache dos pedidos à IA."""
    anexar(conn)
    ent = "estado='sugerida' AND origem IN ('llm','regra')"
    sug = "estado='sugerido' AND origem IN ('llm','regra')"
    n = _contar(conn, "entidades", ent) + _contar(conn, "resolucoes", sug) + _contar(conn, "entidade_ids", sug)
    cache = _contar(conn, "resolucoes_ia")
    with _op(
        conn,
        "apagar",
        f"Zerou as sugestões de identificação de pessoas ({n})",
        alvo="identificação",
        estimativa=n + cache,
        registra_ajustes=False,
        **ctx,
    ) as op:
        op.apagar("entidades", ent)
        op.apagar("resolucoes", sug)
        op.apagar("entidade_ids", sug)
        # O cache devolveria as mesmas respostas na próxima rodada.
        op.apagar("resolucoes_ia", "1=1")
        _pendencia(op, "identificacao", "caso", "Sugestões apagadas: rode “Identificar pessoas”.")
    return _resultado(op, itens=n)


def zerar_rede_ia(conn: sqlite3.Connection, *, com_revisadas: bool = False, **ctx) -> dict:
    """Apaga relações e papéis que a IA descreveu na Rede; ``com_revisadas``: também os confirmados ou descartados."""
    anexar(conn)
    cond = "1=1" if com_revisadas else "estado='sugestao'"
    n = _contar(conn, "rede_relacoes", cond) + _contar(conn, "rede_papeis", cond)
    with _op(
        conn,
        "apagar",
        f"Zerou as relações e papéis da Rede pela IA ({n})",
        alvo="rede",
        estimativa=n,
        registra_ajustes=False,
        **ctx,
    ) as op:
        op.apagar("rede_relacoes", cond)
        op.apagar("rede_papeis", cond)
    return _resultado(op, itens=n)


def apagar_perguntas(conn: sqlite3.Connection, **ctx) -> dict:
    """Apaga o histórico do Pergunte à IA (a que está sendo respondida fica)."""
    anexar(conn)
    cond = "estado != 'pensando'"
    n = _contar(conn, "perguntas_ia", cond)
    with _op(
        conn,
        "apagar",
        f"Apagou as perguntas à IA ({n})",
        alvo="perguntas",
        estimativa=n,
        registra_ajustes=False,
        **ctx,
    ) as op:
        op.apagar(
            "sintese_ia",
            "chave LIKE 'pergunta|%' AND NOT EXISTS (SELECT 1 FROM perguntas_ia p WHERE p.estado = 'pensando' AND "
            "(sintese_ia.chave = 'pergunta|' || p.id OR sintese_ia.chave LIKE 'pergunta|' || p.id || '|%'))",
        )
        op.apagar("perguntas_ia", cond)
    return _resultado(op, itens=n)


def zerar_calibracao(conn: sqlite3.Connection, **ctx) -> dict:
    """Apaga os experimentos de calibração terminados e os termos do glossário só sugeridos. As amostras revisadas e
    os termos confirmados, ignorados ou escritos pelo analista ficam."""
    anexar(conn)
    exp = "estado != 'executando'"
    glo = "estado='sugerido' AND origem != 'analista'"
    n = _contar(conn, "ref_experimentos", exp) + _contar(conn, "glossario", glo)
    with _op(
        conn,
        "apagar",
        f"Zerou a calibração da IA ({n})",
        alvo="calibração",
        estimativa=n,
        registra_ajustes=False,
        **ctx,
    ) as op:
        op.apagar("ref_experimentos", exp)
        op.apagar("glossario", glo)
    return _resultado(op, itens=n)


# ─── Arquivos gerados ────────────────────────────────────────────────────────


def pasta_do_banco(conn: sqlite3.Connection) -> Path:
    caminho = caminho_do_banco(conn)
    if caminho is None:
        raise RuntimeError("Banco do caso sem arquivo.")
    return caminho.parent


def descartar_pastas(op: Operacao, pasta_caso: Path, relativo: Path, *, menos: tuple[str, ...] = ()) -> int:
    """Manda para a lixeira do caso o que há dentro de ``relativo`` (o desfazer traz de volta). Sem rastro, devolve a
    lista vazia de movimentos e quem chamou apaga depois de gravar."""
    base = pasta_caso / relativo
    if not base.is_dir():
        return 0
    destino = pasta_caso / "lixeira" / f"op-{op.id or 0}-{time.time_ns()}" / relativo
    n = 0
    for f in sorted(base.iterdir()):
        if f.name in menos:
            continue
        if op.sem_rastro:
            op.descartar_depois(f)
        else:
            op.mover(f, destino / f.name, descartar=True)
        n += 1
    return n


def zerar_videos(conn: sqlite3.Connection, **ctx) -> dict:
    """Apaga as cópias H.264 dos vídeos (e o exame deles). O original não muda; a cópia é refeita ao abrir."""
    from kinsight.midia.exibicao import PASTA_EXIBICAO

    anexar(conn)
    pasta = pasta_do_banco(conn)
    n = _contar(conn, "videos_exibicao")
    with _op(
        conn,
        "apagar",
        f"Zerou as cópias de vídeo para o navegador ({n} exame(s))",
        alvo="vídeos",
        estimativa=n,
        registra_ajustes=False,
        **ctx,
    ) as op:
        op.apagar("videos_exibicao", "1=1")
        pastas = descartar_pastas(op, pasta, PASTA_EXIBICAO)
    return _resultado(op, itens=n, pastas=pastas)


# ─── Contagens para a tela ───────────────────────────────────────────────────


def contagens(conn: sqlite3.Connection) -> dict:
    """Quanto há de cada produto (o que o botão de zerar tiraria)."""

    def n(sql: str) -> int:
        return conn.execute(sql).fetchone()[0]

    midia = dict.fromkeys(TIPOS_EXTRACAO, 0)
    for r in conn.execute("SELECT tipo, count(*) FROM extracoes WHERE versao != 'analista' GROUP BY tipo"):
        if r[0] in midia:
            midia[r[0]] = r[1]
    sug = "estado='sugerido' AND origem IN ('llm','regra')"
    pendentes = {
        "entidade_ids": "sugerido",
        "resolucoes": "sugerido",
        "voz_sugestoes": "sugerida",
        "rosto_sugestoes": "sugerida",
        "fatos": "sugerido",
        "fios": "pendente",
        "rede_relacoes": "sugestao",
        "rede_papeis": "sugestao",
        "glossario": "sugerido",
    }

    def mb(tabela: str) -> int:
        """Quanto o instantâneo ocupa para guardar os vetores (vão em hexadecimal: o dobro)."""
        return round(n(f"SELECT coalesce(sum(length(vetor)), 0) FROM {tabela}") * 2 / 1_000_000)

    return {
        "busca_mb": mb("emb_trechos"),
        "rostos_mb": mb("rostos"),
        "analise": n("SELECT count(*) FROM llm_itens"),
        "sintese": n(
            "SELECT (SELECT count(*) FROM fatos) + (SELECT count(*) FROM dossies) + (SELECT count(*) FROM fios)"
            " + (SELECT count(*) FROM temas)"
        ),
        "transcricoes": n(f"SELECT count(*) FROM transcricoes WHERE {_DE_MOTOR} AND NOT {_EM_AVALIACAO}"),
        "midia": midia,
        "busca": n("SELECT count(DISTINCT audio_id) FROM emb_trechos"),
        "identificadores": n("SELECT count(*) FROM identificadores"),
        "vozes": n("SELECT count(*) FROM voz_audios"),
        "impressoes_voz": n("SELECT count(*) FROM voz_vetores"),
        "rostos_agrupados": n("SELECT count(*) FROM rosto_membros"),
        "rostos_detectados": n("SELECT count(*) FROM rostos"),
        "rostos_marcados": n("SELECT count(*) FROM rostos WHERE marca IS NOT NULL"),
        "videos": n("SELECT count(*) FROM videos_exibicao"),
        "identificacao": n(
            "SELECT (SELECT count(*) FROM entidades WHERE estado='sugerida' AND origem IN ('llm','regra'))"
            f" + (SELECT count(*) FROM resolucoes WHERE {sug}) + (SELECT count(*) FROM entidade_ids WHERE {sug})"
        ),
        "rede": n(
            "SELECT (SELECT count(*) FROM rede_relacoes WHERE estado='sugestao')"
            " + (SELECT count(*) FROM rede_papeis WHERE estado='sugestao')"
        ),
        "rede_revisadas": n(
            "SELECT (SELECT count(*) FROM rede_relacoes WHERE estado!='sugestao')"
            " + (SELECT count(*) FROM rede_papeis WHERE estado!='sugestao')"
        ),
        "perguntas": n("SELECT count(*) FROM perguntas_ia WHERE estado != 'pensando'"),
        "calibracao": n(
            "SELECT (SELECT count(*) FROM ref_experimentos WHERE estado != 'executando')"
            " + (SELECT count(*) FROM glossario WHERE estado='sugerido' AND origem != 'analista')"
        ),
        "decisoes": {t: n(f"SELECT count(*) FROM {t} WHERE estado != '{e}'") for t, e in pendentes.items()},
    }
