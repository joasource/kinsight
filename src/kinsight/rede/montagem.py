"""Montagem da rede do recorte, com cache enquanto o banco não muda."""

from __future__ import annotations

import os
import sqlite3
import threading
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import fields

from kinsight.query import Filtros, ativa
from kinsight.rede import disco
from kinsight.rede.base import Escolha, Identidades, escolha_contas
from kinsight.rede.camadas import (
    _agenda,
    _citacoes,
    _citou,
    _conteudo,
    _fatos,
    _google,
    _marcacoes,
    _membros,
    _nos,
    _pix,
    _repasses,
    _respostas,
)
from kinsight.rede.modelo import SQL_ITENS, _chave_conteudo, _chave_previa, _contraparte, _Ocorrencia, _Rede, _remetente

# Rede montada por recorte, reaproveitada entre cliques (cada gaveta montava tudo de novo: 0,4–1,1 s). Vale só enquanto
# o banco não muda: a chave leva a impressão dos arquivos dele (ver ``_impressao``).
MAX_CACHE = 4
_cache: OrderedDict[tuple, _Rede] = OrderedDict()
_trava = threading.Lock()  # só para olhar e mexer no cache: nunca fica presa enquanto uma rede é montada
_montando: dict[tuple, threading.Lock] = {}  # chave → quem está montando (o mesmo pedido espera; os outros não)


# Vigias: uma conexão SQLite por arquivo de banco, só para ler ``PRAGMA data_version``, que muda quando qualquer
# outra conexão (deste ou de outro processo) confirma uma gravação. Nunca abrir os arquivos do banco (caso.db, -wal,
# -shm) com open() num processo que usa o SQLite: no Linux, fechar QUALQUER descritor de um arquivo solta TODAS as
# travas fcntl que o processo tem nele. Sem a trava do -shm, o próximo processo que abre o banco (CLI, tarefa) se
# acha o primeiro, zera o -shm e o servidor morre com SIGBUS ao ler a memória mapeada (quedas de 05 e 06/10/2026).
MAX_VIGIAS = 16
_vigias: OrderedDict[str, tuple[tuple[int, int], sqlite3.Connection]] = OrderedDict()
_trava_vigias = threading.Lock()


def _versao_dados(arquivo: str, st: os.stat_result) -> int:
    """``data_version`` do banco pela vigia dele (reaberta se o arquivo foi trocado: outro inode)."""
    ident = (st.st_dev, st.st_ino)
    with _trava_vigias:
        v = _vigias.get(arquivo)
        if v is None or v[0] != ident:
            if v is not None:
                v[1].close()
            v = (ident, sqlite3.connect(arquivo, check_same_thread=False, timeout=30))
            _vigias[arquivo] = v
            while len(_vigias) > MAX_VIGIAS:
                _vigias.popitem(last=False)[1][1].close()
        _vigias.move_to_end(arquivo)
        return v[1].execute("PRAGMA data_version").fetchone()[0]


def _impressao(conn: sqlite3.Connection) -> tuple | None:
    """O estado de cada banco aberto na conexão: o arquivo (inode, tamanho, data) e a versão dos dados vista pela
    vigia dele, que sobe a cada gravação confirmada por qualquer conexão. None (sem cache) para banco em memória."""
    partes: list = []
    for x in conn.execute("PRAGMA database_list"):
        arquivo = x[2]
        if not arquivo:
            if x[1] == "main":
                return None
            continue
        try:
            st = os.stat(arquivo)
        except FileNotFoundError:
            partes += [arquivo, None]
            continue
        partes += [arquivo, (st.st_ino, st.st_mtime_ns, st.st_size), _versao_dados(arquivo, st)]
    return tuple(partes)


# Filtros que só olham o que o selo vigia. Os demais (busca, relevância, marcadores, rostos…) leem outras tabelas, e a
# rede deles vale só enquanto o banco inteiro não muda.
FILTROS_DO_SELO = frozenset(
    ("contas", "conversas", "fontes", "tipos_conversa", "tipos_item", "de", "ate", "identificadores_so_texto")
)
_PADRAO = Filtros()


