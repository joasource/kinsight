"""Papel provável: métricas, evidências, prompt, esquema, validação e geração."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Literal

from kinsight import rede as rd
from kinsight.pipeline.analise import normalizar
from kinsight.query import ativa
from kinsight.rede.ia.comum import (
    CONFIANCAS,
    MAX_REFS,
    NATUREZAS,
    PAPEIS,
    PROMPT_VERSAO,
    SECOES_RELACAO,
    Resultado,
    SemMaterial,
    _gravar,
    _hash,
    _limpo,
    _texto_limpo,
)
from kinsight.sintese.base import (
    conferir_janela,
    estimar_tokens,
    lote_na_janela,
)

# ─── Papel provável: material ────────────────────────────────────────────────


@dataclass
class Evidencia:
    tipo: Literal["relacao", "dossie", "fato"]
    texto: str  # a linha, sem a ref
    itens: list[int]
    par: list[str] | None = None  # relação: o par
    conversa_id: int | None = None  # dossiê
    fato_id: int | None = None

    def custo(self) -> int:
        return estimar_tokens(self.texto) + 4


@dataclass
class MaterialPapel:
    no: str
    rotulo: str
    descricao: str  # quem é (titular, alvo, telefones)
    metricas: dict
    vizinhos: list[str] = field(default_factory=list)  # contexto sem ref
    evidencias: list[Evidencia] = field(default_factory=list)
    total: int = 0

    def hash(self) -> str:
        return _hash(
            {
                "v": PROMPT_VERSAO,
                "d": [self.rotulo, self.descricao],
                "m": self.metricas,
                "z": self.vizinhos,
                "e": [(e.tipo, e.texto, e.itens) for e in self.evidencias],
            }
        )


OBSERVADAS = ("direta", "grupo", "resposta", "mencao", "repasse")
MAX_VIZINHOS = 12
TOKENS_EVIDENCIAS = 9000  # na janela de referência; cresce com a janela do perfil


def metricas(r: rd._Rede, no: str) -> dict:
    """Grau, intermediação (posição entre as pessoas), comunidade e ponte, calculados pelo programa."""
    saida = rd._saida(r, 3)
    nos = {n["id"]: n for n in saida["nos"]}
    n = nos.get(no)
    if n is None:
        return {}
    pessoas = [x for x in saida["nos"] if x["tipo"] in ("pessoa", "titular")]
    # Empates dividem a posição; quem não intermedeia ninguém (0) não tem posição (não vai ao modelo como "37ª").
    posicao = 1 + sum(x["intermediacao"] > n["intermediacao"] for x in pessoas) if n["intermediacao"] > 0 else None
    titulares = {x["id"] for x in saida["nos"] if x.get("titular")}
    outras = set()
    for e in saida["arestas"]:
        if e["camada"] in rd.CAMADAS_COMUNIDADE and no in (e["source"], e["target"]):
            v = e["target"] if e["source"] == no else e["source"]
            c = nos.get(v, {}).get("comunidade")
            if v not in titulares and c is not None and c != n["comunidade"]:
                outras.add(c)
    com = next((c for c in saida["comunidades"] if c["id"] == n["comunidade"]), None)
    return {
        "grau": n["grau"],
        "itens": n["itens"],
        "ligacoes": n["ligacoes"],
        "intermediacao": n["intermediacao"],
        "posicao_intermediacao": posicao,
        "pessoas": len(pessoas),
        "comunidade": n["comunidade"],
        "membros_comunidade": com["membros"] if com else None,
        "ponte_para": sorted(outras),
    }


def _texto_metricas(m: dict, titular: bool) -> str:
    if not m:
        return "(sem métricas)"
    partes = [
        f"ligada diretamente a {m['grau']} pessoas ou grupos",
        f"{m['itens']} itens e {m['ligacoes']} ligações telefônicas nas ligações de conversa",
    ]
    if m["posicao_intermediacao"]:
        partes.append(f"{m['posicao_intermediacao']}ª em intermediação entre {m['pessoas']} pessoas")
    if titular:
        partes.append("titular de aparelho apreendido (fica fora das comunidades)")
    elif m["comunidade"]:
        partes.append(f"comunidade {m['comunidade']} ({m['membros_comunidade']} membros)")
    else:
        partes.append("sem comunidade (só fala com titulares ou com poucos)")
    if m["ponte_para"]:
        partes.append("ponte para as comunidades " + ", ".join(map(str, m["ponte_para"])))
    return "; ".join(partes) + "."


def _vizinhos(r: rd._Rede, no: str) -> list[str]:
    por: dict[str, Counter] = defaultdict(Counter)
    for e in r.arestas.values():
        if e.camada in OBSERVADAS and no in (e.a, e.b) and e.n:
            por[e.b if e.a == no else e.a][e.camada] += e.n
    linhas = []
    for v, cs in sorted(por.items(), key=lambda kv: -sum(kv[1].values()))[:MAX_VIZINHOS]:
        rot = r.nos.get(v, {}).get("label", v)
        tipo = " (grupo)" if v.startswith("g:") else " (titular de aparelho)" if r.nos.get(v, {}).get("titular") else ""
        linhas.append(f"{rot}{tipo}: " + ", ".join(f"{c} {n}" for c, n in cs.most_common()))
    return linhas


def material_papel(conn: sqlite3.Connection, r: rd._Rede, no: str) -> MaterialPapel:
    if no not in r.nos:
        raise KeyError("Pessoa não encontrada na rede.")
    d = r.nos[no]
    if d["tipo"] in ("grupo", "conteudo", "financeiro", "conta_google", "aparelho_android"):
        raise SemMaterial(
            "O papel provável é só de pessoas (não de grupo, arquivo, titular financeiro nem conta ou aparelho Google)."
        )
    desc = [f"tipo do nó: {d['tipo']}"]
    if d.get("titular"):
        desc.append("titular de aparelho apreendido")
    if d.get("alvo"):
        desc.append("alvo do caso (cadastro de pessoas)")
    if d.get("telefones"):
        desc.append("telefones: " + ", ".join(d["telefones"][:3]))
    met = metricas(r, no)
    m = MaterialPapel(no, d["label"], "; ".join(desc), met, _vizinhos(r, no))
    rotulo = {k: v["label"] for k, v in r.nos.items()}
    # 1. Relacionamentos já descritos (os descartados ficam fora).
    for x in conn.execute(
        "SELECT a, b, conteudo, estado FROM rede_relacoes WHERE (a = ? OR b = ?) AND estado != 'descartado' "
        "ORDER BY estado = 'confirmado' DESC, id",
        (no, no),
    ):
        c = json.loads(x["conteudo"])
        outro = x["b"] if x["a"] == no else x["a"]
        nome_outro = rotulo.get(outro) or c.get("rotulos", {}).get("b" if x["a"] == no else "a") or outro
        nat = ", ".join(NATUREZAS.get(n.get("tipo"), n.get("tipo")) for n in c.get("natureza") or [])
        sint = " ".join(e["texto"] for e in c.get("sintese") or [])[:700]
        itens = list(dict.fromkeys(i for s in SECOES_RELACAO for e in c.get(s) or [] for i in e.get("itens") or []))
        estado = "revisado pelo analista" if x["estado"] == "confirmado" else "sugestão da IA, não revisada"
        m.evidencias.append(
            Evidencia(
                "relacao",
                f"Relacionamento com {nome_outro} ({estado}) · natureza: {nat or 'não informada'} · {sint}",
                itens[:30],
                par=[x["a"], x["b"]],
            )
        )
    # 2. Papel atribuído nos dossiês das conversas.
    titular_conta = r.ident.titular_conta
    for x in conn.execute(
        "SELECT d.conversa_id, d.conteudo, c.conta_id, coalesce(c.rotulo, c.nome, c.numero, c.jid) AS nome "
        "FROM dossies d JOIN conversas c ON c.id = d.conversa_id ORDER BY d.conversa_id"
    ):
        for p in json.loads(x["conteudo"]).get("pessoas") or []:
            nome = p.get("nome") or ""
            alvo = (
                titular_conta.get(x["conta_id"])
                if normalizar(nome).strip() == rd.TITULAR_DA_CONTA
                else r.citado(nome, x["conversa_id"])
            )
            if alvo == no:
                m.evidencias.append(
                    Evidencia(
                        "dossie",
                        f"Dossiê da conversa “{x['nome']}”: {nome} — {_limpo(p.get('papel'), 300)}",
                        list(p.get("audios") or [])[:10],
                        conversa_id=x["conversa_id"],
                    )
                )
    # 3. Fatos de que a pessoa é parte (confirmados primeiro).
    for f in conn.execute(
        f"""SELECT f.id, f.tipo, f.descricao, f.valor, f.partes, f.estado, f.audio_id, f.conversa_id, a.conta_id,
                   a.ts_local FROM fatos f JOIN audios a ON a.id = f.audio_id
            WHERE f.estado != 'descartado' AND {ativa()} ORDER BY f.estado = 'confirmado' DESC, a.ts_epoch, f.id"""
    ):
        partes = [p for p in json.loads(f["partes"] or "[]") if isinstance(p, str)]
        nos = {
            titular_conta.get(f["conta_id"])
            if normalizar(p).strip() == rd.TITULAR_DA_CONTA
            else r.citado(p, f["conversa_id"])
            for p in partes
        }
        if no not in nos:
            continue
        dia = (f["ts_local"] or "")[:10] or "sem data"
        confirmado = ", confirmado pelo analista" if f["estado"] == "confirmado" else ""
        valor = f" · valor {f['valor']}" if f["valor"] else ""
        m.evidencias.append(
            Evidencia(
                "fato",
                f"Fato ({f['tipo']}, {dia}{confirmado}): {_limpo(f['descricao'], 300)}{valor} · partes: "
                + ", ".join(partes),
                [f["audio_id"]],
                fato_id=f["id"],
            )
        )
    m.total = len(m.evidencias)
    return m


SISTEMA_PAPEL = """\
Você é analista de inteligência policial e sugere o PAPEL PROVÁVEL de uma pessoa na investigação, a partir \
das evidências já produzidas sobre ela (descrições de relacionamentos, fatos extraídos, papéis atribuídos nos \
dossiês das conversas) e de métricas da rede de vínculos calculadas pelo programa.

