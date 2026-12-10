"""Material comum da síntese: os áudios relevantes de uma conversa, na ordem, e a memória final."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field

from kinsight.pipeline.blocos import CARACTERES_POR_TOKEN, cabecalho_conversa, estimar_tokens
from kinsight.pipeline.conteudo import ROTULO_TIPO, Remetentes, com_mensagens, conteudos
from kinsight.query import ativa

SINTESE_VERSAO = "1.1"  # sobe a cada mudança de prompt ou esquema da síntese (1.1: refs curtas nos prompts)
SINTESE_VERSAO_MSG = "2.1"  # casos com mensagens (UFDR): prompts que falam de itens e remetentes


@dataclass
class ItemRel:
    audio_id: int
    data: str  # "AAAA-MM-DD HH:MM" (horário local) ou "data desconhecida"
    relevancia: int
    resumo: str
    trechos: list[str]
    texto: str
    herdado: bool
    falante: str | None = None
    origem: str = ""  # casos com mensagens: tipo e remetente ("mensagem · enviado por …"); vazio no IPED

    @property
    def dia(self) -> str | None:
        return self.data[:10] if self.data[:1].isdigit() else None


@dataclass
class Material:
    conversa_id: int
    cabecalho: str
    memoria: dict
    itens: list[ItemRel] = field(default_factory=list)

    @property
    def mensagens(self) -> bool:
        """Material de caso com mensagens (UFDR): os itens trazem tipo e remetente."""
        return any(i.origem for i in self.itens)

    @property
    def ids(self) -> set[int]:
        return {i.audio_id for i in self.itens}

    def refs(self) -> dict[int, int]:
        """Número curto de cada item na conversa (1, 2, 3… na ordem), que os prompts usam no lugar do número do
        item: com números longos e lotes grandes o modelo errava dígitos (escrevia 392 em vez de 3392)."""
        out: dict[int, int] = {}
        for i in self.itens:
            out.setdefault(i.audio_id, len(out) + 1)
        return out

    def hash(self) -> str:
        """Identifica o material (não o modelo): muda quando a triagem ou a memória mudam."""
        bruto = json.dumps(
            {
                "v": SINTESE_VERSAO_MSG if self.mensagens else SINTESE_VERSAO,
                "m": self.memoria,
                "i": [
                    (i.audio_id, i.relevancia, i.resumo, i.trechos)
                    + ((i.falante,) if i.falante else ())
                    + ((i.origem,) if i.origem else ())
                    for i in self.itens
                ],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(bruto.encode()).hexdigest()


class Comuns:
    """O que não depende da conversa e que ``material`` consultaria a cada chamada: quem lista muitas conversas
    (a Central confere o dossiê de cada uma) monta uma vez e repassa."""

    def __init__(self, conn: sqlite3.Connection):
        self.com_mensagens = com_mensagens(conn)
        self.remetentes = Remetentes(conn) if self.com_mensagens else None
        self.ha_vozes = conn.execute("SELECT 1 FROM vozes WHERE estado = 'confirmada' LIMIT 1").fetchone() is not None


def material(
    conn: sqlite3.Connection, conversa_id: int, min_relevancia: int = 2, comuns: Comuns | None = None
) -> Material | None:
    conv = conn.execute(
        "SELECT c.*, ct.numero AS conta_numero, ct.rotulo AS conta_rotulo FROM conversas c "
        "LEFT JOIN contas ct ON ct.id = c.conta_id WHERE c.id = ?",
        (conversa_id,),
    ).fetchone()
    if conv is None:
        return None
    mem = conn.execute("SELECT memoria FROM memorias_conversa WHERE conversa_id = ?", (conversa_id,)).fetchone()
    m = Material(conversa_id, cabecalho_conversa(conv), json.loads(mem[0]) if mem else {})
    linhas: dict[int, sqlite3.Row] = {}
    # Só os itens das fontes ativas: deixar uma fonte fora do caso muda o material (o dossiê fica desatualizado)
    # e trazê-la de volta o restaura.
    for r in conn.execute(
        f"""
            SELECT a.id, a.ts_local, a.transcricao, a.tipo, a.texto, a.remetente, a.remetente_nome, a.de_titular,
                   a.encaminhada, l.relevancia AS rel_llm, rv.relevancia AS rel_analista, l.resumo, l.trechos,
                   l.herdado_de
            FROM llm_itens l JOIN audios a ON a.id = l.audio_id LEFT JOIN revisoes rv ON rv.audio_id = a.id
            WHERE a.conversa_id = ? AND coalesce(l.triagem, '') != 'descartado' AND {ativa()}
            ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id""",
        (conversa_id,),
    ):
        # A relevância atribuída pelo analista prevalece sobre a da IA.
        rel = r["rel_analista"] if r["rel_analista"] is not None else r["rel_llm"]
        if rel < min_relevancia:
            continue
        m.itens.append(
            ItemRel(
                audio_id=r["id"],
                data=(r["ts_local"] or "data desconhecida")[:16].replace("T", " "),
                relevancia=rel,
                resumo=r["resumo"] or "",
                trechos=[t["texto"] for t in json.loads(r["trechos"] or "[]") if not t.get("descricao_ia")],
                texto=(r["transcricao"] or "").strip(),
                herdado=r["herdado_de"] is not None,
            )
        )
        linhas[r["id"]] = r
    if linhas:
        comuns = comuns or Comuns(conn)
    if linhas and comuns.com_mensagens:
        # Texto de mensagens e mídias (legenda + texto extraído; nunca a descrição por IA) e quem enviou.
        conts = conteudos(conn, list(linhas.values()))
        rem = comuns.remetentes
        for i in m.itens:
            r, c = linhas[i.audio_id], conts[i.audio_id]
            i.texto = c.citavel
            de = rem.rotulo(r["remetente"], r["remetente_nome"], r["de_titular"])
            i.origem = (
                ROTULO_TIPO.get(c.tipo, c.tipo)
                + (f" · enviado por {de}" if de else "")
                + (" (encaminhado)" if r["encaminhada"] else "")
            )
    if m.itens and comuns.ha_vozes:  # itens só existem com linhas, e aí ``comuns`` já foi montado
        from kinsight.vozes import falantes_confirmados

        f = falantes_confirmados(conn, [i.audio_id for i in m.itens])
        for i in m.itens:
            i.falante = f.get(i.audio_id)
    return m


def conversas_com_material(
    conn: sqlite3.Connection, min_relevancia: int = 2, conversas: list[int] | None = None
) -> list[int]:
    w, p = "", [min_relevancia, min_relevancia]
    if conversas:
        w = f" AND a.conversa_id IN ({','.join('?' * len(conversas))})"
        p += conversas
    return [
        r[0]
        for r in conn.execute(
            f"""
        SELECT a.conversa_id FROM llm_itens l JOIN audios a ON a.id = l.audio_id
        LEFT JOIN revisoes rv ON rv.audio_id = a.id
        WHERE a.conversa_id IS NOT NULL AND coalesce(l.triagem, '') != 'descartado' AND {ativa()}
          AND ((rv.relevancia IS NOT NULL AND rv.relevancia >= ?) OR (rv.relevancia IS NULL AND l.relevancia >= ?)){w}
        GROUP BY a.conversa_id ORDER BY count(*) DESC""",
            p,
        )
    ]


# Tamanho do pedido diante da janela de contexto do perfil. Só para conferir se cabe: o gemma ficou entre 2,85
# e 2,96 caracteres por token, então a estimativa erra para mais. (A divisão dos lotes segue com
# CARACTERES_POR_TOKEN: mudá-la refaria os pedidos já guardados.)
CARACTERES_POR_TOKEN_JANELA = 2.7
MARGEM_JANELA = 512
JANELA_REFERENCIA = 16384  # janela em que os tamanhos de lote foram calibrados (gemma 12b numa RTX 3060)


def tokens_pedido(msgs: list[dict]) -> int:
    return int(sum(len(m["content"]) for m in msgs) / CARACTERES_POR_TOKEN_JANELA) + 1


def limite_pedido(perfil) -> int:
    """Tokens que o pedido pode ocupar sem tirar espaço da resposta na janela de contexto do perfil."""
    return perfil.context_window - perfil.max_tokens_saida - MARGEM_JANELA


ESCALA_MAXIMA = 4.0  # lotes até 4× os de referência: além disso o modelo tende a perder o que está no meio


def escala_janela(perfil) -> float:
    """Quantas vezes a janela do perfil é maior que a de referência, entre 1 (perfis menores ficam com os lotes de
    sempre; o pedido que não couber é acusado por ``conferir_janela``) e ESCALA_MAXIMA."""
    return min(ESCALA_MAXIMA, max(1.0, perfil.context_window / JANELA_REFERENCIA))


def lote_na_janela(perfil, base: int, fracao: float = 0.6) -> int:
    """Lote de ``base`` tokens (estimativa de CARACTERES_POR_TOKEN) ampliado na proporção da janela do perfil,
    sem passar de ``fracao`` do que o pedido pode ocupar."""
    if perfil is None:
        return base
    cabe = int(limite_pedido(perfil) * fracao * CARACTERES_POR_TOKEN_JANELA / CARACTERES_POR_TOKEN)
    return max(base, min(int(base * escala_janela(perfil)), cabe))


def conferir_janela(perfil, msgs: list[dict], descricao: str) -> list[dict]:
    """Devolve ``msgs`` se o pedido cabe na janela; senão, erro (o Ollama cortaria o início sem avisar)."""
    from kinsight.llm.provedores import ErroDefinitivo

    n, lim = tokens_pedido(msgs), limite_pedido(perfil)
    if n > lim:
        raise ErroDefinitivo(
            f"pedido {descricao} tem ~{n} tokens e o perfil comporta {lim} (context_window "
            f"{perfil.context_window} − max_tokens_saida {perfil.max_tokens_saida} − margem {MARGEM_JANELA}); "
            "aumente context_window ou reduza max_tokens_saida/o briefing"
        )
    return msgs


def em_lotes(itens: list, tokens: callable, limite: int) -> list[list]:
    """Divide em lotes consecutivos de até ``limite`` tokens (um item maior que o limite fica sozinho)."""
    lotes, atual, soma = [], [], 0
    for it in itens:
        t = tokens(it)
        if atual and soma + t > limite:
            lotes.append(atual)
            atual, soma = [], 0
        atual.append(it)
        soma += t
    if atual:
        lotes.append(atual)
    return lotes


def _falante(it: ItemRel) -> str:
    """Tipo e remetente (casos com mensagens) e falante provável pela voz, quando há."""
    return (f" · {it.origem}" if it.origem else "") + (f" · falante provável (voz): {it.falante}" if it.falante else "")


def texto_memoria(memoria: dict) -> str:
    linhas = []
    if memoria.get("resumo"):
        linhas.append(f"Resumo: {memoria['resumo']}")
    if memoria.get("pessoas"):
        linhas.append("Pessoas: " + "; ".join(f"{p.get('nome')} ({p.get('papel')})" for p in memoria["pessoas"]))
    return "\n".join(linhas) or "(sem memória)"


__all__ = [
    "MARGEM_JANELA",
    "SINTESE_VERSAO",
    "SINTESE_VERSAO_MSG",
    "ItemRel",
    "Material",
    "conferir_janela",
    "conversas_com_material",
    "em_lotes",
    "escala_janela",
    "estimar_tokens",
    "limite_pedido",
    "lote_na_janela",
    "material",
    "texto_memoria",
    "tokens_pedido",
]
