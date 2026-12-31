"""O que cada item diz, para a IA (Etapa 6 do UFDR): áudios, mensagens de texto e mídias com texto.

- **Texto citável** do item: transcrição (áudio), corpo da mensagem (texto) ou, nas mídias, a legenda e o texto
  extraído do anexo (OCR, PDF, fala do vídeo) em uso. É contra ele que as citações da IA são conferidas.
- **Descrição por IA** das imagens: entra no pedido marcada como tal e NUNCA vale como citação (não é texto
  do item, é a leitura de outro modelo).
- **Itens classificados**: áudio transcrito, mensagem de texto não trivial, mídia com legenda, texto extraído
  ou descrição. **Linhas de contexto** (sem ref, não classificadas): ligações, avisos do sistema, mensagens
  triviais ("ok", "kkk", "bom dia"), áudios sem transcrição e mídias sem texto.
- **Remetente** declarado pela fonte, com o rótulo do analista quando há, senão o nome segundo o aparelho.

Casos sem mensagens (CSV do IPED: só áudios, sem remetente) não usam nada disto: ``com_mensagens`` é falso e a
análise monta o mesmo pedido de antes (respostas já obtidas continuam reaproveitáveis).
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache

from kinsight.ingest.paths import format_phone
from kinsight.ingest.ufdr import telefone_do_id
from kinsight.midia import texto_limpo

TIPOS_MIDIA = ("imagem", "video", "documento")
ROTULO_TIPO = {
    "audio": "áudio",
    "texto": "mensagem",
    "imagem": "imagem",
    "video": "vídeo",
    "documento": "documento",
    "figurinha": "figurinha",
    "ligacao": "ligação",
    "sistema": "aviso do sistema",
    "outro": "item",
}
ROTULO_EXTRACAO = {"ocr": "Texto na imagem (OCR)", "documento": "Texto do documento", "fala": "Fala do vídeo"}
MAX_CITAVEL = 4000  # caracteres de texto extraído por item (PDFs longos)
MAX_DESCRICAO = 800
MAX_CONTEXTO = 200  # caracteres por linha de contexto

# Mensagem trivial: até MAX_PALAVRAS_TRIVIAL palavras, todas deste vocabulário (ou risadas), sem números.
MAX_PALAVRAS_TRIVIAL = 6
_TEXTO_TRIVIAIS = """
ok okay okk blz beleza blza sim s nao n ta to tah bom boa bem dia tarde noite oi oii ola opa eai e ai aii vlw valeu
obrigado obrigada obg brigado brigada tmj show top certo certeza isso entao pode ser ne hum hm hmm ah ahh aham uhum
fechou fechado tranquilo trankilo suave de nada bj bjs beijo beijos abraco abracos amem deus te abencoe
tudo td com voce vc tb tbm tambem mesmo verdade serio legal massa firmeza fmz demorou falou flw ja joia pronto
"""
_TRIVIAIS = frozenset(_TEXTO_TRIVIAIS.split())
_RISADA = re.compile(r"^(k{2,}|(ha)+h?|(he)+h?|(hua)+|rs+|kk+[a-z]*)$")
# Avisos do sistema que não dizem nada (criptografia) ou repetem uma ligação que já está na linha do tempo.
_AVISO_VAZIO = re.compile(r"end-to-end encrypted|protegidas com criptografia|criptografia de ponta a ponta", re.I)
_AVISO_LIGACAO = re.compile(
    r"^\W*(missed|incoming|outgoing|declined|rejected)( voice| video)? call\b|^📞|"
    r"^\W*chamada( de voz| de vídeo)? (perdida|recebida|efetuada|recusada)",
    re.I,
)


def _norm(texto: str) -> list[str]:
    from kinsight.pipeline.analise import normalizar

    return normalizar(texto).split()


# Mensagens curtas se repetem aos milhares ("ok", "kkk", "bom dia") e a normalização (NFKD + regex) é o custo da conta:
# só as curtas vão para o cache, para ele não guardar textos longos.
_MAX_TEXTO_EM_CACHE = 200


@lru_cache(maxsize=100_000)
def _trivial_curto(texto: str) -> bool:
    return _trivial(texto)


def trivial(texto: str | None) -> bool:
    """Mensagem sem conteúdo próprio: vazia/só emoji, saudação, concordância, risada."""
    texto = texto or ""
    return _trivial_curto(texto) if len(texto) <= _MAX_TEXTO_EM_CACHE else _trivial(texto)


# Texto longo nunca é trivial (até 6 palavras): a normalização, que passa caractere a caractere, só se faz no começo.
_PREFIXO_LONGO = 100


# Sete pedaços separados por espaço, cada um com letra ou dígito ASCII: já há mais de 6 palavras, seja qual for o resto
# (o espaço continua separando e a letra ASCII sobrevive à normalização). Evita normalizar quase todo texto.
_PEDACO = re.compile(r"\S+")
_LETRA_OU_DIGITO = re.compile(r"[0-9A-Za-z]")


def _muitas_palavras(texto: str) -> bool:
    """Passa pelos pedaços um a um e para no sétimo. (Uma expressão só, tentada a partir de cada posição, ficava
    quadrática em texto longo sem espaços.)"""
    n = 0
    for p in _PEDACO.finditer(texto):
        if _LETRA_OU_DIGITO.search(texto, p.start(), p.end()):
            n += 1
            if n > MAX_PALAVRAS_TRIVIAL:
                return True
    return False


def _trivial(texto: str) -> bool:
    if _muitas_palavras(texto):
        return False
    if len(texto) > _PREFIXO_LONGO and len(_norm(texto[:_PREFIXO_LONGO])[:-1]) > MAX_PALAVRAS_TRIVIAL:
        return False  # as palavras completas do começo já passam do limite (a última pode estar cortada)
    palavras = _norm(texto)
    if not palavras:
        return True
    if len(palavras) > MAX_PALAVRAS_TRIVIAL or any(any(c.isdigit() for c in w) for w in palavras):
        return False
    return all(w in _TRIVIAIS or _RISADA.match(w) for w in palavras)


def com_mensagens(conn: sqlite3.Connection) -> bool:
    """O caso tem mensagens (UFDR): itens que não são áudio ou remetente declarado."""
    return (
        conn.execute(
            "SELECT 1 FROM audios WHERE tipo != 'audio' OR remetente IS NOT NULL OR de_titular IS NOT NULL LIMIT 1"
        ).fetchone()
        is not None
    )


@dataclass
class Conteudo:
    tipo: str
    citavel: str  # texto contra o qual as citações são conferidas ("" se não há)
    partes: list[tuple[str | None, str]]  # (rótulo, texto) na ordem em que vão ao pedido; rótulo None = corpo
    descricao: str = ""  # descrição por IA (marcada; não vale como citação)

    @property
    def classificavel(self) -> bool:
        if self.tipo == "audio":
            return bool(self.citavel)
        if self.tipo == "texto":
            return not trivial(self.citavel)
        if self.tipo in TIPOS_MIDIA:
            return bool(self.citavel or self.descricao)
        return False


def _extracoes(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[tuple[str, str]]]:
    out: dict[int, list[tuple[str, str]]] = {}
    for i in range(0, len(ids), 500):
        lote = ids[i : i + 500]
        for r in conn.execute(
            f"""
                SELECT x.audio_id, e.tipo, e.texto, e.dados FROM extracoes e JOIN anexos x ON x.id = e.anexo_id
                WHERE x.audio_id IN ({",".join("?" * len(lote))}) AND e.em_uso = 1 AND e.status = 'ok'
                  AND trim(coalesce(e.texto, '')) != ''
                ORDER BY x.audio_id, x.seq, CASE e.tipo WHEN 'descricao' THEN 1 ELSE 0 END, e.id""",
            lote,
        ):
            texto = r[2]
            if r[1] == "descricao" and r[3]:  # sem os itens que a IA de visão nega ("arma: não visível")
                texto = texto_limpo(texto, json.loads(r[3])) or ""
            out.setdefault(r[0], []).append((r[1], texto.strip()))
    return out


def conteudos(
    conn: sqlite3.Connection, rows: list[sqlite3.Row], memo: dict[int, Conteudo] | None = None
) -> dict[int, Conteudo]:
    """``rows``: linhas de ``audios`` com id, tipo, transcricao e texto. ``memo``: conteúdos já montados (e onde os
    novos ficam) por quem faz várias contas sobre o mesmo banco sem gravar entre elas (a situação da Central):
    cada item, e a leitura das extrações das mídias, é feito uma vez só."""
    if memo is not None:
        falta = [r for r in rows if r["id"] not in memo]
        if falta:
            memo.update(conteudos(conn, falta))
        return {r["id"]: memo[r["id"]] for r in rows}
    midias = [r["id"] for r in rows if r["tipo"] in TIPOS_MIDIA]
    ext = _extracoes(conn, midias) if midias else {}
    out = {}
    for r in rows:
        tipo = r["tipo"] or "audio"
        if tipo == "audio":
            t = (r["transcricao"] or "").strip()
            out[r["id"]] = Conteudo(tipo, t, [(None, t)] if t else [])
        elif tipo in TIPOS_MIDIA:
            partes: list[tuple[str | None, str]] = []
            legenda = (r["texto"] or "").strip()
            if legenda:
                partes.append(("Legenda", legenda))
            desc = []
            resto = MAX_CITAVEL
            for tx, texto in ext.get(r["id"], []):
                if tx == "descricao":
                    desc.append(texto)
                elif resto > 0:
                    partes.append((ROTULO_EXTRACAO.get(tx, tx), texto[:resto]))
                    resto -= len(texto)
            out[r["id"]] = Conteudo(
                tipo, "\n".join(t for _, t in partes), partes, " ".join(" ".join(desc).split())[:MAX_DESCRICAO]
            )
        else:
            t = (r["texto"] or "").strip()
            out[r["id"]] = Conteudo(tipo, t, [(None, t)] if t else [])
    return out


def classificaveis(conn: sqlite3.Connection) -> int:
    """Quantos itens do caso a análise classificaria (antes de tirar os repetidos)."""
    rows = conn.execute(
        "SELECT id, tipo, transcricao, texto FROM audios WHERE conversa_id IS NOT NULL AND "
        "tipo NOT IN ('ligacao', 'sistema', 'figurinha')"
    ).fetchall()
    return sum(c.classificavel for c in conteudos(conn, rows).values())


def impressao(citavel: str, descricao: str = "") -> str:
    """Impressão do que a IA leu de um item (texto citável + descrição por IA), gravada com a classificação
    (``llm_itens.texto_hash``, v17): se mudar, a classificação está desatualizada."""
    bruto = " ".join((citavel or "").split()) + "\x1f" + " ".join((descricao or "").split())
    return hashlib.sha256(bruto.encode()).hexdigest()[:16]


def impressoes(
    conn: sqlite3.Connection,
    ids: list[int] | None = None,
    *,
    memo: dict[int, Conteudo] | None = None,
    so_hash_de: set[int] | None = None,
) -> dict[int, tuple[str, bool]]:
    """Impressão atual e se o item é classificável, para os ``ids`` (None: todos os itens com conversa).
    ``so_hash_de``: calcula a impressão só desses itens (a conta da Central compara a impressão apenas dos já
    classificados); nos outros ela vem vazia. ``memo``: ver ``conteudos``."""
    sql = "SELECT id, tipo, transcricao, texto FROM audios"
    out: dict[int, tuple[str, bool]] = {}
    lotes = [None] if ids is None else [ids[i : i + 900] for i in range(0, len(ids), 900)]
    for lote in lotes:
        rows = conn.execute(
            sql + " WHERE conversa_id IS NOT NULL"
            if lote is None
            else sql + f" WHERE id IN ({','.join('?' * len(lote))})",
            lote or [],
        ).fetchall()
        for i, c in conteudos(conn, rows, memo).items():
            tem = so_hash_de is None or i in so_hash_de
            out[i] = (impressao(c.citavel, c.descricao) if tem else "", c.classificavel)
    return out


def texto_citavel(conn: sqlite3.Connection, audio_id: int) -> str:
    r = conn.execute("SELECT id, tipo, transcricao, texto FROM audios WHERE id = ?", (audio_id,)).fetchone()
    return conteudos(conn, [r])[audio_id].citavel if r else ""


# ─── Remetente ───────────────────────────────────────────────────────────────


class Remetentes:
    """Rótulo de quem enviou cada item: rótulo do analista > nome segundo o aparelho > nome no relatório."""

    def __init__(self, conn: sqlite3.Connection):
        self.rotulos: dict[str, str] = {}
        for numero, rotulo in conn.execute(
            "SELECT numero, rotulo FROM contas WHERE rotulo IS NOT NULL AND numero IS NOT NULL UNION ALL "
            "SELECT numero, rotulo FROM conversas WHERE rotulo IS NOT NULL AND numero IS NOT NULL"
        ):
            self.rotulos.setdefault(numero, rotulo)
        self.nomes = dict(conn.execute("SELECT chave, nome_fonte FROM nomes_fonte WHERE nome_fonte IS NOT NULL"))

    def rotulo(self, remetente: str | None, remetente_nome: str | None, de_titular: int | None) -> str | None:
        if de_titular == 1:
            return "titular da conta"
        if not remetente:
            return "outro participante" if de_titular == 0 else None
        tel = telefone_do_id(remetente)
        chave = tel or remetente
        nome = (
            self.rotulos.get(chave)
            or self.nomes.get(chave)
            or self.nomes.get(remetente)
            or (" ".join((remetente_nome or "").split()) or None)
        )
        # Telefone de verdade (ids de usuário do Messenger têm 15+ dígitos): mostra formatado ao lado do nome.
        ident = format_phone(tel) if tel and 10 <= len(tel) <= 13 else (None if nome else remetente.split("@")[0])
        if nome and ident:
            return f"{nome} ({ident})"
        return nome or ident


# ─── Linhas de contexto ──────────────────────────────────────────────────────


def data_item(ts: str | None, *, br: bool = False) -> str:
    """Data e hora de um item na linha do pedido à IA: ``2026-05-03 14:22`` ou, com ``br``, ``03/05/2026 14:22``
    (o formato em que a resposta escreve datas: a IA copia em vez de converter)."""
    if not ts:
        return "data desconhecida"
    d = ts[:16].replace("T", " ")
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}{d[10:]}" if br and len(d) >= 10 else d


def linha_contexto(
    r: sqlite3.Row, c: Conteudo | None, de: str | None, *, com_ligacoes: bool = False, data_br: bool = False
) -> str | None:
    """Uma linha curta (sem ref) para itens não classificados; None para o que nem como contexto interessa.
    ``com_ligacoes``: a conversa tem registros de ligação (os avisos do sistema sobre chamadas seriam repetição);
    ``data_br``: data como DD/MM/AAAA (ver ``data_item``)."""
    tipo = r["tipo"] or "audio"
    if tipo == "figurinha":
        return None
    if tipo == "sistema":
        t = (r["texto"] or "").strip()
        if not t or _AVISO_VAZIO.search(t) or (com_ligacoes and _AVISO_LIGACAO.search(t)):
            return None
        de = None  # "System Message"
    data = data_item(r["ts_local"], br=data_br)
    dur = f", {round(r['duracao'])}s" if r["duracao"] else ""
    if tipo == "ligacao":
        o_que = f"{(r['texto'] or 'ligação').strip()}{dur}"
    elif tipo == "sistema":
        o_que = f"aviso do sistema: {(r['texto'] or '').strip()}"
    elif tipo == "audio":
        o_que = f"áudio{dur} sem transcrição"
    elif tipo == "texto":
        o_que = f"mensagem: {c.citavel if c else (r['texto'] or '')}"
    else:
        o_que = f"{ROTULO_TIPO.get(tipo, tipo)} sem texto"
    linha = " ".join(f"{data}{f' · de {de}' if de else ''} · {o_que}".split())
    return linha[:MAX_CONTEXTO] + ("…" if len(linha) > MAX_CONTEXTO else "")


def linha_vizinha(r: sqlite3.Row, c: Conteudo | None, de: str | None, *, com_ligacoes: bool = False) -> str | None:
    """Linha de contexto de um item anterior, na classificação de itens avulsos: os classificáveis entram com o
    texto (resumido), os demais como em ``linha_contexto``."""
    if c is None or not c.classificavel:
        return linha_contexto(r, c, de, com_ligacoes=com_ligacoes)
    data = (r["ts_local"] or "data desconhecida")[:16].replace("T", " ")
    texto = " ".join((c.citavel or c.descricao).split())
    linha = f"{data}{f' · de {de}' if de else ''} · {ROTULO_TIPO.get(c.tipo, c.tipo)}: {texto}"
    return linha[:MAX_CONTEXTO] + ("…" if len(linha) > MAX_CONTEXTO else "")
