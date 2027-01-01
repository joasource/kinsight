"""Arestas, a rede montada e as ocorrências de conteúdo."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from kinsight.pipeline.analise import normalizar
from kinsight.query import BASE_FROM, ativa
from kinsight.rede.base import MIN_TEXTO_ENCAMINHADO, MIN_TEXTO_REPASSE, Escolha, Identidades, digitos_tel
from kinsight.stats.painel import _segundos

# ─── Montagem ────────────────────────────────────────────────────────────────


@dataclass
class _Aresta:
    a: str
    b: str
    camada: str
    n: int = 0
    por_tipo: Counter = field(default_factory=Counter)
    ab: int = 0  # de a para b (a mensagem saiu de a; na resposta, a respondeu b)
    ba: int = 0
    lig: int = 0
    lig_atendidas: int = 0
    lig_seg: int = 0
    primeiro: str | None = None
    ultimo: str | None = None
    conversas: set[int] = field(default_factory=set)
    itens: list[int] = field(default_factory=list)
    admin: bool = False
    saiu: dict | None = None  # membro/grupo: saiu ou foi removido ({como, em}; banco do WhatsApp)
    via: Counter = field(default_factory=Counter)  # repasse: quem fez a ponte
    notas: dict[int, str] = field(default_factory=dict)  # item → o que ele mostra nesta ligação
    nomes: list[dict] = field(default_factory=list)  # agenda: {de, nome, app}
    pix: list[dict] = field(default_factory=list)  # pix: as chaves
    fatos: list[dict] = field(default_factory=list)  # fato: os fatos extraídos pela IA
    valor: float = 0.0  # fato: soma dos valores interpretados (R$)
    google: list[dict] = field(default_factory=list)  # google: por que a conta ou o aparelho se liga ({texto, …})

    def datar(self, ts: str | None) -> None:
        if ts:
            self.primeiro = min(self.primeiro or ts, ts)
            self.ultimo = max(self.ultimo or ts, ts)

    def somar(self, item: sqlite3.Row, de: str | None) -> None:
        self.n += 1
        self.por_tipo[item["tipo"]] += 1
        if de == self.a:
            self.ab += 1
        elif de == self.b:
            self.ba += 1
        self.datar(item["ts_local"])
        self.conversas.add(item["conversa_id"])
        self.itens.append(item["id"])
        if item["tipo"] == "ligacao":
            d = json.loads(item["detalhes"] or "{}")
            seg = _segundos(d.get("duracao")) or int(item["duracao"] or 0)
            self.lig += 1
            self.lig_seg += seg
            self.lig_atendidas += d.get("situacao") == "Established" or seg > 0


class _Rede:
    def __init__(self, conn: sqlite3.Connection, juntar: Iterable[int] = (), contas: Escolha = ()) -> None:
        self.conn: sqlite3.Connection | None = conn
        self.ident = Identidades.carregar(conn, juntar, contas)
        self.aparelhos: list[dict] = []
        self.arestas: dict[tuple[str, str, str], _Aresta] = {}
        self.nos: dict[str, dict] = {}
        self.nomes: dict[str, Counter] = defaultdict(Counter)  # nó → (prioridade, nome) → vezes
        self.telefones: dict[str, set[str]] = defaultdict(set)
        self.fontes: dict[str, set[int]] = defaultdict(set)
        self.participantes: dict[int, set[str]] = defaultdict(set)  # conversa → titular, interlocutor, quem escreveu
        self.individuais: set[int] = set()
        self._nomes_norm: dict[str, set[str]] = {}
        # max_direto → _saida: intermediação e comunidades custam, e a IA lê a mesma rede várias vezes.
        self.saida: dict[int, dict] = {}
        self.respostas: dict[int, bytes] = {}  # max_direto → a resposta da API já compactada
        self.outro_lado = self._outro_lado()
        self.guardar: tuple | None = None  # (selo, recorte): onde a rede fica em disco (rede/disco.py)

    def __getstate__(self) -> dict:
        # o que se refaz sozinho fica de fora do arquivo
        return self.__dict__ | {"conn": None, "guardar": None, "_nomes_norm": {}}

    def _outro_lado(self) -> dict[int, str]:
        """Conversa individual sem o número do outro lado (SMS do aparelho: ``nativo:<id>``): o interlocutor é o
        remetente mais frequente que não é o titular."""
        votos: dict[int, Counter] = defaultdict(Counter)
        for x in self.conn.execute(
            f"""SELECT a.conversa_id, a.conta_id, a.remetente, coalesce(a.app, c.app) AS app, count(*) AS n
                FROM audios a NOT INDEXED JOIN conversas c ON c.id = a.conversa_id
                WHERE c.tipo = 'individual' AND c.numero IS NULL AND a.remetente IS NOT NULL
                  AND coalesce(a.de_titular, 0) = 0 AND {ativa()}
                GROUP BY 1, 2, 3, 4"""
        ):
            no = self.ident.no(x["remetente"], x["app"])
            if no and no != self.ident.titular_conta.get(x["conta_id"]):
                votos[x["conversa_id"]][no] += x["n"]
        return {cid: v.most_common(1)[0][0] for cid, v in votos.items()}

    def aresta(self, x: str, y: str, camada: str) -> _Aresta | None:
        if x == y:
            return None
        a, b = sorted((x, y))
        k = (a, b, camada)
        if k not in self.arestas:
            self.arestas[k] = _Aresta(a, b, camada)
        return self.arestas[k]

    def nome(self, no: str, prioridade: int, nome: str | None) -> None:
        if nome and nome.strip() and nome != "System Message":
            self.nomes[no][(prioridade, nome.strip())] += 1

    def citado(self, nome: str, conversa_id: int) -> str | None:
        """Nó de um nome citado na conversa: o de ``Identidades.citado``; sem identificação, o participante da conversa
        com esse nome (ou primeiro nome) na agenda, no perfil ou no rótulo, se for um só."""
        no = self.ident.citado(nome, conversa_id)
        if no and no.startswith("n:"):
            achados = [x for x in self.participantes.get(conversa_id, ()) if no[2:] in self.nomes_norm(x)]
            if len(achados) == 1:
                return achados[0]
        return no

    def nomes_norm(self, no: str) -> set[str]:
        if no not in self._nomes_norm:
            nomes = {normalizar(n).strip() for _, n in self.nomes.get(no, ())}
            self._nomes_norm[no] = nomes | {n.split()[0] for n in nomes if n and len(n.split()[0]) >= 3}
        return self._nomes_norm[no]

    def ver_tel(self, no: str, valor: str | None) -> None:
        if no.startswith(("t:", "e:", "a:")) and (d := digitos_tel(valor)):
            self.telefones[no].add(d)


def _contraparte(r: _Rede, c: sqlite3.Row) -> str | None:
    if not c["numero"] and (no := r.outro_lado.get(c["conversa_id"])):
        return no
    return r.ident.no(c["numero"] or c["jid"], c["app"])


def _remetente(r: _Rede, item: sqlite3.Row, titular: str | None, outro: str | None) -> str | None:
    """Nó de quem enviou o item: o remetente declarado; sem ele, o sentido (titular ou o outro lado)."""
    if item["de_titular"] == 1:
        return titular
    if no := r.ident.no(item["remetente"], item["app"]):
        return no
    return outro if item["de_titular"] == 0 else None


SQL_ITENS = f"""
    SELECT a.id, a.conversa_id, a.conta_id, a.fonte_id, a.tipo, a.remetente, a.remetente_nome, a.de_titular,
           a.ts_local, a.duracao, a.sha256, a.n_ocorrencias, a.resposta_id, coalesce(a.app, c.app) AS app,
           a.texto, a.encaminhada,
           CASE WHEN a.tipo = 'ligacao' THEN a.detalhes END AS detalhes,
           c.tipo AS ctipo, c.jid, c.numero, c.rotulo AS crotulo, c.nome AS cnome, nfc.nome_fonte AS nome_agenda,
           nfr.nome_fonte AS nome_agenda_rem
    {BASE_FROM}
    WHERE {{where}} AND a.tipo != 'sistema' AND c.tipo IN ('individual', 'grupo') AND c.conta_id IS NOT NULL
      AND coalesce(c.app, '') != 'aparelho'
    -- em ordem de item: sem isto o índice que o banco escolhe (com ou sem período) mudava o nome que desempata
    ORDER BY a.id
