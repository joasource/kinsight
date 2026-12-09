"""Dossiê de cada conversa: síntese, pessoas e papéis, cronologia e pontos de atenção.

O modelo recebe a memória final da conversa e o resultado da triagem de cada áudio relevante
(resumo e citações), identificados por números curtos ``[ref N]`` (a ordem do item na conversa; com o número
do item o modelo errava dígitos). As refs valem para a conversa inteira, então os parciais e a junção usam os
mesmos números; a resposta é convertida para os números dos itens na validação. Toda afirmação do dossiê tem
de citar os áudios que a sustentam:

- refs que não estão no material enviado são removidas (``refs_invalidas``);
- afirmação que fica sem nenhum áudio válido é marcada ``sem_fonte`` (não é apagada: o analista vê);
- a data de cada entrada da cronologia é a do áudio mais antigo citado, e não a que o modelo escrever.

Conversas grandes são resumidas por períodos e os resumos parciais, com seus números de áudio,
combinados numa última chamada. Se os parciais não cabem juntos na janela de contexto do perfil, são
combinados em etapas (grupos consecutivos que cabem, depois os resultados dos grupos); um pedido que não
cabe de jeito nenhum vira erro, em vez de ir ao provedor (o Ollama cortaria o início sem avisar).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from kinsight.db import now_iso
from kinsight.entidades.resolucao import ConsultaIA
from kinsight.sintese.base import (
    Material,
    _falante,
    conferir_janela,
    em_lotes,
    estimar_tokens,
    limite_pedido,
    lote_na_janela,
    texto_memoria,
    tokens_pedido,
)

TOKENS_LOTE = 6000  # na janela de referência (16384); cresce com a janela do perfil
SECOES = ("sintese", "pessoas", "cronologia", "pontos_atencao")

SISTEMA = """\
Você é analista de inteligência policial e redige o DOSSIÊ de uma conversa de WhatsApp apreendida, \
a partir da triagem já feita de cada áudio (resumo e citações). O material vem de transcrições \
automáticas; o falante de cada áudio não é identificado.

## Objeto da investigação (briefing)
{briefing}

## O dossiê
- "sintese": de 1 a 4 parágrafos sobre o que a conversa revela de interesse para a investigação.
- "pessoas": quem aparece e o papel que parece ter (até 15), escritos como aparecem nos áudios.
- "cronologia": os acontecimentos de interesse em ordem, um por entrada, em uma frase cada (até 25).
- "pontos_atencao": o que merece verificação ou diligência (contradições, pessoas a identificar, \
valores, bens, datas combinadas), até 8.

## Regras
- Cada entrada tem "refs": os números [ref N] dos áudios que a sustentam. Só use números da lista \
recebida. Entrada sem áudio que a sustente não deve existir.
- Escreva de forma objetiva, sem adjetivos e sem conclusões que o material não sustenta; possibilidades \
são possibilidades ("pode ser", "aparentemente").
- Não atribua falas a pessoas sem que o material indique.
- Nunca invente nomes, valores ou datas."""

# Casos com mensagens (UFDR): itens de vários tipos, com remetente declarado pelo aplicativo.
SISTEMA_MSG = """\
Você é analista de inteligência policial e redige o DOSSIÊ de uma conversa de WhatsApp (ou outro \
aplicativo de mensagens) apreendida, a partir da triagem já feita de cada item relevante (resumo e \
citações). Os itens são mensagens de texto, áudios (transcrição automática) e mídias (legenda e texto \
extraído: OCR de imagem, texto de documento, fala de vídeo). Cada item traz o tipo e o remetente \
registrado pelo aplicativo; "titular da conta" é o dono do aparelho apreendido.

## Objeto da investigação (briefing)
{briefing}

## O dossiê
- "sintese": de 1 a 4 parágrafos sobre o que a conversa revela de interesse para a investigação.
- "pessoas": quem aparece e o papel que parece ter (até 15), escritos como aparecem nos itens.
- "cronologia": os acontecimentos de interesse em ordem, um por entrada, em uma frase cada (até 25).
- "pontos_atencao": o que merece verificação ou diligência (contradições, pessoas a identificar, \
valores, bens, datas combinadas, comprovantes), até 8.