## Objeto da investigação (briefing)
{briefing}

## Papéis possíveis
- lideranca: decide, dá ordens, coordena outras pessoas.
- operador_financeiro: movimenta, guarda ou organiza dinheiro e pagamentos para o grupo.
- interposta_pessoa: empresta nome, conta ou documento para ocultar o verdadeiro dono (laranja).
- intermediario: liga pessoas ou grupos que não falam entre si; repassa ordens, contatos ou conteúdo.
- executor: cumpre tarefas operacionais (entregas, buscas, serviços) por ordem de outros.
- fornecedor: fornece bens, mercadorias ou serviços ao grupo.
- cliente: compra ou contrata do grupo.
- circulo_pessoal: família, relação afetiva ou amizade, sem participação evidente na atividade.
- prestador: profissional que presta serviço (contador, advogado, despachante, motorista) sem indício \
de participação além do serviço.
- contato_eventual: contato pontual, sem papel definido.
- outro: nenhum dos anteriores (descreva em "detalhe").

## A resposta
- "candidatos": de 1 a 3 papéis, do mais ao menos provável, cada um com "confianca" (baixa, media, alta), \
"detalhe" (o papel em poucas palavras, no contexto do caso), "justificativa", "refs" (números [ref N] das \
evidências que o sustentam), "contradiz" (o que no material vai contra esse papel; vazio se nada) e \
"refs_contradiz".

