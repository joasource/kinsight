"""Relacionamento A–B: material, prompts, esquema, lotes, junção, validação e geração."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from kinsight import rede as rd
from kinsight.pipeline.conteudo import ROTULO_TIPO, conteudos
from kinsight.query import ativa
from kinsight.rede.ia.comum import (
    _CAMADA_NOTA,
    CAMADAS_RELACAO,
    LIMITES_RELACAO,
    MAX_REFS,
    MAX_TEXTO_ITEM,
    NATUREZAS,
    PROMPT_VERSAO,
    SECOES_RELACAO,
    TEXTO_RELACAO,
    Resultado,
    SemMaterial,
    _gravar,
    _hash,
    _refs,
    _texto_limpo,
    par,
)
from kinsight.sintese.base import (
    conferir_janela,
    em_lotes,
    estimar_tokens,
    limite_pedido,
    lote_na_janela,
    tokens_pedido,
)

TOKENS_LOTE = 6000  # na janela de referência; cresce com a janela do perfil (como o dossiê)
MAX_TOKENS_MATERIAL = 36000  # acima disso a relação vai como amostra (não depende do perfil: o hash fica estável)


# ─── Relacionamento A–B: material ────────────────────────────────────────────


@dataclass
class LinhaRelacao:
    item_id: int
    dia: str | None
    texto: str  # a linha, sem a ref
    relevancia: int | None

    def custo(self) -> int:
        return estimar_tokens(self.texto) + 4


@dataclass
class MaterialRelacao:
    a: str
    b: str
    rotulo_a: str
    rotulo_b: str
    contexto: list[str] = field(default_factory=list)  # registros sem item (ligações, agenda, Pix, grupos)
    linhas: list[LinhaRelacao] = field(default_factory=list)
    total: int = 0  # linhas antes da amostra
    ligacoes: int = 0

    @property
    def amostra(self) -> bool:
        return len(self.linhas) < self.total

    def refs(self) -> dict[int, int]:
        return _refs(ln.item_id for ln in self.linhas)

    def hash(self) -> str:
        return _hash(
            {
                "v": PROMPT_VERSAO,
                "r": [self.rotulo_a, self.rotulo_b],
                "c": self.contexto,
                "l": [(ln.item_id, ln.texto) for ln in self.linhas],
            }
        )

    def periodo(self, linhas: list[LinhaRelacao] | None = None) -> str:
        dias = [ln.dia for ln in (linhas if linhas is not None else self.linhas) if ln.dia]
        return f"{min(dias)} a {max(dias)}" if dias else "período sem data"


def _quem(r: rd._Rede, no: str | None, a: str, b: str, nome: str | None = None) -> str:
    if no == a:
        return "A"
    if no == b:
        return "B"
    if no and no in r.nos:
        return r.nos[no]["label"]
    return nome or "remetente não identificado"


def _contexto(r: rd._Rede, a: str, b: str) -> list[str]:
    linhas = []
    for camada in ("agenda", "pix"):
        e = r.arestas.get((a, b, camada))
        if not e:
            continue
        for x in e.nomes:
            de = "A" if x["de"] == a else "B" if x["de"] == b else r.nos.get(x["de"], {}).get("label", x["de"])
            outro = "B" if de == "A" else "A"
            linhas.append(f"Agenda: {de} tem {outro} salvo como “{x['nome'] or 'sem nome'}” ({x['app']}).")
        for x in e.pix:
            linhas.append(
                f"Pix: a chave {x['chave']} está em nome de {x['nome'] or 'titular não informado'} "
                f"({x['documento']}){', escolha do analista' if x['escolhido'] else ''}."
            )
    grupos_a = {e.b if e.a == a else e.a: e.n for e in r.arestas.values() if e.camada == "grupo" and a in (e.a, e.b)}
    grupos_b = {e.b if e.a == b else e.a: e.n for e in r.arestas.values() if e.camada == "grupo" and b in (e.a, e.b)}
    comuns = sorted(set(grupos_a) & set(grupos_b), key=lambda g: -(grupos_a[g] + grupos_b[g]))
    if comuns:
        partes = [
            f"“{r.nos.get(g, {}).get('label', g)}” (A {grupos_a[g]}, B {grupos_b[g]} mensagens)" for g in comuns[:8]
        ]
        linhas.append("Grupos em que as duas escrevem: " + "; ".join(partes) + ".")
    return linhas


def material_relacao(conn: sqlite3.Connection, r: rd._Rede, a: str, b: str) -> MaterialRelacao:
    a, b = par(a, b)
    rot = {no: r.nos[no]["label"] if no in r.nos else no for no in (a, b)}
    m = MaterialRelacao(a, b, rot[a], rot[b], contexto=_contexto(r, a, b))
    notas: dict[int, list[str]] = defaultdict(list)
    ids: set[int] = set()
    for camada in CAMADAS_RELACAO:
        e = r.arestas.get((a, b, camada))
        if not e:
            continue
        for i in e.itens:
            ids.add(i)
            if camada in _CAMADA_NOTA:
                nota = e.notas.get(i)
                if camada == "repasse" and e.via:
                    via = ", ".join(r.nos.get(no, {}).get("label", no) for no in e.via)
                    nota = f"{nota or 'passou'}; ponte: {via}"
                notas[i].append(f"{_CAMADA_NOTA[camada]}{f': {nota}' if nota else ''}")
    if not ids:
        return m
    rows = conn.execute(
        f"""SELECT a.id, a.tipo, a.ts_local, a.texto, a.transcricao, a.duracao, a.de_titular, a.remetente,
                   a.remetente_nome, a.conta_id, a.conversa_id, a.encaminhada, a.detalhes,
                   coalesce(a.app, c.app) AS app, c.tipo AS ctipo, c.rotulo, c.nome, c.numero, c.jid,
                   l.resumo, coalesce(rv.relevancia, l.relevancia) AS rel
            FROM audios a JOIN conversas c ON c.id = a.conversa_id
            LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes rv ON rv.audio_id = a.id
            WHERE a.id IN (SELECT value FROM json_each(?)) AND {ativa()}
            ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id""",
        (json.dumps(sorted(ids)),),
    ).fetchall()
    conts = conteudos(conn, rows)
    lig: Counter = Counter()
    lig_seg = 0
    lig_dias: list[str] = []
    for x in rows:
        titular = r.ident.titular_conta.get(x["conta_id"])
        outro = None if x["ctipo"] == "grupo" else rd._contraparte(r, x)
        de = rd._remetente(r, x, titular, outro)
        data = (x["ts_local"] or "data desconhecida")[:16].replace("T", " ")
        if x["tipo"] == "ligacao":
            d = json.loads(x["detalhes"] or "{}")
            seg = rd._segundos(d.get("duracao")) or int(x["duracao"] or 0)
            lig[_quem(r, de, a, b)] += 1
            lig["atendidas"] += d.get("situacao") == "Established" or seg > 0
            lig_seg += seg
            if x["ts_local"]:
                lig_dias.append(x["ts_local"][:10])
            continue
        texto = " ".join((conts[x["id"]].citavel or "").split())
        if len(texto) > MAX_TEXTO_ITEM:
            texto = (f"(resumo da triagem) {x['resumo']} · início: " if x["resumo"] else "") + texto[:300] + "…"
        elif not texto and x["resumo"]:
            texto = f"(resumo da triagem) {x['resumo']}"
        nota = "; ".join(notas.get(x["id"], []))
        if not texto and not nota:
            continue  # nada a ler (figurinha, áudio sem transcrição, mídia sem texto)
        onde = "conversa individual" if x["ctipo"] != "grupo" else f"grupo “{x['rotulo'] or x['nome'] or x['jid']}”"
        tipo = ROTULO_TIPO.get(x["tipo"], x["tipo"]) + (" encaminhado" if x["encaminhada"] else "")
        linha = f"{data} · de {_quem(r, de, a, b, x['remetente_nome'])} · {tipo} · {onde}"
        linha += f" · {texto}" if texto else ""
        linha += f" [{nota}]" if nota else ""
        m.linhas.append(LinhaRelacao(x["id"], x["ts_local"][:10] if x["ts_local"] else None, linha, x["rel"]))
    n_lig = sum(v for k, v in lig.items() if k != "atendidas")
    if n_lig:
        quem = ", ".join(f"{k} ligou {v}" for k, v in sorted(lig.items()) if k != "atendidas")
        m.contexto.insert(
            0,
            f"Ligações telefônicas entre A e B: {n_lig} ({lig['atendidas']} atendidas, {round(lig_seg / 60)} min no "
            f"total), de {min(lig_dias, default='?')} a {max(lig_dias, default='?')}; {quem}.",
        )
    m.ligacoes = n_lig
    m.total = len(m.linhas)
    m.linhas = _amostra(m.linhas)
    return m


def _amostra(linhas: list[LinhaRelacao]) -> list[LinhaRelacao]:
    """Até MAX_TOKENS_MATERIAL: primeiro os itens relevantes da triagem (maior relevância), depois os outros
    espaçados por igual no tempo; volta à ordem do tempo."""
    if sum(ln.custo() for ln in linhas) <= MAX_TOKENS_MATERIAL:
        return linhas
    escolhidos: set[int] = set()
    soma = 0
    for i in sorted(
        (i for i, ln in enumerate(linhas) if (ln.relevancia or 0) >= 2), key=lambda i: -(linhas[i].relevancia or 0)
    ):
        if soma + linhas[i].custo() > MAX_TOKENS_MATERIAL:
            break
        escolhidos.add(i)
        soma += linhas[i].custo()
    resto = [i for i in range(len(linhas)) if i not in escolhidos]
    if resto and soma < MAX_TOKENS_MATERIAL:
        media = sum(linhas[i].custo() for i in resto) / len(resto)
        cabe = int((MAX_TOKENS_MATERIAL - soma) / media)
        if cabe > 0:
            passo = max(1.0, len(resto) / cabe)
            k = 0.0
            while int(k) < len(resto) and soma < MAX_TOKENS_MATERIAL:
                i = resto[int(k)]
                if soma + linhas[i].custo() <= MAX_TOKENS_MATERIAL:
                    escolhidos.add(i)
                    soma += linhas[i].custo()
                k += passo
    return [linhas[i] for i in sorted(escolhidos)]


# ─── Relacionamento A–B: prompts e esquema ───────────────────────────────────

SISTEMA_RELACAO = """\
Você é analista de inteligência policial e descreve o RELACIONAMENTO entre duas pessoas, A e B, a partir \
do material apreendido que as liga: itens trocados entre as duas (mensagens, áudios com transcrição \
automática, mídias com legenda ou texto extraído), respostas e marcações em grupos, repasses de arquivos e, \
marcados como "(IA)", citações e fatos extraídos antes por IA. Cada item diz quem o enviou.

