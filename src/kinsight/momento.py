"""O que aconteceu no mesmo momento, em todos os aparelhos do caso.

A aba "Contexto" mostra o antes e o depois na mesma conversa; aqui o intervalo em volta de um item (ou de um
horário qualquer) atravessa todas as conversas e todas as fontes ativas: mensagens, ligações, mídias e apagados.
É o que o analista montava abrindo conversa por conversa — "recebeu o aviso às 14h02, ligou para B às 14h05,
avisou o grupo às 14h07".

Só o horário **da mensagem** serve para dizer "no mesmo minuto". O IPED, sem metadado, dá ao áudio a data do
arquivo no backup (``mtime_backup``) e os arquivos do aparelho trazem a data do arquivo (``arquivo_modificado``/
``arquivo_criado``): esses ficam fora por padrão e, se o analista pedir, voltam com o selo de horário aproximado
— para um "aconteceu junto" sem fundamento não ir parar no relatório.

Duplicatas (a mesma mensagem registrada por dois aparelhos) contam uma vez, pela principal, e a fonte deixada
fora do caso não entra (``query.ativa``/``query.principal``). Ordem determinística: horário, depois id.
"""

from __future__ import annotations

import bisect
import itertools
import math
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from kinsight.ingest.duplicatas import origem_das_fontes, sql_origem
from kinsight.query import ativa, principal

# Origem do horário que é o da própria mensagem (o resto é data de arquivo ou desconhecida).
HORARIO_DA_MENSAGEM = ("mensagem", "nome_arquivo", "metadado", "registro_apple", "data_original", "data_aparelho")

PADRAO_MIN = 15
MAXIMO_MIN = 24 * 60
LIMITE = 500


def horario_confiavel(ts_fonte: str | None) -> bool:
    return ts_fonte in HORARIO_DA_MENSAGEM


@dataclass
class Momento:
    centro_id: int | None
    centro_ts: int | None  # epoch (UTC) do centro do intervalo
    de: int | None
    ate: int | None
    centro_aproximado: bool = False
    ids: list[int] = field(default_factory=list)  # em ordem de horário
    deltas: dict[int, int] = field(default_factory=dict)  # segundos em relação ao centro
    aproximados: set[int] = field(default_factory=set)
    total: int = 0  # no intervalo, antes do teto
    resumo: dict = field(default_factory=dict)

    @property
    def cortado(self) -> bool:
        return self.total > len(self.ids)


def _resumo(conn: sqlite3.Connection, ids: list[int]) -> dict:
    if not ids:
        return {"itens": 0, "fontes": 0, "conversas": 0, "ligacoes": 0, "apagados": 0}
    marcas = ",".join("?" * len(ids))
    r = conn.execute(
        f"SELECT count(*), count(DISTINCT fonte_id), count(DISTINCT conversa_id), "
        f"coalesce(sum(tipo = 'ligacao'), 0), coalesce(sum(deleted = 1), 0) FROM audios WHERE id IN ({marcas})",
        ids,
    ).fetchone()
    return {"itens": r[0], "fontes": r[1], "conversas": r[2], "ligacoes": r[3], "apagados": r[4]}


