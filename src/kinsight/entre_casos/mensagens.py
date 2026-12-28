"""A mesma mensagem em dois casos, casada pelo identificador que o próprio aplicativo dá a ela (``audios.msg_uid``):
grupo em comum e conversa entre dois titulares. Lida ao vivo: os dois casos são percorridos na ordem do índice do
identificador e juntados em fluxo, sem carregar nenhum deles.

Só vale identificador global: o key_id do WhatsApp e o Message-ID do e-mail. Nos outros aplicativos o id é um número
local do aparelho, e coincidiria sem relação nenhuma.
"""

from __future__ import annotations

import heapq
import sqlite3
import unicodedata
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import groupby
from operator import itemgetter

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.casos import CasoErro, ConfigCaso
from kinsight.entre_casos import auditoria, elegiveis, visuais
from kinsight.entre_casos.consulta import _mesma_extracao
from kinsight.entre_casos.elegiveis import Situacao
from kinsight.export.markdown.formato import hora_local
from kinsight.ingest.sobreposicao import chave_telefone
from kinsight.ingest.ufdr import telefone_do_id
from kinsight.mcp.formato import trecho
from kinsight.query import ativa, principal

AVISO = (
    "Observação do material: mensagens com o mesmo identificador nos dois casos, conferidas pela hora. Diferença entre "
    "os lados (apagada, texto, mídia, transcrição) pede conferência: pode vir da extração ou do processamento de cada "
    "caso, não só de quem usou o aparelho."
)
DIFERENCAS = ("apagada", "sem_texto", "texto", "midia", "transcricao")
QUALQUER = "qualquer"
FILTROS = (*DIFERENCAS, QUALQUER)
# Os dois aparelhos guardam a hora da mesma mensagem com segundos de diferença (quem envia grava a sua; quem recebe,
# a do servidor). 5 minutos cobrem relógio adiantado e envio em sinal ruim sem aceitar um id curto que se repete.
TOLERANCIA_WHATSAPP_S = 300
# O Message-ID é único por norma; a folga de um dia só separa o programa que o repete (a hora pode ser a do cabeçalho
# de um lado e a da entrega na caixa do outro).
TOLERANCIA_EMAIL_S = 86_400
LIMITE_MAXIMO = 500
TRECHO = 300

_MIDIA = (
    f"({tem_arquivo_sql('a', 'audios')} OR EXISTS (SELECT 1 FROM anexos x WHERE x.audio_id = a.id AND "
    f"x.tipo != 'link' AND {tem_arquivo_sql('x', 'anexos')}))"
)
# msg_uid, id, conversa, hora, app, apagada, texto, transcrição, remetente, grupo, jid, mídia
_SQL = (
    "SELECT a.msg_uid, a.id, a.conversa_id, a.ts_epoch, a.app, a.deleted, a.texto, a.transcricao, a.remetente, "
    f"coalesce(c.tipo = 'grupo' OR c.jid LIKE '%@g.us', 0), c.jid, {_MIDIA} "
    "FROM audios a INDEXED BY ix_audios_uid LEFT JOIN conversas c ON c.id = a.conversa_id "
    f"WHERE a.msg_uid > '' AND a.app IN ('whatsapp', 'email') AND a.tipo != 'sistema' AND {ativa()} AND {principal()} "
    # id local que o kinsight dá ao e-mail do Gmail sem Message-ID
    "AND a.msg_uid NOT LIKE 'gmail:%' ORDER BY a.msg_uid"
)


class Par:
    """Uma mensagem casada, sem o texto (só o que ordena, agrupa e filtra)."""

    __slots__ = ("conversa_a", "conversa_b", "diferencas", "email", "grupo", "item_a", "item_b", "ts", "ts_b")

    def __init__(self, a: tuple, b: tuple, diferencas: tuple[str, ...]):
        self.item_a, self.item_b = a[1], b[1]
        self.conversa_a, self.conversa_b = a[2], b[2]
        self.ts, self.ts_b = a[3] if a[3] is not None else b[3], b[3]
        self.email, self.grupo = a[4] == "email", bool(a[9] or b[9])
        self.diferencas = diferencas

    @property
    def ordem(self) -> tuple:
        return (self.ts is None, self.ts or 0, self.item_a, self.item_b)


@lru_cache(maxsize=4096)
def _fone(ident: str | None) -> str | None:
    return chave_telefone(telefone_do_id(ident))


def _confere(a: tuple, b: tuple) -> bool:
    if a[4] != b[4]:
        return False
    if a[4] == "email":
        return a[3] is None or b[3] is None or abs(a[3] - b[3]) <= TOLERANCIA_EMAIL_S
    if a[3] is None or b[3] is None or abs(a[3] - b[3]) > TOLERANCIA_WHATSAPP_S:
        return False
    if (a[9] or b[9]) and a[10] != b[10]:
        return False
    fa, fb = _fone(a[8]), _fone(b[8])
    return not fa or not fb or fa == fb


