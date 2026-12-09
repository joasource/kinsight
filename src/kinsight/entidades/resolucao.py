"""Sugestões de identificação: sementes, regras e IA.

Nada aqui confirma identidade. As **sementes** registram o que a extração já prova (o telefone de cada
conta apreendida) e o que o briefing descreve (alvos, como sugestão). As **regras** propõem o óbvio
(mesmo telefone, mesmo nome já confirmado). A **IA** recebe cada nome citado com o contexto dos áudios
e a lista de pessoas possíveis, e devolve uma sugestão com justificativa e os áudios que a sustentam.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from kinsight.casos import ConfigCaso
from kinsight.db import now_iso
from kinsight.entidades import (
    ENTIDADE_DA_MENCAO,
    _nome_conversa,
    _valor_exibicao,
    adicionar_id,
    criar,
    mesmo_telefone,
    nomear_genericos,
    norm_id,
    resolver,
    rotulo_do_numero,
)
from kinsight.ingest.paths import format_phone
from kinsight.llm.provedores import ErroLLM, Provedor
from kinsight.pipeline.analise import normalizar

TIPOS_CANDIDATOS = ("pessoa", "telefone", "empresa")
MAX_OPCOES = 15
MAX_AUDIOS_CONTEXTO = 6


# ─── Candidatos ──────────────────────────────────────────────────────────────


@dataclass
class Candidato:
    tipo: str
    norm: str
    valor: str
    conversa_id: int
    n: int
    audios: list[int] = field(default_factory=list)

    @property
    def chave(self) -> str:
        return f"{self.tipo}|{self.norm}|{self.conversa_id}"


def candidatos(conn: sqlite3.Connection, tipos: tuple[str, ...] = TIPOS_CANDIDATOS) -> list[Candidato]:
    """Menções (por conversa) ainda sem resolução confirmada ou sugerida, das mais citadas às menos."""
    rows = conn.execute(
        f"""
        SELECT m.tipo, m.valor_norm, coalesce(a.conversa_id, 0) AS conversa_id, count(*) AS n,
               group_concat(DISTINCT m.audio_id) AS audios
        FROM mencoes m JOIN audios a ON a.id = m.audio_id
        WHERE m.tipo IN ({",".join("?" * len(tipos))}) AND length(m.valor_norm) >= 2 AND NOT EXISTS (
            SELECT 1 FROM resolucoes r WHERE r.mencao_tipo = m.tipo AND r.mencao_norm = m.valor_norm
              AND (r.conversa_id = 0 OR r.conversa_id = a.conversa_id) AND r.estado IN ('confirmado', 'sugerido'))
        GROUP BY m.tipo, m.valor_norm, a.conversa_id ORDER BY n DESC""",
        tipos,
    ).fetchall()
    return [
        Candidato(
            r["tipo"],
            r["valor_norm"],
            _valor_exibicao(conn, r["tipo"], r["valor_norm"]),
            r["conversa_id"],
            r["n"],
            sorted(int(x) for x in r["audios"].split(",")),
        )
        for r in rows
    ]


# ─── Sementes ────────────────────────────────────────────────────────────────


def semear_contas(conn: sqlite3.Connection, usuario: str | None) -> int:
    """Uma pessoa por conta apreendida (titular), identificada pelo número da conta e com o nome que o
    analista deu ao número; titulares ainda com nome provisório recebem o nome real, se já houver."""
    n = 0
    for ct in conn.execute("SELECT * FROM contas WHERE coalesce(app, '') != 'aparelho'").fetchall():
        existe = conn.execute(
            "SELECT 1 FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id WHERE i.tipo = 'telefone' "
            "AND i.valor_norm = ? AND e.estado IN ('ativa', 'sugerida')",
            (ct["numero"],),
        ).fetchone()
        if existe:
            continue
        ids = [("telefone", ct["numero"])] + ([("email", ct["email"])] if ct["email"] else [])
        criar(
            conn,
            "pessoa",
            rotulo_do_numero(conn, ct["numero"]) or f"Titular da conta {format_phone(ct['numero'])}",
            usuario=usuario,
            origem="conta",
            descricao="Titular da conta de WhatsApp apreendida (número da própria conta).",
            ids=ids,
        )
        n += 1
    nomear_genericos(conn, usuario=usuario)
    return n


# ─── Regras ──────────────────────────────────────────────────────────────────


def _indice_nomes(conn: sqlite3.Connection) -> dict[str, set[int]]:
    idx: dict[str, set[int]] = {}
    for r in conn.execute(
        "SELECT i.valor_norm, i.entidade_id FROM entidade_ids i JOIN entidades e ON "
        "e.id = i.entidade_id WHERE i.tipo IN ('nome', 'apelido') AND i.estado = 'confirmado' "
        "AND e.estado = 'ativa'"
    ):
        idx.setdefault(r[0], set()).add(r[1])
    return idx


def _telefones(conn: sqlite3.Connection) -> list[tuple[int, str]]:
    return [
        (r[0], r[1])
        for r in conn.execute(
            "SELECT i.entidade_id, i.valor_norm FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id "
            "WHERE i.tipo = 'telefone' AND i.estado = 'confirmado' AND e.estado = 'ativa'"
        )
    ]


def aplicar_regras(conn: sqlite3.Connection, cands: list[Candidato]) -> set[str]:
    """Sugestões diretas. Devolve as chaves dos candidatos que receberam sugestão."""
    nomes, fones = _indice_nomes(conn), _telefones(conn)
    tipo_ent = dict(conn.execute("SELECT id, tipo FROM entidades"))
    nome_ent = dict(conn.execute("SELECT id, nome FROM entidades"))
    feitos: set[str] = set()
    for c in cands:
        if c.tipo == "telefone":
            achados = {eid for eid, t in fones if mesmo_telefone(t, c.norm)}
            if len(achados) == 1:
                eid = achados.pop()
                resolver(
                    conn,
                    eid,
                    c.tipo,
                    c.valor,
                    c.conversa_id,
                    origem="regra",
                    confianca="alta",
                    justificativa=f"O número citado ({c.valor}) é telefone confirmado de {nome_ent[eid]}.",
                    evidencias=c.audios[:8],
                    mencao_norm=c.norm,
                )
                feitos.add(c.chave)
            continue
        achados = {eid for eid in nomes.get(c.norm, set()) if tipo_ent.get(eid) == ENTIDADE_DA_MENCAO[c.tipo]}
        if len(achados) == 1:
            eid = achados.pop()
            resolver(
                conn,
                eid,
                c.tipo,
                c.valor,
                c.conversa_id,
                origem="regra",
                confianca="media",
                justificativa=f"“{c.valor}” é nome ou apelido confirmado de {nome_ent[eid]} (o mesmo nome "
                "pode designar outra pessoa: confira o contexto).",
                evidencias=c.audios[:8],
                mencao_norm=c.norm,
            )
            feitos.add(c.chave)
    return feitos


# ─── Semelhança de nomes (para escolher as opções mostradas à IA) ────────────

_DIMINUTIVOS = ("zinho", "zinha", "inho", "inha")
_EQUIVALENTES = {"jr": "junior", "jun": "junior"}


def _base(palavra: str) -> str:
    for suf in _DIMINUTIVOS:
        if palavra.endswith(suf) and len(palavra) - len(suf) >= 3:
            palavra = palavra[: -len(suf)]
            break
    return _EQUIVALENTES.get(palavra, palavra)


def nomes_parecidos(a: str, b: str) -> bool:
    """ "juninho" ~ "junior", "julinho" ~ "julio", "joao" ~ "joao pedro"."""
    ta, tb = [_base(t) for t in a.split()], [_base(t) for t in b.split()]
    for x in ta:
        for y in tb:
            if x == y or (min(len(x), len(y)) >= 3 and (x.startswith(y) or y.startswith(x))):
                return True
    return False


# ─── IA ──────────────────────────────────────────────────────────────────────

SISTEMA = """\
Você é analista de inteligência policial e ajuda a identificar quem é citado em áudios de WhatsApp \
apreendidos. O material são transcrições automáticas, com erros de reconhecimento.

