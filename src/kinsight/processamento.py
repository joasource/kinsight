"""Central de processamento: a situação de cada etapa do caso (feito, pendente, desatualizado) e as tarefas que
completam o que falta.

Etapas, na ordem em que dependem umas das outras:

1. **transcricao** dos áudios (Whisper; o texto novo passa a ser usado; o original da fonte fica guardado);
2. o texto das mídias, em três etapas independentes: **texto_imagens** (2a, OCR), **texto_documentos** (2b, PDF) e
   **fala_videos** (2c, Whisper nos vídeos). Cada uma tem a sua situação, o seu botão e o seu refazer; o passo
   ``texto`` do ``processar_itens`` as atende com ``tipos`` (veja ``itens_da_etapa``). ``midia`` ainda é aceita como
   atalho para as três;
3. **descricao** das imagens e vídeos pela IA de visão (opcional, lenta);
4. **classificacao** (triagem por IA): pendentes = itens com texto ainda não classificados; desatualizados = o
   texto mudou depois da classificação (impressão gravada em ``llm_itens.texto_hash``, v17);
5. **busca** por significado; 6. **vozes**; 7. **rostos**; 8. **identificadores** citados (regras, sem IA; também
   rodam sozinhos no fim da importação e das tarefas que mudam o texto em uso). Cada uma é uma tarefa própria;
9. **sintese**: dossiês das conversas com itens relevantes (desatualizado = o material mudou).

As tarefas das etapas 1 a 4 (com 2a a 2c) usam a operação ``processar_itens`` com os itens que faltam (o mesmo menu
Processar das telas); a classificação de itens avulsos leva as mensagens anteriores da conversa como contexto. As
etapas 5 a 8 viram as operações próprias (``tarefas_das_etapas``), na ordem rostos, vozes, identificadores e busca:
as duas últimas leem o texto que as etapas 1 a 3 produzem, e as tarefas do caso rodam uma de cada vez, na ordem da
fila.

**Refazer** (``itens_da_etapa(..., refazer=True)``): todos os itens elegíveis da etapa, não só os que faltam; o
resultado novo sobrescreve o anterior. Refazer a classificação é uma análise completa sem reaproveitar respostas.

**Por fonte**: com mais de uma fonte ativa, a situação traz também cada fonte (``por_fonte``), e ``fontes`` restringe
a situação e as tarefas aos itens das fontes escolhidas (cada conversa é de uma fonte só). Nas vozes, a fonte limita
só o cálculo das impressões: o agrupamento junta sempre o caso todo, porque o mesmo falante aparece em várias fontes
(idem o agrupamento dos rostos).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter, OrderedDict
from collections.abc import Callable

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.fontes_ativas import rotulos as rotulos_das_fontes
from kinsight.pipeline.conteudo import impressoes
from kinsight.query import SQL_ATIVIDADE_FORA, SQL_GMAIL_PROMOCOES, SQL_GOOGLE_FOTOS, ativa

# As duas contas mais caras da situação (impressão do texto de cada item e índice da busca) só dependem do banco: ficam
# guardadas enquanto ele não muda, com a mesma impressão que a Rede usa (arquivos + ``data_version``). Dentro de uma
# transação aberta, ou com o banco em memória, não há cache. Quem recebe o valor guardado não o altera.
_MAX_CACHE = 4
_cache: OrderedDict[tuple, object] = OrderedDict()
_trava_cache = threading.Lock()


def _guardado(conn: sqlite3.Connection, nome: str, args: tuple, calcular: Callable[[], object]):
    from kinsight.rede.montagem import _impressao

    impressao = None if conn.in_transaction else _impressao(conn)
    if impressao is None:
        return calcular()
    chave = (nome, impressao, args)
    with _trava_cache:
        if chave in _cache:
            _cache.move_to_end(chave)
            return _cache[chave]
    valor = calcular()
    with _trava_cache:
        _cache[chave] = valor
        while len(_cache) > _MAX_CACHE:
            _cache.popitem(last=False)
    return valor


ETAPAS_ITENS = {
    "transcricao": ["texto"],
    "texto_imagens": ["texto"],
    "texto_documentos": ["texto"],
    "fala_videos": ["texto"],
    "descricao": ["descricao"],
    "classificacao": ["classificar"],
}

# As três etapas do texto das mídias e o tipo de anexo de cada uma (a extração gravada vem de ``EXTRACAO_DO_ANEXO``).
ETAPAS_MIDIA = {"texto_imagens": "imagem", "texto_documentos": "documento", "fala_videos": "video"}
# ``midia`` (a etapa única de antes) continua valendo como a união das três, para links e abas antigos.
ETAPA_MIDIA_JUNTA = "midia"


def preencher_impressoes(conn: sqlite3.Connection) -> int:
    """Migração v17: grava a impressão do texto atual nas classificações já feitas, menos onde o texto mudou
    depois delas segundo as datas que o banco guarda (versão da transcrição em uso, ou texto extraído/corrigido em
    uso, criados depois da classificação). Essas ficam sem impressão e aparecem como desatualizadas."""
    mudou = {
        r[0]
        for r in conn.execute("""
        SELECT l.audio_id FROM llm_itens l JOIN audios a ON a.id = l.audio_id
        JOIN transcricoes t ON t.audio_id = a.id AND t.versao = a.transcricao_versao
        WHERE t.criado_em > l.atualizado_em
        UNION
        SELECT l.audio_id FROM llm_itens l JOIN anexos x ON x.audio_id = l.audio_id
        JOIN extracoes e ON e.anexo_id = x.id AND e.em_uso = 1 AND e.status = 'ok'
        WHERE e.criado_em > l.atualizado_em""")
    }
    ids = [r[0] for r in conn.execute("SELECT audio_id FROM llm_itens WHERE texto_hash IS NULL")]
    imp = impressoes(conn, ids)
    novos = [(imp[i][0], i) for i in ids if i in imp and i not in mudou]
    conn.executemany("UPDATE llm_itens SET texto_hash = ? WHERE audio_id = ?", novos)
    return len(novos)


def _filtro(conversas: list[int] | None, alias: str = "a") -> tuple[str, list]:
    # Itens de fontes fora do caso não entram no que falta processar (voltam a contar se a fonte voltar).
    so_ativas = ativa(f"{alias}.fonte_id")
    if not conversas:
        return f"{alias}.conversa_id IS NOT NULL AND {so_ativas}", []
    return f"{alias}.conversa_id IN ({','.join('?' * len(conversas))}) AND {so_ativas}", list(conversas)


# Cada etapa lê o banco uma vez e devolve ``resumo(fontes)``: a situação no escopo todo (``None``) ou só nos itens
# dessas fontes. Assim a Central mostra o caso e cada fonte sem repetir as consultas pesadas.
Fontes = frozenset[int] | None
Resumo = Callable[[Fontes], dict]


def _fontes_dos_itens(conn: sqlite3.Connection) -> dict[int, int]:
    return dict(conn.execute("SELECT id, fonte_id FROM audios"))


def _da(fonte_de: dict[int, int], fontes: Fontes) -> Callable[[int], bool]:
    return (lambda _i: True) if fontes is None else (lambda i: fonte_de.get(i) in fontes)


def _agrupados(itens: list, fonte_de: Callable[[object], int | None]) -> Callable[[Fontes], list]:
    """``do_escopo(fontes)``: os itens do escopo, na ordem em que vieram. A Central pede o caso e depois cada fonte:
    agrupar uma vez evita percorrer todos os itens de novo para cada uma."""
    grupos: dict[int | None, list] = {}

    def do_escopo(fontes: Fontes) -> list:
        if fontes is None:
            return itens
        if len(fontes) > 1:  # juntar os grupos mudaria a ordem
            return [x for x in itens if fonte_de(x) in fontes]
        if not grupos:
            for x in itens:
                grupos.setdefault(fonte_de(x), []).append(x)
        return grupos.get(next(iter(fontes)), [])

    return do_escopo


def _transcricao(conn: sqlite3.Connection, conversas: list[int] | None) -> Resumo:
    w, p = _filtro(conversas)
    rows = conn.execute(
        f"""
        SELECT a.id, a.fonte_id, trim(coalesce(a.transcricao, '')) != '' AS com_texto,
               NOT {tem_arquivo_sql("a", "audios")} AS sem_arquivo,
               coalesce(a.status_transcricao = 'baixa_confianca', 0) AS duvidosa,
               {tem_arquivo_sql("a", "audios")} AND trim(coalesce(a.transcricao, '')) = ''
                 AND NOT EXISTS (SELECT 1 FROM transcricoes t WHERE t.audio_id = a.id AND t.versao != 'iped') AS pend,
               a.transcricao_versao IS NULL AND EXISTS (
                 SELECT 1 FROM transcricoes t WHERE t.audio_id = a.id AND t.versao != 'iped' AND t.suspeita IS NULL
                   AND trim(coalesce(t.texto, '')) != '') AS nao_adotada,
               CASE WHEN a.transcricao_versao IS NULL THEN (
                 SELECT t.versao FROM transcricoes t WHERE t.audio_id = a.id AND t.versao != 'iped'
                   AND t.suspeita IS NULL AND trim(coalesce(t.texto, '')) != ''
                 ORDER BY t.criado_em DESC, t.versao LIMIT 1) END AS versao_nova
        FROM audios a WHERE a.tipo = 'audio' AND {w}
        ORDER BY a.ts_epoch, a.id""",
        p,
    ).fetchall()
    do_escopo = _agrupados(rows, lambda r: r["fonte_id"])

    def resumo(fontes: Fontes) -> dict:
        rs = do_escopo(fontes)
        todos = [r["id"] for r in rs if not r["sem_arquivo"]]
        pend = [r["id"] for r in rs if r["pend"]]
        # Versão que o botão "Adotar" da Central usa: a mais frequente entre as não adotadas (desempate pelo nome).
        contagem = Counter(r["versao_nova"] for r in rs if r["nao_adotada"] and r["versao_nova"])
        versao_nao_adotada = min(contagem, key=lambda v: (-contagem[v], v)) if contagem else None
        return {
            "total": len(rs),
            "com_texto": sum(r["com_texto"] for r in rs),
            "sem_arquivo": sum(r["sem_arquivo"] for r in rs),
            "duvidosas": sum(r["duvidosa"] for r in rs),
            "pendentes": len(pend),
            "elegiveis": len(todos),
            "ids": pend,
            "todos": todos,
            "nao_adotadas": sum(r["nao_adotada"] for r in rs),
            "versao_nao_adotada": versao_nao_adotada,
        }

    return resumo


def _midia(
    conn: sqlite3.Connection, conversas: list[int] | None, fonte_de: dict[int, int], google_fotos: bool = False
) -> Resumo:
    """``resumo(fontes)`` devolve ``{"texto_imagens", "texto_documentos", "fala_videos", "descricao"}`` (as quatro
    etapas vêm dos mesmos anexos, lidos uma vez).

    Unidades: ``com_arquivo`` e ``feitos`` contam **anexos** (a barra da tela é feitos/com_arquivo); ``pendentes``,
    ``falhas``, ``elegiveis``, ``ids`` e ``todos`` contam **itens** (o botão "Processar N" e o "ver itens" andam por
    item, que é o que o ``processar_itens`` recebe); ``anexos`` lista os anexos que faltam."""
    from kinsight.midia import EXTRACAO_DO_ANEXO, TIPOS_ANEXO, TIPOS_EXTRACAO, VERSAO_ANALISTA, selecionar

    linhas = selecionar(conn, TIPOS_ANEXO, conversas=conversas or None, google_fotos=google_fotos)
    fora = {r[0] for r in conn.execute(f"SELECT a.id FROM audios a WHERE NOT {ativa()}")}
    if fora:
        linhas = [r for r in linhas if r["audio_id"] not in fora]
    # Uma leitura só de ``extracoes`` (a tabela guarda textos longos de OCR e PDF: ler uma vez por tipo e por
    # situação percorria tudo outras tantas vezes). Mesmas regras de ``midia.feitos``: já tem o tipo por algum motor
    # ou pelo analista, falhas são refeitas.
    ja: dict[str, set[int]] = {t: set() for t in TIPOS_EXTRACAO}
    # Anexos em que um motor já viu que não há o que mostrar ao modelo de visão: só a miniatura da prévia (ou
    # figurinha animada, que o ffmpeg não abre) e arquivo corrompido. A descrição os pula sem gravar nada.
    sem_imagem: set[int] = set()
    # Já tentados e com falha (refeitos a cada rodada: continuam pendentes, mas a Central os mostra à parte).
    com_erro: dict[str, set[int]] = {t: set() for t in TIPOS_EXTRACAO}
    for anexo, tipo, status, versao in conn.execute("SELECT anexo_id, tipo, status, versao FROM extracoes"):
        if status in ("miniatura", "ilegivel") and versao != VERSAO_ANALISTA:
            sem_imagem.add(anexo)
        if tipo in ja:
            (com_erro if status == "erro" else ja)[tipo].add(anexo)

    do_escopo = _agrupados(linhas, lambda r: fonte_de.get(r["audio_id"]))

    def resumo(fontes: Fontes) -> dict:
        rows = do_escopo(fontes)
        com = [r for r in rows if r["origem"]]  # solto ou dentro de um zip
        out: dict[str, dict] = {}
        for etapa, tipo in ETAPAS_MIDIA.items():
            ext = EXTRACAO_DO_ANEXO[tipo]
            do_tipo = [r for r in com if r["tipo"] == tipo]
            falta = [r for r in do_tipo if r["id"] not in ja[ext]]
            pend = sorted({r["audio_id"] for r in falta})
            out[etapa] = {
                "com_arquivo": len(do_tipo),
                "feitos": len(do_tipo) - len(falta),
                "pendentes": len(pend),
                "falhas": len({r["audio_id"] for r in falta if r["id"] in com_erro[ext]}),
                "elegiveis": len({r["audio_id"] for r in do_tipo}),
                "ids": pend,
                "todos": sorted({r["audio_id"] for r in do_tipo}),
                "anexos": sorted(r["id"] for r in falta),
            }
        # Miniaturas (só a prévia do WhatsApp) e documentos não vão ao modelo de visão.
        visiveis = [
            r
            for r in com
            if r["tipo"] in ("imagem", "video") and (r["tamanho"] or 0) >= 12_000 and r["id"] not in sem_imagem
        ]
        falta_desc = [r for r in visiveis if r["id"] not in ja["descricao"]]
        pend_desc = sorted({r["audio_id"] for r in falta_desc})
        out["descricao"] = {
            "com_arquivo": sum(1 for r in com if r["tipo"] in ("imagem", "video")),
            "feitos": sum(1 for r in visiveis if r["id"] in ja["descricao"]),
            "pendentes": len(pend_desc),
            "falhas": len({r["audio_id"] for r in falta_desc if r["id"] in com_erro["descricao"]}),
            "elegiveis": len({r["audio_id"] for r in visiveis}),
            "ids": pend_desc,
            "todos": sorted({r["audio_id"] for r in visiveis}),
            "anexos": sorted(r["id"] for r in falta_desc),
        }
        return out

    return resumo


def _classificacao(
    conn: sqlite3.Connection,
    conversas: list[int] | None,
    fonte_de: dict[int, int],
    promocoes: bool = False,
    atividade: bool = False,
    google_fotos: bool = False,
    memo: dict | None = None,
) -> Resumo:
    w, p = _filtro(conversas)
    ids = [r[0] for r in conn.execute(f"SELECT a.id FROM audios a WHERE {w}", p)]
    classif = {
        r[0]: (r[1], r[2])
        for r in conn.execute(
            f"SELECT l.audio_id, l.texto_hash, l.herdado_de FROM llm_itens l JOIN audios a ON a.id = l.audio_id "
            f"WHERE {w}",
            p,
        )
    }
    imp = _guardado(
        conn,
        "impressoes",
        (tuple(conversas or ()),),
        lambda: impressoes(conn, ids, memo=memo, so_hash_de=set(classif)),
    )
    # Promoções e Social do Gmail: fora do que falta, a menos que se peça (o que já foi classificado continua contando)
    gmail_promocoes = {r[0] for r in conn.execute(f"SELECT a.id FROM audios a WHERE {w} AND {SQL_GMAIL_PROMOCOES}", p)}
    gmail_promocoes = {i for i in gmail_promocoes if imp.get(i, ("", False))[1] and i not in classif}
    # idem a navegação, o uso de app e os vídeos da Minha Atividade do Google
    sql_atividade = f"SELECT a.id FROM audios a WHERE {w} AND {SQL_ATIVIDADE_FORA}"
    atividade_fora = {r[0] for r in conn.execute(sql_atividade, p)}
    atividade_fora = {i for i in atividade_fora if imp.get(i, ("", False))[1] and i not in classif}
    fora = (set() if promocoes else gmail_promocoes) | (set() if atividade else atividade_fora)
    if not (google_fotos or conversas):
        fora |= {r[0] for r in conn.execute(f"SELECT a.id FROM audios a WHERE {w} AND {SQL_GOOGLE_FOTOS}", p)} - set(
            classif
        )
    classificaveis = [i for i in ids if imp.get(i, ("", False))[1] and i not in fora]
    nunca = not conn.execute("SELECT 1 FROM llm_itens LIMIT 1").fetchone()

    do_escopo = _agrupados(classificaveis, fonte_de.get)

    def resumo(fontes: Fontes) -> dict:
        cl = do_escopo(fontes)
        da = _da(fonte_de, fontes)
        pend = [i for i in cl if i not in classif]
        # Ocorrências que herdam o resultado (mesmo conteúdo) acompanham a de origem.
        desat = [i for i in cl if i in classif and classif[i][1] is None and classif[i][0] != imp[i][0]]
        return {
            "classificaveis": len(cl),
            "classificados": sum(1 for i in cl if i in classif),
            "pendentes": len(pend),
            "desatualizados": len(desat),
            "ids": pend + desat,
            "todos": cl,
            "nunca": nunca,
            "gmail_promocoes": sum(1 for i in gmail_promocoes if da(i)),
            "atividade_fora": sum(1 for i in atividade_fora if da(i)),
        }

    return resumo


def _sintese(conn: sqlite3.Connection, conversas: list[int] | None) -> Resumo:
    from kinsight.sintese import listar_dossies

    ds = [d for d in listar_dossies(conn) if not conversas or d["conversa_id"] in conversas]
    fontes_da_conversa: dict[int, set[int]] = {}
    if ds:
        for cid, fid in conn.execute("SELECT DISTINCT conversa_id, fonte_id FROM audios WHERE conversa_id IS NOT NULL"):
            fontes_da_conversa.setdefault(cid, set()).add(fid)

    def resumo(fontes: Fontes) -> dict:
        dd = [d for d in ds if fontes is None or fontes & fontes_da_conversa.get(d["conversa_id"], set())]
        sem = [d["conversa_id"] for d in dd if not d["gerado_em"]]
        desat = [d["conversa_id"] for d in dd if d["desatualizado"]]
        return {
            "conversas": len(dd),
            "feitos": len(dd) - len(sem),
            "pendentes": len(sem),
            "desatualizados": len(desat),
            "conversas_ids": sem + desat,
            "todas_ids": [d["conversa_id"] for d in dd],
        }

    return resumo


def _por_fonte(conn: sqlite3.Connection, sql: str) -> dict[int, tuple]:
    return {r[0]: tuple(r[1:]) for r in conn.execute(sql)}


def _vozes_por_fonte(conn: sqlite3.Connection) -> dict[int, tuple]:
    """Por fonte: (áudios com arquivo numa conversa, com impressão de voz), a conta da Central."""
    return _por_fonte(
        conn,
        "SELECT a.fonte_id, count(*), sum(EXISTS (SELECT 1 FROM voz_vetores v WHERE v.audio_id = a.id)) FROM audios a "
        f"WHERE a.tipo = 'audio' AND {tem_arquivo_sql('a', 'audios')} AND a.conversa_id IS NOT NULL GROUP BY 1",
    )


# o exame ligado deu erro (o Refazer dos rostos examina de novo só esses; os que deram certo ficam)
_ROSTO_ERRO = (
    "EXISTS (SELECT 1 FROM rosto_origens o JOIN rosto_arquivos r ON r.id = o.arquivo_id "
    "WHERE o.{col} = {alias}.id AND r.status = 'erro')"
)


def _rostos_por_fonte(conn: sqlite3.Connection, google_fotos: bool = False) -> dict[int, dict[str, list[int]]]:
    """Por fonte e tipo (imagem, video, perfil): [com arquivo, examinados, com erro], com a regra da fila."""
    from kinsight.rostos import fora_do_lote

    out: dict[int, dict[str, list[int]]] = {}
    for sql in (
        "SELECT a.fonte_id, x.tipo, count(*), sum(EXISTS (SELECT 1 FROM rosto_origens o WHERE o.anexo_id = x.id)), "
        f"sum({_ROSTO_ERRO.format(col='anexo_id', alias='x')}) "
        "FROM anexos x JOIN audios a ON a.id = x.audio_id "
        f"WHERE x.tipo IN ('imagem', 'video') AND {tem_arquivo_sql('x')} AND NOT {fora_do_lote(google_fotos)} "
        "GROUP BY 1, 2",
        "SELECT f.fonte_id, 'perfil', count(*), sum(EXISTS (SELECT 1 FROM rosto_origens o WHERE o.foto_id = f.id)), "
        f"sum({_ROSTO_ERRO.format(col='foto_id', alias='f')}) "
        "FROM fotos_perfil f WHERE f.arquivo_local IS NOT NULL GROUP BY 1",
    ):
        for fid, tipo, n, feitos, erros in conn.execute(sql):
            out.setdefault(fid, {})[tipo] = [n, feitos or 0, erros or 0]
    return out


def _busca_vozes(
    conn: sqlite3.Connection, cfg, fonte_de: dict[int, int], google_fotos: bool = False, memo: dict | None = None
) -> Resumo:
    """Busca, vozes, rostos e identificadores: no caso todo e por fonte (cada uma com a sua tarefa)."""
    from kinsight import identificadores
    from kinsight.rostos import rostos_por_qualidade
    from kinsight.rostos.instalacao import avisos as avisos_rostos
    from kinsight.semantica import situacao as sit_busca

    b = dict(
        _guardado(
            conn,
            "busca",
            (cfg.llm.embeddings.model_dump_json(),),
            lambda: sit_busca(conn, cfg.llm.embeddings, com_ids=True, memo=memo),
        )
    )
    pend_busca, idx_busca = set(b.pop("ids_pendentes")), b.pop("ids_indexaveis")
    vet = conn.execute(
        "SELECT count(*) FROM voz_vetores v JOIN audios a ON a.id = v.audio_id "
        f"WHERE {tem_arquivo_sql('a', 'audios')} AND a.conversa_id IS NOT NULL"
    ).fetchone()[0]
    vozes_f = _vozes_por_fonte(conn)
    com_arquivo = sum(n for n, _ in vozes_f.values())
    rostos_f = _rostos_por_fonte(conn, google_fotos)
    # Os totais do caso saem das contas por fonte (uma varredura só dos anexos, não uma por fonte e outra pelo caso)
    r = {"examinados": 0, "com_arquivo": 0, "por_origem": {}, "rostos": rostos_por_qualidade(conn)}
    for t in ("imagem", "video", "perfil"):
        n = sum(d[t][0] for d in rostos_f.values() if t in d)
        feitos = sum(d[t][1] for d in rostos_f.values() if t in d)
        r["por_origem"][t] = {"com_arquivo": n, "examinados": feitos, "pendentes": n - feitos}
        r["com_arquivo"] += n
        r["examinados"] += feitos
    r["pendentes"] = r["com_arquivo"] - r["examinados"]
    avisos = avisos_rostos(cfg)
    ident_f = identificadores.situacao_por_fonte(conn)
    ident = {k: sum(d[k] for d in ident_f.values()) for k in ("com_texto", "lidos", "pendentes")} | {
        "ocorrencias": identificadores.ocorrencias(conn)
    }

    idx_do_escopo = _agrupados(idx_busca, fonte_de.get)

    def resumo(fontes: Fontes) -> dict:
        if fontes is None:
            busca = b
            vozes = {"com_arquivo": com_arquivo, "feitos": vet, "pendentes": max(com_arquivo - vet, 0)}
            rostos = {
                "com_arquivo": r["com_arquivo"],
                "feitos": r["examinados"],
                "pendentes": r["pendentes"],
                "erros": sum(x[2] for d in rostos_f.values() for x in d.values()),
                "por_tipo": {t: d["pendentes"] for t, d in r["por_origem"].items()},
            }
            ids_ = ident
        else:
            idx = idx_do_escopo(fontes)
            pend = sum(1 for i in idx if i in pend_busca)
            busca = b | {"com_transcricao": len(idx), "indexados": len(idx) - pend, "pendentes": pend}
            n = sum(vozes_f.get(f, (0, 0))[0] for f in fontes)
            feitos = sum(vozes_f.get(f, (0, 0))[1] or 0 for f in fontes)
            vozes = {"com_arquivo": n, "feitos": feitos, "pendentes": max(n - feitos, 0)}
            soma = {t: [0, 0, 0] for t in ("imagem", "video", "perfil")}
            for f in fontes:
                for t, x in rostos_f.get(f, {}).items():
                    soma[t] = [a + b for a, b in zip(soma[t], x, strict=True)]
            rostos = {
                "com_arquivo": sum(n for n, _, _ in soma.values()),
                "feitos": sum(feitos for _, feitos, _ in soma.values()),
                "pendentes": sum(n - feitos for n, feitos, _ in soma.values()),
                "erros": sum(e for _, _, e in soma.values()),
                "por_tipo": {t: n - feitos for t, (n, feitos, _) in soma.items()},
            }
            ids_ = {k: sum(ident_f.get(f, {}).get(k, 0) for f in fontes) for k in ("com_texto", "lidos", "pendentes")}
            ids_["ocorrencias"] = None
        return {
            "busca": busca,
            "vozes": vozes,
            # Os rostos achados são contados no caso todo (o agrupamento junta as fontes).
            "rostos": rostos | {"rostos": sum(r["rostos"].values()), "avisos": avisos},
            "identificadores": ids_,
        }

    return resumo


_SO_PARA_LANCAR = ("ids", "todos", "anexos")


def _sem_listas(s: dict) -> dict:
    for e in ("transcricao", *ETAPAS_MIDIA, "descricao", "classificacao"):
        s[e] = {k: v for k, v in s[e].items() if k not in _SO_PARA_LANCAR}
    s["sintese"] = {k: v for k, v in s["sintese"].items() if k != "todas_ids"}
    return s


def fontes_ativas(conn: sqlite3.Connection) -> list[dict]:
    """Fontes ativas com o rótulo gravado e o nome curto da interface (o mesmo do seletor de fontes)."""
    nomes = rotulos_das_fontes(conn)
    return [
        {"id": r["id"], "rotulo": r["rotulo"]} | _nome(nomes, r["id"])
        for r in conn.execute("SELECT id, rotulo FROM fontes WHERE fora_em IS NULL ORDER BY id")
    ]


def _nome(nomes: dict[int, dict], fonte_id: int) -> dict:
    n = nomes.get(fonte_id) or {}
    return {"rotulo_curto": n.get("curto") or f"fonte #{fonte_id}", "rotulo_detalhe": n.get("detalhe")}


def situacao(
    conn: sqlite3.Connection,
    cfg,
    *,
    conversas: list[int] | None = None,
    fontes: list[int] | None = None,
    ids: bool = False,
    por_fonte: bool = True,
    promocoes: bool = False,
    atividade: bool = False,
    google_fotos: bool = False,
) -> dict:
    """Situação das etapas (no caso todo ou só nas ``conversas``; ``fontes``: só os itens delas). ``ids``:
    inclui as listas de itens (e, nas mídias, de anexos) que faltam (para lançar as tarefas; a tela recebe só as
    contagens). ``por_fonte``: com mais de uma fonte ativa (no escopo) e sem ``conversas``, inclui a situação de
    cada uma (só contagens)."""
    escolhidas = frozenset(fontes) if fontes else None
    fonte_de = _fontes_dos_itens(conn)
    memo: dict = {}  # conteúdos dos itens, montados uma vez para a classificação e para a busca
    etapas: dict[str, Resumo] = {
        "transcricao": _transcricao(conn, conversas),
        "classificacao": _classificacao(conn, conversas, fonte_de, promocoes, atividade, google_fotos, memo),
        "sintese": _sintese(conn, conversas),
    }
    midia = _midia(conn, conversas, fonte_de, google_fotos)
    extra = None if conversas else _busca_vozes(conn, cfg, fonte_de, google_fotos, memo)
    minis = None
    hashes = None
    if not conversas:  # uma varredura só para o caso e as fontes
        from kinsight import hashes_arquivos
        from kinsight.midia.arquivos import situacao_miniaturas

        minis = situacao_miniaturas(conn)
        hashes = hashes_arquivos.situacao(conn)

    def montar(f: Fontes) -> dict:
        m = midia(f)
        out = {
            "transcricao": etapas["transcricao"](f),
            **{e: m[e] for e in ETAPAS_MIDIA},
            "descricao": m["descricao"],
            "classificacao": etapas["classificacao"](f),
            "sintese": etapas["sintese"](f),
        }
        if extra:
            out |= extra(f)
        if minis:
            vazia = {"midias": 0, "prontas": 0, "com_senha": 0, "pendentes": 0}
            out["miniaturas"] = minis[0] if f is None else {k: sum(minis[1].get(i, vazia)[k] for i in f) for k in vazia}
        if hashes:
            vazia_h = hashes_arquivos._vazio_contagem()
            out["hashes"] = (
                hashes[0] if f is None else {k: sum(hashes[1].get(i, vazia_h)[k] for i in f) for k in vazia_h}
            )
        return out

    out = montar(escolhidas)
    marcas = ",".join("?" * len(escolhidas or ()))
    # para a caixa "Incluir o Google Fotos" da Central (numa conversa escolhida ele já entra)
    out["google_fotos"] = (
        0
        if conversas
        else conn.execute(
            f"SELECT count(*) FROM audios a WHERE {SQL_GOOGLE_FOTOS} AND {ativa()}"
            + (f" AND a.fonte_id IN ({marcas})" if escolhidas else ""),
            sorted(escolhidas or ()),
        ).fetchone()[0]
    )
    if extra and escolhidas is None:  # vídeos para o navegador: só no caso todo (cada conteúdo uma vez)
        from kinsight.midia import exibicao
        from kinsight.midia.protecao import situacao_protecao

        out["exibicao"] = exibicao.situacao(conn)
        out["membros"] = membros_lidos(conn)
        out["protecao"] = situacao_protecao(conn)
    if not ids:
        _sem_listas(out)
    ativas = fontes_ativas(conn) if por_fonte and not conversas else []
    ativas = [f for f in ativas if escolhidas is None or f["id"] in escolhidas]
    if len(ativas) > 1:
        out["por_fonte"] = [
            {"fonte_id": f["id"]}
            | {k: f[k] for k in ("rotulo", "rotulo_curto", "rotulo_detalhe")}
            | _sem_listas(montar(frozenset({f["id"]})))
            for f in ativas
        ]
        for f in out["por_fonte"]:
            f["sintese"].pop("conversas_ids", None)
    return out


def membros_lidos(conn: sqlite3.Connection) -> list[dict]:
    """Fontes UFDR ativas e se o banco do WhatsApp já foi lido para completar os membros dos grupos (tarefa
    ``completar_membros``; a importação desde a v28 já lê)."""
    out = []
    nomes = rotulos_das_fontes(conn)
    for f in conn.execute(
        "SELECT id, rotulo, parametros FROM fontes WHERE tipo = 'ufdr' AND fora_em IS NULL ORDER BY id"
    ):
        m = json.loads(f["parametros"] or "{}").get("membros_banco") or {}
        out.append(
            {"fonte_id": f["id"], "rotulo": f["rotulo"]}
            | _nome(nomes, f["id"])
            | {"lido_em": m.get("lido_em"), "ex_membros": m.get("ex_membros")}
        )
    return out


def conversas_das_fontes(conn: sqlite3.Connection, fontes: list[int], google_fotos: bool = True) -> list[int]:
    """``google_fotos=False``: sem a conversa do Google Fotos (a análise de uma conversa escolhida a incluiria)."""
    fora = "" if google_fotos else f" AND NOT {SQL_GOOGLE_FOTOS}"
    return [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT conversa_id FROM audios a "
            f"WHERE fonte_id IN ({','.join('?' * len(fontes))}) AND conversa_id IS NOT NULL{fora} ORDER BY 1",
            fontes,
        )
    ]


ETAPAS_PENDENTES = ("transcricao", ETAPA_MIDIA_JUNTA, *ETAPAS_MIDIA, "descricao", "classificacao")

# Etapas 5 a 8, na ordem em que entram na fila (depois do processar_itens e antes da síntese): rostos e vozes leem o
# arquivo; identificadores e busca, o texto que as etapas 1 a 3 produzem.
ETAPAS_TAREFA = ("rostos", "vozes", "identificadores", "busca")

# Limite de itens de uma tarefa ``processar_itens`` (``ParamsItens.itens``).
LOTE_ITENS = 100_000


def tarefas_das_etapas(
    conn: sqlite3.Connection,
    cfg,
    etapas: list[str],
    *,
    fontes: list[int] | None = None,
    refazer: bool = False,
    google_fotos: bool = False,
) -> list[tuple[str, dict]]:
    """(operação, parâmetros) das ``etapas`` 5 a 8 que têm o que fazer no caso todo ou nas ``fontes``, na ordem da
    fila. A conta é a mesma da Central, para o botão de N nunca pôr na fila uma tarefa vazia. ``refazer``: busca
    reindexa e vozes recalculam os vetores (dos itens das fontes); identificadores releem tudo; rostos examinam de
    novo os que deram erro (os que deram certo ficam: os rostos podem ter decisões do analista)."""
    from kinsight import identificadores
    from kinsight.semantica import PARAMETROS_MUDARAM
    from kinsight.semantica import situacao as sit_busca

    fs = sorted(set(fontes or ()))
    da = (lambda _f: True) if not fs else (lambda f: f in fs)
    base = {"fontes": fs} if fs else {}
    out: list[tuple[str, dict]] = []
    for e in ETAPAS_TAREFA:
        if e not in etapas:
            continue
        if e == "rostos":
            por = [x for f, d in _rostos_por_fonte(conn, google_fotos).items() if da(f) for x in d.values()]
            n = sum(t - feitos + (erros if refazer else 0) for t, feitos, erros in por)
            if n:
                out.append(
                    (
                        "detectar_rostos",
                        base
                        | ({"refazer": True, "so_erros": True} if refazer else {})
                        | ({"incluir_google_fotos": True} if google_fotos else {}),
                    )
                )
        elif e == "vozes":
            por = [x for f, x in _vozes_por_fonte(conn).items() if da(f)]
            if sum(t if refazer else t - (feitos or 0) for t, feitos in por):
                out.append(("agrupar_vozes", base | ({"refazer_vetores": True} if refazer else {})))
        elif e == "identificadores":
            s = identificadores.situacao(conn, fs or None)
            if s["com_texto"] if refazer else s["pendentes"]:
                out.append(("extrair_identificadores", base | ({"refazer": True} if refazer else {})))
        else:
            s = sit_busca(conn, cfg.llm.embeddings, fontes=fs or None)
            if fs and s["parametros_mudaram"]:
                raise ValueError(PARAMETROS_MUDARAM)
            if s["com_transcricao"] if refazer else (s["pendentes"] or s["parametros_mudaram"]):
                out.append(("indexar_busca", base | ({"reindexar": True} if refazer else {})))
    return out


def pendentes(
    conn: sqlite3.Connection, etapa: str, conversas: list[int] | None = None, fontes: list[int] | None = None
) -> list[int]:
    """Itens que faltam numa etapa (classificação: pendentes e desatualizados), calculando só essa etapa."""
    escolhidas = frozenset(fontes) if fontes else None
    if etapa == "transcricao":
        return _transcricao(conn, conversas)(escolhidas)["ids"]
    if etapa == ETAPA_MIDIA_JUNTA:
        m = _midia(conn, conversas, _fontes_dos_itens(conn))(escolhidas)
        return sorted({i for e in ETAPAS_MIDIA for i in m[e]["ids"]})
    if etapa in (*ETAPAS_MIDIA, "descricao"):
        return _midia(conn, conversas, _fontes_dos_itens(conn))(escolhidas)[etapa]["ids"]
    if etapa == "classificacao":
        return _classificacao(conn, conversas, _fontes_dos_itens(conn))(escolhidas)["ids"]
    raise ValueError(f"Etapa desconhecida: {etapa}")


TIPOS_DO_TEXTO = ("audio", "imagem", "documento", "video")


def _expandir_midia(etapas: list[str]) -> list[str]:
    """``midia`` (a etapa única de antes) vira as três do texto das mídias; sem repetir nenhuma."""
    return list(dict.fromkeys(x for e in etapas for x in (ETAPAS_MIDIA if e == ETAPA_MIDIA_JUNTA else (e,))))


def _tipos_do_texto(etapas: list[str], passos: list[str]) -> list[str] | None:
    """Tipos que o passo ``texto`` deve atender para as ``etapas`` pedidas; ``None`` quando atende todos (ou não há
    passo texto). Sem isto, pedir só o OCR das imagens faria o Whisper correr nos áudios e nos vídeos dos mesmos
    itens, que é justamente o que a separação das etapas evita."""
    if "texto" not in passos:
        return None
    tipos = {"audio"} if "transcricao" in etapas else set()
    tipos |= {t for e, t in ETAPAS_MIDIA.items() if e in etapas}
    return None if tipos == set(TIPOS_DO_TEXTO) else [t for t in TIPOS_DO_TEXTO if t in tipos]


def itens_da_etapa(
    conn: sqlite3.Connection,
    cfg,
    etapas: list[str],
    *,
    conversas: list[int] | None = None,
    fontes: list[int] | None = None,
    refazer: bool = False,
    promocoes: bool = False,
    atividade: bool = False,
    google_fotos: bool = False,
) -> tuple[list[int], list[str], list[str] | None]:
    """Itens que faltam nas ``etapas`` (transcricao, texto_imagens, texto_documentos, fala_videos, descricao,
    classificacao), os passos de ``processar_itens`` correspondentes, na ordem certa, e os ``tipos`` que o passo
    texto deve atender (``None``: todos). Itens que ainda vão ganhar texto entram também na classificação (o passo
    pula os que continuarem sem texto). ``fontes``: só os itens delas. ``refazer``: todos os elegíveis da etapa."""
    s = situacao(
        conn,
        cfg,
        conversas=conversas,
        fontes=fontes,
        ids=True,
        por_fonte=False,
        promocoes=promocoes,
        atividade=atividade,
        google_fotos=google_fotos,
    )
    etapas = _expandir_midia(etapas)
    itens: set[int] = set()
    passos: set[str] = set()
    for e in etapas:
        if e not in ETAPAS_ITENS:
            raise ValueError(f"Etapa desconhecida: {e}")
        itens |= set(s[e]["todos" if refazer else "ids"])
        passos |= set(ETAPAS_ITENS[e])
    ordem = ("texto", "descricao", "classificar")
    passos_ordenados = [x for x in ordem if x in passos]
    return sorted(itens), passos_ordenados, _tipos_do_texto(etapas, passos_ordenados)


def lancar_etapas(
    conn: sqlite3.Connection,
    cfg,
    etapas: list[str],
    *,
    conversa: int | None = None,
    fontes: list[int] | None = None,
    perfil: str | None = None,
    paralelo: int | None = None,
    refazer: bool = False,
    promocoes: bool = False,
    atividade: bool = False,
    google_fotos: bool = False,
) -> list[tuple[str, dict]]:
    """(operação, parâmetros) do que falta nas ``etapas`` (ou, com ``refazer``, de todos os elegíveis), na ordem da
    fila: os itens (transcrição, texto das mídias, descrição, classificação) numa tarefa "Processar itens"; a
    análise completa se a classificação for refeita; rostos, vozes, identificadores e busca, cada uma na sua
    tarefa; e a síntese por último (as tarefas do caso rodam na ordem da fila). A interface e a CLI põem na fila
    exatamente isto. Lista vazia: nada falta. ``ValueError`` nos pedidos que não valem (etapa desconhecida, busca
    por fonte com o índice a refazer, etapa de caso inteiro numa conversa)."""
    etapas = _expandir_midia(etapas)
    fs = list(fontes or [])
    das_tarefas = [e for e in etapas if e in ETAPAS_TAREFA]
    if conversa and das_tarefas:
        # Rodam no caso todo ou por fonte; numa conversa, rodariam no caso todo sem ninguém perceber.
        raise ValueError("Busca, vozes, rostos e identificadores não rodam numa conversa só.")
    conversas = [conversa] if conversa else None
    out: list[tuple[str, dict]] = []
    # Antes de pôr qualquer coisa na fila: uma recusa (busca por fonte com o índice a refazer) não deixa a
    # sequência pela metade.
    extras = tarefas_das_etapas(conn, cfg, das_tarefas, fontes=fs, refazer=refazer, google_fotos=google_fotos)
    de_itens = [
        e for e in etapas if e != "sintese" and e not in ETAPAS_TAREFA and not (refazer and e == "classificacao")
    ]
    if de_itens:
        itens, passos, tipos = itens_da_etapa(
            conn,
            cfg,
            de_itens,
            conversas=conversas,
            fontes=fs,
            refazer=refazer,
            promocoes=promocoes,
            atividade=atividade,
            google_fotos=google_fotos,
        )
        # Uma tarefa aceita até ``LOTE_ITENS`` itens: o OCR das imagens de um caso grande passa disso (o botão
        # falhava com "List should have at most 100000 items"). Vão em tarefas seguidas, na ordem dos itens.
        for i in range(0, len(itens), LOTE_ITENS):
            out.append(
                (
                    "processar_itens",
                    {
                        "itens": itens[i : i + LOTE_ITENS],
                        "passos": passos,
                        "refazer": refazer,
                        "perfil": perfil,
                        "perfil_visao": perfil,
                        "paralelo": paralelo,
                    }
                    | ({"tipos": tipos} if tipos is not None else {}),
                )
            )
    if refazer and "classificacao" in etapas:
        # Cada conversa é de uma fonte só: refazer em fontes escolhidas é a análise completa das conversas delas.
        alvo = conversas or (conversas_das_fontes(conn, fs, google_fotos) if fs else [])
        if alvo or not fs:
            out.append(
                (
                    "analise_llm",
                    {
                        "perfil": perfil,
                        "conversas": alvo,
                        "reanalisar": True,
                        "paralelo": paralelo,
                        "incluir_promocoes": promocoes,
                        "incluir_atividade": atividade,
                        "incluir_google_fotos": google_fotos,
                    },
                )
            )
    out += extras
    if "sintese" in etapas:
        si = situacao(conn, cfg, conversas=conversas, fontes=fs, ids=True, por_fonte=False)["sintese"]
        convs = si["todas_ids" if refazer else "conversas_ids"]
        if convs:
            out.append(("sintese", {"conversas": convs, "temas": False, "perfil": perfil, "refazer": refazer}))
    return out