def _so_o_que_o_selo_ve(f: Filtros) -> bool:
    return all(getattr(f, c.name) == getattr(_PADRAO, c.name) for c in fields(f) if c.name not in FILTROS_DO_SELO)


def _selo(conn: sqlite3.Connection) -> tuple | None:
    """``("selo", arquivo, valor)`` do caso, que só muda quando muda algo que a rede lê. None sem cache possível (banco
    em memória, transação aberta, banco anexado ou ainda sem a tabela)."""
    bancos = [x for x in conn.execute("PRAGMA database_list") if x[2]]
    if conn.in_transaction or len(bancos) != 1 or bancos[0][1] != "main":
        return None
    try:
        r = conn.execute("SELECT selo FROM main.rede_revisao WHERE id = 1").fetchone()
    except sqlite3.OperationalError:
        return None
    return ("selo", bancos[0][2], r[0].hex()) if r else None


def _marca(conn: sqlite3.Connection, f: Filtros) -> tuple | None:
    """O que precisa continuar igual para a rede deste recorte valer."""
    if conn.in_transaction:
        return None
    return (_selo(conn) if _so_o_que_o_selo_ve(f) else None) or _impressao(conn)


def _montar(
    conn: sqlite3.Connection,
    tz: str,
    f: Filtros | None,
    max_direto: int,
    juntar: Iterable[int] = (),
    contas: Mapping[int, str] | Escolha | None = None,
) -> _Rede:
    """A rede do recorte, do cache se o banco não mudou desde que foi montada. Dentro de uma transação aberta (com
    gravações ainda não confirmadas, que a impressão não vê) monta sempre de novo. ``contas``: o estado escolhido de
    cada conta (junta, separada, oculta), que vale sobre o do aparelho em ``juntar``."""
    escolha = escolha_contas(contas)
    f = f or Filtros()
    marca = _marca(conn, f)
    if marca is None:
        return _construir(conn, tz, f, max_direto, juntar, escolha)
    juntar = tuple(sorted(set(juntar)))
    chave = (marca, tz, repr(f), max_direto, juntar, escolha)
    with _trava:
        if chave in _cache:
            _cache.move_to_end(chave)
            return _cache[chave]
        montagem = _montando.setdefault(chave, threading.Lock())
    with montagem:
        with _trava:
            if chave in _cache:
                return _cache[chave]
        try:
            guardada = disco.ler(marca, chave[1:]) if marca[0] == "selo" else None
            r = guardada or _construir(conn, tz, f, max_direto, juntar, escolha)
            # algo confirmado no meio da montagem: serve este pedido, mas não é guardado com a marca de antes
            if guardada or _marca(conn, f) == marca:
                if marca[0] == "selo":
                    r.guardar = (marca, chave[1:])
                with _trava:
                    _cache[chave] = r
                    while len(_cache) > MAX_CACHE:
                        _cache.popitem(last=False)
        finally:
            with _trava:
                _montando.pop(chave, None)
        return r


def gravar_mantendo_rede(conn: sqlite3.Connection, gravar: Callable[[], None]) -> bool:
    """Faz UMA gravação que a rede não lê (a auditoria do MCP) e passa para a impressão nova as redes do cache que
    valiam logo antes dela. A trava de escrita é tomada antes de ler a impressão, para ninguém confirmar no meio; o que
    outra conexão confirmar depois muda o ``data_version`` desta, e o cache não é tocado (a rede é montada de novo,
    como sempre). Não dá para contar quanto a versão da vigia subiu: ela sobe uma vez por conferida, não por gravação.
    Devolve se reancorou."""
    arquivo = "" if conn.in_transaction else conn.execute("PRAGMA database_list").fetchone()[2]
    # redes guardadas pelo selo não dependem disto: a auditoria não muda o selo
    if not arquivo or not any(arquivo in c[0] and c[0][0] != "selo" for c in list(_cache)):
        gravar()
        return False
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = _impressao(conn)
        minha = conn.execute("PRAGMA data_version").fetchone()[0]
        gravar()
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    depois = _impressao(conn)
    if antes is None or depois is None or len(depois) != len(antes):
        return False
    # lida depois da impressão: o que foi confirmado até ela aparece aqui
    if conn.execute("PRAGMA data_version").fetchone()[0] != minha:
        return False
    with _trava:
        for chave in [c for c in _cache if c[0] == antes]:
            _cache[(depois, *chave[1:])] = _cache.pop(chave)
    return True


