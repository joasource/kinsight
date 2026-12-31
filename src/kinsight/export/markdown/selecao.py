"""O que entra no pacote de markdown: parâmetros escolhidos pelo analista e as consultas que os aplicam.

A mesma seleção serve à prévia (contagens e tokens estimados) e à geração (os itens, na ordem), então os dois nunca
discordam. Regras fixas: só fontes ativas (``ativa()``), horários convertidos de ``ts_utc`` para o fuso do caso e
ordem ``(ts_epoch, id)`` para o pacote sair igual quando nada mudou.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator

from kinsight.casos import normalizar_pasta_saida
from kinsight.export.leitor.recorte import REL_SQL
from kinsight.export.markdown.formato import CONTEUDOS, ROTULO_TIPO
from kinsight.ingest.paths import format_phone
from kinsight.pipeline.blocos import estimar_tokens
from kinsight.query import APPS_ACERVO, SQL_ATIVIDADE_FORA, ativa, principal

# Acervos que o analista liga e desliga (e-mail não é acervo na query, mas tem a sua página; aqui entra junto).
ACERVOS = ("emails", "arquivos", "fotos", "notas", "calendario", "atividade")
TIPOS_ITEM = tuple(ROTULO_TIPO)
# Tokens de cabeçalho por item que a prévia soma ao texto (linha de cabeçalho e rótulos); a geração conta o real.
TOKENS_POR_ITEM = 35

_CATEGORIA = (
    "(CASE WHEN c.app = 'email' THEN 'emails' "
    + " ".join(f"WHEN c.app = '{app}' THEN '{ac}'" for app, ac in APPS_ACERVO.items())
    + " ELSE 'conversa' END)"
)
_CAMPOS_TEXTO = "length(coalesce(a.texto, '')) + length(coalesce(a.transcricao, '')) + length(coalesce(a.midia, ''))"
_APAGADO = (
    "(coalesce(a.deleted, 0) = 1 OR coalesce(a.carved, 0) = 1 "
    "OR coalesce(a.estado_origem, '') IN ('Deleted', 'Trash', 'Lixeira'))"
)


class ParamsMarkdown(BaseModel):
    pasta_destino: str | None = Field(
        default=None,
        title="Pasta de destino",
        description="Pasta (no servidor) onde gravar só este pacote. Vazio: a pasta de saída do caso (ou exports/).",
        json_schema_extra={"formato": "diretorio"},
    )

    @field_validator("pasta_destino")
    @classmethod
    def _pasta_destino(cls, v: str | None) -> str | None:
        return normalizar_pasta_saida(v)

    # ─── quais conversas ─────────────────────────────────────────────────────
    conversas: list[int] = Field(
        default_factory=list,
        title="Conversas",
        description="Vazio: todas as conversas (diálogo) que passam nos filtros abaixo, mais os acervos escolhidos. "
        "Com conversas marcadas, entram só elas (inclusive e-mail e acervo), ainda sob os filtros de itens.",
        json_schema_extra={"formato": "conversas"},
    )
    contas: list[int] = Field(default_factory=list, title="Contas", description="Vazio: todas.")
    fontes: list[int] = Field(default_factory=list, title="Fontes (extrações)", description="Vazio: todas as ativas.")
    tipo_conversa: Literal["todas", "individual", "grupo"] = Field(default="todas", title="Tipo de conversa")
    participantes: list[str] = Field(
        default_factory=list,
        title="Participantes",
        description='Só conversas em que algum destes enviou mensagem ou é membro; "titular" é o dono do aparelho.',
    )
    de: str | None = Field(default=None, title="De (AAAA-MM-DD)", description="No fuso do caso.")
    ate: str | None = Field(default=None, title="Até (AAAA-MM-DD)", description="No fuso do caso, inclusive.")

    # ─── quais itens ─────────────────────────────────────────────────────────
    tipos_item: list[str] = Field(default_factory=list, title="Tipos de item", description="Vazio: todos.")
    acervos: list[str] = Field(
        default_factory=list,
        title="Acervos",
        description="Acervos que entram além das conversas: " + ", ".join(ACERVOS) + ". Vale sem conversas marcadas.",
    )
    conteudo: list[str] = Field(
        default_factory=lambda: list(CONTEUDOS),
        title="Conteúdo de cada item",
        description="texto, transcricao, ocr, pdf, fala, descricao (a descrição por IA sai sempre como sugestão).",
    )
    recorte: Literal["tudo", "marcados", "relevancia", "fatos_confirmados"] = Field(
        default="tudo",
        title="Recorte analítico",
        description="tudo | marcados (itens com marcador) | relevancia (da triagem, mínima abaixo) | "
        "fatos_confirmados (itens citados por fato confirmado).",
    )
    marcadores: list[str] = Field(
        default_factory=list, title="Marcadores", description="Vazio, com recorte marcados: qualquer."
    )
    relevancia_min: int = Field(default=1, ge=0, le=3, title="Relevância mínima")
    apagados: bool = Field(default=True, title="Incluir apagados recuperados")
    encaminhadas: bool = Field(default=True, title="Incluir encaminhadas")
    duplicatas: bool = Field(
        default=False,
        title="Incluir cópias de outras fontes",
        description="Cópia da mesma mensagem registrada por outra fonte; entra como item próprio, com a marca "
        "de cópia.",
    )
    atividade_completa: bool = Field(
        default=False,
        title="Atividade completa do Google",
        description="Navegação, uso de app e vídeos ficam fora por padrão (muito volume, pouco dizem um a um).",
    )

    # ─── o que mais vai no pacote e como se divide ───────────────────────────
    resumo_ia: bool = Field(
        default=True,
        title="Resumo da IA (dossiês e fatos)",
        description="01-resumo.md com cada dossiê e fato rotulado como confirmado ou sugestão da IA.",
    )
    max_tokens_arquivo: int | None = Field(
        default=50_000,
        ge=1000,
        title="Tokens por arquivo",
        description="Estimativa; nenhum item é partido ao meio. Vazio: um arquivo por conversa (ou por mês).",
    )
    dividir_por: Literal["conversa", "mes"] = Field(default="conversa", title="Dividir por")
    destino: Literal["arquivo", "ia_local", "ia_externa"] = Field(
        default="arquivo",
        title="Destino declarado",
        description="Para onde o pacote vai. IA externa só com a autorização registrada no caso (o kinsight não envia "
        "nada: o analista leva o pacote).",
    )

    @field_validator("tipos_item")
    @classmethod
    def _tipos(cls, v: list[str]) -> list[str]:
        if ruins := [t for t in v if t not in TIPOS_ITEM]:
            raise ValueError(f"Tipo de item inválido: {', '.join(ruins)}.")
        return list(dict.fromkeys(v))

    @field_validator("acervos")
    @classmethod
    def _acervos(cls, v: list[str]) -> list[str]:
        if ruins := [t for t in v if t not in ACERVOS]:
            raise ValueError(f"Acervo inválido: {', '.join(ruins)}.")
        return list(dict.fromkeys(v))

    @field_validator("conteudo")
    @classmethod
    def _conteudo(cls, v: list[str]) -> list[str]:
        if ruins := [t for t in v if t not in CONTEUDOS]:
            raise ValueError(f"Conteúdo inválido: {', '.join(ruins)}.")
        if not v:
            raise ValueError("Escolha ao menos um conteúdo para cada item.")
        return list(dict.fromkeys(v))

    @field_validator("de", "ate")
    @classmethod
    def _data(cls, v: str | None) -> str | None:
        if v:
            datetime.strptime(v, "%Y-%m-%d")
        return v or None

    @model_validator(mode="after")
    def _periodo(self) -> ParamsMarkdown:
        if self.de and self.ate and self.de > self.ate:
            raise ValueError("A data inicial é depois da final.")
        return self

    def conteudo_set(self) -> set[str]:
        return set(self.conteudo)


# ─── SQL ─────────────────────────────────────────────────────────────────────

_FROM = """FROM audios a JOIN conversas c ON c.id = a.conversa_id LEFT JOIN contas ct ON ct.id = c.conta_id
    LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes r ON r.audio_id = a.id"""


def _lista(valores: list) -> tuple[str, list]:
    """Parâmetro único com a lista em JSON: sem limite de variáveis do SQLite para milhares de ids."""
    return "(SELECT value FROM json_each(?))", [json.dumps(list(valores))]


def limites_utc(de: str | None, ate: str | None, tz: str) -> tuple[str | None, str | None]:
    """Início (inclusivo) e fim (exclusivo) do período, em UTC como o banco grava: meia-noite local de ``de`` e do dia
    seguinte a ``ate``."""
    z = ZoneInfo(tz)

    def utc(dia: str, soma: int) -> str:
        d = datetime.combine(datetime.strptime(dia, "%Y-%m-%d").date() + timedelta(days=soma), time(0), z)
        return d.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")

    return (utc(de, 0) if de else None, utc(ate, 1) if ate else None)


def _filtro_conversas(p: ParamsMarkdown) -> tuple[str, list]:
    w: list[str] = []
    prm: list = []
    if p.conversas:
        marcas, v = _lista(sorted(set(p.conversas)))
        w.append(f"c.id IN {marcas}")
        prm += v
    else:
        marcas = ",".join("?" * len(p.acervos))
        w.append(f"({_CATEGORIA} = 'conversa'" + (f" OR {_CATEGORIA} IN ({marcas}))" if p.acervos else ")"))
        prm += p.acervos
    if p.contas:
        marcas, v = _lista(p.contas)
        w.append(f"c.conta_id IN {marcas}")
        prm += v
    if p.tipo_conversa == "grupo":
        w.append("c.tipo = 'grupo'")
    elif p.tipo_conversa == "individual":
        w.append("c.tipo != 'grupo'")
    if p.participantes:
        ids = [x for x in p.participantes if x != "titular"]
        marcas, v = _lista(ids)
        sub = [f"SELECT conversa_id FROM audios WHERE remetente IN {marcas}"]
        prm_p = list(v)
        sub.append(f"SELECT conversa_id FROM conversa_membros WHERE identificador IN {marcas} OR telefone IN {marcas}")
        prm_p += v + v
        if "titular" in p.participantes:
            sub.append("SELECT conversa_id FROM audios WHERE de_titular = 1")
        w.append(f"c.id IN ({' UNION '.join(sub)})")
        prm += prm_p
    return " AND ".join(w), prm


def _filtro_itens(p: ParamsMarkdown, tz: str) -> tuple[str, list]:
    w = [ativa(), "a.conversa_id IS NOT NULL"]
    prm: list = []
    if not p.duplicatas:
        w.append(principal())
    if p.fontes:
        marcas, v = _lista(p.fontes)
        w.append(f"a.fonte_id IN {marcas}")
        prm += v
    if p.tipos_item:
        marcas, v = _lista(p.tipos_item)
        w.append(f"coalesce(a.tipo, 'audio') IN {marcas}")
        prm += v
    ini, fim = limites_utc(p.de, p.ate, tz)
    if ini:
        w.append("a.ts_utc >= ?")
        prm.append(ini)
    if fim:
        w.append("a.ts_utc < ?")
        prm.append(fim)
    if not p.apagados:
        w.append(f"NOT {_APAGADO}")
    if not p.encaminhadas:
        w.append("coalesce(a.encaminhada, 0) = 0")
    if not p.atividade_completa:
        w.append(f"NOT {SQL_ATIVIDADE_FORA}")
    if p.recorte == "marcados":
        if p.marcadores:
            marcas, v = _lista(p.marcadores)
            w.append(f"a.id IN (SELECT audio_id FROM audio_tags WHERE tag IN {marcas})")
            prm += v
        else:
            w.append("a.id IN (SELECT audio_id FROM audio_tags)")
    elif p.recorte == "relevancia":
        w.append(f"({REL_SQL}) >= ?")
        prm.append(p.relevancia_min)
    elif p.recorte == "fatos_confirmados":
        w.append("a.id IN (SELECT audio_id FROM fatos WHERE estado = 'confirmado')")
    return " AND ".join(w), prm


def nome_conversa(c: sqlite3.Row | dict) -> str:
    return c["rotulo"] or c["nome"] or format_phone(c["numero"]) or c["jid"]


def resumo_selecao(conn: sqlite3.Connection, p: ParamsMarkdown, tz: str) -> list[dict]:
    """Uma linha por conversa com itens na seleção: contagem, texto (caracteres) e período. É a base da prévia e do
    índice do pacote; ordem fixa por id."""
    wc, pc = _filtro_conversas(p)
    wi, pi = _filtro_itens(p, tz)
    rows = conn.execute(
        f"""SELECT c.id, c.rotulo, c.nome, c.numero, c.jid, c.tipo, c.app, c.conta_id,
                   coalesce(ct.rotulo, ct.numero) AS conta, {_CATEGORIA} AS categoria,
                   count(*) AS itens, sum({_CAMPOS_TEXTO}) AS caracteres,
                   min(a.ts_utc) AS inicio, max(a.ts_utc) AS fim
            {_FROM} WHERE {wc} AND {wi} GROUP BY c.id ORDER BY c.id""",
        pc + pi,
    ).fetchall()
    return [dict(r) | {"nome": nome_conversa(r)} for r in rows]


def tokens_estimados(caracteres: int | None, itens: int) -> int:
    return estimar_tokens("x" * int(caracteres or 0)) + itens * TOKENS_POR_ITEM


def itens_por_tipo(conn: sqlite3.Connection, p: ParamsMarkdown, tz: str) -> dict[str, int]:
    wc, pc = _filtro_conversas(p)
    wi, pi = _filtro_itens(p, tz)
    return {
        t: n
        for t, n in conn.execute(
            f"SELECT coalesce(a.tipo, 'audio') AS t, count(*) {_FROM} WHERE {wc} AND {wi} GROUP BY t ORDER BY t",
            pc + pi,
        )
    }


# Os itens de uma conversa: o mesmo FROM e a mesma ordem para quem lê os itens e para quem só quer os ids.
_FROM_ITENS = """FROM audios a JOIN conversas c ON c.id = a.conversa_id
    LEFT JOIN nomes_fonte nf ON nf.chave = a.remetente
    LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes r ON r.audio_id = a.id"""
_ORDEM_ITENS = "a.ts_epoch IS NULL, a.ts_epoch, a.id"


def ids_da_conversa(conn: sqlite3.Connection, p: ParamsMarkdown, tz: str, conversa_id: int) -> list[int]:
    """Os ids da seleção numa conversa, na ordem do pacote, para recortar uma janela sem carregar os itens.

    Vêm todos numa linha só: o sqlite3 solta e retoma o GIL a cada linha devolvida, e várias chamadas do MCP lendo
    conversas de dezenas de milhares de itens ao mesmo tempo passavam o tempo se revezando em vez de trabalhar."""
    wi, pi = _filtro_itens(p, tz)
    # ORDER BY dentro do agregado (SQLite 3.44+): é o único jeito de a ordem do resultado ser garantida.
    ids = conn.execute(
        f"SELECT json_group_array(a.id ORDER BY {_ORDEM_ITENS}) {_FROM_ITENS} WHERE a.conversa_id = ? AND {wi}",
        [conversa_id, *pi],
    ).fetchone()[0]
    return json.loads(ids)


def itens_da_conversa(
    conn: sqlite3.Connection, p: ParamsMarkdown, tz: str, conversa_id: int, *, ids: list[int] | None = None
) -> list[sqlite3.Row]:
    """Os itens da seleção numa conversa, na ordem do pacote. ``ids`` restringe a esses itens (lista vazia: nenhum)."""
    wi, pi = _filtro_itens(p, tz)
    onde, prm = "a.conversa_id = ?", [conversa_id]
    if ids is not None:
        marcas, v = _lista(ids)
        # o "+" tira o índice da conversa do plano: busca pelos ids em vez de varrer a conversa inteira
        onde, prm = f"+a.conversa_id = ? AND a.id IN {marcas}", [conversa_id, *v]
    return conn.execute(
        f"""SELECT a.id, a.ts_utc, a.ts_fonte, a.tipo, a.app, a.duracao, a.transcricao, a.confianca,
                   a.status_transcricao, a.transcricao_versao, a.texto, a.remetente, a.de_titular,
                   coalesce(nf.nome_fonte, a.remetente_nome) AS remetente_nome, a.encaminhada, a.deleted, a.carved,
                   a.estado_origem, a.resposta_id, a.duplicata_de, a.detalhes, a.nome, a.sha256, a.fonte_id
            {_FROM_ITENS}
            WHERE {onde} AND {wi} ORDER BY {_ORDEM_ITENS}""",
        [*prm, *pi],
    ).fetchall()


# "Relevante" na lista de conversas: relevância 2 ou 3 da triagem (já com o ajuste do analista), na escala do recorte.
REL_RELEVANTE = 2


def conversas_selecionaveis(conn: sqlite3.Connection) -> list[dict]:
    """Todas as conversas do caso (diálogo, e-mail e acervo) para o analista marcar: categoria, conta, fontes e
    contagem só das fontes ativas e das mensagens principais, numa consulta só."""
    rows = conn.execute(
        f"""SELECT c.id, c.rotulo, c.nome, c.numero, c.jid, c.tipo, c.app, c.conta_id,
                   coalesce(ct.rotulo, ct.numero) AS conta, {_CATEGORIA} AS categoria,
                   count(*) AS itens, min(a.ts_utc) AS inicio, max(a.ts_utc) AS fim,
                   group_concat(DISTINCT a.fonte_id) AS fontes,
                   sum(CASE WHEN ({REL_SQL}) >= {REL_RELEVANTE} THEN 1 ELSE 0 END) AS relevantes
            FROM audios a JOIN conversas c ON c.id = a.conversa_id LEFT JOIN contas ct ON ct.id = c.conta_id
                 LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes r ON r.audio_id = a.id
            WHERE {ativa()} AND {principal()} GROUP BY c.id ORDER BY c.id"""
    ).fetchall()
    return [
        {
            "id": r["id"],
            "nome": nome_conversa(r),
            "tipo": r["tipo"],
            "categoria": r["categoria"],
            "conta_id": r["conta_id"],
            "conta": r["conta"],
            "fontes": sorted(int(x) for x in (r["fontes"] or "").split(",") if x),
            "itens": r["itens"],
            "relevantes": r["relevantes"] or 0,
            "inicio": r["inicio"],
            "fim": r["fim"],
        }
        for r in rows
    ]