## Regras
- Cada entrada tem "refs": os números [ref N] dos itens que a sustentam. Só use números da lista \
recebida. Entrada sem item que a sustente não deve existir.
- Atribua o que foi dito ou escrito ao remetente do item ("o titular escreveu", "Fulano enviou áudio"). \
Item marcado como encaminhado NÃO é de autoria de quem o enviou: diga que foi encaminhado.
- O que vem de OCR ou de texto de documento é o que está escrito na imagem ou no arquivo (comprovante, \
print, contrato), não fala de ninguém.
- Escreva de forma objetiva, sem adjetivos e sem conclusões que o material não sustenta; possibilidades \
são possibilidades ("pode ser", "aparentemente").
- Nunca invente nomes, valores ou datas."""

SISTEMA_COMBINAR = """\
Você é analista de inteligência policial. Recebe dossiês PARCIAIS da mesma conversa de WhatsApp, \
cada um sobre um período, e redige o dossiê único da conversa.

## Objeto da investigação (briefing)
{briefing}

## Regras
- Mesmas seções: "sintese" (1 a 4 parágrafos), "pessoas" (até 15), "cronologia" (até 25, em ordem), \
"pontos_atencao" (até 8).
- Una o que se repete, preserve o que é específico e mantenha em cada entrada os números de referência \
(ref N) das entradas parciais que ela resume. Só use números que aparecem nos parciais.
- Em cada entrada, no máximo {max_refs} números: os que melhor sustentam a afirmação.
- Não acrescente fatos que não estejam nos parciais."""

_ENTRADA = {
    "type": "object",
    "properties": {"texto": {"type": "string"}, "refs": {"type": "array", "items": {"type": "integer"}}},
    "required": ["texto", "refs"],
    "additionalProperties": False,
}
_PESSOA = {
    "type": "object",
    "properties": {
        "nome": {"type": "string"},
        "papel": {"type": "string"},
        "refs": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["nome", "papel", "refs"],
    "additionalProperties": False,
}
ESQUEMA = {
    "type": "object",
    "properties": {
        "sintese": {"type": "array", "items": _ENTRADA},
        "pessoas": {"type": "array", "items": _PESSOA},
        "cronologia": {"type": "array", "items": _ENTRADA},
        "pontos_atencao": {"type": "array", "items": _ENTRADA},
    },
    "required": list(SECOES),
    "additionalProperties": False,
}
LIMITES = {"sintese": 4, "pessoas": 15, "cronologia": 25, "pontos_atencao": 8}

# Junção dos parciais: os tetos viram gramática no Ollama. Sem eles o modelo copiava as listas inteiras de
# números dos parciais e a resposta estourava max_tokens_saida (conversa longa cortada no teto de saída).
# Só a junção tem tetos: o esquema entra na chave do cache, e os parciais já gerados continuam valendo.
MAX_REFS_JUNCAO = 8
TEXTO_JUNCAO = {"sintese": 1000, "cronologia": 300, "pontos_atencao": 300}


def _com_tetos(entrada: dict, campos: dict[str, int]) -> dict:
    props = {k: v | ({"maxLength": campos[k]} if k in campos else {}) for k, v in entrada["properties"].items()}
    props["refs"] = props["refs"] | {"maxItems": MAX_REFS_JUNCAO}
    return entrada | {"properties": props}


ESQUEMA_JUNCAO = ESQUEMA | {
    "properties": {
        s: {
            "type": "array",
            "maxItems": LIMITES[s],
            "items": _com_tetos(_PESSOA, {"nome": 80, "papel": 200})
            if s == "pessoas"
            else _com_tetos(_ENTRADA, {"texto": TEXTO_JUNCAO[s]}),
        }
        for s in SECOES
    }
}


def _linha(it, ref: int) -> str:
    resumo = it.resumo or it.texto[:300]
    trechos = "".join(f" “{t}”" for t in it.trechos[:2])
    return f"[ref {ref}] {it.data} · relevância {it.relevancia}{_falante(it)} · {resumo}{trechos}"


def _custo(it) -> int:
    """Tokens do item no pedido (com ref de três dígitos), para montar os lotes."""
    return estimar_tokens(_linha(it, 999))


def _pedido(mat: Material, lote: list, briefing: str, periodo: str | None) -> list[dict]:
    cab = f"## Conversa\n{mat.cabecalho}\n\n## Memória da análise (conversa inteira)\n{texto_memoria(mat.memoria)}"
    fios = mat.memoria.get("fios_abertos") or []
    if fios:
        cab += "\nAssuntos em aberto no fim da conversa: " + "; ".join(fios)
    nome = "Itens relevantes" if mat.mensagens else "Áudios relevantes"
    titulo = f"## {nome} ({periodo})" if periodo else f"## {nome}"
    refs = mat.refs()
    corpo = "\n".join(_linha(it, refs[it.audio_id]) for it in lote)
    sistema = SISTEMA_MSG if mat.mensagens else SISTEMA
    return [
        {"role": "system", "content": sistema.format(briefing=briefing)},
        {"role": "user", "content": f"{cab}\n\n{titulo}\n{corpo}\n\nRedija o dossiê em JSON."},
    ]


def _parcial_texto(n: int, periodo: str, d: dict) -> str:
    linhas = [f"## Parcial {n} ({periodo})"]
    for s in SECOES:
        for e in d.get(s) or []:
            if not isinstance(e, dict):
                continue
            refs = ", ".join(f"ref {a}" for a in e.get("refs") or [])
            texto = f"{e.get('nome')}: {e.get('papel')}" if s == "pessoas" else e.get("texto")
            linhas.append(f"- [{s}] {texto} ({refs})")
    return "\n".join(linhas)


def _periodo(lote: list) -> str:
    dias = [it.dia for it in lote if it.dia]
    return f"{min(dias)} a {max(dias)}" if dias else "período sem data"


def tokens_lote(perfil=None) -> int:
    """Itens por parcial: a resposta do dossiê tem tamanho limitado (LIMITES), então o lote cresce com a janela."""
    return lote_na_janela(perfil, TOKENS_LOTE)


def _conferido(ia: ConsultaIA, mat: Material, msgs: list[dict]) -> list[dict]:
    return conferir_janela(ia.prov.perfil, msgs, f"do dossiê da conversa #{mat.conversa_id}")


def _pedido_combinar(mat: Material, briefing: str, textos: list[str]) -> list[dict]:
    return [
        {"role": "system", "content": SISTEMA_COMBINAR.format(briefing=briefing, max_refs=MAX_REFS_JUNCAO)},
        {
            "role": "user",
            "content": f"## Conversa\n{mat.cabecalho}\n\n" + "\n\n".join(textos) + "\n\nRedija o dossiê único em JSON.",
        },
    ]


def _periodo_grupo(grupo: list[tuple[str, str]]) -> str:
    inicio, fim = grupo[0][0].split(" a ")[0], grupo[-1][0].split(" a ")[-1]
    return inicio if inicio == fim else f"{inicio} a {fim}"


def _combinar(ia: ConsultaIA, mat: Material, briefing: str, parciais: list[tuple[str, str]]) -> tuple[dict, int]:
    """Combina os parciais ``(período, texto)`` num dossiê; em etapas se não couberem juntos na janela."""
    lim, chamadas, etapa = limite_pedido(ia.prov.perfil), 0, 0
    while tokens_pedido(_pedido_combinar(mat, briefing, [t for _, t in parciais])) > lim:
        grupos: list[list[tuple[str, str]]] = [[]]
        for parc in parciais:
            if grupos[-1] and tokens_pedido(_pedido_combinar(mat, briefing, [t for _, t in grupos[-1] + [parc]])) > lim:
                grupos.append([])
            grupos[-1].append(parc)
        if len(grupos) == len(parciais):  # nenhum par cabe junto: juntar não reduz o material
            break  # o pedido final abaixo acusa o tamanho
        etapa += 1
        novos = []
        for g, grupo in enumerate(grupos, 1):
            if len(grupo) == 1:
                novos.append(grupo[0])
                continue
            per = _periodo_grupo(grupo)
            d = ia(
                f"dossie|{mat.conversa_id}|j{etapa}.{g}",
                _pedido_combinar(mat, briefing, [t for _, t in grupo]),
                ESQUEMA_JUNCAO,
                "dossie",
            )
            chamadas += 1
            novos.append((per, _parcial_texto(g, per, d)))
        parciais = novos
    msgs = _conferido(ia, mat, _pedido_combinar(mat, briefing, [t for _, t in parciais]))
    return ia(f"dossie|{mat.conversa_id}|final", msgs, ESQUEMA_JUNCAO, "dossie"), chamadas + 1


@dataclass
class ResultadoDossie:
    chamadas: int = 0
    refs_invalidas: int = 0
    sem_fonte: int = 0
    reaproveitado: bool = False


def validar(dados: dict, mat: Material) -> tuple[dict, int, int]:
    """Converte as refs da resposta nos números dos itens (descartando as que não existem), data a cronologia
    pelos itens citados e ordena."""
    datas = {it.audio_id: it.dia for it in mat.itens}
    por_ref = {r: a for a, r in mat.refs().items()}
    invalidas = sem_fonte = 0
    out: dict[str, list] = {}
    for s in SECOES:
        lista = []
        for e in (dados.get(s) or [])[: LIMITES[s]]:
            if not isinstance(e, dict):
                continue
            refs = [r for r in e.get("refs") or [] if isinstance(r, int) and not isinstance(r, bool)]
            ok = list(dict.fromkeys(por_ref[r] for r in refs if r in por_ref))
            invalidas += len([r for r in refs if r not in por_ref])
            if s == "pessoas":
                nome = " ".join(str(e.get("nome") or "").split())
                if not nome:
                    continue
                item = {"nome": nome[:120], "papel": " ".join(str(e.get("papel") or "").split())[:300]}
            else:
                texto = " ".join(str(e.get("texto") or "").split())
                if not texto:
                    continue
                item = {"texto": texto[:1500]}
            item["audios"] = ok
            if not ok:
                item["sem_fonte"] = True
                sem_fonte += 1
            if s == "cronologia":
                dias = sorted(d for d in (datas.get(a) for a in ok) if d)
                item["data"] = dias[0] if dias else None
            lista.append(item)
        if s == "cronologia":
            lista.sort(key=lambda e: (e["data"] is None, e["data"] or ""))
        out[s] = lista
    return out, invalidas, sem_fonte


def gerar(
    conn: sqlite3.Connection, ia: ConsultaIA, mat: Material, briefing: str | None, *, refazer: bool = False
) -> ResultadoDossie:
    res = ResultadoDossie()
    h = mat.hash()
    atual = conn.execute(
        "SELECT entrada_hash, modelo FROM dossies WHERE conversa_id = ?", (mat.conversa_id,)
    ).fetchone()
    if atual and not refazer and atual["entrada_hash"] == h and atual["modelo"] == ia.prov.perfil.modelo:
        res.reaproveitado = True
        return res
    b = (briefing or "").strip() or "(não informado)"
    lotes = em_lotes(mat.itens, _custo, tokens_lote(ia.prov.perfil))
    if len(lotes) == 1:
        dados = ia(f"dossie|{mat.conversa_id}", _conferido(ia, mat, _pedido(mat, lotes[0], b, None)), ESQUEMA, "dossie")
        res.chamadas = 1
    else:
        parciais = []
        for n, lote in enumerate(lotes, 1):
            per = _periodo(lote)
            d = ia(f"dossie|{mat.conversa_id}|{n}", _conferido(ia, mat, _pedido(mat, lote, b, per)), ESQUEMA, "dossie")
            parciais.append((per, _parcial_texto(n, per, d)))
        dados, res.chamadas = _combinar(ia, mat, b, parciais)
        res.chamadas += len(lotes)
    conteudo, res.refs_invalidas, res.sem_fonte = validar(dados, mat)
    conteudo["periodo"] = _periodo(mat.itens)
    conn.execute(
        "INSERT INTO dossies(conversa_id, conteudo, entrada_hash, modelo, itens, refs_invalidas, gerado_em) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(conversa_id) DO UPDATE SET conteudo=excluded.conteudo, "
        "entrada_hash=excluded.entrada_hash, modelo=excluded.modelo, itens=excluded.itens, "
        "refs_invalidas=excluded.refs_invalidas, gerado_em=excluded.gerado_em, revisado_por=NULL, revisado_em=NULL",
        (
            mat.conversa_id,
            json.dumps(conteudo, ensure_ascii=False),
            h,
            ia.prov.perfil.modelo,
            len(mat.itens),
            res.refs_invalidas,
            now_iso(),
        ),
    )
    conn.commit()
    return res


def chamadas_previstas(mat: Material, perfil=None) -> int:
    """Mínimo previsto: as etapas extras de combinação dependem do tamanho das respostas."""
    n = len(em_lotes(mat.itens, _custo, tokens_lote(perfil)))
    return 1 if n == 1 else n + 1