_separaveis: OrderedDict[tuple, list[int]] = OrderedDict()


def aparelhos_separaveis(conn: sqlite3.Connection) -> list[int]:
    """Aparelhos (fontes) cujas contas ficam em mais de um nó sem juntar: o que a tela da rede junta por padrão."""
    impressao = _marca(conn, _PADRAO)
    with _trava:
        if impressao is not None and impressao in _separaveis:
            return _separaveis[impressao]
    ident = Identidades.carregar(conn)
    r = sorted(
        f
        for f, contas in ident.contas_fonte.items()
        if len({ident.separado[c] for c in contas if c in ident.contas}) > 1
    )
    if impressao is not None:
        with _trava:
            _separaveis[impressao] = r
            while len(_separaveis) > MAX_CACHE:
                _separaveis.popitem(last=False)
    return r


def _liga_por_arquivo(it: sqlite3.Row) -> bool:
    """Se o arquivo entra em "Mesmo arquivo". Figurinha não: circula sozinha entre todos (seria uma parte grande
    dessas ligações) e não mostra vínculo. Arquivo vazio fica com ``n_ocorrencias`` 1 (não liga ninguém)."""
    return bool(it["sha256"]) and (it["n_ocorrencias"] or 0) > 1 and it["tipo"] != "figurinha"


def _encaminhados(conn: sqlite3.Connection, por_sha: dict[str, dict]) -> set[str]:
    """Os arquivos da camada que têm a marca de encaminhado em alguma conversa do caso (fora do recorte também): o
    conteúdo circulou (meme, corrente, vídeo viral) e vai para "Arquivo em circulação", não "Mesmo arquivo"."""
    shas = [s for s, locais in por_sha.items() if len(locais) > 1]
    achados: set[str] = set()
    for i in range(0, len(shas), 500):
        lote = shas[i : i + 500]
        achados.update(
            x
            for (x,) in conn.execute(
                f"SELECT DISTINCT a.sha256 FROM audios a WHERE a.sha256 IN ({','.join('?' * len(lote))}) "
                f"AND a.encaminhada = 1 AND {ativa()}",
                lote,
            )
        )
    return achados


def _passagens(candidatas: list[tuple[str | tuple[str, str], sqlite3.Row, _Ocorrencia]]) -> dict[str, list]:
    """As passagens por conteúdo. Começo e fim de texto que só um item tem não repassam nada: ficam de fora sem
    normalizar o texto inteiro; o mesmo texto bruto é normalizado uma vez só. A ordem das chaves é a do primeiro item
    de cada uma."""
    vezes = Counter(previa for previa, _, _ in candidatas)
    inteiras: dict[tuple, str] = {}
    passagens: dict[str, list[_Ocorrencia]] = defaultdict(list)
    for previa, it, ocorrencia in candidatas:
        if vezes[previa] < 2:
            continue
        if isinstance(previa, tuple):
            bruto = (it["texto"], it["encaminhada"])
            if (previa := inteiras.get(bruto)) is None:
                previa = inteiras[bruto] = _chave_conteudo(it)
        passagens[previa].append(ocorrencia)
    return passagens