## Objeto da investigação (briefing)
{briefing}

## Tarefa
Você recebe um nome, apelido ou telefone citado em uma conversa, os trechos dos áudios em que aparece e \
uma lista de pessoas já cadastradas no caso. Diga se a menção provavelmente designa uma delas.

## Regras
- Escolha uma pessoa da lista ("escolha" = id) só se o texto sustentar: nome ou apelido compatível E \
assunto, relação ou papel coerentes com o que se sabe dela.
- Apelidos comuns ("Júnior", "Juninho", "o menino", "meu irmão") sem outros elementos: confiança "baixa".
- Se a memória da conversa ou os áudios tratam a menção e uma pessoa da lista como pessoas diferentes, não \
as associe.
- Se ninguém da lista servir: "escolha" = 0. Se a pessoa citada tiver papel relevante nos áudios, proponha \
cadastrá-la ("nova" = true): em "nome_sugerido" só o nome ou apelido mais completo que o texto permitir \
(sem descrição, cargo ou parênteses) e em "descricao" o papel dela nos áudios, em até 20 palavras.
- "confianca": quão seguro é associar à pessoa escolhida; para cadastro novo, quão seguro é que se trata de \
alguém diferente de todos da lista.
- Isto é uma sugestão para um analista confirmar: nunca trate a identidade como certa.
- "justificativa": uma ou duas frases com os elementos do texto que levaram à sugestão; se descartou alguém \
da lista com nome parecido (por exemplo um alvo), diga por quê.
- "audios": números dos áudios que sustentam a sugestão (só os recebidos)."""

ESQUEMA = {
    "type": "object",
    "properties": {
        "escolha": {"type": "integer"},
        "nova": {"type": "boolean"},
        "nome_sugerido": {"type": "string"},
        "descricao": {"type": "string"},
        "confianca": {"type": "string", "enum": ["alta", "media", "baixa"]},
        "justificativa": {"type": "string"},
        "audios": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["escolha", "nova", "nome_sugerido", "descricao", "confianca", "justificativa", "audios"],
    "additionalProperties": False,
}

SISTEMA_BRIEFING = """\
Você extrai de um briefing de investigação policial as pessoas e empresas nele descritas, para cadastro. \
Copie nomes, apelidos, telefones e documentos exatamente como aparecem; não invente nada. "alvo" = true \
para investigados; false para pessoas apenas citadas (vítimas, testemunhas, parentes). "descricao": o \
papel da pessoa segundo o briefing, em até 25 palavras."""

ESQUEMA_BRIEFING = {
    "type": "object",
    "properties": {
        "entidades": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tipo": {"type": "string", "enum": ["pessoa", "empresa"]},
                    "nome": {"type": "string"},
                    "apelidos": {"type": "array", "items": {"type": "string"}},
                    "telefones": {"type": "array", "items": {"type": "string"}},
                    "documentos": {"type": "array", "items": {"type": "string"}},
                    "descricao": {"type": "string"},
                    "alvo": {"type": "boolean"},
                },
                "required": ["tipo", "nome", "apelidos", "telefones", "documentos", "descricao", "alvo"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["entidades"],
    "additionalProperties": False,
}


class ConsultaIA:
    """Chamada ao modelo com registro (resolucoes_ia ou sintese_ia) e reaproveitamento de pedido idêntico."""

    TABELAS = ("resolucoes_ia", "sintese_ia")

    def __init__(
        self,
        conn: sqlite3.Connection,
        prov: Provedor,
        tabela: str = "resolucoes_ia",
        cache_extra: sqlite3.Connection | None = None,
        reusar: bool = True,
    ):
        if tabela not in self.TABELAS:
            raise ValueError(tabela)
        self.conn, self.prov, self.tabela = conn, prov, tabela
        self.cache_extra = cache_extra  # outro banco só para consulta (ex.: o do caso, numa comparação em rascunho)
        self.reusar = reusar  # False: chama o modelo mesmo com pedido idêntico já respondido (e grava por cima)
        self.ultimo_id: int | None = None
        self.chamadas = self.reaproveitadas = self.tokens_entrada = self.tokens_saida = 0

    def __call__(self, chave: str, mensagens: list[dict], esquema: dict, nome: str) -> dict:
        bruto = json.dumps(
            {"modelo": self.prov.perfil.modelo, "m": mensagens, "s": esquema}, ensure_ascii=False, sort_keys=True
        )
        h = hashlib.sha256(bruto.encode()).hexdigest()
        antes = (
            self.reusar
            and self.conn.execute(
                f"SELECT id, resposta FROM {self.tabela} WHERE entrada_hash = ? AND resposta IS NOT NULL", (h,)
            ).fetchone()
        )
        if antes:
            self.reaproveitadas += 1
            self.ultimo_id = antes[0]
            return json.loads(antes[1])
        if (
            self.reusar
            and self.cache_extra is not None
            and (
                antes := self.cache_extra.execute(
                    f"SELECT resposta FROM {self.tabela} WHERE entrada_hash = ? AND resposta IS NOT NULL", (h,)
                ).fetchone()
            )
        ):
            self.reaproveitadas += 1
            self.ultimo_id = None
            return json.loads(antes[0])
        t0 = time.monotonic()
        r = self.prov.gerar(mensagens, esquema, nome)
        self.chamadas += 1
        self.tokens_entrada += r.tokens_entrada
        self.tokens_saida += r.tokens_saida
        self.ultimo_id = self.conn.execute(
            f"INSERT OR REPLACE INTO {self.tabela}(chave, entrada_hash, modelo, pedido, resposta, tokens_entrada, "
            "tokens_saida, duracao_s, criado_em) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                chave,
                h,
                r.modelo or self.prov.perfil.modelo,
                json.dumps(mensagens, ensure_ascii=False),
                json.dumps(r.dados, ensure_ascii=False),
                r.tokens_entrada,
                r.tokens_saida,
                round(time.monotonic() - t0, 2),
                now_iso(),
            ),
        ).lastrowid
        return r.dados


def extrair_do_briefing(conn: sqlite3.Connection, ia: ConsultaIA, config: ConfigCaso, usuario: str | None) -> int:
    """Alvos e pessoas do briefing viram entidades sugeridas (uma vez por texto de briefing)."""
    briefing = (config.briefing or "").strip()
    if not briefing:
        return 0
    dados = ia(
        "briefing",
        [{"role": "system", "content": SISTEMA_BRIEFING}, {"role": "user", "content": briefing}],
        ESQUEMA_BRIEFING,
        "entidades_briefing",
    )
    n = 0
    for e in dados.get("entidades") or []:
        nome = " ".join(str(e.get("nome") or "").split())
        if not nome or e.get("tipo") not in ("pessoa", "empresa"):
            continue
        existe = conn.execute(
            "SELECT e.id FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id WHERE i.tipo = 'nome' "
            "AND i.valor_norm = ? AND e.estado IN ('ativa', 'sugerida')",
            (normalizar(nome),),
        ).fetchone()
        ids = (
            [("apelido", a) for a in e.get("apelidos") or []]
            + [("telefone", t) for t in e.get("telefones") or []]
            + [("documento", d) for d in e.get("documentos") or []]
        )
        if existe:
            for t, v in ids:
                adicionar_id(
                    conn, existe[0], t, v, origem="briefing", estado="sugerido", usuario=usuario, auditar=False
                )
            continue
        criar(
            conn,
            e["tipo"],
            nome,
            usuario=usuario,
            origem="briefing",
            estado="sugerida",
            alvo=bool(e.get("alvo")),
            descricao=(e.get("descricao") or "").strip() or None,
            justificativa="Extraída do briefing do caso pela IA.",
            ids=ids,
        )
        n += 1
    return n


def _opcoes(conn: sqlite3.Connection, c: Candidato) -> list[dict]:
    """Pessoas mostradas à IA: alvos, nomes parecidos, interlocutor da conversa e titular da conta."""
    tipo = ENTIDADE_DA_MENCAO[c.tipo]
    ents = {
        r["id"]: dict(r)
        for r in conn.execute(
            "SELECT id, nome, alvo, descricao, estado FROM entidades "
            "WHERE tipo = ? AND estado IN ('ativa', 'sugerida')",
            (tipo,),
        )
    }
    if not ents:
        return []
    ids_por_ent: dict[int, list[tuple[str, str, str]]] = {}
    for r in conn.execute("SELECT entidade_id, tipo, valor, valor_norm FROM entidade_ids WHERE estado != 'rejeitado'"):
        if r[0] in ents:
            ids_por_ent.setdefault(r[0], []).append((r[1], r[2], r[3]))
    conversa = conn.execute("SELECT numero, conta_id FROM conversas WHERE id = ?", (c.conversa_id,)).fetchone()
    numeros = {n for n in (conversa["numero"] if conversa else None,) if n}
    if conversa and conversa["conta_id"]:
        numeros |= {r[0] for r in conn.execute("SELECT numero FROM contas WHERE id = ?", (conversa["conta_id"],))}
    pontos: dict[int, int] = {}
    for eid, e in ents.items():
        idents = ids_por_ent.get(eid, [])
        p = 0
        if e["alvo"]:
            p += 2
        if any(t in ("nome", "apelido") and nomes_parecidos(c.norm, vn) for t, _, vn in idents):
            p += 3
        if c.tipo == "telefone" and any(t == "telefone" and mesmo_telefone(vn, c.norm) for t, _, vn in idents):
            p += 5
        if any(t == "telefone" and vn in numeros for t, _, vn in idents):
            p += 1
        if p:
            pontos[eid] = p
    escolhidos = sorted(pontos, key=lambda i: (-pontos[i], ents[i]["nome"]))[:MAX_OPCOES]
    out = []
    for eid in escolhidos:
        idents = ids_por_ent.get(eid, [])
        papel = (
            "interlocutor desta conversa"
            if any(t == "telefone" and vn == (conversa["numero"] if conversa else "") for t, _, vn in idents)
            else (
                "titular da conta onde está esta conversa"
                if any(t == "telefone" and vn in numeros for t, _, vn in idents)
                else None
            )
        )
        out.append(
            {
                "id": eid,
                "nome": ents[eid]["nome"],
                "alvo": bool(ents[eid]["alvo"]),
                "apelidos": [v for t, v, _ in idents if t == "apelido"][:6],
                "telefones": [format_phone(vn) for t, _, vn in idents if t == "telefone"][:3],
                "descricao": ents[eid]["descricao"],
                "papel": papel,
            }
        )
    return out


def _contexto(conn: sqlite3.Connection, c: Candidato) -> str:
    conv = conn.execute("SELECT * FROM conversas WHERE id = ?", (c.conversa_id,)).fetchone()
    linhas = [
        f"## Menção\n“{c.valor}” ({'telefone' if c.tipo == 'telefone' else c.tipo}), citada {c.n} vez(es) "
        f"na conversa {_nome_conversa(conv) or '(sem conversa)'}" + (f" ({conv['tipo']})" if conv else "") + "."
    ]
    mem = conn.execute("SELECT memoria FROM memorias_conversa WHERE conversa_id = ?", (c.conversa_id,)).fetchone()
    if mem:
        papeis = [
            p
            for p in json.loads(mem[0]).get("pessoas") or []
            if nomes_parecidos(c.norm, normalizar(str(p.get("nome", ""))))
        ]
        if papeis:
            linhas.append("\n## O que a memória da conversa diz")
            linhas += [f"- {p.get('nome')}: {p.get('papel')}" for p in papeis[:4]]
    linhas.append("\n## Áudios em que aparece")
    for a in conn.execute(
        "SELECT a.id, a.ts_local, l.resumo, l.trechos FROM audios a LEFT JOIN llm_itens l ON l.audio_id = a.id "
        "WHERE a.id IN (SELECT value FROM json_each(?)) ORDER BY l.relevancia DESC, a.ts_epoch LIMIT ?",
        (json.dumps(c.audios), MAX_AUDIOS_CONTEXTO),
    ):
        trechos = [t["texto"] for t in json.loads(a["trechos"] or "[]")][:2]
        linhas.append(
            f"[áudio {a['id']}] {(a['ts_local'] or '')[:10]} · {a['resumo'] or ''}"
            + ("".join(f"\n    “{t}”" for t in trechos))
        )
    return "\n".join(linhas)


def _texto_opcoes(opcoes: list[dict]) -> str:
    if not opcoes:
        return "## Pessoas cadastradas\n(nenhuma pessoa parecida cadastrada)"
    linhas = ["## Pessoas cadastradas (possíveis)"]
    for o in opcoes:
        extras = [
            x
            for x in (
                "ALVO" if o["alvo"] else None,
                f"apelidos: {', '.join(o['apelidos'])}" if o["apelidos"] else None,
                f"telefones: {', '.join(o['telefones'])}" if o["telefones"] else None,
                o["papel"],
                o["descricao"],
            )
            if x
        ]
        linhas.append(f"[id {o['id']}] {o['nome']}" + (f" — {' — '.join(extras)}" if extras else ""))
    return "\n".join(linhas)


@dataclass
class ResultadoIA:
    consultados: int = 0
    associados: int = 0
    novas: int = 0
    sem_sugestao: int = 0
    falhas: int = 0


def sugerir_com_ia(
    conn: sqlite3.Connection,
    ia: ConsultaIA,
    config: ConfigCaso,
    cands: list[Candidato],
    usuario: str | None,
    progresso: Callable[[int, int], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> ResultadoIA:
    sistema = SISTEMA.format(briefing=(config.briefing or "").strip() or "(não informado)")
    res = ResultadoIA()
    novas_nesta: dict[str, int] = {}
    for i, c in enumerate(cands):
        if progresso:
            progresso(i, len(cands))
        opcoes = _opcoes(conn, c)
        msgs = [
            {"role": "system", "content": sistema},
            {"role": "user", "content": _contexto(conn, c) + "\n\n" + _texto_opcoes(opcoes) + "\n\nResponda em JSON."},
        ]
        try:
            d = ia(c.chave, msgs, ESQUEMA, "identificacao")
        except ErroLLM as e:
            res.falhas += 1
            if log:
                log(f"“{c.valor}” (conversa {c.conversa_id}): falha na IA: {e}", "aviso")
            conn.commit()
            continue
        res.consultados += 1
        validos = {o["id"] for o in opcoes}
        audios = [a for a in d.get("audios") or [] if a in c.audios] or c.audios[:5]
        just = (d.get("justificativa") or "").strip() or None
        conf = d.get("confianca") if d.get("confianca") in ("alta", "media", "baixa") else "baixa"
        if d.get("escolha") in validos:
            resolver(
                conn,
                d["escolha"],
                c.tipo,
                c.valor,
                c.conversa_id,
                origem="llm",
                confianca=conf,
                justificativa=just,
                evidencias=audios,
                mencao_norm=c.norm,
            )
            res.associados += 1
        elif d.get("nova") and c.tipo != "telefone":
            nome = re.sub(r"\s*[(\[].*?[)\]]", "", str(d.get("nome_sugerido") or ""))  # sem "(papel)"
            nome = " ".join(nome.split()) or c.valor
            chave_nome = normalizar(nome)
            ja_sugerida = conn.execute(
                "SELECT e.id FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id WHERE i.tipo = 'nome' "
                "AND i.valor_norm = ? AND e.estado = 'sugerida' AND e.origem = 'llm'",
                (chave_nome,),
            ).fetchone()
            eid = novas_nesta.get(chave_nome) or (ja_sugerida[0] if ja_sugerida else None)
            if eid is None:
                ids = [("apelido", c.valor)] if normalizar(c.valor) != chave_nome else []
                eid = criar(
                    conn,
                    ENTIDADE_DA_MENCAO[c.tipo],
                    nome,
                    usuario=usuario,
                    origem="llm",
                    estado="sugerida",
                    descricao=(d.get("descricao") or "").strip() or None,
                    justificativa=just,
                    ids=ids,
                )
                res.novas += 1
            novas_nesta[chave_nome] = eid
            resolver(
                conn,
                eid,
                c.tipo,
                c.valor,
                c.conversa_id,
                origem="llm",
                confianca=conf,
                justificativa=just,
                evidencias=audios,
                mencao_norm=c.norm,
            )
        else:
            res.sem_sugestao += 1
        conn.commit()
    if progresso:
        progresso(len(cands), len(cands))
    return res


def para_ia(cands: list[Candidato], feitos: set[str], min_mencoes: int, limite: int | None) -> list[Candidato]:
    out = [c for c in cands if c.chave not in feitos and c.n >= min_mencoes and c.tipo in ENTIDADE_DA_MENCAO]
    return out[:limite] if limite else out


def norm_mencao(tipo: str, valor: str) -> str:
    return norm_id("telefone", valor) if tipo == "telefone" else normalizar(valor)
