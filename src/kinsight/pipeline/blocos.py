"""Planejamento da análise: quais itens entram e como são agrupados em blocos.

- Ordem: conta → conversa → sessão → horário. Cada conversa é lida do início ao fim, em
  sequência, porque a memória de um bloco alimenta o seguinte.
- Conteúdo repetido (mesmo SHA-256: espelho entre contas ou encaminhamento) é analisado uma
  única vez, na primeira ocorrência; as demais herdam o resultado.
- Itens sem transcrição ficam de fora.
- Um bloco não mistura conversas; tenta não partir sessões e respeita o limite de tokens.
- Casos com mensagens (UFDR, Etapa 6): entram também mensagens de texto e mídias com texto, cada item com o
  remetente; ligações, avisos do sistema, mensagens triviais e itens sem texto vão como linhas de contexto
  (sem ref) antes do item seguinte. Ver ``pipeline.conteudo``.
- Itens avulsos (``planejar_itens``: o analista pede a classificação de itens escolhidos): cada item leva as
  mensagens anteriores da conversa como linhas de contexto e a memória que a conversa tinha antes dele.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

from kinsight.ingest.paths import format_phone
from kinsight.query import SQL_ATIVIDADE_FORA, SQL_GMAIL_PROMOCOES, SQL_GOOGLE_FOTOS

CARACTERES_POR_TOKEN = 3.2  # português, estimativa conservadora


def estimar_tokens(texto: str) -> int:
    return int(len(texto) / CARACTERES_POR_TOKEN) + 1


@dataclass
class Item:
    audio_id: int
    sha256: str | None
    ts_local: str | None
    duracao: float | None
    texto: str
    duvidosa: bool
    sessao: int | None
    tokens: int
    falante: str | None = None  # pessoa confirmada pelo analista a partir da voz (Etapa 4a)
    # Casos com mensagens (Etapa 6); nos demais ficam vazios e o pedido é o mesmo de antes.
    tipo: str = "audio"
    de: str | None = None  # remetente segundo a fonte
    encaminhada: bool = False
    partes: list[tuple[str | None, str]] = field(default_factory=list)  # (rótulo, texto) das mídias
    descricao: str = ""  # descrição por IA (não vale como citação)
    contexto: list[str] = field(default_factory=list)  # linhas de contexto que vêm antes do item


@dataclass
class ConversaPlano:
    conversa_id: int
    cabecalho: str
    blocos: list[list[Item]] = field(default_factory=list)
    memoria: dict | None = None  # memória inicial (itens avulsos); None = início da conversa

    @property
    def itens(self) -> int:
        return sum(len(b) for b in self.blocos)


@dataclass
class Plano:
    conversas: list[ConversaPlano]
    itens_escopo: int  # itens selecionados pelo escopo
    sem_texto: int  # sem transcrição (ficam de fora)
    repetidos: int  # mesmo conteúdo de outro item do escopo (herdam)
    duplicatas: dict[int, list[int]]  # audio_id analisado → demais ocorrências com o mesmo sha256
    com_mensagens: bool = False  # pedido no formato com mensagens e remetentes (Etapa 6)
    por_tipo: dict[str, int] = field(default_factory=dict)  # itens analisados por tipo
    contexto: int = 0  # linhas de contexto (não classificadas)
    avulso: bool = False  # itens escolhidos fora da sequência (não alteram a memória da conversa)
    fora: list[int] = field(default_factory=list)  # itens pedidos que ficaram de fora (sem texto)

    @property
    def blocos(self) -> int:
        return sum(len(c.blocos) for c in self.conversas)

    @property
    def itens(self) -> int:
        return sum(c.itens for c in self.conversas)

    @property
    def tokens_itens(self) -> int:
        return sum(i.tokens for c in self.conversas for b in c.blocos for i in b)


MAX_CONTEXTO_ANTES = 12  # linhas de contexto antes de um item (as mais recentes); as demais são omitidas
AVISO_AVULSOS = (
    "Atenção: itens avulsos desta conversa, classificados fora da sequência. As linhas iniciadas por "
    '"·" antes de cada item são as mensagens anteriores a ele na conversa, só como contexto: não têm '
    "ref e não devem ser classificadas."
)


def cabecalho_conversa(row: sqlite3.Row) -> str:
    conta = format_phone(row["conta_numero"]) or row["conta_numero"] or "desconhecida"
    if row["conta_rotulo"]:
        conta += f" ({row['conta_rotulo']})"
    tipos = {
        "individual": "conversa individual",
        "grupo": "grupo",
        "lid": "conversa individual (contato sem número)",
        "proprio": "conversa consigo mesmo",
        "export": "conversa exportada",
        "avulso": "itens avulsos",
        "arquivos": "arquivos encontrados numa pasta do aparelho, sem conversa (não há remetente nem diálogo)",
    }
    outro = format_phone(row["numero"]) or row["jid"] or "desconhecido"
    if row["rotulo"]:
        outro += f" ({row['rotulo']})"
    linhas = [
        f"Aparelho/conta onde o áudio foi encontrado: {conta}",
        f"Tipo: {tipos.get(row['tipo'], row['tipo'])}",
        f"{'Grupo' if row['tipo'] == 'grupo' else 'Outro participante'}: {outro}",
    ]
    if row["notas"]:
        linhas.append(f"Notas do analista: {row['notas'][:500]}")
    return "\n".join(linhas)


def planejar(
    conn: sqlite3.Connection,
    *,
    conversas: list[int] | None = None,
    contas: list[int] | None = None,
    limite_itens: int | None = None,
    tokens_por_bloco: int = 2500,
    max_itens_bloco: int = 30,
    incluir_promocoes: bool = False,
    incluir_atividade: bool = False,
    incluir_google_fotos: bool = False,
) -> Plano:
    """``incluir_promocoes``: também os e-mails do Gmail das categorias Promoções e Social. ``incluir_atividade``:
    também a navegação, o uso de app e os vídeos da Minha Atividade do Google."""
    w, p = ["a.conversa_id IS NOT NULL"], []
    if not incluir_promocoes:
        w.append(f"NOT {SQL_GMAIL_PROMOCOES}")
    if not incluir_atividade:
        w.append(f"NOT {SQL_ATIVIDADE_FORA}")
    if not (incluir_google_fotos or conversas):
        w.append(f"NOT {SQL_GOOGLE_FOTOS}")
    if conversas:
        w.append(f"a.conversa_id IN ({','.join('?' * len(conversas))})")
        p += conversas
    if contas:
        w.append(f"a.conta_id IN ({','.join('?' * len(contas))})")
        p += contas
    from kinsight.pipeline.conteudo import com_mensagens

    msgs = com_mensagens(conn)
    extra = ", a.tipo, a.texto, a.remetente, a.remetente_nome, a.de_titular, a.encaminhada" if msgs else ""
    rows = conn.execute(
        f"""
        SELECT a.id, a.sha256, a.ts_local, a.duracao, a.transcricao, a.status_transcricao, a.sessao, a.conversa_id,
               a.duplicata_de {extra}
        FROM audios a WHERE {" AND ".join(w)}
        ORDER BY a.conta_id, a.conversa_id, a.ts_epoch IS NULL, a.ts_epoch, a.id""",
        p,
    ).fetchall()

    vistos: dict = {}
    duplicatas: dict[int, list[int]] = {}
    por_conversa: dict[int, list[Item]] = {}
    sem_texto = repetidos = n = 0
    n_contexto = 0
    if msgs:
        sem_texto, repetidos, n_contexto = _itens_com_mensagens(
            conn, rows, limite_itens, vistos, duplicatas, por_conversa
        )
        rows_iter: list = []
    else:
        rows_iter = rows
    selecionados = {r["id"] for r in rows_iter}
    for r in rows_iter:
        texto = (r["transcricao"] or "").strip()
        if not texto:
            sem_texto += 1
            continue
        if r["duplicata_de"] in selecionados:  # mesma mensagem registrada por outra fonte: herda o resultado
            duplicatas.setdefault(r["duplicata_de"], []).append(r["id"])
            repetidos += 1
            continue
        if r["sha256"] and r["sha256"] in vistos:
            duplicatas.setdefault(vistos[r["sha256"]], []).append(r["id"])
            repetidos += 1
            continue
        if limite_itens is not None and n >= limite_itens:
            continue
        if r["sha256"]:
            vistos[r["sha256"]] = r["id"]
        n += 1
        por_conversa.setdefault(r["conversa_id"], []).append(
            Item(
                audio_id=r["id"],
                sha256=r["sha256"],
                ts_local=r["ts_local"],
                duracao=r["duracao"],
                texto=texto,
                duvidosa=r["status_transcricao"] == "baixa_confianca",
                sessao=r["sessao"],
                tokens=estimar_tokens(texto),
            )
        )
    # Repetições de itens que ficaram de fora pelo limite não contam.
    if limite_itens is not None:
        analisados = {i.audio_id for its in por_conversa.values() for i in its}
        duplicatas = {k: v for k, v in duplicatas.items() if k in analisados}
        repetidos = sum(len(v) for v in duplicatas.values())

    _marcar_falantes(conn, por_conversa)
    cabecalhos = _cabecalhos(conn, list(por_conversa))

    planos = [
        ConversaPlano(cid, cabecalhos.get(cid, ""), _dividir(itens, tokens_por_bloco, max_itens_bloco))
        for cid, itens in por_conversa.items()
    ]
    # Conversas longas primeiro: são cadeias sequenciais e dominam o tempo total em paralelo.
    planos.sort(key=lambda c: -len(c.blocos))
    por_tipo: dict[str, int] = {}
    for its in por_conversa.values():
        for i in its:
            por_tipo[i.tipo] = por_tipo.get(i.tipo, 0) + 1
    return Plano(
        planos, len(rows), sem_texto, repetidos, duplicatas, com_mensagens=msgs, por_tipo=por_tipo, contexto=n_contexto
    )


def _dividir(itens: list[Item], tokens_por_bloco: int, max_itens_bloco: int) -> list[list[Item]]:
    blocos: list[list[Item]] = []
    atual: list[Item] = []
    tokens = 0
    for it in itens:
        cheio = atual and (tokens + it.tokens > tokens_por_bloco or len(atual) >= max_itens_bloco)
        # Perto do limite, prefere cortar na troca de sessão.
        troca = atual and it.sessao != atual[-1].sessao and tokens > tokens_por_bloco * 0.6
        if cheio or troca:
            blocos.append(atual)
            atual, tokens = [], 0
        atual.append(it)
        tokens += it.tokens
    if atual:
        blocos.append(atual)
    return blocos


def _marcar_falantes(conn: sqlite3.Connection, por_conversa: dict[int, list[Item]]) -> None:
    from kinsight.vozes import falantes_confirmados

    todos = [i.audio_id for its in por_conversa.values() for i in its]
    if todos and conn.execute("SELECT 1 FROM vozes WHERE estado = 'confirmada' LIMIT 1").fetchone():
        falantes = falantes_confirmados(conn, todos)
        for its in por_conversa.values():
            for i in its:
                i.falante = falantes.get(i.audio_id)


def _cabecalhos(conn: sqlite3.Connection, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    return {
        r["id"]: cabecalho_conversa(r)
        for r in conn.execute(
            f"""
        SELECT c.*, ct.numero AS conta_numero, ct.rotulo AS conta_rotulo FROM conversas c
        LEFT JOIN contas ct ON ct.id = c.conta_id WHERE c.id IN ({",".join("?" * len(ids))})""",
            ids,
        )
    }


def memoria_antes(conn: sqlite3.Connection, conversa_id: int, audio_id: int) -> dict | None:
    """Memória que a conversa tinha logo antes do item, na análise em sequência mais recente que o leu
    (None: o item nunca foi lido em sequência ou abria a conversa)."""
    r = conn.execute(
        """
        SELECT b.analise_id, b.seq FROM analise_blocos b, json_each(b.audio_ids) j
        WHERE b.conversa_id = ? AND b.seq >= 0 AND j.value = ? AND b.resposta IS NOT NULL
        ORDER BY b.id DESC LIMIT 1""",
        (conversa_id, audio_id),
    ).fetchone()
    if r is None or r["seq"] == 0:
        return None
    m = conn.execute(
        "SELECT memoria FROM analise_blocos WHERE analise_id = ? AND conversa_id = ? AND seq = ? "
        "AND memoria IS NOT NULL ORDER BY id DESC LIMIT 1",
        (r["analise_id"], conversa_id, r["seq"] - 1),
    ).fetchone()
    return json.loads(m[0]) if m else None


def planejar_itens(
    conn: sqlite3.Connection, itens: list[int], *, tokens_por_bloco: int = 2500, max_itens_bloco: int = 30
) -> Plano:
    """Plano para classificar só os itens escolhidos. Cada item leva até ``MAX_CONTEXTO_ANTES`` linhas com o que
    veio antes dele na conversa (inclusive itens classificáveis, resumidos) e a conversa começa com a memória que
    tinha antes do primeiro item escolhido. Itens sem texto ficam em ``fora``."""
    from kinsight.pipeline.conteudo import Remetentes, com_mensagens, conteudos, linha_vizinha

    msgs = com_mensagens(conn)
    alvo = set(itens)
    convs: set[int] = set()
    lista = sorted(alvo)
    for i in range(0, len(lista), 900):
        lote = lista[i : i + 900]
        convs |= {
            r[0]
            for r in conn.execute(
                f"SELECT DISTINCT conversa_id FROM audios WHERE id IN ({','.join('?' * len(lote))}) "
                "AND conversa_id IS NOT NULL",
                lote,
            )
        }
    rem = Remetentes(conn)
    por_conversa: dict[int, list[Item]] = {}
    fora: list[int] = []
    n_ctx = 0
    janela = MAX_CONTEXTO_ANTES * 3  # figurinhas e avisos vazios não viram linha
    for cid in sorted(convs):
        rows = conn.execute(
            """
            SELECT a.id, a.sha256, a.ts_local, a.duracao, a.transcricao, a.status_transcricao, a.sessao,
                   a.conversa_id, a.tipo, a.texto, a.remetente, a.remetente_nome, a.de_titular, a.encaminhada
            FROM audios a WHERE a.conversa_id = ? ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id""",
            (cid,),
        ).fetchall()
        posicoes = [i for i, r in enumerate(rows) if r["id"] in alvo]
        usados = sorted({j for i in posicoes for j in range(max(0, i - janela), i + 1)})
        conts = conteudos(conn, [rows[j] for j in usados])
        com_ligacoes = any(r["tipo"] == "ligacao" for r in rows)
        for i in posicoes:
            r = rows[i]
            c = conts[r["id"]]
            if not c.classificavel:
                fora.append(r["id"])
                continue
            ctx: list[str] = []
            for j in range(i - 1, max(-1, i - janela - 1), -1):
                v = rows[j]
                de_v = rem.rotulo(v["remetente"], v["remetente_nome"], v["de_titular"]) if msgs else None
                linha = linha_vizinha(v, conts.get(v["id"]), de_v, com_ligacoes=com_ligacoes)
                if linha:
                    ctx.append(linha)
                if len(ctx) >= MAX_CONTEXTO_ANTES:
                    break
            ctx.reverse()
            n_ctx += len(ctx)
            de = rem.rotulo(r["remetente"], r["remetente_nome"], r["de_titular"]) if msgs else None
            tipo = c.tipo if msgs else "audio"
            por_conversa.setdefault(cid, []).append(
                Item(
                    audio_id=r["id"],
                    sha256=r["sha256"],
                    ts_local=r["ts_local"],
                    duracao=r["duracao"],
                    texto=c.citavel,
                    duvidosa=c.tipo == "audio" and r["status_transcricao"] == "baixa_confianca",
                    sessao=r["sessao"],
                    tokens=estimar_tokens("\n".join([c.citavel, c.descricao, *ctx])) + 12,
                    tipo=tipo,
                    de=de,
                    encaminhada=bool(r["encaminhada"]) and msgs,
                    partes=c.partes if msgs and c.tipo not in ("audio", "texto") else [],
                    descricao=c.descricao if msgs else "",
                    contexto=ctx,
                )
            )
    # Ocorrências que herdavam o resultado de um item escolhido continuam herdando.
    escolhidos = [i.audio_id for its in por_conversa.values() for i in its]
    duplicatas: dict[int, list[int]] = {}
    for i in range(0, len(escolhidos), 900):
        lote = escolhidos[i : i + 900]
        for a, origem in conn.execute(
            f"SELECT audio_id, herdado_de FROM llm_itens WHERE herdado_de IN ({','.join('?' * len(lote))})", lote
        ):
            if a not in alvo:
                duplicatas.setdefault(origem, []).append(a)
    _marcar_falantes(conn, por_conversa)
    cabecalhos = _cabecalhos(conn, list(por_conversa))
    planos = []
    for cid, its in por_conversa.items():
        cp = ConversaPlano(
            cid,
            f"{cabecalhos.get(cid, '')}\n\n{AVISO_AVULSOS}",
            _dividir(its, tokens_por_bloco, max_itens_bloco),
            memoria=memoria_antes(conn, cid, its[0].audio_id),
        )
        planos.append(cp)
    por_tipo: dict[str, int] = {}
    for its in por_conversa.values():
        for it in its:
            por_tipo[it.tipo] = por_tipo.get(it.tipo, 0) + 1
    return Plano(
        planos,
        len(alvo),
        len(fora),
        sum(len(v) for v in duplicatas.values()),
        duplicatas,
        com_mensagens=msgs,
        por_tipo=por_tipo,
        contexto=n_ctx,
        avulso=True,
        fora=fora,
    )


def _itens_com_mensagens(
    conn: sqlite3.Connection,
    rows: list[sqlite3.Row],
    limite_itens: int | None,
    vistos: dict,
    duplicatas: dict[int, list[int]],
    por_conversa: dict[int, list[Item]],
) -> tuple[int, int, int]:
    """Itens classificados e linhas de contexto de um caso com mensagens. Devolve (fora, repetidos, contexto)."""
    from kinsight.pipeline.conteudo import Remetentes, conteudos, linha_contexto

    conts = conteudos(conn, rows)
    rem = Remetentes(conn)
    pendente: dict[int, list[str]] = {}
    com_ligacoes = {r["conversa_id"] for r in rows if r["tipo"] == "ligacao"}
    selecionados = {r["id"] for r in rows}
    fora = repetidos = n = n_ctx = 0
    for r in rows:
        if limite_itens is not None and n >= limite_itens:
            break
        c = conts[r["id"]]
        de = rem.rotulo(r["remetente"], r["remetente_nome"], r["de_titular"])
        cid = r["conversa_id"]
        if c.classificavel and r["duplicata_de"] in selecionados:
            # Mesma mensagem registrada por outra fonte (v20): conta uma vez e herda o resultado da principal.
            duplicatas.setdefault(r["duplicata_de"], []).append(r["id"])
            repetidos += 1
            continue
        if not c.classificavel:
            fora += 1
            linha = linha_contexto(r, c, de, com_ligacoes=cid in com_ligacoes)
            if linha:
                pendente.setdefault(cid, []).append(linha)
            continue
        # Mesmo conteúdo = mesmo arquivo (áudio) ou mesmo arquivo com o mesmo texto (legenda pode mudar).
        chave = (r["sha256"] if c.tipo == "audio" else (r["sha256"], c.citavel, c.descricao)) if r["sha256"] else None
        if chave is not None and chave in vistos:
            duplicatas.setdefault(vistos[chave], []).append(r["id"])
            repetidos += 1
            continue
        if chave is not None:
            vistos[chave] = r["id"]
        n += 1
        ctx = pendente.pop(cid, [])
        if len(ctx) > MAX_CONTEXTO_ANTES:
            ctx = [
                f"(… {len(ctx) - MAX_CONTEXTO_ANTES} linhas de contexto anteriores omitidas)",
                *ctx[-MAX_CONTEXTO_ANTES:],
            ]
        n_ctx += len(ctx)
        texto_prompt = "\n".join([c.citavel, c.descricao, *ctx])
        por_conversa.setdefault(cid, []).append(
            Item(
                audio_id=r["id"],
                sha256=r["sha256"],
                ts_local=r["ts_local"],
                duracao=r["duracao"],
                texto=c.citavel,
                duvidosa=c.tipo == "audio" and r["status_transcricao"] == "baixa_confianca",
                sessao=r["sessao"],
                tokens=estimar_tokens(texto_prompt) + 12,
                tipo=c.tipo,
                de=de,
                encaminhada=bool(r["encaminhada"]),
                partes=c.partes if c.tipo != "audio" and c.tipo != "texto" else [],
                descricao=c.descricao,
                contexto=ctx,
            )
        )
    return fora, repetidos, n_ctx