def _construir(
    conn: sqlite3.Connection,
    tz: str,
    f: Filtros | None,
    max_direto: int,
    juntar: Iterable[int] = (),
    contas: Escolha = (),
) -> _Rede:
    r = _Rede(conn, juntar, contas)
    f = f or Filtros()
    where, p = f.sql(tz)
    remetente_do_item: dict[int, str] = {}
    titular_do_item: dict[int, str] = {}
    item_do_id: dict[int, sqlite3.Row] = {}
    respostas: list[tuple[int, int]] = []
    # Arquivo → local (o diálogo titular↔outro ou o grupo) → (pessoa que representa o local, itens). O mesmo
    # diálogo visto dos dois aparelhos é um local só (não liga os dois titulares por "mesmo arquivo").
    por_sha: dict[str, dict[tuple[str, ...], tuple[str, list[int]]]] = defaultdict(dict)
    candidatas: list[tuple[str | tuple, sqlite3.Row, _Ocorrencia]] = []  # passagens de um conteúdo, na ordem dos itens
    escreveu: set[tuple[str, str]] = set()

    for it in conn.execute(SQL_ITENS.format(where=where), p):
        titular = r.ident.titular_conta.get(it["conta_id"])
        if not titular:
            continue
        r.fontes[titular].add(it["fonte_id"])
        item_do_id[it["id"]] = it
        titular_do_item[it["id"]] = titular
        chave = _chave_previa(it)
        if it["ctipo"] == "grupo":
            g = f"g:{it['jid']}"
            r.nome(g, 0, it["crotulo"])
            r.nome(g, 1, it["cnome"])
            r.fontes[g].add(it["fonte_id"])
            de = _remetente(r, it, titular, None)
            r.participantes[it["conversa_id"]].add(titular)
            if de:
                r.participantes[it["conversa_id"]].add(de)
                remetente_do_item[it["id"]] = de
                r.fontes[de].add(it["fonte_id"])
                r.ver_tel(de, it["remetente"])
                r.nome(de, 2, it["nome_agenda_rem"])
                r.nome(de, 4, it["remetente_nome"])
                escreveu.add((de, g))
                if e := r.aresta(de, g, "grupo"):
                    e.somar(it, de)
                _marcacoes(r, it, de)
                if chave and it["ts_local"]:
                    recebeu = frozenset() if de == titular else frozenset((titular,))
                    candidatas.append((chave, it, _Ocorrencia(it["ts_local"], it["id"], de, recebeu, g)))
            if it["resposta_id"]:
                respostas.append((it["id"], it["resposta_id"]))
            if _liga_por_arquivo(it):
                por_sha[it["sha256"]].setdefault((g,), (g, []))[1].append(it["id"])
            continue
        outro = _contraparte(r, it)
        if not outro:
            continue
        r.fontes[outro].add(it["fonte_id"])
        r.participantes[it["conversa_id"]] |= {titular, outro}
        r.individuais.add(it["conversa_id"])
        r.ver_tel(outro, it["numero"] or it["jid"])
        r.nome(outro, 1, it["crotulo"])
        r.nome(outro, 2, it["nome_agenda"])
        r.nome(outro, 3, it["cnome"])
        de = _remetente(r, it, titular, outro)
        if de == outro:
            r.nome(outro, 4, it["remetente_nome"])
        remetente_do_item[it["id"]] = de or ""
        if e := r.aresta(titular, outro, "direta"):
            e.somar(it, de)
        if chave and de in (titular, outro) and it["ts_local"]:
            para = outro if de == titular else titular
            candidatas.append((chave, it, _Ocorrencia(it["ts_local"], it["id"], de, frozenset((para,)), para)))
        if _liga_por_arquivo(it):
            local = tuple(sorted((titular, outro)))
            por_sha[it["sha256"]].setdefault(local, (outro, []))[1].append(it["id"])

    _respostas(r, respostas, remetente_do_item, item_do_id)
    _repasses(r, _passagens(candidatas), item_do_id)
    _citacoes(r, item_do_id, remetente_do_item, titular_do_item)
    _citou(r, item_do_id, remetente_do_item, f.identificadores_so_texto)
    _fatos(r, item_do_id, titular_do_item)
    _membros(r, escreveu)
    _conteudo(r, por_sha, max_direto, item_do_id, _encaminhados(conn, por_sha))
    _pix(r)
    _agenda(r, f)
    _google(r, f)
    _nos(r)
    r.conn = None  # a rede pode ficar no cache além da conexão que a montou
    return r
