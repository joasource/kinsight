"""Prompt e formato de saída da análise por LLM.

Qualquer mudança no texto do prompt ou no esquema deve subir ``PROMPT_VERSAO``: a versão é
gravada em cada análise e entra na chave de reaproveitamento dos blocos.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from kinsight.casos import Categoria
from kinsight.pipeline.conteudo import ROTULO_TIPO

PROMPT_VERSAO = "2.2"
# Casos com mensagens (Etapa 6): textos, mídias e remetentes. 3.1: a descrição da imagem pela IA de visão conta
# como evidência para relevância e categorias (continua sem poder ser citada). 3.2: aspecto de droga e apetrechos
# (balança de precisão, embalagens para fracionar) contam; "não identificado" ao lado deles não descarta (uma
# balança de precisão com pó ficava relevância 1, sem a categoria de drogas). 3.3: marca de arma só se estiver escrita
# (uma Taurus virou Glock no resumo). 3.4: simulacro também conta (pistola real descrita como simulacro ficou 0).
# 3.5: haxixe, skunk, sintéticos e o material em filme plástico/prensado (um bloco de haxixe prensado ficava 0).
PROMPT_VERSAO_MENSAGENS = "3.5"


def versao_prompt(com_mensagens: bool = False) -> str:
    return PROMPT_VERSAO_MENSAGENS if com_mensagens else PROMPT_VERSAO


TIPOS_ENTIDADE = ["pessoa", "telefone", "valor", "local", "veiculo", "empresa", "conta_financeira", "outro"]

MAX_FIOS, MAX_PESSOAS = 12, 20

SISTEMA = """\
Você é analista de inteligência policial e faz a triagem de áudios de WhatsApp apreendidos \
em investigação criminal, com base nas transcrições automáticas desses áudios.

## Objeto da investigação (briefing)
{briefing}

## Como ler o material
- Cada item é a transcrição automática de um áudio. Há erros de reconhecimento, palavras trocadas \
e gírias: interprete com cautela e não trate um erro de transcrição como fato.
- Os áudios de uma conversa podem ter sido gravados por qualquer um dos participantes; o falante \
não é identificado. Não atribua a fala a alguém sem que o próprio texto indique.
- Itens marcados como (transcrição duvidosa) têm baixa confiança de reconhecimento.
{regra_falante}- Quando um nome ou apelido puder corresponder a investigado ou pessoa citada no briefing, anote \
na memória ("pessoas") como possibilidade ("pode ser …"), nunca como fato.
- Use a MEMÓRIA DA CONVERSA para entender referências a fatos anteriores ("aquilo", "o menino", \
"o de ontem"), mas classifique cada item pelo que ele próprio diz.

## Relevância (0 a 3)
0 = sem relação com a investigação (assunto pessoal, trivial, ruído, áudio sem conteúdo).
1 = contexto: ajuda a entender relações, rotina ou vínculos, sem fato de interesse.
2 = relevante: menciona fato, pessoa, valor, bem, local ou ação ligados ao objeto da investigação \
(inclui negócios, dívidas e pagamentos de investigados).
3 = muito relevante: RESERVADO a indício direto do que o briefing investiga: ocultação ou \
dissimulação de bens ou valores (pôr bem ou conta em nome de terceiro, "laranja", empresa de \
fachada, dinheiro em espécie para não deixar rastro); entrega ou guarda de dinheiro, drogas ou \
armas; ordens dentro da organização; ameaças; fala que identifica investigado nesse contexto.
Uma negociação ou dívida comum entre particulares (compra e venda de carro, parcelas, atraso de \
pagamento, discussão sobre o acordo) é 2, e não 3, se não tiver um desses elementos. Repetir o \
mesmo assunto em vários áudios não o torna mais relevante: avalie cada áudio.
Mencionar carro, dinheiro, documento ou viagem não basta: o que conta é a ligação com o objeto \
da investigação (patrimônio e negócios de investigados, valores relevantes, ocultação, crimes). \
Assuntos práticos sem esse conteúdo (defeito mecânico, horário de encontro sem objeto, saudações) \
são 0 ou 1, mesmo dentro de uma conversa relevante.
Na dúvida entre 1 e 2, escolha 2 (a decisão final é de um analista humano). Na dúvida entre 2 e 3, \
escolha 2 e deixe o resumo mostrar o ponto de interesse.

## Categorias possíveis
{categorias}

