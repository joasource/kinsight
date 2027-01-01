"""Constantes da rede e identidade dos nós (telefones, entidades confirmadas, contas do aparelho)."""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

from kinsight.ingest.paths import format_phone
from kinsight.ingest.sobreposicao import chave_telefone, telefone_da_conta
from kinsight.pipeline.analise import normalizar
from kinsight.query import ativa

CAMADAS = (
    "direta",
    "grupo",
    "resposta",
    "membro",
    "conteudo",
    "circulacao",
    "repasse",
    "mencao",
    "citou",
    "agenda",
    "pix",
    "google",
    "citacao",
    "fato",
)
# Nós dos retornos do Google (camada ``google``): conta (``gc:<ID da conta>``) e aparelho Android (``ad:<Android ID>``).
TIPOS_GOOGLE = frozenset(("conta_google", "aparelho_android"))
EstadoConta = Literal["junta", "separada", "oculta"]
ESTADOS_CONTA: tuple[EstadoConta, ...] = ("junta", "separada", "oculta")
Escolha = tuple[tuple[int, EstadoConta], ...]  # contas com estado escolhido pelo analista, em ordem (chave de cache)


def escolha_contas(contas: Mapping[int, str] | Iterable[tuple[int, str]] | None) -> Escolha:
    """As contas com o estado escolhido na tela da rede (junta, separada ou oculta), normalizadas e em ordem. O que
    não vem aqui segue o aparelho: junta se ele está em ``juntar``, separada se não."""
    pares = (contas.items() if isinstance(contas, Mapping) else contas) or ()
    saida: dict[int, EstadoConta] = {}
    for cid, estado in pares:
        if estado not in ESTADOS_CONTA:
            raise ValueError(f"Estado de conta inválido: {estado!r} (use {', '.join(ESTADOS_CONTA)}).")
        saida[int(cid)] = estado
    return tuple(sorted(saida.items()))


CAMADAS_IA = {"citacao", "fato"}  # inferidas pela IA (sugestão); as outras são observadas no material
# Texto que conta como "o mesmo conteúdo" no repasse: encaminhado com ao menos tanto, ou qualquer um com ao menos tanto.
MIN_TEXTO_ENCAMINHADO = 15
MIN_TEXTO_REPASSE = 60
_RE_MARCACAO = re.compile(r"@(\d{10,15})\b")
TITULAR_DA_CONTA = "titular da conta"  # como a IA se refere ao titular nas menções e nos fatos
# Até tantos nós com a betweenness exata; acima, estimada por amostra (fica rápida em casos grandes).
LIMITE_INTERMEDIACAO_EXATA = 1500
AMOSTRA_INTERMEDIACAO = 300  # acima do limite, caminhos mais curtos a partir destes nós (sorteio de semente fixa)
CAMADAS_COMUNIDADE = ("direta", "grupo", "resposta", "membro")  # só o que se observa de conversa
MIN_COMUNIDADE = 3
# Estabilidade das comunidades: o Louvain tem aleatoriedade, e quem fica na fronteira entre dois blocos muda de lado
# conforme a semente. Roda-se de novo com sementes fixas e mede-se quanto cada um fica com os mesmos colegas.
RODADAS_ESTABILIDADE = 20
RODADAS_ESTABILIDADE_REDE_GRANDE = 8  # redes acima de NOS_REDE_GRANDE: o Louvain custa e a medida só precisa do rumo
NOS_REDE_GRANDE = 2000
LIMIAR_FRONTEIRA = 0.7  # estabilidade abaixo disso = nó de fronteira
CAMADAS_CAMINHO = ("direta", "grupo", "resposta", "mencao", "repasse")  # padrão do caminho A→B: o observado de conversa
# Nunca no caminho, nem se a página pedir (ela manda as camadas ligadas na legenda): a conta e o aparelho do Google
# não são pessoas, e passar por eles juntaria quem só tem o mesmo telefone de recuperação.
CAMADAS_SEM_CAMINHO = frozenset(("google",))
MAX_PASSOS_CAMINHO = 8
_RE_TEL = re.compile(r"^\+?[\d\s().-]{6,}$")
_SUFIXOS_TEL = ("@s.whatsapp.net", "@c.us")
# Aplicativos cujos identificadores são telefones; nos outros (Messenger, Instagram…), um id só de dígitos é usuário.
APPS_TELEFONE = {"whatsapp", "sms", "telefone"}


