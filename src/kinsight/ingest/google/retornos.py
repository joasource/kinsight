"""Retorno de dados cadastrais do Google, como está gravado no caso: os ofícios, os identificadores consultados
(aparelhos por IMEI, contas por e-mail), os indícios que saltam da leitura e a conferência dos arquivos de cada ofício
(carta, anexo e zips). Só leitura do banco: nada aqui grava."""

from __future__ import annotations

import json
import os
import sqlite3
from collections import defaultdict
from collections.abc import Iterable

from kinsight.ingest.google.cruzar import citacoes_imei, imei14, imeis_ufdr

# (ofício, tipo, valor, Android ID, conta a que se liga): o que os indícios precisam saber de cada consulta
Linha = tuple[str, str, str, str | None, str | None]


def indicios(linhas: Iterable[Linha], ufdr: dict[str, list[dict]] | None = None) -> list[str]:
    """Avisos para o analista sobre os IMEIs pedidos: dois IMEIs num mesmo Android ID (aparelho com dois chips), o
    mesmo IMEI pedido em dois ofícios, IMEI que chega ao aparelho de uma conta e IMEI de aparelho extraído no caso
    (``ufdr``: ``cruzar.imeis_ufdr``, IMEI de 14 dígitos → fontes). Ordem determinística; nada é juntado."""
    imeis = sorted({x for x in linhas if x[1] == "imei"}, key=lambda x: (x[2], x[0], x[3] or "", x[4] or ""))
    por_android: dict[str, set[str]] = defaultdict(set)
    oficios: dict[str, set[str]] = defaultdict(set)
    contas: dict[str, set[str]] = defaultdict(set)
    for oficio, _tipo, valor, android, conta in imeis:
        oficios[valor].add(oficio)
        if android:
            por_android[android].add(valor)
        if conta:
            contas[valor].add(conta)
    saida = []
    for android, valores in sorted(por_android.items()):
        if len(valores) > 1:
            saida.append(
                f"O aparelho de Android ID {android} foi alcançado por {len(valores)} IMEIs "
                f"({', '.join(sorted(valores))}): provável aparelho com dois chips."
            )
    for valor, nomes in sorted(oficios.items()):
        if len(nomes) > 1:
            saida.append(f"O IMEI {valor} foi pedido em {len(nomes)} ofícios ({'; '.join(sorted(nomes))}).")
    for valor, quem in sorted(contas.items()):
        saida.append(f"O IMEI {valor} chega ao aparelho da conta {', '.join(sorted(quem))}.")
    for valor in sorted(oficios):
        if fontes := (ufdr or {}).get(imei14(valor) or ""):
            onde = ", ".join(x["rotulo"] or f"Fonte {x['fonte_id']}" for x in fontes)
            saida.append(f"O IMEI {valor} é do aparelho extraído em {onde}.")
    return saida


def _json(texto: str | None, padrao):
    try:
        return json.loads(texto) if texto else padrao
    except ValueError:
        return padrao


def listar(conn: sqlite3.Connection) -> dict:
    """Ofícios, consultas (com a conta ligada e quantos itens do caso citam o IMEI) e os indícios."""
    oficios = []
    for r in conn.execute(
        "SELECT r.*, (SELECT count(*) FROM retorno_arquivos x WHERE x.retorno_id = r.id "
        "AND x.contentor_pai_id IS NOT NULL) AS arquivos, "
        "(SELECT count(*) FROM consultas_google c WHERE c.retorno_id = r.id) AS consultas "
        "FROM retornos_google r ORDER BY r.ref_interna"
    ):
        oficios.append(
            {
                "id": r["id"],
                "ref_interna": r["ref_interna"],
                "rotulo": r["rotulo"] or r["ref_interna"],
                "autos": r["autos"],
                "data_carta": r["data_carta"],
                "inicio": r["inicio"],
                "fim": r["fim"],
                "carta_nome": r["carta_nome"],
                "anexo_nome": r["anexo_nome"],
                "hashes_carta": r["hashes_carta"],
                "nao_localizados": [str(x) for x in _json(r["nao_localizados"], [])],
                "arquivos": r["arquivos"],
                "consultas": r["consultas"],
            }
        )
    ufdr = imeis_ufdr(conn)
    consultas = []
    for c in conn.execute(
        "SELECT c.*, r.ref_interna, coalesce(r.rotulo, r.ref_interna) AS oficio, a.nome AS arquivo, "
        "f.rotulo AS fonte_rotulo, json_extract(f.parametros, '$.email') AS email "
        "FROM consultas_google c JOIN retornos_google r ON r.id = c.retorno_id "
        "LEFT JOIN retorno_arquivos a ON a.id = c.arquivo_id LEFT JOIN fontes f ON f.id = c.fonte_id "
        "ORDER BY r.ref_interna, c.tipo, c.valor, coalesce(c.preservado, 0), c.id"
    ):
        chave = imei14(c["valor"]) if c["tipo"] == "imei" else None
        n, valor = citacoes_imei(conn, chave) if chave else (0, None)
        consultas.append(
            {
                "id": c["id"],
                "retorno_id": c["retorno_id"],
                "oficio": c["oficio"],
                "ref_interna": c["ref_interna"],
                "tipo": c["tipo"],
                "valor": c["valor"],
                "android_id": c["android_id"],
                "gaia": c["gaia"],
                "caminho": [[str(a), str(b)] for a, b in _json(c["caminho"], [])],
                "resultado": c["resultado"],
                "preservado": c["preservado"],
                "arquivo": c["arquivo"],
                "fonte_id": c["fonte_id"],
                "fonte_rotulo": c["fonte_rotulo"],
                "email": c["email"],
                "citado": {"valor": valor, "itens": n} if n and valor else None,
                "ufdr": ufdr.get(chave, []) if chave else [],
                "inicio": c["inicio"],
                "fim": c["fim"],
            }
        )
    return {
        "retornos": oficios,
        "consultas": consultas,
        "indicios": indicios(
            ((c["oficio"], c["tipo"], c["valor"], c["android_id"], c["email"]) for c in consultas), ufdr
        ),
    }