## Objeto da investigação (briefing)
{briefing}

## A resposta
- "sintese": de 1 a 3 parágrafos sobre como as duas se relacionam e o que isso importa para a investigação.
- "natureza": de 1 a 3 naturezas da relação, cada uma com o "tipo" e a "justificativa" daquele tipo. \
Tipos: familiar, afetiva, comercial, financeira, trabalho \
(hierarquia ou emprego), coordenacao (organizam juntas uma atividade), social (amizade, convívio), \
indeterminada (o material não permite dizer).
- "marcos": acontecimentos datados da relação, em ordem, uma frase cada (até 12).
- "assuntos": os assuntos recorrentes entre as duas (até 8).
- "pontos_atencao": o que merece verificação ou diligência (até 6).

## Regras
- Cada entrada tem "refs": os números [ref N] dos itens que a sustentam. Só use números da lista recebida. \
Entrada sem item que a sustente não deve existir. No máximo {max_refs} números por entrada.
- Nos textos, escreva os nomes das pessoas, sem "A", "B", "(A)" ou "(B)", e sem números de ref (elas vão só \
em "refs").
- Atribua o que foi dito ao remetente do item. Item encaminhado NÃO é de autoria de quem o enviou.
- O que vem de OCR ou de documento é o que está escrito na imagem ou no arquivo, não fala de ninguém.
- Os registros de contexto (ligações, agenda, Pix, grupos) não têm ref: use-os para entender, não como prova.
- Objetivo, sem adjetivos e sem conclusões que o material não sustenta; possibilidades são possibilidades \
("pode ser", "aparentemente"). Nunca invente nomes, valores ou datas."""

SISTEMA_RELACAO_JUNCAO = """\
Você é analista de inteligência policial. Recebe descrições PARCIAIS do relacionamento entre as mesmas duas \
pessoas, cada uma sobre um período, e redige a descrição única.