def em_volta(
    conn: sqlite3.Connection,
    *,
    audio_id: int | None = None,
    ts: int | None = None,
    antes_min: int = PADRAO_MIN,
    depois_min: int = PADRAO_MIN,
    aproximados: bool = False,
    limite: int = LIMITE,
) -> Momento:
    """Itens de todas as fontes ativas entre ``antes_min`` minutos antes e ``depois_min`` depois do item (ou do
    instante ``ts``, em epoch UTC). Passando do ``limite``, ficam os mais próximos do centro (o total acompanha).

    O item de partida entra sempre (mesmo cópia ou de horário aproximado), para a lista ter onde se situar. Item
    sem horário não tem intervalo: volta vazio, com ``centro_ts`` nulo."""
    antes_min = max(0, min(antes_min, MAXIMO_MIN))
    depois_min = max(0, min(depois_min, MAXIMO_MIN))
    m = Momento(centro_id=audio_id, centro_ts=ts, de=None, ate=None)
    if audio_id is not None:
        r = conn.execute("SELECT ts_epoch, ts_fonte FROM audios WHERE id = ?", (audio_id,)).fetchone()
        if r is None:
            raise KeyError(audio_id)
        m.centro_ts = r["ts_epoch"]
        m.centro_aproximado = r["ts_epoch"] is not None and not horario_confiavel(r["ts_fonte"])
    if m.centro_ts is None:
        return m
    m.de, m.ate = m.centro_ts - antes_min * 60, m.centro_ts + depois_min * 60
    filtro_horario = "" if aproximados else f"AND a.ts_fonte IN ({','.join('?' * len(HORARIO_DA_MENSAGEM))})"
    params: list = [m.de, m.ate, *([] if aproximados else HORARIO_DA_MENSAGEM)]
    linhas = conn.execute(
        f"SELECT a.id, a.ts_epoch, a.ts_fonte FROM audios a WHERE a.ts_epoch BETWEEN ? AND ? "
        f"AND {ativa()} AND {principal()} {filtro_horario}",
        params,
    ).fetchall()
    achados = {r["id"]: (r["ts_epoch"], r["ts_fonte"]) for r in linhas}
    if audio_id is not None and audio_id not in achados:
        r = conn.execute("SELECT ts_epoch, ts_fonte FROM audios WHERE id = ?", (audio_id,)).fetchone()
        achados[audio_id] = (r["ts_epoch"], r["ts_fonte"])
    m.total = len(achados)
    escolhidos = sorted(achados, key=lambda i: (abs(achados[i][0] - m.centro_ts), i))[: max(limite, 1)]
    if audio_id is not None and audio_id not in escolhidos:
        escolhidos[-1] = audio_id
    m.ids = sorted(escolhidos, key=lambda i: (achados[i][0], i))
    m.deltas = {i: achados[i][0] - m.centro_ts for i in m.ids}
    m.aproximados = {i for i in m.ids if not horario_confiavel(achados[i][1])}
    m.resumo = _resumo(conn, m.ids)
    return m


# ─── Momentos fora do padrão ──────────────────────────────────────────────────
#
# Três sinais, calculados na hora (nada gravado), sempre com o item de onde partir:
#
# - **pico coordenado**: dois ou mais aparelhos (num caso de uma fonte só, conversas) com muito mais atividade que o
#   normal deles **no mesmo bloco de 10 minutos** (±1 bloco). "Normal" é a média daquele aparelho no mesmo dia da
#   semana e hora, no período em que ele tem dados; pico é ``x ≥ λ + 4√λ + 3`` e pelo menos 8 itens;
# - **silêncio coordenado**: dois ou mais aparelhos que vinham ativos (20+ itens na semana anterior) e param juntos
#   (início a menos de 2 h um do outro) por mais tempo que o normal deles (24 h ou o percentil 95 das pausas, o que
#   for maior) — troca de aparelho, de aplicativo ou de chip, ou um "some todo mundo";
# - **período com muitas apagadas**: hora em que metade ou mais dos itens de um aparelho (10+) foi apagada. A extração
#   não diz **quando** a mensagem foi apagada, só que foi: a hora é a do envio das mensagens, e a tela diz isso.
#
# Só os itens com horário da mensagem, sem mensagens de sistema, cada mensagem uma vez e só as fontes ativas.

BLOCO_S = 600
PICO_MIN = 8
SILENCIO_MIN_S = 24 * 3600
SILENCIO_JANELA_S = 2 * 3600
SILENCIO_ANTES = 20
APAGADAS_MIN = 10
LIMITE_MOMENTOS = 50
CONVERSAS_MIN = 100  # caso de uma fonte: conversas com pelo menos tantos itens entram como unidade
CONVERSAS_MAX = 40


