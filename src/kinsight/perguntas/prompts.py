"""Pergunte à IA: instruções, esquemas e pedidos (pergunta, junção da varredura e conferência)."""

from __future__ import annotations

import json
import re

from .base import MAX_PARAGRAFOS, MAX_REFS, MAX_TEXTO_PARAGRAFO, Linha, Material, _limpo

# ─── Pedido e resposta ───────────────────────────────────────────────────────

ESQUEMA = {
    "type": "object",
    "properties": {
        "encontrou": {"type": "boolean"},
        "paragrafos": {
            "type": "array",
            "maxItems": MAX_PARAGRAFOS,
            "items": {
                "type": "object",
                "properties": {
                    "texto": {"type": "string", "maxLength": MAX_TEXTO_PARAGRAFO},
                    "refs": {"type": "array", "items": {"type": "integer"}, "maxItems": MAX_REFS},
                },
                "required": ["texto", "refs"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["encontrou", "paragrafos"],
    "additionalProperties": False,
}

_REGRAS = """Regras:
- Use SOMENTE o que está nos itens. Não invente nomes, datas, valores, lugares ou fatos.
- Em cada parágrafo, ponha em "refs" os números [ref N] dos itens que o sustentam (até {max_refs}); só números que \
aparecem nos itens. Não escreva "[ref N]" dentro do texto.
- Separe o que está dito expressamente do que é inferência ("sugere", "provavelmente").
- Descrições de imagem por IA e resumos são leituras de máquina: use com cautela e diga quando a resposta depende delas.
- Se os itens não respondem, "encontrou": false e um parágrafo curto dizendo o que não foi encontrado.
- Datas: escreva a data exatamente como aparece no item citado (DD/MM/AAAA), sem converter nem calcular. Não \
transforme "ontem", "amanhã" ou "sexta" numa data; diga quando foi dito ("em 03/05/2026 combinam para 'amanhã'").
- Português do Brasil, objetivo, sem repetir a pergunta."""

SISTEMA = (
    """Você auxilia um analista de investigação criminal a ler o material extraído de um celular (mensagens, \
transcrições de áudios, textos extraídos de mídias, ligações). Responda à pergunta do analista sobre o material abaixo.

"""
    + _REGRAS
    + """

Contexto do caso (briefing do analista): {briefing}"""
)

SISTEMA_JUNCAO = (
    """Você auxilia um analista de investigação criminal. A conversa foi lida em partes e cada parte respondeu à \
pergunta do analista com o que ela traz. Redija a resposta única à pergunta a partir dessas respostas parciais: \
junte o que se repete, mantenha a ordem dos acontecimentos e, em cada parágrafo, as refs das partes que o sustentam. \
Não acrescente nada que não esteja nas respostas parciais.

Divergências:
- Quando partes dizem coisas incompatíveis sobre o mesmo fato (ex.: uma diz que o pagamento foi feito e outra que \
não; valores, datas, lugares ou pessoas diferentes para o mesmo fato), NÃO escolha um lado, não concilie e não \
repita só uma das versões em outro parágrafo: escreva um parágrafo com "divergencia": true dizendo o que cada parte \
afirma (com a data), com as refs de todas as versões.
- Mudança que a própria conversa anuncia ("mudou", "agora é", "remarcaram") não é conflito: conte na ordem, com as \
datas ("em 03/05 combinam X; em 10/05 mudam para Y"), com "divergencia": false. Afirmações opostas sobre um fato já \
acontecido (pagou / não pagou) são divergência.
- Nos demais parágrafos, "divergencia": false. Nenhum parágrafo pode contradizer outro.

"""
    + _REGRAS
    + """

Contexto do caso (briefing do analista): {briefing}"""
)


ESQUEMA_JUNCAO = json.loads(json.dumps(ESQUEMA))  # + "divergencia" no parágrafo
_PAR_JUNCAO = ESQUEMA_JUNCAO["properties"]["paragrafos"]["items"]
_PAR_JUNCAO["properties"]["divergencia"] = {"type": "boolean"}
_PAR_JUNCAO["required"] = ["texto", "refs", "divergencia"]

# conferência depois da junção: uma chamada curta só para achar parágrafos que se contradizem (o modelo pequeno
# redige e compara mal ao mesmo tempo); os pares ficam marcados ``divergencia`` e lado a lado, sem reescrever o texto
ESQUEMA_CONFERENCIA = {
    "type": "object",
    "properties": {
        "conflitos": {
            "type": "array",
            "maxItems": MAX_PARAGRAFOS,
            "items": {
                "type": "object",
                "properties": {
                    "a": {"type": "integer"},
                    "b": {"type": "integer"},
                    "motivo": {"type": "string", "maxLength": 300},
                },
                "required": ["a", "b", "motivo"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["conflitos"],
    "additionalProperties": False,
}

SISTEMA_CONFERENCIA = """Você revisa a resposta de uma IA a um analista de investigação criminal. Os parágrafos \
numerados abaixo foram redigidos a partir de partes diferentes de uma conversa. Liste em "conflitos" cada par de \
parágrafos (números "a" e "b") que afirmam coisas incompatíveis sobre o mesmo fato: um diz que algo aconteceu e o \
outro que não; valores, datas, lugares ou pessoas diferentes para o mesmo fato. Em "motivo", diga em poucas palavras \
o que diverge.
Não é conflito: mudança que a própria conversa anuncia ("mudou", "agora é", "remarcaram"); fatos diferentes; um \
parágrafo que só detalha o outro. Na dúvida, não liste. Lista vazia se não houver conflito. Português do Brasil."""

_ROTULO_DIVERGENCIA = "Divergência entre partes da conversa"


def _historico(anteriores: list[dict]) -> str:
    if not anteriores:
        return ""
    blocos = []
    for a in anteriores:
        texto = " ".join(_RE_ITEM.sub("", p["texto"]) for p in (a.get("paragrafos") or []))
        blocos.append(f"Pergunta: {a['pergunta']}\nResposta: {_limpo(texto, 1500)}")
    return "## Perguntas anteriores do analista nesta conversa (para entender o seguimento)\n" + "\n\n".join(blocos)


def _sistema(briefing: str | None, juncao: bool = False) -> str:
    b = (briefing or "").strip() or "(não informado)"
    return (SISTEMA_JUNCAO if juncao else SISTEMA).format(briefing=b, max_refs=MAX_REFS)


def _cabecalho(m: Material) -> str:
    cab = f"## Sobre o material\n{m.cabecalho}"
    if m.contexto:
        cab += f"\n\n## Orientação (sem ref; não cite)\n{m.contexto}"
    return cab


def pedido(
    m: Material,
    linhas: list[Linha],
    pergunta: str,
    briefing: str | None,
    *,
    anteriores: list[dict] | None = None,
    observacao: str = "",
) -> list[dict]:
    refs = m.refs()
    corpo = "\n".join(f"[ref {refs[ln.item_id]}] {ln.texto}" for ln in linhas)
    partes = [_cabecalho(m)]
    if hist := _historico(anteriores or []):
        partes.append(hist)
    partes.append(f"## Itens{f' ({observacao})' if observacao else ''}\n{corpo}")
    partes.append(f"## Pergunta do analista\n{pergunta}\n\nResponda em JSON.")
    return [{"role": "system", "content": _sistema(briefing)}, {"role": "user", "content": "\n\n".join(partes)}]


def pedido_juncao(
    m: Material, pergunta: str, briefing: str | None, textos: list[str], anteriores: list[dict] | None = None
) -> list[dict]:
    partes = [_cabecalho(m)]
    if hist := _historico(anteriores or []):
        partes.append(hist)
    partes.append("## Respostas parciais, na ordem da conversa\n" + "\n\n".join(textos))
    partes.append(f"## Pergunta do analista\n{pergunta}\n\nRedija a resposta única em JSON.")
    return [
        {"role": "system", "content": _sistema(briefing, juncao=True)},
        {"role": "user", "content": "\n\n".join(partes)},
    ]


_RE_ITEM = re.compile(r"\s*\(#\d+(?:, #\d+)*\)")