## Regras de saída
- Devolva UM objeto para CADA item recebido, identificado pelo número "ref". Não pule nenhum.
- Para relevância 0 ou 1: "resumo" = "", "trechos" = [], "entidades" = [].
- Para relevância 2 ou 3:
  - "resumo": uma frase objetiva (até 30 palavras) dizendo o que o áudio relata. Sem conclusões \
que o texto não sustenta.
  - "trechos": de 1 a 3 citações que justifiquem a relevância, cada uma com até 200 caracteres, \
COPIADAS DO TEXTO DESTE MESMO ITEM (mesma ref), letra por letra: mantenha "pra", "tá", "tô", \
gírias, palavrões e erros de transcrição exatamente como estão; não corrija, não resuma e não \
junte frases de pontos diferentes. Nunca use frase de outro item, mesmo que trate do mesmo assunto.
  - "entidades": pessoas, apelidos, telefones, valores, locais, veículos, empresas e contas citados, \
escritos como aparecem no texto.
- "categorias": só chaves da lista acima; lista vazia se nenhuma se aplica.
- "memoria": a memória da conversa ATUALIZADA com este trecho: "resumo" (até 120 palavras sobre \
o que interessa à investigação), "pessoas" (quem aparece e qual papel parece ter, no máximo \
{max_pessoas}) e "fios_abertos" (assuntos pendentes a acompanhar nos próximos áudios: pagamentos \
combinados, entregas marcadas, pessoas a identificar; no máximo {max_fios}). Remova fios resolvidos.
- Nunca invente fatos, nomes ou valores."""


def texto_categorias(categorias: list[Categoria]) -> str:
    return "\n".join(f"- {c.chave}: {c.descricao}" for c in categorias) or "- (nenhuma definida)"


REGRA_FALANTE = (
    "- Alguns itens indicam o falante provável, reconhecido pela voz e confirmado por analista: use como "
    "indicação forte, mas não como certeza.\n"
)


# ─── Casos com mensagens (Etapa 6) ───────────────────────────────────────────
# O texto é o mesmo, com trocas pontuais: o material deixa de ser só áudio.
_TROCAS_MENSAGENS = [
    (
        """faz a triagem de áudios de WhatsApp apreendidos \
em investigação criminal, com base nas transcrições automáticas desses áudios.""",
        """faz a triagem de mensagens apreendidas \
(WhatsApp e outros aplicativos) em investigação criminal: áudios (pela transcrição automática), mensagens de \
texto e mídias (legenda e texto extraído de imagens, documentos e vídeos).""",
    ),
    (
        """- Cada item é a transcrição automática de um áudio. Há erros de reconhecimento, palavras trocadas \
e gírias: interprete com cautela e não trate um erro de transcrição como fato.
- Os áudios de uma conversa podem ter sido gravados por qualquer um dos participantes; o falante \
não é identificado. Não atribua a fala a alguém sem que o próprio texto indique.
- Itens marcados como (transcrição duvidosa) têm baixa confiança de reconhecimento.
""",
        """- Cada item tem número "ref", data, tipo (áudio, mensagem, imagem, vídeo, documento) e quem o enviou \