@dataclass
class _Unidade:
    id: int
    rotulo: str
    ts: list[int] = field(default_factory=list)
    ids: list[int] = field(default_factory=list)
    apagado: list[int] = field(default_factory=list)
    conversas: list[int | None] = field(default_factory=list)  # conversa de cada item, na mesma ordem de ``ids``


def _unidades(conn: sqlite3.Connection, pacote: bool = False) -> tuple[str, list[_Unidade]]:
    fontes = conn.execute("SELECT id, rotulo FROM fontes WHERE fora_em IS NULL ORDER BY id").fetchall()
    por_fonte = len(fontes) > 1
    base = (
        f"FROM audios a WHERE a.ts_epoch IS NOT NULL AND a.tipo != 'sistema' AND {ativa()} AND {principal()} "
        f"AND a.ts_fonte IN ({','.join('?' * len(HORARIO_DA_MENSAGEM))})"
    )
    if pacote:  # Caso portátil: só os itens da tabela temporária do pacote (export/portatil/itens_pacote.py)
        base += " AND a.id IN (SELECT id FROM temp.portatil_itens)"
    if por_fonte:
        rotulos = {f["id"]: f["rotulo"] or f"Fonte {f['id']}" for f in fontes}
        origem = origem_das_fontes(conn)  # entregas da mesma conta: um lado só, senão "coordenariam" entre si
        rotulos = {k: v for k, v in rotulos.items() if origem.get(k, k) == k}
        chave = sql_origem("a.fonte_id", origem)
    else:
        rotulos = {
            r[0]: r[1] or f"Conversa {r[0]}"
            for r in conn.execute(
                f"SELECT a.conversa_id, (SELECT coalesce(c.rotulo, c.nome, c.numero, c.jid) FROM conversas c "
                f"WHERE c.id = a.conversa_id), count(*) AS n {base} AND a.conversa_id IS NOT NULL "
                f"GROUP BY a.conversa_id HAVING n >= ? ORDER BY n DESC, a.conversa_id LIMIT ?",
                (*HORARIO_DA_MENSAGEM, CONVERSAS_MIN, CONVERSAS_MAX),
            )
        }
        chave = "a.conversa_id"
    unidades = {k: _Unidade(k, v) for k, v in rotulos.items()}
    for u, ts, i, ap, cv in conn.execute(
        f"SELECT {chave}, a.ts_epoch, a.id, (a.deleted = 1 OR a.carved = 1), a.conversa_id {base} "
        f"ORDER BY a.ts_epoch, a.id",
        HORARIO_DA_MENSAGEM,
    ):
        if (x := unidades.get(u)) is not None:
            x.ts.append(ts)
            x.ids.append(i)
            x.apagado.append(1 if ap else 0)
            x.conversas.append(cv)
    return ("fonte" if por_fonte else "conversa"), [u for u in unidades.values() if u.ts]


def _ponto(u: _Unidade, ini: int, fim: int, item: int | None = None) -> tuple[int, int | None]:
    """(item, conversa) onde abrir a conversa daquela unidade no intervalo [ini, fim). Sem ``item`` de partida, é o
    primeiro item da conversa com mais itens no intervalo (empate: a de menor id) — num aparelho com dezenas de
    conversas, é onde o momento aconteceu. Com ``item``, é a conversa dele."""
    if item is not None:
        return item, u.conversas[u.ids.index(item)]
    a, b = bisect.bisect_left(u.ts, ini), bisect.bisect_left(u.ts, fim)
    n: dict[int | None, int] = defaultdict(int)
    for c in u.conversas[a:b]:
        n[c] += 1
    melhor = min(n, key=lambda c: (-n[c], c is None, c or 0))
    k = next(k for k in range(a, b) if u.conversas[k] == melhor)
    return u.ids[k], melhor


