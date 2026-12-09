"""Fatos estruturados: transações, bens, vínculos societários e eventos citados nos áudios relevantes.

Para cada conversa, os áudios relevantes (transcrição completa) vão ao modelo em lotes, numerados
``[ref 1]``, ``[ref 2]``… dentro do lote (números curtos: com o número do item o modelo errava dígitos). Cada
fato devolvido tem de apontar **uma** ref do lote e trazer uma citação literal do item:

- fato que aponta ref fora do lote é descartado (contado em ``refs_invalidas``);
- a citação é conferida contra a transcrição daquele áudio, com o mesmo critério da triagem
  (literal; quase literal é trocada pela redação exata; divergente fica marcada para revisão).

Os fatos nascem "sugeridos". Reextrair a mesma conversa preserva os que o analista já confirmou ou
descartou e troca só as sugestões.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass

from kinsight.db import now_iso
from kinsight.entidades.resolucao import ConsultaIA
from kinsight.pipeline.analise import conferir_trecho, normalizar
from kinsight.sintese.base import (
    Material,
    _falante,
    conferir_janela,
    em_lotes,
    estimar_tokens,
    lote_na_janela,
    texto_memoria,
)

TIPOS_FATO = ["transacao", "bem", "vinculo", "evento"]
TOKENS_LOTE = 3000  # na janela de referência (16384); cresce com a janela do perfil


def tokens_lote(perfil=None) -> int:
    """Itens por lote. A resposta cresce com o lote (fatos por item), então o lote também fica limitado à metade
    do teto de saída do perfil."""
    if perfil is None:
        return TOKENS_LOTE
    return max(TOKENS_LOTE, min(lote_na_janela(perfil, TOKENS_LOTE), perfil.max_tokens_saida // 2))


SISTEMA = """\
Você é analista de inteligência policial. Extraia FATOS objetivos de transcrições automáticas de \
áudios de WhatsApp apreendidos, para uma planilha de análise. As transcrições têm erros de \
reconhecimento; o falante de cada áudio não é identificado.

## Objeto da investigação (briefing)
{briefing}

## Tipos de fato
- transacao: pagamento, transferência, depósito, Pix, empréstimo, dívida, cobrança, entrega ou guarda \
de dinheiro, compra ou venda com valor.
- bem: imóvel, veículo, conta bancária, empresa ou outro bem, e em nome de quem está ou quem é o dono \
de fato.
- vinculo: sociedade, sócio, "laranja", procuração, pessoa que responde por empresa ou conta de outro.
- evento: encontro, viagem, entrega, reunião ou ação combinada, com data ou local quando ditos.

## Regras
- Um fato por item da lista, só o que o áudio AFIRMA ou COMBINA; não deduza, não complete lacunas.
- "ref": o número [ref N] do áudio de onde o fato foi tirado. Se o fato aparece em vários, escolha o \
mais claro.
- "trecho": citação de até 200 caracteres COPIADA LETRA POR LETRA desse mesmo áudio (mantenha "pra", \
"tá", gírias e erros de transcrição).
- "descricao": uma frase objetiva (até 30 palavras), sem adjetivos e sem conclusões.
- "quando": a referência de tempo como dita ("sexta", "dia 10", "mês passado"); vazio se não houver.
- "valor": o valor como dito ("15 mil", "R$ 2.500"); vazio se não houver.
- "partes": pessoas, apelidos ou empresas envolvidos, escritos como aparecem.
- Assuntos sem relação com o objeto da investigação não são fatos. Se não houver fatos, devolva lista vazia.
- Nunca invente nomes, valores ou datas."""

# Casos com mensagens (UFDR): itens de vários tipos, com remetente declarado pelo aplicativo.
SISTEMA_MSG = """\
Você é analista de inteligência policial. Extraia FATOS objetivos de itens de conversas de WhatsApp \
(ou outro aplicativo de mensagens) apreendidas, para uma planilha de análise. Os itens são mensagens de \
texto, transcrições automáticas de áudios (com erros de reconhecimento) e texto extraído de mídias \
(legenda, OCR de imagem, texto de documento, fala de vídeo). Cada item traz o tipo e o remetente \
registrado pelo aplicativo; "titular da conta" é o dono do aparelho apreendido.

## Objeto da investigação (briefing)
{briefing}