def da_conta(conn: sqlite3.Connection, fonte_id: int) -> list[dict]:
    """Consultas dos ofícios que chegaram à conta: o pedido por e-mail e o IMEI que levou a um aparelho dela."""
    return [
        {
            "oficio": r["oficio"],
            "tipo": r["tipo"],
            "valor": r["valor"],
            "android_id": r["android_id"],
            "caminho": [[str(a), str(b)] for a, b in _json(r["caminho"], [])],
            "resultado": r["resultado"],
        }
        for r in conn.execute(
            "SELECT c.*, coalesce(r.rotulo, r.ref_interna) AS oficio FROM consultas_google c "
            "JOIN retornos_google r ON r.id = c.retorno_id WHERE c.fonte_id = ? "
            "ORDER BY r.ref_interna, c.tipo, c.valor, coalesce(c.preservado, 0), c.id",
            (fonte_id,),
        )
    ]


def _no_disco(caminho: str, tamanho: int | None) -> str:
    try:
        return "tamanho_diferente" if tamanho is not None and os.path.getsize(caminho) != tamanho else "presente"
    except OSError:
        return "ausente"


def custodia(conn: sqlite3.Connection, ids: Iterable[int] | None = None, limite: int | None = 30) -> list[dict]:
    """Por ofício, para a Integridade e a certidão: carta, anexo e zip externo (SHA-256) e a conferência par a par dos
    internos (SHA-512 calculado contra o da carta). ``ids``: só esses ofícios; ``limite``: quantos nomes de
    divergentes devolver (a Integridade mostra uns poucos; a certidão precisa de todos)."""
    escolhidos = None if ids is None else set(ids)
    saida = []
    for r in conn.execute("SELECT * FROM retornos_google ORDER BY ref_interna").fetchall():
        if escolhidos is not None and r["id"] not in escolhidos:
            continue
        arquivos = conn.execute(
            "SELECT * FROM retorno_arquivos WHERE retorno_id = ? ORDER BY nome", (r["id"],)
        ).fetchall()
        externos = [a for a in arquivos if a["contentor_pai_id"] is None]
        internos = [a for a in arquivos if a["contentor_pai_id"] is not None]
        calculados = [a for a in internos if a["sha512"]]
        divergentes = [a["nome"] for a in calculados if a["sha512_google"] and a["sha512"] != a["sha512_google"]]
        saida.append(
            {
                "id": r["id"],
                "ref_interna": r["ref_interna"],
                "rotulo": r["rotulo"] or r["ref_interna"],
                "data_carta": r["data_carta"],
                "carta": {"nome": r["carta_nome"], "sha256": r["carta_sha256"]} if r["carta_nome"] else None,
                "anexo": {"nome": r["anexo_nome"], "sha256": r["anexo_sha256"]} if r["anexo_nome"] else None,
                "hashes_carta": r["hashes_carta"],
                "externos": [
                    {
                        "nome": a["nome"],
                        "tamanho": a["tamanho"],
                        "sha256": a["sha256"],
                        "no_disco": _no_disco(a["caminho"], a["tamanho"]),
                    }
                    for a in externos
                ],
                "internos": len(internos),
                "conferidos": len(calculados),
                "iguais": sum(bool(a["sha512_google"]) and a["sha512"] == a["sha512_google"] for a in calculados),
                "sem_hash_carta": sum(not a["sha512_google"] for a in internos),
                "pendentes": len(internos) - len(calculados),
                "divergentes": divergentes[:limite] if limite is not None else divergentes,
            }
        )
    return saida