def _normal(texto: str | None) -> str:
    return unicodedata.normalize("NFC", " ".join(texto.split())) if texto else ""


def _diferencas(a: tuple, b: tuple) -> tuple[str, ...]:
    ta, tb = a[6], b[6]
    if ta != tb:
        ta, tb = _normal(ta), _normal(tb)
    saida = []
    if bool(a[5]) != bool(b[5]):
        saida.append("apagada")
    if bool(ta and ta.strip()) != bool(tb and tb.strip()):
        saida.append("sem_texto")
    elif ta != tb:
        saida.append("texto")
    if a[11] != b[11]:
        saida.append("midia")
    if bool(a[7] and a[7].strip()) != bool(b[7] and b[7].strip()):
        saida.append("transcricao")
    return tuple(saida)


def _grupos(conn: sqlite3.Connection) -> Iterator[tuple[str, list[tuple]]]:
    cur = conn.cursor()
    cur.row_factory = None
    for uid, linhas in groupby(cur.execute(_SQL), key=itemgetter(0)):
        yield uid, list(linhas)


def casar(conn_a: sqlite3.Connection, conn_b: sqlite3.Connection) -> Iterator[Par | None]:
    """Uma ``Par`` por identificador que está nos dois casos; ``None`` quando nenhum item dos dois lados confere.

    Vários itens com o mesmo identificador num caso (lista de transmissão, duas contas): vale o par que confere com
    a menor diferença de hora e, no empate, os menores números de item."""
    outros = _grupos(conn_b)
    b = next(outros, None)
    for uid, de_a in _grupos(conn_a):
        # str do Python e ordem BINARY do SQLite coincidem (UTF-8 preserva a ordem dos pontos de código)
        while b is not None and b[0] < uid:
            b = next(outros, None)
        if b is None:
            return
        if b[0] != uid:
            continue
        melhor = None
        for x in de_a:
            for y in b[1]:
                if _confere(x, y):
                    ordem = (abs((x[3] or 0) - (y[3] or 0)), x[1], y[1])
                    if melhor is None or ordem < melhor[0]:
                        melhor = (ordem, x, y)
        yield Par(melhor[1], melhor[2], _diferencas(melhor[1], melhor[2])) if melhor else None


def _passa(p: Par, diferenca: str | None, conversa_a: int | None, conversa_b: int | None) -> bool:
    if (conversa_a is not None and p.conversa_a != conversa_a) or (
        conversa_b is not None and p.conversa_b != conversa_b
    ):
        return False
    return diferenca is None or (bool(p.diferencas) if diferenca == QUALQUER else diferenca in p.diferencas)


def _zeradas() -> dict[str, int]:
    return dict.fromkeys(FILTROS, 0)


def _somar(totais: dict[str, int], p: Par) -> None:
    for d in p.diferencas:
        totais[d] += 1
    totais[QUALQUER] += bool(p.diferencas)


@dataclass
class Comparacao:
    casadas: int = 0
    total: int = 0  # as que passam no filtro
    descartadas: int = 0
    diferencas: dict = field(default_factory=_zeradas)
    conversas: dict = field(default_factory=dict)  # (conversa_a, conversa_b) → resumo
    pares: list = field(default_factory=list)


def comparar(
    conn_a: sqlite3.Connection,
    conn_b: sqlite3.Connection,
    *,
    diferenca: str | None = None,
    conversa_a: int | None = None,
    conversa_b: int | None = None,
    primeiros: int = 0,
) -> Comparacao:
    """Percorre os dois casos uma vez: conta, resume por conversa e guarda só os ``primeiros`` pares em ordem de
    tempo (a memória não cresce com o tamanho dos casos)."""
    r = Comparacao()

    def filtrados() -> Iterator[Par]:
        for p in casar(conn_a, conn_b):
            if p is None:
                r.descartadas += 1
                continue
            r.casadas += 1
            _somar(r.diferencas, p)
            if not _passa(p, diferenca, conversa_a, conversa_b):
                continue
            r.total += 1
            c = r.conversas.get((p.conversa_a, p.conversa_b))
            if c is None:
                tipo = "email" if p.email else "grupo" if p.grupo else "individual"
                c = r.conversas[p.conversa_a, p.conversa_b] = {
                    "tipo": tipo,
                    "mensagens": 0,
                    "primeira": None,
                    "ultima": None,
                    "diferencas": _zeradas(),
                }
            c["mensagens"] += 1
            _somar(c["diferencas"], p)
            if p.ts is not None:
                c["primeira"] = p.ts if c["primeira"] is None else min(c["primeira"], p.ts)
                c["ultima"] = p.ts if c["ultima"] is None else max(c["ultima"], p.ts)
            yield p

    if primeiros:
        r.pares = heapq.nsmallest(primeiros, filtrados(), key=lambda p: p.ordem)
    else:
        for _ in filtrados():
            pass
    return r