## Regras
- Só use números da lista de evidências recebida; no máximo {max_refs} por campo. Papel sem evidência que o \
sustente não deve ser sugerido.
- Confiança: "alta" só com várias evidências independentes que apontam o mesmo papel e nada relevante \
contra; "media" com evidência clara mas única ou com ressalvas; "baixa" com indício indireto. Os candidatos \
são alternativas: não repita a mesma confiança por hábito.
- "contradiz": procure ativamente o que enfraquece o papel (evidência de outro papel, pouca participação, só \
falas de terceiros, possibilidade de explicação inocente). Só deixe vazio se não houver nada.
- Nos textos, sem números de ref (elas vão só em "refs" e "refs_contradiz").
- Métricas e ligações mais fortes não têm ref: são contexto (quem é central ou ponte), não prova de papel.
- Escreva o nome da pessoa, de forma objetiva; possibilidades são possibilidades. Nunca invente nomes, \
valores ou datas."""

ESQUEMA_PAPEL = {
    "type": "object",
    "properties": {
        "candidatos": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "papel": {"type": "string", "enum": list(PAPEIS)},
                    "detalhe": {"type": "string", "maxLength": 200},
                    "confianca": {"type": "string", "enum": list(CONFIANCAS)},
                    "justificativa": {"type": "string", "maxLength": 700},
                    "refs": {"type": "array", "items": {"type": "integer"}, "maxItems": MAX_REFS},
                    "contradiz": {"type": "string", "maxLength": 400},
                    "refs_contradiz": {"type": "array", "items": {"type": "integer"}, "maxItems": MAX_REFS},
                },
                "required": ["papel", "detalhe", "confianca", "justificativa", "refs", "contradiz", "refs_contradiz"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["candidatos"],
    "additionalProperties": False,
}


def evidencias_no_pedido(m: MaterialPapel, perfil=None) -> list[Evidencia]:
    """As evidências que cabem no pedido, na ordem de prioridade (relações, dossiês, fatos)."""
    lim, soma, out = lote_na_janela(perfil, TOKENS_EVIDENCIAS), 0, []
    for e in m.evidencias:
        if soma + e.custo() > lim:
            break
        out.append(e)
        soma += e.custo()
    return out


def _pedido_papel(m: MaterialPapel, evs: list[Evidencia], briefing: str) -> list[dict]:
    corpo = f"## Pessoa\n{m.rotulo} ({m.descricao})\n\n## Métricas da rede (sem ref)\n"
    corpo += _texto_metricas(m.metricas, "titular de aparelho" in m.descricao)
    if m.vizinhos:
        corpo += "\n\n## Ligações mais fortes (sem ref; camada e itens)\n" + "\n".join(f"- {v}" for v in m.vizinhos)
    corpo += "\n\n## Evidências\n" + "\n".join(f"[ref {n}] {e.texto}" for n, e in enumerate(evs, 1))
    if len(evs) < m.total:
        corpo += f"\n(seguem {len(evs)} de {m.total} evidências: as que couberam, na ordem relações, dossiês, fatos)"
    return [
        {"role": "system", "content": SISTEMA_PAPEL.format(briefing=briefing, max_refs=MAX_REFS)},
        {"role": "user", "content": f"{corpo}\n\nSugira o papel provável em JSON."},
    ]


def validar_papel(dados: dict, evs: list[Evidencia]) -> tuple[dict, int]:
    invalidas = 0
    citadas: set[int] = set()

    def conv(refs) -> list[int]:
        nonlocal invalidas
        ok = []
        for x in refs or []:
            if isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= len(evs):
                if x not in ok:
                    ok.append(x)
            else:
                invalidas += 1
        citadas.update(ok)
        return ok

    cands = []
    for c in (dados.get("candidatos") or [])[:3]:
        if not isinstance(c, dict):
            continue
        refs, contra = conv(c.get("refs")), conv(c.get("refs_contradiz"))
        cands.append(
            {
                "papel": c.get("papel") if c.get("papel") in PAPEIS else "outro",
                "detalhe": _texto_limpo(c.get("detalhe"), lambda n: "")[:200],
                "confianca": c.get("confianca") if c.get("confianca") in CONFIANCAS else "baixa",
                "justificativa": _texto_limpo(c.get("justificativa"), lambda n: "")[:700],
                "evidencias": refs,
                "contradiz": _texto_limpo(c.get("contradiz"), lambda n: "")[:400],
                "evidencias_contradiz": contra,
                "sem_fonte": not refs,
            }
        )
    evidencias = {
        str(n): {"tipo": e.tipo, "texto": e.texto, "itens": e.itens, "par": e.par, "conversa_id": e.conversa_id}
        for n, e in enumerate(evs, 1)
        if n in citadas
    }
    return {"candidatos": cands, "evidencias": evidencias}, invalidas


def gerar_papel(
    conn: sqlite3.Connection, ia, m: MaterialPapel, briefing: str | None, *, refazer: bool = False
) -> Resultado:
    if not m.evidencias:
        raise SemMaterial(
            f"Não há evidências sobre {m.rotulo} para a IA ler: descreva antes os relacionamentos dela ou rode a "
            "síntese (dossiês e fatos)."
        )
    res = Resultado()
    h = m.hash()
    atual = conn.execute("SELECT entrada_hash, modelo FROM rede_papeis WHERE no = ?", (m.no,)).fetchone()
    if atual and not refazer and atual["entrada_hash"] == h and atual["modelo"] == ia.prov.perfil.modelo:
        res.reaproveitado = True
        return res
    evs = evidencias_no_pedido(m, ia.prov.perfil)
    b = (briefing or "").strip() or "(não informado)"
    msgs = conferir_janela(ia.prov.perfil, _pedido_papel(m, evs, b), f"do papel de {m.rotulo}")
    dados = ia(f"papel|{m.no}", msgs, ESQUEMA_PAPEL, "papel")
    res.chamadas = 1
    conteudo, res.refs_invalidas = validar_papel(dados, evs)
    res.sem_fonte = sum(c["sem_fonte"] for c in conteudo["candidatos"])
    conteudo |= {
        "rotulo": m.rotulo,
        "metricas": m.metricas,
        "evidencias_lidas": len(evs),
        "evidencias_total": m.total,
    }
    _gravar(conn, "rede_papeis", {"no": m.no}, conteudo, h, ia.prov.perfil.modelo, len(evs), res)
    return res