segundo o aparelho ("enviado por …"). Áudios são transcrições automáticas: há erros de reconhecimento, \
palavras trocadas e gírias; interprete com cautela e não trate um erro de transcrição como fato. O texto de \
imagens e documentos também é lido por máquina (OCR) e pode ter erros.
- O remetente diz de que aparelho/conta o item saiu, não quem o escreveu ou falou: outra pessoa pode usar o \
aparelho. Item marcado (encaminhado) foi escrito ou gravado por terceiro e só repassado pelo remetente: não \
atribua o conteúdo a quem encaminhou.
- Itens marcados como (transcrição duvidosa) têm baixa confiança de reconhecimento.
- "Descrição automática (IA)" é o que um modelo de visão viu na imagem ou no vídeo. Não é texto do item: nunca a \
cite em "trechos". Mas conta como evidência do conteúdo da mídia: imagem de droga, arma ou munição, dinheiro em \
quantidade, comprovante, documento ou bem ligado ao objeto da investigação deve ser classificada pelo que mostra \
(relevância e categorias), mesmo sem legenda nem texto. Em investigação de tráfico, contam como droga (relevância 2 \
ou 3 e a categoria de drogas, se houver) o material com aspecto de entorpecente (pedra ou fragmentos amarelados, pó \
branco, erva ou tablete prensado, bloco resinoso ou granular marrom/dourado como haxixe, flores secas com cristais, \
comprimidos coloridos com logotipo, cristais, selos de papel, porções embaladas, material desconhecido embrulhado em \
filme plástico ou prensado; etiqueta com nome de variedade de maconha como Kush ou Haze reforça) e os apetrechos de \
preparo e venda: balança de precisão ou digital pequena, sobretudo com material ou peso no visor, embalagens \
pequenas para fracionar (saquinhos, papelotes, pinos), material prensado. O modelo de visão erra e exagera: cigarro \
comum, remédio de farmácia, suplemento, comida, faca de cozinha, moedas ou objeto "não identificado" sozinho não \
bastam; mas "não identificado" sobre balança, em embalagem fracionada ou com aspecto de droga conta. Avalie o \
detalhe descrito e o contexto da conversa.
- Arma em imagem ou vídeo conta pelo tipo (pistola, revólver, fuzil…), e simulacro também (é usado em ameaça e \
roubo, e o modelo de visão confunde arma real com simulacro): relevância 2 ou 3 e a categoria de armas, se houver; \
arma de jogo, desenho ou filme não conta. No resumo, não diga marca nem modelo de arma \
que não esteja escrito no item ou lido na própria arma ("inscrição …"): a aparência não basta.
- Linhas iniciadas por "·" (ligações, avisos do sistema, mensagens curtas como "ok" ou "kkk", mídias sem \
texto) são só contexto da conversa: não têm ref e não devem ser classificadas.
""",
    ),
    ("áudio sem conteúdo)", "item sem conteúdo)"),
    (
        "Repetir o mesmo assunto em vários áudios não o torna mais relevante: avalie cada áudio.",
        "Repetir o mesmo assunto em vários itens não o torna mais relevante: avalie cada item.",
    ),
    ("dizendo o que o áudio relata.", "dizendo o que o item relata."),
    (
        """COPIADAS DO TEXTO DESTE MESMO ITEM (mesma ref), letra por letra:""",
        """COPIADAS DO TEXTO DESTE MESMO ITEM (mesma ref: transcrição, mensagem, legenda ou texto extraído do \
anexo; nunca da descrição automática), letra por letra:""",
    ),
    (
        """- Para relevância 2 ou 3:
  - "resumo": uma frase objetiva (até 30 palavras) dizendo o que o item relata.""",
        """- Para relevância 2 ou 3:
  - "resumo": uma frase objetiva (até 30 palavras) dizendo o que o item relata. Se a relevância vem só do que \
