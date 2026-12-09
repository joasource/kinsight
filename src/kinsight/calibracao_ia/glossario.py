"""Glossário do caso: quem é quem e o que os termos querem dizer, segundo o analista.

Entram no pedido à IA só os termos **confirmados** e só nos trechos em que aparecem (o pedido continua pequeno
mesmo com um glossário grande, e os trechos sem nenhum termo ficam idênticos, com a resposta reaproveitada).
Os nomes e apelidos confirmados em Pessoas entram sozinhos, sem precisar cadastrar de novo.

O significado é sempre apresentado à IA como provável; as citações continuam literais.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field

from kinsight.db import now_iso
from kinsight.llm.provedores import ErroLLM as ErroLLMBase

TIPOS = ("pessoa", "empresa", "lugar", "codigo", "giria", "outro")
ROTULO_TIPO = {
    "pessoa": "pessoa",
    "empresa": "empresa",
    "lugar": "lugar",
    "codigo": "termo em código",
    "giria": "gíria",
    "outro": "outro",
}
MIN_CARACTERES = 3  # termos mais curtos casariam com palavras comuns
MAX_POR_TRECHO = 25


def normalizar(texto: str) -> str:
    from kinsight.pipeline.analise import normalizar as _n

    return _n(texto or "")


@dataclass
class Termo:
    termo: str
    tipo: str
    significado: str
    variantes: list[str] = field(default_factory=list)
    origem: str = "glossario"  # glossario | pessoas

    @property
    def normas(self) -> list[str]:
        vistos: list[str] = []
        for t in (self.termo, *self.variantes):
            n = normalizar(t)
            if len(n) >= MIN_CARACTERES and n not in vistos:
                vistos.append(n)
        return vistos

    def linha(self) -> str:
        outras = [v for v in self.variantes if normalizar(v) != normalizar(self.termo)]
        tambem = f" (também escrito: {', '.join(f'“{v}”' for v in outras[:6])})" if outras else ""
        return f"- “{self.termo}”{tambem} — {ROTULO_TIPO.get(self.tipo, self.tipo)}: {self.significado}"


def carregar(conn: sqlite3.Connection) -> list[Termo]:
    """Termos confirmados do glossário e, de Pessoas, nomes e apelidos confirmados de entidades ativas."""
    termos: list[Termo] = []
    usados: set[str] = set()
    for r in conn.execute("""
            SELECT g.*, e.nome AS e_nome, e.alvo AS e_alvo FROM glossario g
            LEFT JOIN entidades e ON e.id = g.entidade_id AND e.estado = 'ativa'
            WHERE g.estado = 'confirmado' ORDER BY g.id"""):
        sig = (r["significado"] or "").strip()
        if r["e_nome"]:
            ent = r["e_nome"] + (" (investigado)" if r["e_alvo"] else "")
            sig = f"{ent}{f'; {sig}' if sig and normalizar(sig) != normalizar(r['e_nome']) else ''}"
        if not sig:
            continue
        t = Termo(r["termo"], r["tipo"], sig, json.loads(r["variantes"] or "[]"))
        termos.append(t)
        usados |= set(t.normas)
    for r in conn.execute("""
            SELECT e.id, e.nome, e.tipo, e.alvo, i.valor FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id
            WHERE e.estado = 'ativa' AND i.estado = 'confirmado' AND i.tipo IN ('apelido', 'nome')
            ORDER BY e.alvo DESC, e.id, i.id"""):
        n = normalizar(r["valor"])
        if len(n) < MIN_CARACTERES or n in usados or n == normalizar(r["nome"]):
            continue
        usados.add(n)
        tipo = {"pessoa": "pessoa", "empresa": "empresa", "local": "lugar"}.get(r["tipo"], "outro")
        termos.append(
            Termo(r["valor"], tipo, f"pode ser {r['nome']}" + (" (investigado)" if r["alvo"] else ""), origem="pessoas")
        )
    return termos


def assinatura(termos: list[Termo]) -> str | None:
    if not termos:
        return None
    bruto = json.dumps([[t.termo, t.tipo, t.significado, t.variantes] for t in termos], ensure_ascii=False)
    return hashlib.sha256(bruto.encode()).hexdigest()[:16]


def do_texto(termos: list[Termo], texto: str) -> list[Termo]:
    """Termos que aparecem no texto (palavra inteira, sem acento e sem diferença de maiúsculas)."""
    alvo = f" {normalizar(texto)} "
    return [t for t in termos if any(f" {n} " in alvo for n in t.normas)][:MAX_POR_TRECHO]


def secao(termos: list[Termo]) -> str:
    return (
        "## Glossário do caso (confirmado pelo analista)\n"
        "Termos que aparecem neste trecho e o significado provável segundo o analista. Use para entender quem "
        "é quem e o que os termos indicam, mas trate o significado como provável, não como fato. Nos "
        '"trechos", continue copiando o texto exatamente como está escrito.\n' + "\n".join(t.linha() for t in termos)
    )


def com_glossario(conteudo: str, termos: list[Termo]) -> str:
    """Pedido do bloco com a seção do glossário antes dos itens (sem termos no trecho: o mesmo pedido)."""
    achados = do_texto(termos, conteudo) if termos else []
    if not achados:
        return conteudo
    marca = "\n## Itens\n"
    i = conteudo.find(marca)
    if i < 0:
        return conteudo + "\n\n" + secao(achados)
    return conteudo[:i] + "\n" + secao(achados) + "\n" + conteudo[i:]


# ─── Cadastro ────────────────────────────────────────────────────────────────

ESTADOS = ("sugerido", "confirmado", "ignorado")


def _ocupados(conn: sqlite3.Connection, exceto: int | None = None) -> dict[str, int]:
    """Grafia normalizada → id do termo do glossário que já a usa (termo ou variante)."""
    out: dict[str, int] = {}
    for r in conn.execute("SELECT id, termo, variantes FROM glossario"):
        if r["id"] == exceto:
            continue
        for t in (r["termo"], *json.loads(r["variantes"] or "[]")):
            out.setdefault(normalizar(t), r["id"])
    return out


def _limpar_variantes(termo: str, variantes: list[str]) -> list[str]:
    vistos, out = {normalizar(termo)}, []
    for v in variantes:
        v = " ".join(str(v).split())[:120]
        n = normalizar(v)
        if n and n not in vistos:
            vistos.add(n)
            out.append(v)
    return out[:20]


def listar(conn: sqlite3.Connection, estado: str | None = None) -> list[dict]:
    sql = """SELECT g.*, e.nome AS entidade_nome, e.alvo AS entidade_alvo FROM glossario g
             LEFT JOIN entidades e ON e.id = g.entidade_id"""
    rows = conn.execute(
        sql
        + (" WHERE g.estado = ?" if estado else "")
        + " ORDER BY CASE g.estado WHEN 'sugerido' THEN 0 WHEN 'confirmado' THEN 1 ELSE 2 END, "
        "coalesce(g.ocorrencias, 0) DESC, g.termo",
        (estado,) if estado else (),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["variantes"] = json.loads(d["variantes"] or "[]")
        d["exemplos"] = json.loads(d["exemplos"] or "[]")
        out.append(d)
    return out


def exemplos(conn: sqlite3.Connection, termo_id: int, limite: int = 3) -> list[dict]:
    """Trechos dos itens onde o termo aparece (para o analista decidir)."""
    from kinsight.pipeline.conteudo import conteudos

    g = conn.execute("SELECT * FROM glossario WHERE id = ?", (termo_id,)).fetchone()
    if g is None:
        raise LookupError("Termo não encontrado.")
    ids = json.loads(g["exemplos"] or "[]")
    if not ids:
        return []
    rows = conn.execute(
        f"SELECT id, tipo, transcricao, texto, ts_local, conversa_id FROM audios WHERE id IN "
        f"({','.join('?' * len(ids))})",
        ids,
    ).fetchall()
    conts = conteudos(conn, rows)
    normas = Termo(g["termo"], g["tipo"], "", json.loads(g["variantes"] or "[]")).normas
    out = []
    for r in rows:
        texto = " ".join((conts[r["id"]].citavel or conts[r["id"]].descricao).split())
        out.append(
            {
                "audio_id": r["id"],
                "conversa_id": r["conversa_id"],
                "ts": r["ts_local"],
                "tipo": r["tipo"],
                "trecho": _janela_texto(texto, normas),
            }
        )
        if len(out) >= limite:
            break
    return out


def _janela_texto(texto: str, normas: list[str], raio: int = 140) -> str:
    """Pedaço do texto em volta da primeira ocorrência do termo (busca aproximada, sem acento)."""
    import unicodedata

    plano = "".join(c for c in unicodedata.normalize("NFKD", texto.casefold()) if not unicodedata.combining(c))
    pos = -1
    if len(plano) == len(texto):  # sem caracteres que mudam de tamanho: posição vale para o texto original
        for n in normas:
            pos = plano.find(n.split()[0]) if n else -1
            if pos >= 0:
                break
    if pos < 0 or len(texto) <= 2 * raio:
        return texto[: 2 * raio] + ("…" if len(texto) > 2 * raio else "")
    ini = max(0, pos - raio)
    return ("…" if ini else "") + texto[ini : pos + raio] + ("…" if pos + raio < len(texto) else "")


def salvar(
    conn: sqlite3.Connection,
    *,
    termo_id: int | None = None,
    termo: str | None = None,
    tipo: str | None = None,
    significado: str | None = None,
    variantes: list[str] | None = None,
    entidade_id: int | None = None,
    estado: str | None = None,
    usuario: str | None = None,
    limpar_entidade: bool = False,
) -> dict:
    """Cria (termo_id None: termo do analista, já confirmado) ou altera um termo. Confirmar exige significado
    ou pessoa ligada."""
    agora = now_iso()
    atual = None
    if termo_id is not None:
        atual = conn.execute("SELECT * FROM glossario WHERE id = ?", (termo_id,)).fetchone()
        if atual is None:
            raise LookupError("Termo não encontrado.")
    novo = (
        dict(atual)
        if atual
        else {
            "termo": None,
            "tipo": "outro",
            "significado": None,
            "variantes": "[]",
            "entidade_id": None,
            "estado": "confirmado",
            "origem": "analista",
            "ocorrencias": None,
            "exemplos": None,
            "justificativa": None,
        }
    )
    if termo is not None:
        novo["termo"] = " ".join(termo.split())[:120]
    if not novo["termo"] or len(normalizar(novo["termo"])) < MIN_CARACTERES:
        raise ValueError(f"O termo precisa ter pelo menos {MIN_CARACTERES} letras ou números.")
    if tipo is not None:
        if tipo not in TIPOS:
            raise ValueError(f"Tipo inválido: {tipo}")
        novo["tipo"] = tipo
    if significado is not None:
        novo["significado"] = " ".join(significado.split())[:300] or None
    if variantes is not None:
        novo["variantes"] = json.dumps(_limpar_variantes(novo["termo"], variantes), ensure_ascii=False)
    else:
        novo["variantes"] = json.dumps(
            _limpar_variantes(novo["termo"], json.loads(novo["variantes"] or "[]")), ensure_ascii=False
        )
    if entidade_id is not None:
        if conn.execute("SELECT 1 FROM entidades WHERE id = ? AND estado = 'ativa'", (entidade_id,)).fetchone() is None:
            raise ValueError("Pessoa/entidade não encontrada (ou não está ativa).")
        novo["entidade_id"] = entidade_id
    elif limpar_entidade:
        novo["entidade_id"] = None
    if estado is not None:
        if estado not in ESTADOS:
            raise ValueError(f"Estado inválido: {estado}")
        novo["estado"] = estado
    if novo["estado"] == "confirmado" and not novo["significado"] and not novo["entidade_id"]:
        raise ValueError("Para confirmar, diga o que o termo significa ou ligue-o a uma pessoa de Pessoas.")
    norm = normalizar(novo["termo"])
    ocupados = _ocupados(conn, exceto=termo_id)
    for t in (novo["termo"], *json.loads(novo["variantes"])):
        if (outro := ocupados.get(normalizar(t))) is not None:
            o = conn.execute("SELECT termo FROM glossario WHERE id = ?", (outro,)).fetchone()
            raise ValueError(f"“{t}” já está no glossário (termo “{o['termo']}”).")
    if atual is None:
        termo_id = conn.execute(
            "INSERT INTO glossario(termo, termo_norm, variantes, tipo, significado, entidade_id, estado, origem, "
            "criado_em, atualizado_em, usuario) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                novo["termo"],
                norm,
                novo["variantes"],
                novo["tipo"],
                novo["significado"],
                novo["entidade_id"],
                novo["estado"],
                "analista",
                agora,
                agora,
                usuario,
            ),
        ).lastrowid
    else:
        conn.execute(
            "UPDATE glossario SET termo=?, termo_norm=?, variantes=?, tipo=?, significado=?, entidade_id=?, "
            "estado=?, atualizado_em=?, usuario=? WHERE id=?",
            (
                novo["termo"],
                norm,
                novo["variantes"],
                novo["tipo"],
                novo["significado"],
                novo["entidade_id"],
                novo["estado"],
                agora,
                usuario,
                termo_id,
            ),
        )
    conn.commit()
    return next(d for d in listar(conn) if d["id"] == termo_id)


def apagar(conn: sqlite3.Connection, termo_id: int) -> None:
    if conn.execute("DELETE FROM glossario WHERE id = ?", (termo_id,)).rowcount == 0:
        raise LookupError("Termo não encontrado.")
    conn.commit()


def _sugerir(
    conn: sqlite3.Connection,
    termo: str,
    tipo: str,
    *,
    variantes: list[str],
    ocorrencias: int,
    exemplos: list[int],
    justificativa: str,
    origem: str,
    significado: str | None = None,
) -> bool:
    """Grava uma sugestão nova (False se o termo ou alguma grafia já está no glossário)."""
    ocupados = _ocupados(conn)
    variantes = [v for v in _limpar_variantes(termo, variantes) if normalizar(v) not in ocupados]
    if normalizar(termo) in ocupados or len(normalizar(termo)) < MIN_CARACTERES:
        return False
    agora = now_iso()
    conn.execute(
        "INSERT INTO glossario(termo, termo_norm, variantes, tipo, significado, estado, origem, ocorrencias, "
        "exemplos, justificativa, criado_em, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            termo,
            normalizar(termo),
            json.dumps(variantes, ensure_ascii=False),
            tipo,
            significado,
            "sugerido",
            origem,
            ocorrencias,
            json.dumps(exemplos[:8]),
            justificativa[:500],
            agora,
            agora,
        ),
    )
    return True


# ─── Levantamento: menções já extraídas (sem IA) ─────────────────────────────

TIPO_DA_MENCAO = {"pessoa": "pessoa", "empresa": "empresa", "local": "lugar", "veiculo": "outro", "outro": "outro"}
MIN_OCORRENCIAS = 3
SEMELHANCA = 0.8  # "Galego"/"Galegu"; o analista desfaz agrupamentos errados ("Paulo"/"Paula")


def _conhecidos(conn: sqlite3.Connection) -> set[str]:
    """Grafias já resolvidas em Pessoas (identificadores ou menções ligadas a uma entidade)."""
    out = {r[0] for r in conn.execute("SELECT valor_norm FROM entidade_ids WHERE estado = 'confirmado'")}
    out |= {r[0] for r in conn.execute("SELECT mencao_norm FROM resolucoes WHERE estado = 'confirmado'")}
    return out


def levantar_mencoes(conn: sqlite3.Connection, *, minimo: int = MIN_OCORRENCIAS, limite: int = 150) -> int:
    """Nomes, apelidos, empresas e lugares que a análise já extraiu e que se repetem, com as grafias parecidas
    agrupadas (erros de transcrição costumam aparecer assim). Devolve quantas sugestões novas foram gravadas."""
    import difflib

    conhecidos = _conhecidos(conn)
    grupos: dict[tuple[str, str], dict] = {}
    for r in conn.execute(
        f"""
            SELECT tipo, valor_norm, max(valor) AS valor, count(DISTINCT audio_id) AS n,
                   group_concat(DISTINCT audio_id) AS ids FROM mencoes
            WHERE tipo IN ({",".join("?" * len(TIPO_DA_MENCAO))}) AND length(valor_norm) >= ?
            GROUP BY tipo, valor_norm ORDER BY n DESC""",
        (*TIPO_DA_MENCAO, MIN_CARACTERES),
    ):
        if r["valor_norm"] in conhecidos or r["valor_norm"].isdigit():
            continue
        tipo = TIPO_DA_MENCAO[r["tipo"]]
        ids = [int(x) for x in (r["ids"] or "").split(",") if x][:50]
        # Grafia parecida com um grupo já aberto (mesmo tipo): vira variante dele.
        alvo = next(
            (
                g
                for (t, n), g in grupos.items()
                if t == tipo
                and min(len(n), len(r["valor_norm"])) >= 5
                and difflib.SequenceMatcher(None, n, r["valor_norm"]).ratio() >= SEMELHANCA
            ),
            None,
        )
        if alvo is not None:
            alvo["variantes"].append(r["valor"])
            alvo["n"] += r["n"]
            alvo["ids"] += [i for i in ids if i not in alvo["ids"]]
        else:
            grupos[(tipo, r["valor_norm"])] = {
                "termo": r["valor"],
                "tipo": tipo,
                "n": r["n"],
                "ids": ids,
                "variantes": [],
            }
    novos = 0
    for g in sorted(grupos.values(), key=lambda g: -g["n"]):
        if g["n"] < minimo:
            continue
        just = f"Citado em {g['n']} itens pela análise por IA"
        if g["variantes"]:
            just += f" (com {len(g['variantes'])} grafia(s) parecida(s): pode ser erro de transcrição)"
        novos += _sugerir(
            conn,
            g["termo"],
            g["tipo"],
            variantes=g["variantes"],
            ocorrencias=g["n"],
            exemplos=g["ids"],
            justificativa=just + ".",
            origem="mencoes",
        )
        if novos >= limite:
            break
    conn.commit()
    return novos


# ─── Levantamento: leitura pela IA ───────────────────────────────────────────

SISTEMA_LEVANTAMENTO = """\
Você é analista de inteligência policial e prepara o GLOSSÁRIO de uma investigação a partir de mensagens e \
transcrições de áudios apreendidos (as transcrições automáticas têm erros de reconhecimento).