_APPS = {
    "whatsapp": "WhatsApp",
    "telefone": "Ligações",
    "sms": "SMS",
    "messenger": "Messenger",
    "instagram": "Instagram",
    "telegram": "Telegram",
}


def _exibir_conta(numero: str) -> str:
    """``5527…`` → telefone; ``telefone:aparelho:<IMEI>`` → "do aparelho (IMEI …)"; ``messenger:<id>`` → o id."""
    if tel := telefone_da_conta(numero):
        return format_phone(tel) or tel
    partes = numero.split(":")
    if len(partes) == 3 and partes[1] == "aparelho":
        imei = partes[2].strip()
        return f"do aparelho (IMEI {imei})" if imei.isdigit() else "sem número (conta do aparelho)"
    return partes[-1]


# ─── Identidade ──────────────────────────────────────────────────────────────


@lru_cache(maxsize=65536)  # os mesmos números em centenas de milhares de itens
def digitos_tel(valor: str | None) -> str | None:
    """Os dígitos de um telefone como vem nas fontes (JID, ``tel:``, discado), com DDI 55 nos brasileiros sem ele;
    None se não for telefone. Tira o prefixo de discagem das ligações (``0`` + operadora + DDD, ou ``0`` + DDD)."""
    v = (valor or "").strip().removeprefix("tel:")
    for s in _SUFIXOS_TEL:
        v = v.removesuffix(s)
    if not _RE_TEL.match(v):
        return None
    d = re.sub(r"\D", "", v)
    if d.startswith("0") and not d.startswith("00"):
        d = d[3:] if len(d) in (13, 14) else d[1:] if len(d) in (11, 12) else d
    if len(d) in (10, 11) and d[0] != "0":
        d = "55" + d
    return d if chave_telefone(d) else None


@lru_cache(maxsize=65536)
def chave_tel(valor: str | None) -> str | None:
    """Chave de comparação (``chave_telefone``) de um telefone como vem nas fontes, ou None se não for telefone."""
    return chave_telefone(d) if (d := digitos_tel(valor)) else None


def _id_bruto(valor: str | None) -> str | None:
    """Identificador que não é telefone (usuário, LID), sem o domínio do WhatsApp."""
    v = (valor or "").strip()
    if not v or v == "System Message":
        return None
    for s in _SUFIXOS_TEL:
        v = v.removesuffix(s)
    return v


@dataclass
class _Entidade:
    id: int
    nome: str
    alvo: bool