a imagem mostra, comece por "Imagem mostra" ou "Vídeo mostra" e deixe "trechos" vazio quando não houver texto do \
item que a justifique.""",
    ),
    ("assuntos pendentes a acompanhar nos próximos áudios:", "assuntos pendentes a acompanhar nos próximos itens:"),
]


def _sistema_mensagens() -> str:
    s = SISTEMA
    for velho, novo in _TROCAS_MENSAGENS:
        assert velho in s, velho[:60]
        s = s.replace(velho, novo)
    return s


def mensagem_sistema(
    briefing: str | None, categorias: list[Categoria], com_falante: bool = False, com_mensagens: bool = False
) -> str:
    """``com_falante``: o caso tem vozes identificadas; ``com_mensagens``: o caso tem mensagens e remetentes
    (UFDR). Sem eles o texto é o mesmo de antes (respostas já obtidas continuam reaproveitáveis)."""
    return (_sistema_mensagens() if com_mensagens else SISTEMA).format(
        briefing=(briefing or "").strip() or "(não informado: avalie indícios de crime em geral)",
        categorias=texto_categorias(categorias),
        max_fios=MAX_FIOS,
        max_pessoas=MAX_PESSOAS,
        regra_falante=REGRA_FALANTE if com_falante else "",
    )


def contexto_hash(
    briefing: str | None, categorias: list[Categoria], com_mensagens: bool = False, glossario: str | None = None
) -> str:
    """``glossario``: assinatura dos termos enviados (sem glossário, a mesma impressão de antes)."""
    d = {"b": briefing or "", "c": [c.model_dump() for c in categorias], "v": versao_prompt(com_mensagens)}
    if glossario:
        d["g"] = glossario
    bruto = json.dumps(d, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(bruto.encode()).hexdigest()


MEMORIA_VAZIA: dict[str, Any] = {"resumo": "", "pessoas": [], "fios_abertos": []}


def mensagem_bloco(cabecalho: str, memoria: dict, itens: list[dict], so_refs: list[int] | None = None) -> str:
    """itens: dicts com ref, data, duracao, texto, duvidosa."""
    linhas = [f"## Conversa\n{cabecalho}", "", "## Memória da conversa (até aqui)"]
    if memoria.get("resumo") or memoria.get("pessoas") or memoria.get("fios_abertos"):
        linhas.append(json.dumps(memoria, ensure_ascii=False))
    else:
        linhas.append("(início da conversa: sem memória)")
    linhas += ["", "## Itens"]
    for it in itens:
        if "tipo" in it:
            linhas += linhas_item_mensagem(it)
            continue
        linhas += [f"· {c}" for c in it.get("contexto") or []]  # só itens avulsos
        dur = f", {round(it['duracao'])}s" if it.get("duracao") else ""
        marca = " (transcrição duvidosa)" if it.get("duvidosa") else ""
        if it.get("falante"):
            marca += f" (falante provável, pela voz: {it['falante']})"
        linhas.append(f"[ref {it['ref']}] {it['data']}{dur}{marca}: {it['texto']}")
    linhas.append("")
    if so_refs:
        linhas.append(
            "ATENÇÃO: a resposta anterior deixou de fora estes itens. Classifique somente as refs "
            f"{', '.join(map(str, so_refs))} e repita a memória sem alterações."
        )
    else:
        linhas.append(
            f"Classifique os {len(itens)} itens (refs {itens[0]['ref']} a {itens[-1]['ref']}) e atualize a memória."
        )
    return "\n".join(linhas)


def linhas_item_mensagem(it: dict) -> list[str]:
    """Item de caso com mensagens: contexto antes (linhas "·"), cabeçalho com tipo e remetente, e o conteúdo.

    it: ref, data, tipo, texto, duracao, duvidosa, falante, de, encaminhada, partes [(rótulo, texto)], descricao,
    contexto [linhas].
    """
    out = [f"· {c}" for c in it.get("contexto") or []]
    cab = f"[ref {it['ref']}] {it['data']} · {ROTULO_TIPO.get(it['tipo'], it['tipo'])}"
    if it.get("duracao") and it["tipo"] in ("audio", "video"):
        cab += f" {round(it['duracao'])}s"
    if it.get("de"):
        cab += f" · enviado por {it['de']}"
    if it.get("encaminhada"):
        cab += " (encaminhado)"
    if it.get("duvidosa"):
        cab += " (transcrição duvidosa)"
    if it.get("falante"):
        cab += f" (falante provável, pela voz: {it['falante']})"
    partes = it.get("partes") or []
    if not partes and not it.get("descricao"):
        out.append(f"{cab}: {it['texto']}")
        return out
    out.append(cab)
    for rotulo, texto in partes:
        out.append(f"  {rotulo}: {' '.join(texto.split())}" if rotulo else f"  {texto}")
    if it.get("descricao"):
        out.append(f"  Descrição automática (IA; o que a imagem mostra, não cite): {it['descricao']}")
    return out


def esquema_saida(categorias: list[Categoria]) -> dict:
    """JSON Schema compatível com o modo estrito da OpenAI e com o 'format' do Ollama."""
    chaves = [c.chave for c in categorias] or ["nenhuma"]
    texto = {"type": "string"}
    item = {
        "type": "object",
        "properties": {
            "ref": {"type": "integer"},
            "relevancia": {"type": "integer", "enum": [0, 1, 2, 3]},
            "categorias": {"type": "array", "items": {"type": "string", "enum": chaves}},
            "resumo": texto,
            "trechos": {"type": "array", "items": texto},
            "entidades": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"tipo": {"type": "string", "enum": TIPOS_ENTIDADE}, "valor": texto},
                    "required": ["tipo", "valor"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["ref", "relevancia", "categorias", "resumo", "trechos", "entidades"],
        "additionalProperties": False,
    }
    memoria = {
        "type": "object",
        "properties": {
            "resumo": texto,
            "pessoas": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"nome": texto, "papel": texto},
                    "required": ["nome", "papel"],
                    "additionalProperties": False,
                },
            },
            "fios_abertos": {"type": "array", "items": texto},
        },
        "required": ["resumo", "pessoas", "fios_abertos"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"itens": {"type": "array", "items": item}, "memoria": memoria},
        "required": ["itens", "memoria"],
        "additionalProperties": False,
    }