def _faixa(tz: ZoneInfo) -> Callable[[int], tuple[int, int]]:
    """Dia da semana e hora local de um instante, com cache por hora (o fuso só muda de hora em hora)."""
    cache: dict[int, tuple[int, int]] = {}

    def f(ts: int) -> tuple[int, int]:
        h = ts // 3600
        if h not in cache:
            d = datetime.fromtimestamp(h * 3600, UTC).astimezone(tz)
            cache[h] = (d.weekday(), d.hour)
        return cache[h]

    return f


def _picos(u: _Unidade, faixa) -> dict[int, tuple[int, float, float, int]]:
    """Blocos de pico da unidade: bloco → (itens, normal, intensidade, item de partida)."""
    contagem: dict[int, int] = defaultdict(int)
    primeiro: dict[int, int] = {}
    for ts, i in zip(u.ts, u.ids, strict=True):
        b = ts // BLOCO_S
        contagem[b] += 1
        primeiro.setdefault(b, i)
    b0, b1 = min(contagem), max(contagem)
    blocos_na_faixa: dict[tuple[int, int], int] = defaultdict(int)
    for h in range(b0 * BLOCO_S // 3600, b1 * BLOCO_S // 3600 + 1):
        blocos_na_faixa[faixa(h * 3600)] += 3600 // BLOCO_S
    itens_na_faixa: dict[tuple[int, int], int] = defaultdict(int)
    for b, n in contagem.items():
        itens_na_faixa[faixa(b * BLOCO_S)] += n
    out = {}
    for b, x in contagem.items():
        s = faixa(b * BLOCO_S)
        # o normal sem o próprio bloco (senão o pico puxa a média para cima)
        lam = (itens_na_faixa[s] - x) / max(blocos_na_faixa[s] - 1, 1)
        if x >= PICO_MIN and x >= lam + 4 * math.sqrt(lam) + 3:
            out[b] = (x, round(lam, 2), (x - lam) / math.sqrt(lam + 1), primeiro[b])
    return out


def _grupos(eventos: list[tuple[int, int]], folga: int) -> list[list[tuple[int, int]]]:
    """Agrupa (instante, unidade) em grupos de instantes encadeados a até ``folga`` um do outro."""
    grupos: list[list[tuple[int, int]]] = []
    for e in sorted(eventos):
        if grupos and e[0] - grupos[-1][-1][0] <= folga:
            grupos[-1].append(e)
        else:
            grupos.append([e])
    return grupos


def momentos(conn: sqlite3.Connection, tz: str, pacote: bool = False) -> dict:
    """Picos e silêncios coordenados e períodos com muitas apagadas (ver o comentário acima). ``pacote=True``: só os
    itens de ``temp.portatil_itens`` (Caso portátil, pacote do caso inteiro)."""
    unidade, unidades = _unidades(conn, pacote)
    zi = ZoneInfo(tz)
    faixa = _faixa(zi)

    def local(ts: int) -> str:
        return datetime.fromtimestamp(ts, UTC).astimezone(zi).strftime("%Y-%m-%d %H:%M:%S")

    por_id = {u.id: u for u in unidades}
    saida: list[dict] = []

    # picos
    picos = {u.id: _picos(u, faixa) for u in unidades}
    eventos = [(b, uid) for uid, p in picos.items() for b in p]
    for g in _grupos(eventos, 1):
        quem = sorted({uid for _, uid in g})
        if len(quem) < 2:
            continue
        partes = []
        for uid in quem:
            bs = [b for b, x in g if x == uid]
            itens = sum(picos[uid][b][0] for b in bs)
            normal = sum(picos[uid][b][1] for b in bs)
            item, conv = _ponto(por_id[uid], bs[0] * BLOCO_S, (bs[-1] + 1) * BLOCO_S)
            partes.append(
                {
                    "id": uid,
                    "rotulo": por_id[uid].rotulo,
                    "itens": itens,
                    "normal": round(normal, 1),
                    "horas": None,
                    "item_id": item,
                    "conversa_id": conv,
                }
            )
        b_ini, b_fim = g[0][0], g[-1][0]
        inicio = b_ini * BLOCO_S
        saida.append(
            {
                "tipo": "pico",
                "inicio_ts": inicio,
                "inicio_local": local(inicio),
                "fim_local": local((b_fim + 1) * BLOCO_S),
                "item_id": picos[g[0][1]][b_ini][3],
                "unidades": partes,
                "forca": round(sum(max(picos[uid][b][2] for b, x in g if x == uid) for uid in quem), 1),
            }
        )

    # silêncios
    inicios: list[tuple[int, int]] = []
    pausa: dict[tuple[int, int], tuple[int, int, int]] = {}
    for u in unidades:
        if len(u.ts) < SILENCIO_ANTES + 1:
            continue
        gaps = sorted(b - a for a, b in itertools.pairwise(u.ts))
        limite = max(SILENCIO_MIN_S, gaps[int(len(gaps) * 0.95)])
        for k in range(1, len(u.ts)):
            g = u.ts[k] - u.ts[k - 1]
            if g < limite:
                continue
            antes = k - bisect.bisect_left(u.ts, u.ts[k - 1] - 7 * 86400)
            if antes >= SILENCIO_ANTES:
                inicios.append((u.ts[k - 1], u.id))
                pausa[(u.ts[k - 1], u.id)] = (g, limite, u.ids[k - 1])
    for g in _grupos(inicios, SILENCIO_JANELA_S):
        quem = sorted({uid for _, uid in g})
        if len(quem) < 2:
            continue
        partes = []
        for uid in quem:
            ts, _ = next(e for e in g if e[1] == uid)
            dur, _lim, ultimo = pausa[(ts, uid)]
            item, conv = _ponto(por_id[uid], 0, 0, ultimo)  # o último item antes da pausa
            partes.append(
                {
                    "id": uid,
                    "rotulo": por_id[uid].rotulo,
                    "itens": None,
                    "normal": None,
                    "horas": round(dur / 3600, 1),
                    "item_id": item,
                    "conversa_id": conv,
                }
            )
        inicio = g[0][0]
        saida.append(
            {
                "tipo": "silencio",
                "inicio_ts": inicio,
                "inicio_local": local(inicio),
                "fim_local": local(g[-1][0]),
                "item_id": pausa[g[0]][2],
                "unidades": partes,
                "forca": round(sum(pausa[e][0] / pausa[e][1] for e in g), 1),
            }
        )

    # apagadas
    for u in unidades:
        por_hora: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0])
        for ts, i, ap in zip(u.ts, u.ids, u.apagado, strict=True):
            h = por_hora[ts // 3600]
            h[0] += 1
            h[1] += ap
            if ap and not h[2]:
                h[2] = i
        for h, (n, ap, item) in por_hora.items():
            if ap >= APAGADAS_MIN and ap * 2 >= n:
                saida.append(
                    {
                        "tipo": "apagadas",
                        "inicio_ts": h * 3600,
                        "inicio_local": local(h * 3600),
                        "fim_local": local((h + 1) * 3600),
                        "item_id": item,
                        "unidades": [
                            {
                                "id": u.id,
                                "rotulo": u.rotulo,
                                "itens": ap,
                                "normal": None,
                                "horas": None,
                                "item_id": item,
                                "conversa_id": u.conversas[u.ids.index(item)],
                            }
                        ],
                        "forca": float(ap),
                    }
                )

    out: dict[str, list[dict]] = {"pico": [], "silencio": [], "apagadas": []}
    for m in sorted(saida, key=lambda m: (-m["forca"], m["inicio_ts"], m["tipo"])):
        if len(out[m["tipo"]]) < LIMITE_MOMENTOS:
            out[m["tipo"]].append(m)
    return {"unidade": unidade, "unidades": len(unidades), **out}