@dataclass
class Identidades:
    """Resolve identificadores (telefone, JID, usuário, conta) para o nó da pessoa."""

    por_tel: dict[str, _Entidade] = field(default_factory=dict)  # chave → entidade confirmada (uma só)
    sugerida: dict[str, _Entidade] = field(default_factory=dict)  # chave → entidade sugerida (dica de nome)
    titular_conta: dict[int, str] = field(default_factory=dict)  # conta → nó do titular
    motivo_conta: dict[int, str] = field(default_factory=dict)  # conta → por que entrou no nó do titular
    contas: dict[int, dict] = field(default_factory=dict)
    titular_fonte: dict[int, str] = field(default_factory=dict)  # fonte → nó do titular (aparelho de um telefone só)
    entidades: dict[int, _Entidade] = field(default_factory=dict)  # pessoas ativas (nó ``e:<id>``)
    por_nome: dict[str, set[int]] = field(default_factory=dict)  # nome/apelido confirmado (normalizado) → entidades
    resolvidas: dict[tuple[str, int], int] = field(default_factory=dict)  # (menção, conversa ou 0) → entidade
    por_documento: dict[str, int] = field(default_factory=dict)  # CPF/CNPJ confirmado → entidade
    juntar: frozenset[int] = frozenset()  # aparelhos (fontes) com as contas juntas por padrão
    escolha: dict[int, EstadoConta] = field(default_factory=dict)  # conta → estado escolhido (vale sobre ``juntar``)
    ocultas: frozenset[int] = frozenset()  # contas fora da rede: os itens delas não entram
    juntados: frozenset[int] = frozenset()  # aparelhos com um titular juntado (``a:<fonte>``) nesta rede
    alias: dict[str, str] = field(default_factory=dict)  # nó de uma conta juntada → ``a:<fonte>``
    separado: dict[int, str] = field(default_factory=dict)  # conta → nó do titular sem juntar
    contas_fonte: dict[int, dict[int, int]] = field(default_factory=dict)  # fonte → conta → itens
    # (valor, app) → nó; só depois de carregado, quando telefones e contas juntadas não mudam mais
    _memo: dict[tuple[str | None, str | None], str | None] | None = field(default=None, repr=False)

    @classmethod
    def carregar(
        cls, conn: sqlite3.Connection, juntar: Iterable[int] = (), contas: Mapping[int, str] | Escolha | None = None
    ) -> Identidades:
        escolha = dict(escolha_contas(contas))
        ident = cls(
            juntar=frozenset(juntar),
            escolha=escolha,
            ocultas=frozenset(c for c, e in escolha.items() if e == "oculta"),
        )
        confirmadas: dict[str, set[int]] = defaultdict(set)
        ents: dict[int, _Entidade] = {}
        for r in conn.execute(
            """SELECT e.id, e.nome, e.alvo, e.estado, i.valor_norm, i.estado AS id_estado
               FROM entidades e JOIN entidade_ids i ON i.entidade_id = e.id
               WHERE i.tipo = 'telefone' AND e.estado IN ('ativa', 'sugerida') AND i.estado != 'rejeitado'"""
        ):
            k = chave_tel(r["valor_norm"])
            if not k:
                continue
            ent = ents.setdefault(r["id"], _Entidade(r["id"], r["nome"], bool(r["alvo"])))
            if r["estado"] == "ativa" and r["id_estado"] == "confirmado":
                confirmadas[k].add(r["id"])
            elif r["estado"] == "sugerida":
                ident.sugerida.setdefault(k, ent)
        # Telefone confirmado em duas entidades: conflito a resolver pelo analista; o nó fica o do telefone.
        ident.por_tel = {k: ents[next(iter(ids))] for k, ids in confirmadas.items() if len(ids) == 1}
        ident._titulares(conn)
        ident._citaveis(conn)
        ident._memo = {}  # daqui em diante nada do que decide o nó muda
        return ident

    def _citaveis(self, conn: sqlite3.Connection) -> None:
        """Pessoas ativas e o que liga uma menção (nome, documento) a elas: resolução confirmada pelo analista ou
        nome/apelido confirmado."""
        for r in conn.execute("SELECT id, nome, alvo FROM entidades WHERE estado = 'ativa'"):
            self.entidades[r["id"]] = _Entidade(r["id"], r["nome"], bool(r["alvo"]))
        for r in conn.execute(
            "SELECT i.entidade_id, i.tipo, i.valor_norm FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id "
            "WHERE i.tipo IN ('nome', 'apelido', 'documento') AND i.estado = 'confirmado' AND e.estado = 'ativa'"
        ):
            if r["tipo"] == "documento":
                self.por_documento.setdefault(re.sub(r"\D", "", r["valor_norm"]), r["entidade_id"])
            else:
                self.por_nome.setdefault(r["valor_norm"], set()).add(r["entidade_id"])
        for r in conn.execute(
            "SELECT r.entidade_id, r.mencao_norm, r.conversa_id FROM resolucoes r JOIN entidades e ON "
            "e.id = r.entidade_id WHERE r.estado = 'confirmado' AND r.mencao_tipo = 'pessoa' AND e.estado = 'ativa'"
        ):
            self.resolvidas[(r["mencao_norm"], r["conversa_id"])] = r["entidade_id"]

    def citado(self, nome: str, conversa_id: int | None) -> str | None:
        """Nó de um nome citado (menção da IA, parte de um fato): a resolução do analista na conversa ou no caso, o
        nome confirmado de uma pessoa (só se for de uma) ou o próprio nome (``n:<normalizado>``)."""
        norm = normalizar(nome or "").strip()
        if not norm:
            return None
        eid = self.resolvidas.get((norm, conversa_id or 0)) or self.resolvidas.get((norm, 0))
        if not eid and len(ids := self.por_nome.get(norm, ())) == 1:
            eid = next(iter(ids))
        return self.ver(f"e:{eid}") if eid else f"n:{norm}"

    def ver(self, no: str) -> str:
        """O nó com as contas juntadas: o do aparelho, se o nó é de uma conta dele."""
        return self.alias.get(no, no)

    def no_tel(self, chave: str) -> str:
        e = self.por_tel.get(chave)
        return self.ver(f"e:{e.id}" if e else f"t:{chave}")

    def no(self, valor: str | None, app: str | None = None) -> str | None:
        """Nó de um identificador de pessoa (remetente, número da conversa, JID individual) no aplicativo."""
        if self._memo is None:
            return self._calcular_no(valor, app)
        try:
            return self._memo[valor, app]
        except KeyError:
            r = self._memo[valor, app] = self._calcular_no(valor, app)
            return r

    def _calcular_no(self, valor: str | None, app: str | None) -> str | None:
        v = (valor or "").strip()
        if (app is None or app in APPS_TELEFONE or v.startswith("tel:") or v.endswith(_SUFIXOS_TEL)) and (
            k := chave_tel(v)
        ):
            return self.no_tel(k)
        bruto = _id_bruto(v)
        if not bruto or bruto.endswith("@g.us"):
            return None
        return f"u:{app}:{bruto.casefold()}" if app and app not in APPS_TELEFONE else f"u:{bruto.casefold()}"

    def _titulares(self, conn: sqlite3.Connection) -> None:
        """Nó do titular de cada conta (contas de arquivos do aparelho não entram)."""
        fontes_da_conta: dict[int, set[int]] = defaultdict(set)
        for r in conn.execute(
            f"SELECT conta_id, fonte_id, count(*) FROM audios a WHERE conta_id IS NOT NULL AND {ativa()} GROUP BY 1, 2"
        ):
            fontes_da_conta[r[0]].add(r[1])
            self.contas_fonte.setdefault(r[1], {})[r[0]] = r[2]
        nos_da_fonte: dict[int, set[str]] = defaultdict(set)
        for r in conn.execute("SELECT * FROM contas WHERE coalesce(app, '') != 'aparelho'"):
            self.contas[r["id"]] = dict(r)
            tel = telefone_da_conta(r["numero"])
            if tel and (k := chave_tel(tel)):
                self.titular_conta[r["id"]] = self.no_tel(k)
                self.motivo_conta[r["id"]] = "telefone da conta"
                if r["id"] in self.ocultas:  # conta oculta: como se o aparelho não a tivesse
                    continue
                for f in fontes_da_conta[r["id"]]:
                    nos_da_fonte[f].add(self.titular_conta[r["id"]])
        for cid, c in self.contas.items():
            if cid in self.titular_conta:
                continue
            nos = set().union(*(nos_da_fonte[f] for f in fontes_da_conta[cid])) if fontes_da_conta[cid] else set()
            if len(nos) == 1:
                self.titular_conta[cid] = next(iter(nos))
                self.motivo_conta[cid] = "conta no mesmo aparelho"
            else:
                self.titular_conta[cid] = f"c:{c['numero']}"
                self.motivo_conta[cid] = "conta sem telefone"
        self.titular_fonte = {f: next(iter(nos)) for f, nos in nos_da_fonte.items() if len(nos) == 1}
        self.separado = dict(self.titular_conta)
        # Cada conta junta, separada ou oculta: o escolhido pelo analista, senão o do aparelho. Junta-se pelo nó (o
        # mesmo telefone em dois aplicativos é um nó só) e só com dois nós ou mais: com um, não há o que juntar.
        juntados = set()
        for f, contas in sorted(self.contas_fonte.items()):
            padrao = "junta" if f in self.juntar else "separada"
            nos = {self.separado[c] for c in contas if c in self.contas and self.escolha.get(c, padrao) == "junta"}
            if len(nos) < 2:
                continue
            for no in sorted(nos):
                self.alias.setdefault(no, f"a:{f}")
            self.titular_fonte[f] = f"a:{f}"
            juntados.add(f)
        self.juntados = frozenset(juntados)
        if self.alias:
            for cid, no in self.titular_conta.items():
                if no in self.alias:
                    self.titular_conta[cid] = self.alias[no]
                    self.motivo_conta[cid] = "contas do aparelho juntadas"
        for cid in self.ocultas:
            self.titular_conta.pop(cid, None)

    def __getstate__(self) -> dict:
        return self.__dict__ | {"_memo": {} if self._memo is not None else None}

    def estado_conta(self, cid: int) -> EstadoConta:
        """Como a conta está nesta rede: oculta, junta (no titular juntado) ou separada (no nó dela)."""
        if cid in self.ocultas:
            return "oculta"
        return "junta" if self.separado.get(cid) in self.alias else "separada"