## Objeto da investigação (briefing)
{briefing}

## Regras
- Mesmas seções: "sintese" (1 a 3 parágrafos), "natureza" (1 a 3, da lista: familiar, afetiva, comercial, \
financeira, trabalho, coordenacao, social, indeterminada), "marcos" (até 12, em ordem), "assuntos" (até 8), \
"pontos_atencao" (até 6).
- Una o que se repete, preserve o que é específico e mantenha em cada entrada os números de referência (ref N) \
das entradas parciais que ela resume, no máximo {max_refs}. Só use números que aparecem nos parciais.
- Nos textos, escreva os nomes das pessoas, sem "A", "B", "(A)" ou "(B)", e sem números de ref (elas vão só em \
"refs"). Não acrescente fatos que não estejam nos parciais."""


def _entrada(maximo: int, natureza: bool = False) -> dict:
    # Na natureza o tipo vem antes do texto: escrevendo o texto primeiro, o modelo escolhia depois um tipo que não
    # batia com ele (num ensaio: tipo "afetiva" com o texto "trabalho").
    props: dict = {"tipo": {"type": "string", "enum": list(NATUREZAS)}} if natureza else {}
    props |= {
        "justificativa" if natureza else "texto": {"type": "string", "maxLength": maximo},
        "refs": {"type": "array", "items": {"type": "integer"}, "maxItems": MAX_REFS},
    }
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


ESQUEMA_RELACAO = {
    "type": "object",
    "properties": {
        s: {
            "type": "array",
            "maxItems": LIMITES_RELACAO[s],
            "items": _entrada(TEXTO_RELACAO[s], s == "natureza"),
        }
        for s in SECOES_RELACAO
    },
    "required": list(SECOES_RELACAO),
    "additionalProperties": False,
}


def _cabecalho(m: MaterialRelacao) -> str:
    cab = f"## Pessoas\nA = {m.rotulo_a}\nB = {m.rotulo_b}"
    if m.contexto:
        cab += "\n\n## Registros de contexto (sem ref)\n" + "\n".join(f"- {c}" for c in m.contexto)
    if m.amostra:
        cab += (
            f"\n\nObservação: a relação tem {m.total} itens com conteúdo; seguem {len(m.linhas)} (todos os relevantes "
            "da triagem que couberam e os demais espaçados no tempo)."
        )
    return cab


def _pedido_relacao(m: MaterialRelacao, lote: list[LinhaRelacao], briefing: str, periodo: str | None) -> list[dict]:
    refs = m.refs()
    corpo = "\n".join(f"[ref {refs[ln.item_id]}] {ln.texto}" for ln in lote)
    titulo = f"## Itens ({periodo})" if periodo else "## Itens"
    return [
        {"role": "system", "content": SISTEMA_RELACAO.format(briefing=briefing, max_refs=MAX_REFS)},
        {"role": "user", "content": f"{_cabecalho(m)}\n\n{titulo}\n{corpo}\n\nDescreva o relacionamento em JSON."},
    ]


def _parcial_texto(n: int, periodo: str, d: dict) -> str:
    linhas = [f"## Parcial {n} ({periodo})"]
    for s in SECOES_RELACAO:
        for e in d.get(s) or []:
            if isinstance(e, dict):
                refs = ", ".join(f"ref {x}" for x in e.get("refs") or [])
                tipo = f"{e.get('tipo')}: " if s == "natureza" else ""
                texto = e.get("justificativa" if s == "natureza" else "texto")
                linhas.append(f"- [{s}] {tipo}{texto} ({refs})")
    return "\n".join(linhas)


def _pedido_juncao(m: MaterialRelacao, briefing: str, textos: list[str]) -> list[dict]:
    return [
        {"role": "system", "content": SISTEMA_RELACAO_JUNCAO.format(briefing=briefing, max_refs=MAX_REFS)},
        {
            "role": "user",
            "content": f"## Pessoas\nA = {m.rotulo_a}\nB = {m.rotulo_b}\n\n"
            + "\n\n".join(textos)
            + "\n\nRedija a descrição única em JSON.",
        },
    ]


def tokens_lote(perfil=None) -> int:
    return lote_na_janela(perfil, TOKENS_LOTE)


def chamadas_relacao(m: MaterialRelacao, perfil=None) -> int:
    """Mínimo previsto (as etapas extras de junção dependem do tamanho das respostas)."""
    n = len(em_lotes(m.linhas, LinhaRelacao.custo, tokens_lote(perfil)))
    return 0 if not m.linhas else 1 if n == 1 else n + 1


def _juntar(ia, m: MaterialRelacao, briefing: str, parciais: list[tuple[str, str]], chave: str) -> tuple[dict, int]:
    """Junta os parciais ``(período, texto)``; em etapas se não couberem juntos na janela (como o dossiê)."""
    lim, chamadas, etapa = limite_pedido(ia.prov.perfil), 0, 0
    while tokens_pedido(_pedido_juncao(m, briefing, [t for _, t in parciais])) > lim:
        grupos: list[list[tuple[str, str]]] = [[]]
        for p in parciais:
            if grupos[-1] and tokens_pedido(_pedido_juncao(m, briefing, [t for _, t in grupos[-1] + [p]])) > lim:
                grupos.append([])
            grupos[-1].append(p)
        if len(grupos) == len(parciais):
            break
        etapa += 1
        novos = []
        for g, grupo in enumerate(grupos, 1):
            if len(grupo) == 1:
                novos.append(grupo[0])
                continue
            per = f"{grupo[0][0].split(' a ')[0]} a {grupo[-1][0].split(' a ')[-1]}"
            d = ia(
                f"{chave}|j{etapa}.{g}", _pedido_juncao(m, briefing, [t for _, t in grupo]), ESQUEMA_RELACAO, "relacao"
            )
            chamadas += 1
            novos.append((per, _parcial_texto(g, per, d)))
        parciais = novos
    msgs = conferir_janela(ia.prov.perfil, _pedido_juncao(m, briefing, [t for _, t in parciais]), f"da relação {chave}")
    return ia(f"{chave}|final", msgs, ESQUEMA_RELACAO, "relacao"), chamadas + 1


def validar_relacao(dados: dict, m: MaterialRelacao) -> tuple[dict, int, int]:
    """Refs da resposta → números dos itens (as inexistentes saem), data dos marcos pelo item mais antigo citado."""
    por_ref = {n: i for i, n in m.refs().items()}
    dias = {ln.item_id: ln.dia for ln in m.linhas}
    invalidas = sem_fonte = 0
    out: dict[str, list] = {}
    for s in SECOES_RELACAO:
        lista = []
        for e in (dados.get(s) or [])[: LIMITES_RELACAO[s]]:
            if not isinstance(e, dict):
                continue
            bruto = e.get("justificativa") if s == "natureza" else e.get("texto")
            if not (texto := _texto_limpo(bruto, lambda n: f"#{por_ref[n]}" if n in por_ref else "")):
                continue
            refs = [x for x in e.get("refs") or [] if isinstance(x, int) and not isinstance(x, bool)]
            ok = list(dict.fromkeys(por_ref[x] for x in refs if x in por_ref))
            invalidas += sum(x not in por_ref for x in refs)
            item: dict = {"texto": texto, "itens": ok}
            if s == "natureza":
                item["tipo"] = e.get("tipo") if e.get("tipo") in NATUREZAS else "indeterminada"
            if not ok:
                item["sem_fonte"] = True
                sem_fonte += 1
            if s == "marcos":
                ds = sorted(d for d in (dias.get(i) for i in ok) if d)
                item["data"] = ds[0] if ds else None
            lista.append(item)
        if s == "marcos":
            lista.sort(key=lambda e: (e["data"] is None, e["data"] or ""))
        out[s] = lista
    return out, invalidas, sem_fonte


def gerar_relacao(
    conn: sqlite3.Connection, ia, m: MaterialRelacao, briefing: str | None, *, refazer: bool = False
) -> Resultado:
    if not m.linhas:
        raise SemMaterial(f"Não há itens com conteúdo entre {m.rotulo_a} e {m.rotulo_b} para a IA ler.")
    res = Resultado()
    h = m.hash()
    atual = conn.execute("SELECT entrada_hash, modelo FROM rede_relacoes WHERE a = ? AND b = ?", (m.a, m.b)).fetchone()
    if atual and not refazer and atual["entrada_hash"] == h and atual["modelo"] == ia.prov.perfil.modelo:
        res.reaproveitado = True
        return res
    b = (briefing or "").strip() or "(não informado)"
    chave = f"relacao|{m.a}|{m.b}"
    lotes = em_lotes(m.linhas, LinhaRelacao.custo, tokens_lote(ia.prov.perfil))

    def conferido(msgs):
        return conferir_janela(ia.prov.perfil, msgs, f"da relação {m.rotulo_a} – {m.rotulo_b}")

    if len(lotes) == 1:
        dados = ia(chave, conferido(_pedido_relacao(m, lotes[0], b, None)), ESQUEMA_RELACAO, "relacao")
        res.chamadas = 1
    else:
        parciais = []
        for n, lote in enumerate(lotes, 1):
            per = m.periodo(lote)
            d = ia(f"{chave}|{n}", conferido(_pedido_relacao(m, lote, b, per)), ESQUEMA_RELACAO, "relacao")
            parciais.append((per, _parcial_texto(n, per, d)))
        dados, res.chamadas = _juntar(ia, m, b, parciais, chave)
        res.chamadas += len(lotes)
    conteudo, res.refs_invalidas, res.sem_fonte = validar_relacao(dados, m)
    conteudo |= {
        "periodo": m.periodo(),
        "rotulos": {"a": m.rotulo_a, "b": m.rotulo_b},
        "contexto": m.contexto,
        "amostra": {"usados": len(m.linhas), "total": m.total} if m.amostra else None,
        "ligacoes": m.ligacoes,
        "sem_fonte": res.sem_fonte,
    }
    _gravar(conn, "rede_relacoes", {"a": m.a, "b": m.b}, conteudo, h, ia.prov.perfil.modelo, len(m.linhas), res)
    return res