# ─── leitura do que aparece ──────────────────────────────────────────────────


def _conversas(conn: sqlite3.Connection, ids: list) -> dict:
    saida = {}
    validos = sorted({i for i in ids if i is not None})
    for n in range(0, len(validos), 500):
        lote = validos[n : n + 500]
        sql = f"SELECT id, coalesce(rotulo, nome, jid) FROM conversas WHERE id IN ({','.join('?' * len(lote))})"
        saida.update((r[0], r[1]) for r in conn.execute(sql, lote))
    return saida


def lados(s: Situacao, ids: list[int], n: int = TRECHO) -> dict[int, dict]:
    """O lado de um caso em cada mensagem casada: item, hora no fuso do caso, remetente, texto e fonte."""
    saida = {}
    for i in range(0, len(ids), 500):
        lote = ids[i : i + 500]
        com_miniatura = visuais.dos_itens(s.conn, lote)
        for r in s.conn.execute(
            "SELECT a.id, a.sha256, a.tipo, a.ts_utc, a.de_titular, a.remetente, a.remetente_nome, a.texto, "
            f"a.transcricao, a.deleted, {_MIDIA} AS tem_midia, a.conversa_id, "
            "coalesce(c.rotulo, c.nome, c.jid) AS conversa, f.id AS fonte_id, f.rotulo AS fonte, "
            "f.sha256 AS fonte_sha256 FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id "
            f"LEFT JOIN fontes f ON f.id = a.fonte_id WHERE a.id IN ({','.join('?' * len(lote))})",
            lote,
        ):
            saida[r["id"]] = {
                "item": r["id"],
                "sha256": r["sha256"],
                "tipo_item": r["tipo"],
                "quando": hora_local(r["ts_utc"], s.fuso),
                "conversa_id": r["conversa_id"],
                "conversa": r["conversa"],
                "remetente": "titular" if r["de_titular"] else r["remetente_nome"] or r["remetente"],
                "texto": trecho(r["texto"], n),
                "transcricao": trecho(r["transcricao"], n),
                "apagada": bool(r["deleted"]),
                "tem_midia": bool(r["tem_midia"]),
                "visuais": com_miniatura.get(r["id"], []),
                "link": f"/analise?audio={r['id']}&caso={s.caso.slug}",
                "fonte": None
                if r["fonte_id"] is None
                else {"id": r["fonte_id"], "rotulo": r["fonte"], "sha256": r["fonte_sha256"]},
            }
    return saida


def mensagens(dentro: list[Situacao], pares: list[Par], n: int = TRECHO) -> list[dict]:
    a = lados(dentro[0], [p.item_a for p in pares], n)
    b = lados(dentro[1], [p.item_b for p in pares], n)
    return [{"a": a[p.item_a], "b": b[p.item_b], "diferencas": list(p.diferencas)} for p in pares]


# ─── consulta ────────────────────────────────────────────────────────────────


@contextmanager
def _dois(inst, usuario: Mapping, caso_a: str, caso_b: str, **escolha):
    if caso_a == caso_b:
        raise ValueError("Escolha dois casos diferentes.")
    with elegiveis.participantes(inst, usuario, [caso_a, caso_b], **escolha) as (dentro, fora):
        yield sorted(dentro, key=lambda s: s.caso.slug != caso_a), fora


def _cabecalho(dentro: list[Situacao], fora: dict) -> dict:
    return {
        "aviso": AVISO,
        "comparado": len(dentro) == 2,
        "casos": [s.publico() for s in dentro],
        "fora": fora,
        "pares_mesma_extracao": _mesma_extracao(dentro),
    }


def _validar(diferenca: str | None) -> None:
    if diferenca is not None and diferenca not in FILTROS:
        raise ValueError(f"Diferença inválida: {diferenca}. Use: {', '.join(FILTROS)}.")


def _auditar(inst, usuario, dentro, resposta, acao, filtros, por_caso, extra, ip) -> None:
    """Sem os dois casos nada foi lido; com eles, cada um registra só os seus números e conversas."""
    if not resposta["comparado"]:
        return
    auditoria.registrar(
        inst,
        usuario["login"],
        acao,
        [(s.caso, por_caso[n]) for n, s in enumerate(dentro)],
        {
            "filtros": filtros,
            "total": resposta["total"],
            "por_caso": {s.caso.slug: por_caso[n] for n, s in enumerate(dentro)},
        },
        extra=extra,
        ip=ip,
    )


