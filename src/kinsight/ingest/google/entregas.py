"""Entregas do retorno do Google: a qual fonte do caso pertence cada entrega de uma conta.

O Google pode entregar a mesma conta mais de uma vez (outro pedido, outro período). Cada entrega nova vira uma **fonte
própria**: os zips internos repetem o nome de uma entrega para a outra, e gravar as duas na mesma fonte sobrescreveria
itens (e o que o analista marcou neles). O que se repete conta uma vez pela deduplicação entre fontes.

Aqui nada é gravado: as funções só leem o inventário da pasta e o que o caso já tem."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

from kinsight.ingest.google.inventario import ContaGoogle, Interno, Inventario
from kinsight.ingest.google.nomes import PRODUTO_APARELHO, analisar_externo

_SO_CADASTRO = ("GoogleAccount", PRODUTO_APARELHO)


@dataclass
class Particao:
    """Os zips de uma conta que vieram juntos: mesma pasta e mesmo protocolo."""

    chave: str
    pasta: str
    protocolo: str
    data: str  # AAAAMMDD do nome do zip externo (o mais antigo)
    internos: list[Interno] = field(default_factory=list)

    @property
    def externos(self) -> list[str]:
        return sorted({i.externo for i in self.internos})


@dataclass
class _Fonte:
    linha: sqlite3.Row
    externos: set[str]
    protocolos: set[str]
    internos: dict[str, sqlite3.Row]  # nome → linha, com ``pai`` (nome do zip externo)


def particoes(inv: Inventario, conta: ContaGoogle) -> list[Particao]:
    """As entregas da conta na pasta, da mais antiga para a mais nova."""
    externos = {e.nome: e for e in inv.externos}
    achadas: dict[tuple[str, str], Particao] = {}
    for i in conta.internos:
        e = externos[i.externo]
        g = inv.entrega_de(i.externo)
        pasta = g.pasta if g else inv.pasta
        nome = analisar_externo(e.nome)
        data = nome.data if nome else ""
        p = achadas.setdefault((pasta, e.protocolo), Particao(conta.chave, pasta, e.protocolo, data))
        p.data = min(p.data, data)
        p.internos.append(i)
    return sorted(achadas.values(), key=lambda p: (p.data, p.protocolo, p.pasta))


def fontes_da_conta(conn: sqlite3.Connection, chave: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM fontes WHERE tipo = 'google_telematico' AND json_extract(parametros, '$.chave') = ? ORDER BY id",
        (chave,),
    ).fetchall()


def _carregar(conn: sqlite3.Connection, linha: sqlite3.Row) -> _Fonte:
    externos, protocolos, internos = set(), set(), {}
    for r in conn.execute(
        "SELECT a.*, p.zip_nome AS pai FROM fonte_arquivos a LEFT JOIN fonte_arquivos p ON p.id = a.contentor_pai_id "
        "WHERE a.fonte_id = ?",
        (linha["id"],),
    ):
        if r["contentor_pai_id"] is None:
            externos.add(r["zip_nome"])
            protocolos.add(r["alvo"])
        else:
            internos[r["zip_nome"]] = r
    return _Fonte(linha, externos, protocolos, internos)


def mesmo_conteudo(i: Interno, r: sqlite3.Row) -> bool:
    """O zip interno é comprovadamente o mesmo da linha: mesmo tamanho e o SHA-512 do PDF do Google bate."""
    anterior = r["sha512_google"] or r["sha512"]
    return r["tamanho"] == i.tamanho and bool(i.sha512_google) and i.sha512_google == anterior


def _conflita(p: Particao, f: _Fonte) -> bool:
    """A fonte já tem, de outro zip externo, um interno de mesmo nome e conteúdo diferente: é outra entrega."""
    for i in p.internos:
        r = f.internos.get(i.nome)
        if not r or r["pai"] == i.externo:
            continue
        anterior = r["sha512_google"] or r["sha512"]
        if r["tamanho"] != i.tamanho or (i.sha512_google and anterior and i.sha512_google != anterior):
            return True
    return False


def resolver(conn: sqlite3.Connection, p: Particao) -> tuple[sqlite3.Row | None, str]:
    """(fonte em que a entrega entra, por quê). ``None`` = fonte nova. A primeira regra que casar vale:

    - ``zip``: a fonte já tem um dos zips externos (retomada, reconferência, externo alterado);
    - ``protocolo``: mesmo protocolo (partes que chegaram depois, de outra pasta);
    - ``identica``: todos os zips internos já estão nela, com o mesmo SHA-512 (cópia com outros nomes de zip);
    - ``cadastral``: dados cadastrais e a quebra telemática da mesma conta ficam juntos.

    Nenhuma vale quando há conflito de conteúdo (``_conflita``)."""
    fontes = [_carregar(conn, r) for r in fontes_da_conta(conn, p.chave)]
    livres = [f for f in fontes if not _conflita(p, f)]
    so_cadastro = all(i.dados.produto in _SO_CADASTRO for i in p.internos)
    regras = (
        ("zip", lambda f: bool(f.externos & set(p.externos))),
        ("protocolo", lambda f: p.protocolo in f.protocolos),
        ("identica", lambda f: all(i.nome in f.internos and mesmo_conteudo(i, f.internos[i.nome]) for i in p.internos)),
        (
            "cadastral",
            lambda f: so_cadastro or json.loads(f.linha["parametros"] or "{}").get("modalidade") == "cadastral",
        ),
    )
    for nome, vale in regras:
        for f in livres:
            if vale(f):
                return f.linha, nome
    return None, "nova"


def particao_de(inv: Inventario, chave: str, externo: str) -> Particao | None:
    conta = inv.contas.get(chave)
    return next((p for p in particoes(inv, conta) if externo in p.externos), None) if conta else None


def fonte_de(conn: sqlite3.Connection, inv: Inventario, chave: str, externo: str) -> sqlite3.Row | None:
    """A fonte do caso em que entra o que a conta tem neste zip externo."""
    p = particao_de(inv, chave, externo)
    return resolver(conn, p)[0] if p else None


def numero(parametros: str | None) -> int:
    """Número da entrega gravado na fonte; sem o campo, é a primeira."""
    return (json.loads(parametros or "{}").get("entrega") or {}).get("n", 1)


def sufixo_rotulo(entrega: dict | None) -> str:
    if not entrega:
        return ""
    d = entrega.get("data") or ""
    data = f", {d[8:10]}/{d[5:7]}/{d[:4]}" if d else ""
    return f" ({entrega['n']}ª entrega{data})"