"""


@dataclass
class _Ocorrencia:
    """Uma passagem de um conteúdo (arquivo ou texto) por uma conversa: quem mandou, quem recebeu, para onde foi."""

    ts: str
    id: int
    de: str
    recebeu: frozenset[str]  # quem recebeu (no grupo: o titular do aparelho, que é quem a fonte mostra)
    destino: str  # para onde foi (o interlocutor ou o grupo)


def _normalizado(texto: str) -> str:
    return " ".join(texto.casefold().split())


def _chave_previa(it: sqlite3.Row) -> str | tuple[str, str] | None:
    """A chave do conteúdo barata. Devolve a própria chave completa (arquivo, ou texto normalizado menor que
    ``MIN_TEXTO_REPASSE``), o par (começo, fim) do texto normalizado, que só com outro item igual pede o texto inteiro,
    ou None quando a chave completa (``_chave_conteudo``) também é None. Só o começo não bastava: mensagens de modelo
    (banco, operadora, corrente) começam iguais e eram normalizadas inteiras à toa."""
    if it["tipo"] == "figurinha":
        return None
    if it["sha256"] and (it["n_ocorrencias"] or 0) > 1:
        return f"h:{it['sha256']}"
    bruto = (it["texto"] or "") if it["tipo"] == "texto" else ""
    minimo = MIN_TEXTO_ENCAMINHADO if it["encaminhada"] else MIN_TEXTO_REPASSE
    if len(bruto) * (1 if bruto.isascii() else 3) < min(minimo, MIN_TEXTO_REPASSE):
        return None
    if len(bruto) > 200:  # pedaços do texto normalizado saem de pedaços do texto: o fim também (o casefold é por letra)
        comeco, fim = _normalizado(bruto[:200]), _normalizado(bruto[-200:])
        if len(comeco) >= MIN_TEXTO_REPASSE and len(fim) >= MIN_TEXTO_REPASSE:
            return comeco[:MIN_TEXTO_REPASSE], fim[-MIN_TEXTO_REPASSE:]
    t = _normalizado(bruto)  # curto, ou com muito espaço numa das pontas
    if len(t) >= MIN_TEXTO_REPASSE:
        return t[:MIN_TEXTO_REPASSE], t[-MIN_TEXTO_REPASSE:]
    if it["encaminhada"] and len(t) >= MIN_TEXTO_ENCAMINHADO:
        return f"x:{t}"
    return None


def _chave_conteudo(it: sqlite3.Row) -> str | None:
    """O que identifica "o mesmo conteúdo" para o repasse: o arquivo (SHA-256) ou o texto (normalizado)."""
    if it["tipo"] == "figurinha":  # figurinha circula sozinha entre todos: não mostra o caminho de um conteúdo
        return None
    if it["sha256"] and (it["n_ocorrencias"] or 0) > 1:
        return f"h:{it['sha256']}"
    bruto = (it["texto"] or "") if it["tipo"] == "texto" else ""
    minimo = MIN_TEXTO_ENCAMINHADO if it["encaminhada"] else MIN_TEXTO_REPASSE
    # o casefold multiplica o tamanho por no máximo 3: curto demais não chega ao mínimo e não precisa ser normalizado
    if len(bruto) * (1 if bruto.isascii() else 3) < min(minimo, MIN_TEXTO_REPASSE):
        return None
    t = " ".join(bruto.casefold().split())
    if len(t) >= MIN_TEXTO_REPASSE or (it["encaminhada"] and len(t) >= MIN_TEXTO_ENCAMINHADO):
        return f"x:{t}"
    return None