def resumo(
    inst: sqlite3.Connection,
    usuario: Mapping,
    caso_a: str,
    caso_b: str,
    *,
    diferenca: str | None = None,
    dispensar_autorizacao: bool = False,
    escopo: Collection[str] | None = None,
    barreira: Callable[[ConfigCaso], bool] | None = None,
    podar: Callable[[dict], None] | None = None,
    acao: str = "entre_casos_mensagens",
    extra: dict | None = None,
    ip: str | None = None,
) -> dict:
    """Quantas mensagens os dois casos têm em comum, por par de conversas, e em quantas os lados diferem."""
    _validar(diferenca)
    escolha = {"dispensar_autorizacao": dispensar_autorizacao, "escopo": escopo, "barreira": barreira}
    with _dois(inst, usuario, caso_a, caso_b, **escolha) as (dentro, fora):
        resposta = _cabecalho(dentro, fora)
        r = comparar(dentro[0].conn, dentro[1].conn, diferenca=diferenca) if resposta["comparado"] else Comparacao()
        conversas = []
        if r.conversas:
            nomes = [_conversas(s.conn, [k[n] for k in r.conversas]) for n, s in enumerate(dentro)]
            for (a, b), c in sorted(
                r.conversas.items(), key=lambda x: (-x[1]["mensagens"], x[0][0] or 0, x[0][1] or 0)
            ):
                conversas.append(
                    {"conversa_a": {"id": a, "nome": nomes[0].get(a)}, "conversa_b": {"id": b, "nome": nomes[1].get(b)}}
                    | c
                )
        resposta |= {
            "diferenca": diferenca,
            "casadas": r.casadas,
            "total": r.total,
            "descartadas": r.descartadas,
            "diferencas": r.diferencas,
            "total_conversas": len(conversas),
            "conversas": conversas,
        }
        if podar:
            podar(resposta)
        por_caso = [
            {"conversas": sorted({c[lado]["id"] for c in resposta["conversas"] if c[lado]["id"] is not None})}
            for lado in ("conversa_a", "conversa_b")
        ]
        _auditar(inst, usuario, dentro, resposta, acao, {"diferenca": diferenca}, por_caso, extra, ip)
    return resposta


def listar(
    inst: sqlite3.Connection,
    usuario: Mapping,
    caso_a: str,
    caso_b: str,
    *,
    conversa_a: int | None = None,
    conversa_b: int | None = None,
    diferenca: str | None = None,
    limite: int = 50,
    offset: int = 0,
    dispensar_autorizacao: bool = False,
    escopo: Collection[str] | None = None,
    barreira: Callable[[ConfigCaso], bool] | None = None,
    podar: Callable[[dict], None] | None = None,
    acao: str = "entre_casos_mensagens",
    extra: dict | None = None,
    ip: str | None = None,
) -> dict:
    """As mensagens casadas em ordem de tempo, lado a lado, de um par de conversas (ou de todas)."""
    _validar(diferenca)
    limite, offset = max(0, min(limite, LIMITE_MAXIMO)), max(0, offset)
    escolha = {"dispensar_autorizacao": dispensar_autorizacao, "escopo": escopo, "barreira": barreira}
    filtros = {"conversa_a": conversa_a, "conversa_b": conversa_b, "diferenca": diferenca}
    with _dois(inst, usuario, caso_a, caso_b, **escolha) as (dentro, fora):
        resposta = _cabecalho(dentro, fora)
        r, pagina = Comparacao(), []
        if resposta["comparado"]:
            r = comparar(dentro[0].conn, dentro[1].conn, primeiros=offset + limite, **filtros)
            pagina = mensagens(dentro, r.pares[offset:])
        resposta |= filtros | {"total": r.total, "limite": limite, "offset": offset, "mensagens": pagina}
        if podar:
            podar(resposta)
        por_caso = [{"itens": sorted(m[lado]["item"] for m in resposta["mensagens"])} for lado in ("a", "b")]
        _auditar(
            inst, usuario, dentro, resposta, acao, filtros | {"limite": limite, "offset": offset}, por_caso, extra, ip
        )
    return resposta


def exigir_comparado(resposta: dict) -> None:
    """Para quem não mostra a lista ``fora`` (a CLI): caso de fora vira erro, não "nada em comum"."""
    if not resposta["comparado"]:
        fora = [f"{c['slug']} ({m.replace('_', ' ')})" for m, lista in resposta["fora"].items() for c in lista]
        raise CasoErro(f"Não há o que comparar: fora do cruzamento {', '.join(fora)}.")
