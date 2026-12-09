"""Caso portátil (21.4, commit 3e): os dados dos filtros por pessoa, identificador e arquivo (hash) da Análise.

Valor grande ou raro demais para virar coluna da tabela (a pessoa que cita, o CPF que aparece, o SHA-256 do arquivo):
vai em fatias que o navegador só lê quando o filtro é usado (``dados/pessoa-itens/``, ``dados/ident-itens/``,
``dados/busca-hash/``). Cada fatia diz quais itens casam (a chave de hash é o hash inteiro; o filtro aceita ele ou o
começo, de 8 caracteres); no navegador vira uma máscara de linhas (``web/src/portatil/mascarasItens.ts``).

Nada daqui nasce do banco sem passar pelo recorte: os ids vêm dos itens já recortados (hashes), de
``temp.portatil_itens`` (identificadores) ou dos perfis que o módulo Pessoas já restringiu ao pacote. O que uma camada
tirada levaria não vai: sem ``hashes``, nenhum hash; sem as duas camadas de transcrição, só o identificador achado
no texto da mensagem; sem o módulo Pessoas, nenhum filtro por pessoa."""

from __future__ import annotations

import re
import sqlite3

from kinsight.export.leitor.recorte import Recorte

from .busca import _diferenca, chave_prefixo
from .itens_pacote import tabela

_HEX = re.compile(r"^[0-9a-f]{16,}$")  # o hash inteiro (SHA-256: 64 caracteres; MD5: 32) é o que o índice guarda


def nome_seguro(tipo: str) -> str:
    """O tipo do identificador como parte de nome de arquivo (o navegador calcula o mesmo, ``nomeSeguro``)."""
    return re.sub(r"[^a-z0-9_]", "_", tipo.lower())


class IndiceHashes:
    """SHA-256 ou MD5 inteiro → itens (ids em diferença), em fatias pelos 2 primeiros caracteres hexadecimais
    (``dados/busca-hash/<hh>.js``). Só os hashes que o pacote leva (camada ``hashes``): o do item e os dos anexos."""

    def __init__(self) -> None:
        self.fatias: dict[str, dict[str, list[int]]] = {}

    def conversa(self, itens: list[dict]) -> None:
        for it in itens:
            for fonte in (it, *(it.get("anexos") or [])):
                for campo in ("sha256", "md5"):
                    h = (fonte.get(campo) or "").lower()
                    if _HEX.match(h):
                        self.fatias.setdefault(h[:2], {}).setdefault(h, []).append(it["id"])

    def saida(self) -> dict[str, dict[str, list[int]]]:
        return {k: {p: _diferenca(ids) for p, ids in sorted(v.items())} for k, v in sorted(self.fatias.items())}


def identificadores(
    conn: sqlite3.Connection, itens: list[int], listados: set[tuple[str, str]], r: Recorte
) -> dict[str, dict[str, list[int]]]:
    """``tipo/<hh>`` → valor normalizado → itens do pacote que o citam (em diferença). Só os valores que a lista do
    módulo Identificadores traz (é de onde o analista chega ao filtro) e, como ela, só o achado no texto quando o pacote
    não leva a camada de transcrição (senão a máscara diria que a transcrição de um item tem aquele CPF)."""
    onde = "" if r.transcricao_inteira else " AND i.campo = 'texto'"
    por: dict[tuple[str, str], list[int]] = {}
    with tabela(conn, itens) as so_itens:
        for audio_id, tipo, norm in conn.execute(
            f"SELECT i.audio_id, i.tipo, i.valor_norm FROM identificadores i WHERE i.audio_id IN ({so_itens}){onde}"
        ):
            if (tipo, norm) in listados:
                por.setdefault((tipo, norm), []).append(audio_id)
    fatias: dict[str, dict[str, list[int]]] = {}
    for (tipo, norm), ids in sorted(por.items()):
        fatias.setdefault(f"{nome_seguro(tipo)}/{chave_prefixo(norm)}", {})[norm] = _diferenca(ids)
    return dict(sorted(fatias.items()))


def pessoas(dados_pessoas: dict[str, object]) -> tuple[list[dict], dict[int, dict]]:
    """O índice (id, nome, total de itens) e, por pessoa, ``{conversas, itens}``: as conversas dela no pacote (o
    navegador expande pelas linhas da tabela) e os itens que a citam fora dessas conversas (em diferença). É o
    ``filtro_audios`` da interface (cita a pessoa ou é de conversa com ela), calculado dos perfis que o módulo Pessoas
    já recortou."""
    indice: list[dict] = []
    fatias: dict[int, dict] = {}
    for chave, perfil in sorted(dados_pessoas.items()):
        if chave == "/entidades":
            continue
        perfil = dict(perfil)  # type: ignore[call-overload]
        conversas = {c["id"]: c["n"] for c in perfil["conversas"]}
        extra = sorted({c["id"] for c in perfil["citacoes"] if c["conversa_id"] not in conversas})
        total = sum(conversas.values()) + len(extra)
        if not total:
            continue
        pessoa = int(chave.rsplit("/", 1)[1])
        indice.append({"id": pessoa, "nome": perfil["nome"], "n": total})
        fatias[pessoa] = {"conversas": sorted(conversas), "itens": _diferenca(extra) if extra else []}
    return sorted(indice, key=lambda x: (-x["n"], x["nome"].lower(), x["id"])), fatias
