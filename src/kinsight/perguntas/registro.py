"""Pergunte à IA: registro em perguntas_ia, execução em segundo plano, leitura e apagamento."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from kinsight.db import caminho_do_banco, connect, now_iso
from kinsight.llm import uso
from kinsight.llm.provedores import ErroLLM
from kinsight.log import logger

from .base import MAX_PERGUNTA, PROMPT_VERSAO, Modo, SemMaterial, historico, material
from .execucao import Cancelada, responder
from .prompts import _RE_ITEM, _ROTULO_DIVERGENCIA
from .selecao import cabe_inteira, lotes

log = logger(__name__)


# ─── Registro ────────────────────────────────────────────────────────────────

_ATIVAS: set[int] = set()  # perguntas sendo respondidas por este processo
_TRAVA = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="kinsight-pergunta")


def _vivo(pid: int | None) -> bool:
    from kinsight.tarefas import _vivo as vivo

    return vivo(pid)


def recuperar_orfas(conn: sqlite3.Connection) -> None:
    """Pergunta "pensando" cujo processo não a responde mais (servidor reiniciado) vira falha."""
    rows = conn.execute("SELECT id, pid FROM perguntas_ia WHERE estado = 'pensando'").fetchall()
    with _TRAVA:
        orfas = [
            r["id"]
            for r in rows
            if (r["pid"] == os.getpid() and r["id"] not in _ATIVAS) or (r["pid"] != os.getpid() and not _vivo(r["pid"]))
        ]
    if orfas:
        conn.executemany(
            "UPDATE perguntas_ia SET estado = 'falhou', erro = 'Interrompida: o servidor foi reiniciado enquanto a "
            "IA respondia. Pergunte de novo.' WHERE id = ? AND estado = 'pensando'",
            [(i,) for i in orfas],
        )
        conn.commit()


def criar(
    conn: sqlite3.Connection,
    alvo: str,
    pergunta: str,
    perfil,
    *,
    autor: str | None,
    perfil_nome: str | None = None,
    varrer: bool = False,
    anterior_id: int | None = None,
    briefing: str | None = None,
) -> int:
    """Grava a pergunta ("pensando") com o modo escolhido. KeyError: alvo não existe; ValueError: pergunta inválida."""
    pergunta = " ".join(str(pergunta or "").split())
    if len(pergunta) < 3:
        raise ValueError("Escreva a pergunta.")
    if len(pergunta) > MAX_PERGUNTA:
        raise ValueError(f"A pergunta passa de {MAX_PERGUNTA} caracteres.")
    m = material(conn, alvo)
    if not m.linhas:
        raise SemMaterial("Não há itens com conteúdo para a IA ler.")
    if anterior_id is not None:
        a = conn.execute("SELECT alvo FROM perguntas_ia WHERE id = ?", (anterior_id,)).fetchone()
        if a is None or a["alvo"] != str(alvo):
            raise ValueError("A pergunta anterior não é desta conversa.")
    anteriores = historico(conn, anterior_id)
    modo: Modo = (
        "varredura" if varrer else "inteira" if cabe_inteira(m, perfil, pergunta, anteriores, briefing) else "trechos"
    )
    total = 0
    if modo == "varredura":
        n = len(lotes(m, perfil, pergunta, anteriores, briefing))
        total = n + (1 if n > 1 else 0)
    pid = conn.execute(
        "INSERT INTO perguntas_ia(alvo, pergunta, anterior_id, modo, estado, itens_total, total, pid, modelo, perfil, "
        "prompt_versao, autor, criada_em) VALUES (?,?,?,?,'pensando',?,?,?,?,?,?,?,?)",
        (
            str(alvo),
            pergunta,
            anterior_id,
            modo,
            len(m.linhas),
            total,
            os.getpid(),
            perfil.modelo,
            perfil_nome,
            PROMPT_VERSAO,
            autor,
            now_iso(),
        ),
    ).lastrowid
    conn.commit()
    with _TRAVA:
        _ATIVAS.add(pid)  # este processo responde (executar ou em_segundo_plano em seguida)
    return pid


def executar(conn: sqlite3.Connection, ia, pid: int, *, briefing: str | None = None, cfg_embeddings=None) -> None:
    """Responde e grava o estado final (pronta, falhou ou cancelada)."""
    with _TRAVA:
        _ATIVAS.add(pid)
    try:
        _executar(conn, ia, pid, briefing, cfg_embeddings)
    finally:
        with _TRAVA:
            _ATIVAS.discard(pid)


def _custo(ia, t0: float) -> tuple:
    """tokens_entrada, tokens_saida e segundos (registro das chamadas ao modelo, ``ConsultaIA``)."""
    return (
        getattr(ia, "tokens_entrada", None),
        getattr(ia, "tokens_saida", None),
        round(time.monotonic() - t0, 1),
    )


def _executar(conn: sqlite3.Connection, ia, pid: int, briefing: str | None, cfg_embeddings) -> None:
    t0 = time.monotonic()
    try:
        res = responder(conn, ia, pid, briefing=briefing, cfg_embeddings=cfg_embeddings)
    except Cancelada:
        conn.execute("UPDATE perguntas_ia SET estado = 'cancelada' WHERE id = ? AND estado = 'pensando'", (pid,))
        conn.commit()
        return
    except (ErroLLM, SemMaterial, KeyError, ValueError) as e:
        conn.rollback()
        conn.execute(
            "UPDATE perguntas_ia SET estado = 'falhou', erro = ?, chamadas = ?, tokens_entrada = ?, tokens_saida = ?, "
            "segundos = ? WHERE id = ? AND estado = 'pensando'",
            (str(e.args[0] if e.args else e)[:1000], ia.chamadas, *_custo(ia, t0), pid),
        )
        conn.commit()
        return
    except Exception as e:
        log.exception("Falha ao responder à pergunta %s", pid)
        conn.rollback()
        conn.execute(
            "UPDATE perguntas_ia SET estado = 'falhou', erro = ? WHERE id = ? AND estado = 'pensando'",
            (f"Erro inesperado: {e}"[:1000], pid),
        )
        conn.commit()
        return
    conn.execute(
        "UPDATE perguntas_ia SET estado = 'pronta', modo = ?, resposta = ?, itens_lidos = ?, refs_invalidas = ?, "
        "chamadas = ?, tokens_entrada = ?, tokens_saida = ?, segundos = ?, busca = ?, respondida_em = ? "
        "WHERE id = ? AND estado = 'pensando'",
        (
            res.resposta.pop("modo"),
            json.dumps(res.resposta, ensure_ascii=False),
            res.lidos,
            res.refs_invalidas,
            ia.chamadas,
            *_custo(ia, t0),
            res.busca,
            now_iso(),
            pid,
        ),
    )
    conn.commit()


def em_segundo_plano(
    conn_pedido: sqlite3.Connection, prov, pid: int, *, briefing: str | None = None, cfg_embeddings=None
) -> None:
    """Responde numa linha de execução própria, com conexão própria ao banco do caso; fecha o provedor no fim."""
    from kinsight.entidades.resolucao import ConsultaIA

    caminho = caminho_do_banco(conn_pedido)
    autor = (conn_pedido.execute("SELECT autor FROM perguntas_ia WHERE id = ?", (pid,)).fetchone() or [None])[0]
    prov.medidor = uso.Medidor(caminho, origem="pergunta", ref=f"pergunta|{pid}", usuario=autor)

    def rodar() -> None:
        conn = connect(caminho)
        try:
            executar(
                conn,
                ConsultaIA(conn, prov, "sintese_ia", reusar=False),
                pid,
                briefing=briefing,
                cfg_embeddings=cfg_embeddings,
            )
        finally:
            conn.close()
            prov.fechar()

    _POOL.submit(rodar)


def publica(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["resposta"] = json.loads(d["resposta"]) if d.get("resposta") else None
    d["cancelar"] = bool(d.get("cancelar"))
    d.pop("pid", None)
    return d


def obter(conn: sqlite3.Connection, pid: int) -> dict:
    recuperar_orfas(conn)
    r = conn.execute("SELECT * FROM perguntas_ia WHERE id = ?", (pid,)).fetchone()
    if r is None:
        raise KeyError("Pergunta não encontrada.")
    return publica(r)


def listar(conn: sqlite3.Connection, alvo: str, *, so_prontas: bool = False) -> list[dict]:
    if not so_prontas:
        recuperar_orfas(conn)
    w = " AND estado = 'pronta'" if so_prontas else ""
    return [publica(r) for r in conn.execute(f"SELECT * FROM perguntas_ia WHERE alvo = ?{w} ORDER BY id", (str(alvo),))]


_CAMPOS_LEITOR = (
    "id",
    "pergunta",
    "anterior_id",
    "modo",
    "resposta",
    "itens_lidos",
    "itens_total",
    "chamadas",
    "segundos",
    "busca",
    "modelo",
    "autor",
    "criada_em",
    "respondida_em",
)


TOKENS = ("tokens_entrada", "tokens_saida")  # custo em tokens: só o admin vê (fora do leitor e do pacote)


def sem_tokens(p: dict) -> dict:
    return {k: v for k, v in p.items() if k not in TOKENS}


def para_leitor(conn: sqlite3.Connection, alvo: str | int) -> list[dict]:
    """As respostas prontas do alvo, como o leitor mostra (e o pacote leva, com a camada "perguntas"), sem os
    tokens."""
    return [{k: p[k] for k in _CAMPOS_LEITOR} for p in listar(conn, str(alvo), so_prontas=True)]


def cancelar(conn: sqlite3.Connection, pid: int) -> None:
    conn.execute(
        "UPDATE perguntas_ia SET cancelar = 1, estado = CASE WHEN modo = 'varredura' THEN estado ELSE 'cancelada' END "
        "WHERE id = ? AND estado = 'pensando'",
        (pid,),
    )
    conn.commit()


def apagar(conn: sqlite3.Connection, pid: int) -> dict:
    """Apaga a pergunta, a resposta e o registro das chamadas ao modelo; devolve o que foi apagado (auditoria)."""
    r = conn.execute("SELECT * FROM perguntas_ia WHERE id = ?", (pid,)).fetchone()
    if r is None:
        raise KeyError("Pergunta não encontrada.")
    if r["estado"] == "pensando":
        raise ValueError("A IA ainda está respondendo: cancele antes de apagar.")
    conn.execute("DELETE FROM sintese_ia WHERE chave = ? OR chave LIKE ?", (f"pergunta|{pid}", f"pergunta|{pid}|%"))
    conn.execute("DELETE FROM perguntas_ia WHERE id = ?", (pid,))
    conn.commit()
    return {
        "alvo": r["alvo"],
        "pergunta": r["pergunta"],
        "autor": r["autor"],
        "criada_em": r["criada_em"],
        "modelo": r["modelo"],
    }


def aviso_data(x: dict) -> str:
    """O aviso de ``data_conferir`` em texto ("" se o parágrafo não tem)."""
    if not (dc := x.get("data_conferir")):
        return ""
    ds = dc["datas"]
    itens = f"dos itens citados ({', '.join(dc['itens'])})" if dc["itens"] else "dos itens citados"
    verbo = "não bate com a data" if len(ds) == 1 else "não batem com as datas"
    return f"{'Data' if len(ds) == 1 else 'Datas'} {', '.join(ds)} {verbo} {itens}, confira."


def texto_para_nota(p: dict) -> str:
    """A pergunta e a resposta como texto para as notas da conversa."""
    paras = (p.get("resposta") or {}).get("paragrafos") or []
    corpo = "\n".join(
        (f"[{_ROTULO_DIVERGENCIA}] " if x.get("divergencia") else "")
        + x["texto"]
        + (
            f" (itens {', '.join('#' + str(i) for i in x['itens'])})"
            if x.get("itens") and not _RE_ITEM.search(x["texto"])
            else ""
        )
        + (f" [{a}]" if (a := aviso_data(x)) else "")
        for x in paras
    )
    data = (p.get("respondida_em") or p.get("criada_em") or "")[:10]
    cab = f"[Pergunta à IA {data} · {p.get('modelo') or ''}] {p['pergunta']}"
    return f"{cab}\n{corpo}\n(Texto gerado por IA — conferir nos itens citados.)"
