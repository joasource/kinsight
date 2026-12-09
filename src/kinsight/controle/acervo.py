"""Ações do administrador sobre o acervo: fontes, áudios, transcrições, contas, conversas, participantes,
revisões, etiquetas e triagem.

Cada função abre uma ``Operacao`` (instantâneo + desfazer + auditoria). Operações grandes fazem antes um
backup automático do caso.db. O que ficar desatualizado (índice de busca, análise, vozes, síntese) vira
*pendência*: nada é recalculado sem o analista pedir. Arquivos de evidência em disco nunca são tocados.

Parâmetros comuns (``**ctx``): ``usuario``, ``motivo``, ``ip``, ``sem_rastro``, ``forcada``.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from kinsight.controle import LIMIAR_BACKUP, Operacao, _colunas, anexar, registrar_pendencia
from kinsight.db import now_iso
from kinsight.ingest import conteudo_vazio

# Estimativa grosseira de linhas dependentes por áudio (transcrições, vetores, análise…), para decidir o backup.
_LINHAS_POR_AUDIO = 5

# Tabelas editáveis campo a campo (edição genérica) e colunas que não se editam por ela.
EDITAVEIS = {"fontes", "evidencias", "contas", "conversas", "audios"}
_FIXAS = {"id"}
_ESPECIAIS_AUDIO = {
    "ts_local",
    "ts_utc",
    "ts_epoch",
    "conversa_id",
    "conta_id",
    "transcricao",
    "transcricao_versao",
    "n_ocorrencias",
    "sessao",
}


def _op(
    conn: sqlite3.Connection,
    tipo: str,
    descricao: str,
    *,
    estimativa: int = 0,
    alvo: str | None = None,
    sempre_backup: bool = False,
    **ctx,
) -> Operacao:
    backup = None
    if (sempre_backup or estimativa > LIMIAR_BACKUP) and not ctx.get("sem_rastro"):
        from kinsight.controle.backups import criar_backup

        backup = criar_backup(conn, "auto", usuario=ctx.get("usuario"), motivo=f"Antes de: {descricao}")["arquivo"]
    return Operacao(conn, tipo=tipo, descricao=descricao, alvo=alvo, backup=backup, **ctx)


def _pendencia(op: Operacao, tipo: str, escopo: str, descricao: str) -> None:
    if not op.sem_rastro:
        registrar_pendencia(op.conn, tipo, escopo, descricao, op.id)


def _pendencias_conversas(op: Operacao, conversas: set[int], motivo: str, *, busca: bool = False) -> None:
    for c in sorted(x for x in conversas if x is not None):
        _pendencia(op, "analise", f"conversa:{c}", f"Análise por LLM desatualizada ({motivo}).")
        _pendencia(op, "sintese", f"conversa:{c}", f"Síntese desatualizada ({motivo}).")
    if conversas:
        _pendencia(op, "vozes", "caso", f"Agrupamento de vozes desatualizado ({motivo}).")
    if busca:
        _pendencia(op, "busca", "caso", f"Índice de busca por significado desatualizado ({motivo}).")


class _Alvo:
    """Conjunto de IDs materializado numa tabela temporária (subconsultas rápidas na cascata)."""

    def __init__(
        self, conn: sqlite3.Connection, ids: list[int] | None = None, sql: str | None = None, params: tuple = ()
    ):
        self.conn, self.nome = conn, f"_alvo_{secrets.token_hex(4)}"
        conn.execute(f"CREATE TEMP TABLE {self.nome}(id INTEGER PRIMARY KEY)")
        if ids is not None:
            conn.executemany(f"INSERT OR IGNORE INTO temp.{self.nome}(id) VALUES (?)", [(i,) for i in ids])
        else:
            conn.execute(f"INSERT OR IGNORE INTO temp.{self.nome}(id) {sql}", params)

    @property
    def sub(self) -> str:
        return f"SELECT id FROM temp.{self.nome}"

    def __len__(self) -> int:
        return self.conn.execute(f"SELECT count(*) FROM temp.{self.nome}").fetchone()[0]

    def fechar(self) -> None:
        self.conn.execute(f"DROP TABLE IF EXISTS temp.{self.nome}")


def _conversas_de(conn: sqlite3.Connection, alvo: _Alvo) -> set[int]:
    return {r[0] for r in conn.execute(f"SELECT DISTINCT conversa_id FROM audios WHERE id IN ({alvo.sub})")}


def _apagar_audios(op: Operacao, alvo: _Alvo, limpar_orfaos: bool) -> dict:
    conn = op.conn
    convs = _conversas_de(conn, alvo)
    contas = {r[0] for r in conn.execute(f"SELECT DISTINCT conta_id FROM audios WHERE id IN ({alvo.sub})")}
    evids = {r[0] for r in conn.execute(f"SELECT DISTINCT evidencia_id FROM audios WHERE id IN ({alvo.sub})")}
    n = op.apagar("audios", f"id IN ({alvo.sub})")
    orfas = {"conversas": 0, "contas": 0, "evidencias": 0}
    if limpar_orfaos:

        def _orfaos(tabela: str, ids: set, livres: str) -> int:
            ids = [i for i in ids if i is not None]
            if not ids:
                return 0
            return op.apagar(tabela, f"id IN ({','.join('?' * len(ids))}) AND {livres}", tuple(ids))

        orfas["conversas"] = _orfaos(
            "conversas", convs, "id NOT IN (SELECT conversa_id FROM audios WHERE conversa_id IS NOT NULL)"
        )
        orfas["contas"] = _orfaos(
            "contas",
            contas,
            "id NOT IN (SELECT conta_id FROM audios WHERE conta_id IS NOT NULL)"
            " AND id NOT IN (SELECT conta_id FROM conversas WHERE conta_id IS NOT NULL)",
        )
        orfas["evidencias"] = _orfaos(
            "evidencias", evids, "id NOT IN (SELECT evidencia_id FROM audios WHERE evidencia_id IS NOT NULL)"
        )
    restantes = {c for c in convs if conn.execute("SELECT 1 FROM conversas WHERE id=?", (c,)).fetchone()}
    _pendencias_conversas(op, restantes, "áudios apagados pelo administrador")
    if "voz_audios" in op.resumo:  # vozes perderam áudios, mesmo que a conversa inteira tenha saído
        _pendencia(op, "vozes", "caso", "Agrupamento de vozes desatualizado (áudios apagados pelo administrador).")
    return {"audios": n, "orfas_removidas": orfas}


def _resultado(op: Operacao, **extra) -> dict:
    return {"operacao": op.id, "resumo": op.resumo, "backup": op.backup, **extra}


# ─── Áudios ──────────────────────────────────────────────────────────────────


def apagar_audios(
    conn: sqlite3.Connection,
    *,
    ids: list[int] | None = None,
    sql: str | None = None,
    params: tuple = (),
    descricao: str | None = None,
    limpar_orfaos: bool = True,
    **ctx,
) -> dict:
    """Apaga áudios (por IDs ou por uma consulta que devolve IDs) e tudo o que depende deles."""
    anexar(conn)
    estimativa = len(ids) if ids is not None else conn.execute(f"SELECT count(*) FROM ({sql})", params).fetchone()[0]
    if not estimativa:
        raise ValueError("Nenhum áudio selecionado.")
    desc = descricao or f"Apagou {estimativa} áudio(s)"
    with _op(
        conn, "apagar", desc, estimativa=estimativa * _LINHAS_POR_AUDIO, alvo=f"{estimativa} áudio(s)", **ctx
    ) as op:
        alvo = _Alvo(conn, ids, sql, params)
        r = _apagar_audios(op, alvo, limpar_orfaos)
        alvo.fechar()
    return _resultado(op, **r)


def _ts(ts_local: str, tz: str) -> dict:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            local = datetime.strptime(ts_local.strip(), fmt)
            break
        except ValueError:
            continue
    else:
        raise ValueError("Data/hora inválida: use AAAA-MM-DD HH:MM[:SS] (hora local do caso).")
    utc = local.replace(tzinfo=ZoneInfo(tz)).astimezone(UTC)
    return {
        "ts_local": local.strftime("%Y-%m-%d %H:%M:%S"),
        "ts_utc": utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ts_epoch": int(utc.timestamp()),
        "ts_fonte": "manual",
    }


def _transcrever(op: Operacao, audio_id: int, texto: str) -> None:
    """Texto manual vira a versão ``manual:<login>``; o original do IPED é guardado antes da 1ª troca."""
    conn = op.conn
    a = conn.execute(
        "SELECT transcricao, confianca, status_transcricao, transcricao_versao FROM audios WHERE id=?", (audio_id,)
    ).fetchone()
    if (
        a["transcricao_versao"] is None
        and not conn.execute("SELECT 1 FROM transcricoes WHERE audio_id=? AND versao='iped'", (audio_id,)).fetchone()
    ):
        op.inserir(
            "transcricoes",
            {
                "audio_id": audio_id,
                "versao": "iped",
                "texto": a["transcricao"],
                "confianca": a["confianca"],
                "criado_em": now_iso(),
                "parametros": json.dumps({"status_transcricao": a["status_transcricao"]}),
            },
        )
    versao = f"manual:{op.usuario or 'admin'}"
    dados = {
        "texto": texto,
        "confianca": None,
        "segmentos": None,
        "suspeita": None,
        "criado_em": now_iso(),
        "parametros": json.dumps({"editada_por": op.usuario, "motivo": op.motivo}, ensure_ascii=False),
    }
    if conn.execute("SELECT 1 FROM transcricoes WHERE audio_id=? AND versao=?", (audio_id, versao)).fetchone():
        op.alterar("transcricoes", "audio_id=? AND versao=?", (audio_id, versao), dados)
    else:
        op.inserir("transcricoes", {"audio_id": audio_id, "versao": versao, **dados})
    op.alterar(
        "audios",
        "id=?",
        (audio_id,),
        {
            "transcricao": texto,
            "confianca": None,
            "status_transcricao": "ok" if texto.strip() else "vazia",
            "transcricao_versao": versao,
        },
    )


def editar_audio(
    conn: sqlite3.Connection, audio_id: int, campos: dict, *, tz: str, mesmo_conteudo: bool = True, **ctx
) -> dict:
    """Edita um áudio. Campos especiais: ``transcricao`` (vira versão manual; com ``mesmo_conteudo``, vale
    para todas as ocorrências do mesmo arquivo), ``ts_local`` (hora local; recalcula UTC) e ``conversa_id``
    (a conta acompanha a da conversa). Os demais são gravados como vierem."""
    anexar(conn)
    a = conn.execute("SELECT * FROM audios WHERE id=?", (audio_id,)).fetchone()
    if a is None:
        raise LookupError(f"Áudio #{audio_id} não encontrado.")
    invalidas = set(campos) - (
        set(_colunas(conn, "audios"))
        - _FIXAS
        - {"ts_utc", "ts_epoch", "conta_id", "transcricao_versao", "n_ocorrencias", "sessao"}
    )
    if invalidas:
        raise ValueError(f"Campos que não se editam aqui: {', '.join(sorted(invalidas))}.")
    with _op(
        conn, "editar", f"Editou o áudio #{audio_id} ({', '.join(sorted(campos))})", alvo=f"áudio #{audio_id}", **ctx
    ) as op:
        convs = {a["conversa_id"]}
        valores = {k: v for k, v in campos.items() if k not in _ESPECIAIS_AUDIO}
        if "ts_local" in campos:
            valores |= _ts(campos["ts_local"], tz)
        if "conversa_id" in campos:
            c = conn.execute("SELECT id, conta_id FROM conversas WHERE id=?", (campos["conversa_id"],)).fetchone()
            if c is None:
                raise LookupError(f"Conversa #{campos['conversa_id']} não encontrada.")
            valores |= {"conversa_id": c["id"], "conta_id": c["conta_id"]}
            convs.add(c["id"])
        if valores:
            op.alterar("audios", "id=?", (audio_id,), valores)
        if "transcricao" in campos:
            texto = campos["transcricao"] or ""
            alvos = [audio_id]
            if mesmo_conteudo and a["sha256"] and not conteudo_vazio(a["sha256"], a["tamanho"]):
                alvos = [r[0] for r in conn.execute("SELECT id FROM audios WHERE sha256=?", (a["sha256"],))]
            for i in alvos:
                _transcrever(op, i, texto)
            convs |= {
                r[0]
                for r in conn.execute(
                    f"SELECT DISTINCT conversa_id FROM audios WHERE id IN ({','.join('?' * len(alvos))})", alvos
                )
            }
        _pendencias_conversas(op, convs, f"áudio #{audio_id} editado", busca="transcricao" in campos)
    return _resultado(op)


def mover_audios(
    conn: sqlite3.Connection,
    *,
    ids: list[int] | None = None,
    sql: str | None = None,
    params: tuple = (),
    conversa_id: int,
    **ctx,
) -> dict:
    anexar(conn)
    c = conn.execute("SELECT id, conta_id FROM conversas WHERE id=?", (conversa_id,)).fetchone()
    if c is None:
        raise LookupError(f"Conversa #{conversa_id} não encontrada.")
    with _op(
        conn, "editar", f"Moveu áudios para a conversa #{conversa_id}", alvo=f"conversa #{conversa_id}", **ctx
    ) as op:
        alvo = _Alvo(conn, ids, sql, params)
        convs = _conversas_de(conn, alvo) | {conversa_id}
        n = op.alterar(
            "audios",
            f"id IN ({alvo.sub}) AND conversa_id IS NOT ?",
            (conversa_id,),
            {"conversa_id": conversa_id, "conta_id": c["conta_id"]},
        )
        alvo.fechar()
        op.descricao = f"Moveu {n} áudio(s) para a conversa #{conversa_id}"
        _pendencias_conversas(op, convs, "áudios movidos entre conversas")
    return _resultado(op, movidos=n)


# ─── Revisões, etiquetas e triagem (em lote) ─────────────────────────────────


def limpar_marcacoes(
    conn: sqlite3.Connection,
    *,
    ids: list[int] | None = None,
    sql: str | None = None,
    params: tuple = (),
    revisoes: bool = False,
    etiquetas: bool = False,
    etiqueta: str | None = None,
    triagem: bool = False,
    **ctx,
) -> dict:
    """Apaga revisões, etiquetas (todas ou uma) e/ou zera a triagem dos áudios selecionados."""
    if not (revisoes or etiquetas or triagem):
        raise ValueError("Escolha o que apagar: revisões, marcadores e/ou triagem.")
    anexar(conn)
    partes = [
        n
        for n, v in (
            ("revisões", revisoes),
            ("marcadores" if not etiqueta else f"marcador “{etiqueta}”", etiquetas),
            ("triagem", triagem),
        )
        if v
    ]
    with _op(conn, "apagar", f"Apagou {', '.join(partes)}", **ctx) as op:
        alvo = _Alvo(conn, ids, sql, params)
        n = {}
        if revisoes:
            n["revisoes"] = op.apagar("revisoes", f"audio_id IN ({alvo.sub})")
        if etiquetas:
            cond, p = (" AND tag=?", (etiqueta.strip().lower(),)) if etiqueta else ("", ())
            n["etiquetas"] = op.apagar("audio_tags", f"audio_id IN ({alvo.sub}){cond}", p)
        if triagem:
            n["triagem"] = op.alterar(
                "llm_itens",
                f"audio_id IN ({alvo.sub}) AND triagem IS NOT NULL",
                (),
                {"triagem": None, "triagem_por": None, "triagem_em": None},
            )
        op.alvo = f"{len(alvo)} áudio(s)"
        alvo.fechar()
    return _resultado(op, removidos=n)


# ─── Transcrições ────────────────────────────────────────────────────────────


def apagar_versao(conn: sqlite3.Connection, versao: str, *, audio_ids: list[int] | None = None, **ctx) -> dict:
    """Apaga uma versão de transcrição. Onde ela está em uso, o áudio volta ao texto do IPED."""
    anexar(conn)
    w, p = "versao=?", [versao]
    if audio_ids:
        w += f" AND audio_id IN ({','.join('?' * len(audio_ids))})"
        p += audio_ids
    n = conn.execute(f"SELECT count(*) FROM transcricoes WHERE {w}", p).fetchone()[0]
    if not n:
        raise LookupError(f"Nenhuma transcrição na versão {versao}.")
    with _op(
        conn, "apagar", f"Apagou a versão de transcrição “{versao}” ({n} áudio(s))", alvo=versao, estimativa=n, **ctx
    ) as op:
        voltaram = 0
        if versao != "iped":
            for r in conn.execute(
                f"""
                    SELECT a.id, t.texto, t.confianca, t.parametros FROM audios a
                    LEFT JOIN transcricoes t ON t.audio_id = a.id AND t.versao = 'iped'
                    WHERE a.transcricao_versao = ? AND a.id IN (SELECT audio_id FROM transcricoes WHERE {w})""",
                [versao, *p],
            ).fetchall():
                status = json.loads(r["parametros"] or "{}").get("status_transcricao") or (
                    "vazia" if not r["texto"] else "sem_confianca"
                )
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
                voltaram += 1
        op.apagar("transcricoes", w, tuple(p))
        if voltaram:
            _pendencia(op, "busca", "caso", f"Índice de busca desatualizado (versão {versao} apagada).")
            _pendencia(
                op, "analise", "caso", f"Análise desatualizada em {voltaram} áudio(s) (versão {versao} apagada)."
            )
    return _resultado(op, voltaram_ao_iped=voltaram)


def apagar_avaliacao(conn: sqlite3.Connection, nome: str, **ctx) -> dict:
    anexar(conn)
    with _op(conn, "apagar", f"Apagou a avaliação às cegas “{nome}”", alvo=nome, **ctx) as op:
        if not op.apagar("avaliacoes_transcricao", "nome=?", (nome,)):
            raise LookupError(f"Avaliação não encontrada: {nome}")
    return _resultado(op)


# ─── Fontes, contas, conversas, participantes ────────────────────────────────


def editar_linha(conn: sqlite3.Connection, tabela: str, id_: int, campos: dict, **ctx) -> dict:
    """Edição genérica campo a campo (fontes, evidências, contas, conversas)."""
    if tabela not in EDITAVEIS - {"audios"}:
        raise ValueError(f"Tabela não editável aqui: {tabela}")
    anexar(conn)
    if conn.execute(f'SELECT 1 FROM "{tabela}" WHERE id=?', (id_,)).fetchone() is None:
        raise LookupError(f"{tabela} #{id_} não encontrado(a).")
    invalidas = set(campos) - (set(_colunas(conn, tabela)) - _FIXAS)
    if invalidas or not campos:
        raise ValueError(f"Campos inválidos: {', '.join(sorted(invalidas)) or '(nenhum)'}.")
    singular = {"fontes": "a fonte", "evidencias": "a evidência", "contas": "a conta", "conversas": "a conversa"}
    with _op(
        conn,
        "editar",
        f"Editou {singular[tabela]} #{id_} ({', '.join(sorted(campos))})",
        alvo=f"{tabela} #{id_}",
        **ctx,
    ) as op:
        op.alterar(tabela, "id=?", (id_,), campos)
        if tabela == "conversas" and "conta_id" in campos:
            # Os áudios acompanham a conta da conversa.
            op.alterar(
                "audios",
                "conversa_id=? AND conta_id IS NOT ?",
                (id_, campos["conta_id"]),
                {"conta_id": campos["conta_id"]},
            )
        if tabela in ("conversas", "contas") and {"rotulo", "numero", "conta_id"} & set(campos):
            convs = (
                {id_}
                if tabela == "conversas"
                else {r[0] for r in conn.execute("SELECT id FROM conversas WHERE conta_id=?", (id_,))}
            )
            _pendencias_conversas(op, convs, "rótulo/número mudou: o cabeçalho enviado à IA mudou")
    return _resultado(op)


def apagar_fonte(conn: sqlite3.Connection, fonte_id: int, *, sempre_backup: bool = False, **ctx) -> dict:
    anexar(conn)
    f = conn.execute("SELECT * FROM fontes WHERE id=?", (fonte_id,)).fetchone()
    if f is None:
        raise LookupError(f"Fonte #{fonte_id} não encontrada.")
    n = conn.execute("SELECT count(*) FROM audios WHERE fonte_id=?", (fonte_id,)).fetchone()[0]
    with _op(
        conn,
        "apagar",
        f"Apagou a fonte #{fonte_id} ({f['rotulo'] or f['caminho']}) com {n} áudio(s)",
        alvo=f"fonte #{fonte_id}",
        estimativa=n * _LINHAS_POR_AUDIO,
        sempre_backup=sempre_backup,
        **ctx,
    ) as op:
        alvo = _Alvo(conn, sql="SELECT id FROM audios WHERE fonte_id=?", params=(fonte_id,))
        r = _apagar_audios(op, alvo, True)
        alvo.fechar()
        op.apagar("fontes", "id=?", (fonte_id,))
    return _resultado(op, **r)


def apagar_conversa(conn: sqlite3.Connection, conversa_id: int, **ctx) -> dict:
    anexar(conn)
    c = conn.execute("SELECT * FROM conversas WHERE id=?", (conversa_id,)).fetchone()
    if c is None:
        raise LookupError(f"Conversa #{conversa_id} não encontrada.")
    n = conn.execute("SELECT count(*) FROM audios WHERE conversa_id=?", (conversa_id,)).fetchone()[0]
    with _op(
        conn,
        "apagar",
        f"Apagou a conversa #{conversa_id} ({c['rotulo'] or c['numero'] or c['jid']}) com {n} áudio(s)",
        alvo=f"conversa #{conversa_id}",
        estimativa=n * _LINHAS_POR_AUDIO,
        **ctx,
    ) as op:
        alvo = _Alvo(conn, sql="SELECT id FROM audios WHERE conversa_id=?", params=(conversa_id,))
        r = _apagar_audios(op, alvo, False)
        alvo.fechar()
        op.apagar("conversas", "id=?", (conversa_id,))
    return _resultado(op, **r)


def fundir_conversas(conn: sqlite3.Connection, origem: int, destino: int, **ctx) -> dict:
    """Passa todos os áudios de ``origem`` para ``destino`` e apaga ``origem`` (com a análise/síntese dela)."""
    if origem == destino:
        raise ValueError("Escolha duas conversas diferentes.")
    anexar(conn)
    d = conn.execute("SELECT * FROM conversas WHERE id=?", (destino,)).fetchone()
    if d is None or conn.execute("SELECT 1 FROM conversas WHERE id=?", (origem,)).fetchone() is None:
        raise LookupError("Conversa não encontrada.")
    with _op(conn, "editar", f"Fundiu a conversa #{origem} na #{destino}", alvo=f"conversa #{destino}", **ctx) as op:
        n = op.alterar("audios", "conversa_id=?", (origem,), {"conversa_id": destino, "conta_id": d["conta_id"]})
        op.apagar("conversas", "id=?", (origem,))
        op.descricao = f"Fundiu a conversa #{origem} na #{destino} ({n} áudio(s))"
        _pendencias_conversas(op, {destino}, f"conversa #{origem} fundida nesta")
    return _resultado(op, movidos=n)


def apagar_conta(conn: sqlite3.Connection, conta_id: int, **ctx) -> dict:
    anexar(conn)
    c = conn.execute("SELECT * FROM contas WHERE id=?", (conta_id,)).fetchone()
    if c is None:
        raise LookupError(f"Conta #{conta_id} não encontrada.")
    n = conn.execute("SELECT count(*) FROM audios WHERE conta_id=?", (conta_id,)).fetchone()[0]
    with _op(
        conn,
        "apagar",
        f"Apagou a conta #{conta_id} ({c['rotulo'] or c['numero']}) com {n} áudio(s)",
        alvo=f"conta #{conta_id}",
        estimativa=n * _LINHAS_POR_AUDIO,
        **ctx,
    ) as op:
        alvo = _Alvo(
            conn,
            sql="SELECT id FROM audios WHERE conta_id=? OR conversa_id IN (SELECT id FROM conversas WHERE conta_id=?)",
            params=(conta_id, conta_id),
        )
        r = _apagar_audios(op, alvo, False)
        alvo.fechar()
        op.apagar("conversas", "conta_id=?", (conta_id,))
        op.apagar("contas", "id=?", (conta_id,))
    return _resultado(op, **r)


def alterar_numero(conn: sqlite3.Connection, numero: str, novo: str, **ctx) -> dict:
    """Corrige o número de um participante em todas as conversas (e contas) em que aparece."""
    novo = "".join(ch for ch in novo if ch.isdigit())
    if not novo:
        raise ValueError("Informe o novo número (só dígitos, com DDI).")
    anexar(conn)
    with _op(conn, "editar", f"Trocou o número {numero} por {novo}", alvo=numero, **ctx) as op:
        convs = {r[0] for r in conn.execute("SELECT id FROM conversas WHERE numero=?", (numero,))}
        n = op.alterar("conversas", "numero=?", (numero,), {"numero": novo})
        n += op.alterar("contas", "numero=?", (numero,), {"numero": novo})
        if not n:
            raise LookupError(f"Número não encontrado: {numero}")
        _pendencias_conversas(op, convs, "número do participante corrigido")
    return _resultado(op)


def apagar_participante(conn: sqlite3.Connection, numero: str, **ctx) -> dict:
    """Apaga todas as conversas com o número (em todas as contas), com os áudios delas."""
    anexar(conn)
    ids = [r[0] for r in conn.execute("SELECT id FROM conversas WHERE numero=?", (numero,))]
    if not ids:
        raise LookupError(f"Número não encontrado: {numero}")
    marca = ",".join("?" * len(ids))
    n = conn.execute(f"SELECT count(*) FROM audios WHERE conversa_id IN ({marca})", ids).fetchone()[0]
    with _op(
        conn,
        "apagar",
        f"Apagou o participante {numero}: {len(ids)} conversa(s), {n} áudio(s)",
        alvo=numero,
        estimativa=n * _LINHAS_POR_AUDIO,
        **ctx,
    ) as op:
        alvo = _Alvo(conn, sql=f"SELECT id FROM audios WHERE conversa_id IN ({marca})", params=tuple(ids))
        r = _apagar_audios(op, alvo, False)
        alvo.fechar()
        op.apagar("conversas", f"id IN ({marca})", tuple(ids))
    return _resultado(op, **r)