## Objeto da investigação (briefing)
{briefing}

## O que procurar
- Apelidos e formas de chamar pessoas ("Galego", "o baixinho", "K7"), e nomes que parecem a mesma pessoa \
escrita de jeitos diferentes (erro de transcrição: "Luiza"/"Luisa").
- Termos em código ou eufemismos ("a encomenda", "o material", "os papéis", "a fruta"), com o significado \
provável pelo contexto.
- Gírias locais ou do grupo que mudam o sentido da frase.
- Empresas, lugares e pontos de encontro citados por apelido ("o galpão", "a loja do Zé").

## Regras
- "termo": escrito EXATAMENTE como aparece no texto de algum item.
- "variantes": outras grafias do mesmo termo que aparecem no texto (inclusive erros de transcrição).
- "significado": o significado provável em poucas palavras, pelo contexto; se não der para saber, "incerto".
- "refs": números dos itens em que o termo aparece.
- "justificativa": uma frase dizendo o que no texto sustenta o significado.
- Não liste palavras comuns sem sentido especial, nomes de pessoas que já aparecem completos e sem apelido, \
números de telefone ou valores.
- Nunca invente: só termos que estão no texto."""

ESQUEMA_LEVANTAMENTO = {
    "type": "object",
    "properties": {
        "termos": {
            "type": "array",
            "maxItems": 40,
            "items": {
                "type": "object",
                "properties": {
                    "termo": {"type": "string", "maxLength": 80},
                    "variantes": {"type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 80}},
                    "tipo": {"type": "string", "enum": list(TIPOS)},
                    "significado": {"type": "string", "maxLength": 200},
                    "refs": {"type": "array", "maxItems": 12, "items": {"type": "integer"}},
                    "justificativa": {"type": "string", "maxLength": 300},
                },
                "required": ["termo", "variantes", "tipo", "significado", "refs", "justificativa"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["termos"],
    "additionalProperties": False,
}

MAX_TEXTO_ITEM = 700


def itens_para_levantamento(conn: sqlite3.Connection, n_itens: int = 400, n_conversas: int = 15) -> list[dict]:
    """Itens das conversas com mais itens relevantes (nota 1 a 3 da IA), em ordem dentro de cada conversa."""
    from kinsight.pipeline.conteudo import conteudos

    convs = [
        r[0]
        for r in conn.execute(
            """
        SELECT a.conversa_id FROM llm_itens l JOIN audios a ON a.id = l.audio_id
        WHERE l.relevancia >= 2 AND a.conversa_id IS NOT NULL GROUP BY a.conversa_id
        ORDER BY count(*) DESC LIMIT ?""",
            (n_conversas,),
        )
    ]
    if not convs:
        return []
    rows = conn.execute(
        f"""
        SELECT a.id, a.tipo, a.transcricao, a.texto, a.conversa_id, l.relevancia FROM llm_itens l
        JOIN audios a ON a.id = l.audio_id WHERE l.relevancia >= 1 AND l.herdado_de IS NULL
        AND a.conversa_id IN ({",".join("?" * len(convs))})
        ORDER BY l.relevancia DESC, a.id LIMIT ?""",
        (*convs, n_itens),
    ).fetchall()
    conts = conteudos(conn, rows)
    ordem_conv = {c: i for i, c in enumerate(convs)}
    itens = []
    for r in sorted(rows, key=lambda r: (ordem_conv[r["conversa_id"]], r["id"])):
        texto = " ".join((conts[r["id"]].citavel or conts[r["id"]].descricao).split())
        if texto:
            itens.append({"audio_id": r["id"], "conversa_id": r["conversa_id"], "texto": texto[:MAX_TEXTO_ITEM]})
    return itens


def levantar_ia(
    conn: sqlite3.Connection,
    prov,
    config,
    *,
    n_itens: int = 400,
    n_conversas: int = 15,
    log: Callable[[str, str], None] | None = None,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    """A IA lê os itens escolhidos em lotes e sugere termos; só ficam os que aparecem de fato no texto lido.
    Pedidos idênticos já feitos são reaproveitados (``sintese_ia``)."""
    from kinsight.entidades.resolucao import ConsultaIA
    from kinsight.sintese.base import conferir_janela, em_lotes, limite_pedido, tokens_pedido

    log = log or (lambda m, n="info": None)
    itens = itens_para_levantamento(conn, n_itens, n_conversas)
    if not itens:
        raise ValueError("Não há itens relevantes classificados pela IA para ler: rode antes a análise por LLM.")
    sistema = SISTEMA_LEVANTAMENTO.format(briefing=(config.briefing or "").strip() or "(não informado)")
    livre = limite_pedido(prov.perfil) - tokens_pedido([{"content": sistema}]) - 200
    limite = max(1500, min(6000, livre))
    lotes = em_lotes(itens, lambda it: tokens_pedido([{"content": it["texto"]}]) + 12, limite)
    log(f"{len(itens)} itens de {len({i['conversa_id'] for i in itens})} conversa(s) em {len(lotes)} pedido(s)")
    ia = ConsultaIA(conn, prov, "sintese_ia")
    achados: dict[str, dict] = {}
    texto_todo = {it["audio_id"]: normalizar(it["texto"]) for it in itens}
    falhas = 0
    for n, lote in enumerate(lotes, 1):
        linhas, conv = [], None
        for ref, it in enumerate(lote, 1):
            if it["conversa_id"] != conv:
                conv = it["conversa_id"]
                linhas.append(f"\n## Conversa {conv}")
            linhas.append(f"[ref {ref}] {it['texto']}")
        msgs = [
            {"role": "system", "content": sistema},
            {
                "role": "user",
                "content": "## Itens"
                + "\n".join(linhas)
                + "\n\nListe os termos do glossário que aparecem nestes itens.",
            },
        ]
        try:
            conferir_janela(prov.perfil, msgs, f"do levantamento do glossário (lote {n})")
            dados = ia(f"glossario|{n}", msgs, ESQUEMA_LEVANTAMENTO, "glossario")
        except ErroLLMBase as e:
            falhas += 1
            log(f"Lote {n} falhou: {e}", "aviso")
            continue
        conn.commit()
        for t in (dados.get("termos") or []) if isinstance(dados, dict) else []:
            termo = " ".join(str(t.get("termo") or "").split())
            norm = normalizar(termo)
            if len(norm) < MIN_CARACTERES or t.get("tipo") not in TIPOS:
                continue
            refs = [r for r in t.get("refs") or [] if isinstance(r, int) and 1 <= r <= len(lote)]
            # Só vale se o termo está no texto lido (nos itens citados ou, se a ref estiver errada, no lote).
            ids = [lote[r - 1]["audio_id"] for r in refs if f" {norm} " in f" {texto_todo[lote[r - 1]['audio_id']]} "]
            if not ids:
                ids = [it["audio_id"] for it in lote if f" {norm} " in f" {texto_todo[it['audio_id']]} "]
            if not ids:
                continue
            a = achados.setdefault(
                norm,
                {
                    "termo": termo,
                    "tipo": t["tipo"],
                    "ids": [],
                    "variantes": [],
                    "significado": str(t.get("significado") or "").strip(),
                    "justificativa": str(t.get("justificativa") or "").strip(),
                },
            )
            a["ids"] += [i for i in ids if i not in a["ids"]]
            for v in t.get("variantes") or []:
                nv = normalizar(str(v))
                if nv and any(f" {nv} " in f" {x} " for x in texto_todo.values()):
                    a["variantes"].append(str(v))
        if progresso:
            progresso(n, len(lotes))
    novos = 0
    for a in sorted(achados.values(), key=lambda a: -len(a["ids"])):
        sig = a["significado"]
        sig = None if not sig or normalizar(sig) in ("incerto", "") else sig
        just = f"Sugerido pela IA ao ler {len(a['ids'])} item(ns)" + (
            f": {a['justificativa']}" if a["justificativa"] else "."
        )
        novos += _sugerir(
            conn,
            a["termo"],
            a["tipo"],
            variantes=a["variantes"],
            ocorrencias=len(a["ids"]),
            exemplos=a["ids"],
            justificativa=just,
            origem="ia",
            significado=sig,
        )
    conn.commit()
    return {
        "itens": len(itens),
        "lotes": len(lotes),
        "falhas": falhas,
        "achados": len(achados),
        "novos": novos,
        "chamadas": ia.chamadas,
        "reaproveitadas": ia.reaproveitadas,
        "tokens_entrada": ia.tokens_entrada,
        "tokens_saida": ia.tokens_saida,
    }