## Tipos de fato
- transacao: pagamento, transferência, depósito, Pix, empréstimo, dívida, cobrança, entrega ou guarda \
de dinheiro, compra ou venda com valor. Comprovantes (OCR) contam como transação registrada.
- bem: imóvel, veículo, conta bancária, empresa ou outro bem, e em nome de quem está ou quem é o dono \
de fato.
- vinculo: sociedade, sócio, "laranja", procuração, pessoa que responde por empresa ou conta de outro.
- evento: encontro, viagem, entrega, reunião ou ação combinada, com data ou local quando ditos.

## Regras
- Um fato por item da lista, só o que o item AFIRMA, REGISTRA ou COMBINA; não deduza, não complete lacunas.
- "ref": o número [ref N] do item de onde o fato foi tirado. Se o fato aparece em vários, escolha o \
mais claro.
- "trecho": citação de até 200 caracteres COPIADA LETRA POR LETRA do texto desse mesmo item (mantenha \
"pra", "tá", gírias, abreviações e erros).
- "descricao": uma frase objetiva (até 30 palavras), sem adjetivos e sem conclusões; diga quem enviou \
quando isso importa. Item encaminhado não é de autoria de quem o enviou.
- "quando": a referência de tempo como dita ou escrita ("sexta", "dia 10", "mês passado"); vazio se não houver.
- "valor": o valor como dito ou escrito ("15 mil", "R$ 2.500"); vazio se não houver.
- "partes": pessoas, apelidos ou empresas envolvidos, escritos como aparecem.
- Assuntos sem relação com o objeto da investigação não são fatos. Se não houver fatos, devolva lista vazia.
- Nunca invente nomes, valores ou datas."""

ESQUEMA = {
    "type": "object",
    "properties": {
        "fatos": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tipo": {"type": "string", "enum": TIPOS_FATO},
                    "descricao": {"type": "string"},
                    "quando": {"type": "string"},
                    "valor": {"type": "string"},
                    "partes": {"type": "array", "items": {"type": "string"}},
                    "ref": {"type": "integer"},
                    "trecho": {"type": "string"},
                },
                "required": ["tipo", "descricao", "quando", "valor", "partes", "ref", "trecho"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["fatos"],
    "additionalProperties": False,
}

# ─── Valores ─────────────────────────────────────────────────────────────────

_NUM = re.compile(r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d+))?\s*(mil\b|milh[aãõo]\w*|mi\b|bilh\w*|k\b)?")
_ESTRANGEIRA = re.compile(r"us\$|u\$|d[oó]lar|euro|€")


def valor_em_reais(texto: str | None) -> float | None:
    """ "R$ 2.500,00" → 2500; "15 mil" → 15000; "1,5 milhão" → 1500000. Outras moedas → None."""
    if not texto:
        return None
    t = texto.casefold()
    if _ESTRANGEIRA.search(t):
        return None
    m = _NUM.search(t)
    if not m:
        return None
    n = float(m.group(1).replace(".", "") + (f".{m.group(2)}" if m.group(2) else ""))
    mult = m.group(3) or ""
    if mult.startswith("milh") or mult == "mi":
        n *= 1e6
    elif mult in ("mil", "k"):
        n *= 1e3
    elif mult.startswith("bilh"):
        n *= 1e9
    return n


# ─── Extração ────────────────────────────────────────────────────────────────


def _linha(it, ref: int) -> str:
    return f"[ref {ref}] {it.data} · relevância {it.relevancia}{_falante(it)}: {it.texto}"


def _custo(it) -> int:
    """Tokens do item no pedido (com ref de três dígitos), para montar os lotes."""
    return estimar_tokens(_linha(it, 999))


def mensagens(mat: Material, lote: list, briefing: str | None) -> list[dict]:
    corpo = "\n".join(_linha(it, n) for n, it in enumerate(lote, 1))
    sistema = SISTEMA_MSG if mat.mensagens else SISTEMA
    return [
        {"role": "system", "content": sistema.format(briefing=(briefing or "").strip() or "(não informado)")},
        {
            "role": "user",
            "content": f"## Conversa\n{mat.cabecalho}\n\n## Contexto da conversa\n"
            f"{texto_memoria(mat.memoria)}\n\n"
            f"## {'Itens' if any(it.origem for it in lote) else 'Áudios'}\n{corpo}\n\n"
            "Extraia os fatos e responda em JSON.",
        },
    ]


def _chave(conversa_id: int, audio_id: int, tipo: str, descricao: str) -> str:
    return hashlib.sha256(f"{conversa_id}|{audio_id}|{tipo}|{normalizar(descricao)}".encode()).hexdigest()[:32]


def com_ids(dados: dict, lote: list) -> list[dict]:
    """Os fatos da resposta com o item de cada um: a ``ref`` (posição no lote) vira ``audio`` (None se não existe)."""
    out = []
    for f in dados.get("fatos") or []:
        if not isinstance(f, dict):
            continue
        ref = f.get("ref")
        ok = isinstance(ref, int) and not isinstance(ref, bool) and 1 <= ref <= len(lote)
        out.append(f | {"audio": lote[ref - 1].audio_id if ok else None})
    return out


@dataclass
class ResultadoFatos:
    lotes: int = 0
    fatos: int = 0
    refs_invalidas: int = 0
    trechos_divergentes: int = 0
    falhas: int = 0


def extrair(conn: sqlite3.Connection, ia: ConsultaIA, mat: Material, briefing: str | None) -> ResultadoFatos:
    """Extrai e grava os fatos de uma conversa (os itens herdados de outra conversa ficam de fora)."""
    res = ResultadoFatos()
    proprios = [it for it in mat.itens if not it.herdado and it.texto]
    perfil = ia.prov.perfil
    lotes = em_lotes(proprios, _custo, tokens_lote(perfil))
    novos: list[tuple] = []
    for n, lote in enumerate(lotes):
        res.lotes += 1
        msgs = conferir_janela(perfil, mensagens(mat, lote, briefing), f"de fatos da conversa #{mat.conversa_id}")
        dados = ia(f"fatos|{mat.conversa_id}|{n}", msgs, ESQUEMA, "fatos")
        pedido_id = ia.ultimo_id
        por_id = {it.audio_id: it for it in lote}
        normas = {a: normalizar(it.texto) for a, it in por_id.items()}
        for f in com_ids(dados, lote):
            it = por_id.get(f["audio"])
            desc = " ".join(str(f.get("descricao") or "").split())[:400]
            if it is None or not desc:
                res.refs_invalidas += 1
                continue
            tipo = f.get("tipo") if f.get("tipo") in TIPOS_FATO else "evento"
            trecho = str(f.get("trecho") or "").strip()[:400]
            conf = (
                conferir_trecho(
                    trecho, it.texto, normas[it.audio_id], {a: nn for a, nn in normas.items() if a != it.audio_id}
                )
                if trecho
                else None
            )
            if conf is not None and not conf["confere"]:
                res.trechos_divergentes += 1
            valor = " ".join(str(f.get("valor") or "").split())[:100] or None
            partes = [" ".join(str(p).split())[:120] for p in (f.get("partes") or []) if str(p).strip()][:10]
            novos.append(
                (
                    _chave(mat.conversa_id, it.audio_id, tipo, desc),
                    tipo,
                    desc,
                    " ".join(str(f.get("quando") or "").split())[:100] or None,
                    valor,
                    valor_em_reais(valor),
                    json.dumps(partes, ensure_ascii=False),
                    mat.conversa_id,
                    it.audio_id,
                    conf["texto"] if conf else None,
                    conf["confere"] if conf else None,
                    conf.get("texto_llm") if conf else None,
                    pedido_id,
                    now_iso(),
                )
            )
    chaves = [x[0] for x in novos]
    conn.execute(
        f"DELETE FROM fatos WHERE conversa_id = ? AND estado = 'sugerido' AND chave NOT IN "
        f"({','.join('?' * len(chaves))})",
        (mat.conversa_id, *chaves),
    )
    conn.executemany(
        "INSERT INTO fatos(chave, tipo, descricao, quando, valor, valor_num, partes, conversa_id, audio_id, trecho, "
        "trecho_confere, trecho_llm, sintese_ia_id, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(chave) DO UPDATE SET quando=excluded.quando, valor=excluded.valor, valor_num=excluded.valor_num, "
        "partes=excluded.partes, trecho=excluded.trecho, trecho_confere=excluded.trecho_confere, "
        "trecho_llm=excluded.trecho_llm, sintese_ia_id=excluded.sintese_ia_id",
        novos,
    )
    conn.commit()
    res.fatos = len(set(chaves))
    return res


def lotes_previstos(mat: Material, perfil=None) -> int:
    proprios = [it for it in mat.itens if not it.herdado and it.texto]
    return len(em_lotes(proprios, _custo, tokens_lote(perfil)))
