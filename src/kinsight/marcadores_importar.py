"""Levar e importar marcações em arquivo (``kinsight-marcacoes-do-pacote`` v2), do pacote portátil ou do próprio caso.

O analista que abriu o Caso portátil marca por conta própria (guardado só no navegador dele). Aqui essas marcas entram
no caso, **sempre com prévia e confirmação**: o arquivo precisa ser do mesmo caso (``caso_uid``), cada marcador do
arquivo ganha uma decisão (criar, juntar ao de mesmo nome, renomear ou pular) e os itens que o caso não tem
ficam de fora.
A origem fica no comentário do marcador criado e na auditoria; o Desfazer usa o que a resposta devolve (itens que
mudaram de fato, marcadores criados), sem mudar o esquema.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from kinsight import marcadores as mk
from kinsight.db import caso_uid, now_iso

TIPO_ARQUIVO = "kinsight-marcacoes-do-pacote"
PACOTE_DO_CASO = "ao-vivo"  # no lugar do id do pacote, quando o arquivo sai do próprio caso
ACOES = ("criar", "juntar", "renomear", "pular")
_COR = re.compile(r"^#[0-9A-Fa-f]{6}$")
MAX_ITENS = 2_000_000


class ArquivoInvalido(ValueError):
    pass


def ler(arquivo: dict[str, Any], conn: sqlite3.Connection) -> tuple[list[dict], dict[int, list[str]]]:
    """Confere o arquivo e devolve (marcadores [{nome, cor}], itens {id: [nomes]}); levanta ``ArquivoInvalido``."""
    if arquivo.get("tipo") != TIPO_ARQUIVO or arquivo.get("versao") != 2:
        raise ArquivoInvalido("Este arquivo não é de marcações do kinsight (versão 2).")
    uid = arquivo.get("caso")
    if not isinstance(uid, str) or uid != caso_uid(conn):
        raise ArquivoInvalido(
            "Estas marcações são de outro caso (ou de um pacote sem a identidade do caso) e não podem ser "
            "importadas aqui."
        )
    marcadores = arquivo.get("marcadores")
    itens = arquivo.get("itens")
    if not isinstance(marcadores, list) or not isinstance(itens, dict) or len(itens) > MAX_ITENS:
        raise ArquivoInvalido("O arquivo está incompleto.")
    ms: list[dict] = []
    for m in marcadores:
        if not isinstance(m, dict) or not isinstance(m.get("nome"), str) or not _COR.match(str(m.get("cor", ""))):
            raise ArquivoInvalido("Há um marcador inválido no arquivo.")
        try:
            mk.normalizar(m["nome"])
        except mk.MarcadorInvalido as e:
            raise ArquivoInvalido(str(e)) from None
        if any(x["nome"] == m["nome"] for x in ms):
            raise ArquivoInvalido("O arquivo repete o nome de um marcador.")
        ms.append({"nome": m["nome"], "cor": m["cor"].upper()})
    nomes = {m["nome"] for m in ms}
    por_item: dict[int, list[str]] = {}
    for k, v in itens.items():
        if not str(k).isdigit() or not isinstance(v, list) or any(n not in nomes for n in v):
            raise ArquivoInvalido("Há um item inválido no arquivo.")
        por_item[int(k)] = list(dict.fromkeys(v))
    return ms, por_item


def exportar(conn: sqlite3.Connection) -> dict:
    """As marcas do caso (fontes ativas) no mesmo arquivo que o pacote gera: nome, cor e itens. Serve para trazer
    num leitor exportado ou Caso portátil do mesmo caso, ou importar em outra instalação que tenha o caso."""
    marcas = mk.marcas_por_item(conn)
    return {
        "tipo": TIPO_ARQUIVO,
        "versao": 2,
        "caso": caso_uid(conn),
        "pacote": PACOTE_DO_CASO,
        "marcadores": [{"nome": m["nome"], "cor": m["cor"].upper()} for m in mk.listar(conn)],
        "itens": {str(i): n for i, n in marcas.items()},
        "gerado_em": now_iso(),
    }


def _ids_do_caso(conn: sqlite3.Connection, ids: list[int]) -> set[int]:
    achados: set[int] = set()
    for k in range(0, len(ids), 900):
        lote = ids[k : k + 900]
        achados.update(
            r[0] for r in conn.execute(f"SELECT id FROM audios WHERE id IN ({','.join('?' * len(lote))})", lote)
        )
    return achados


def _por_marcador(
    ms: list[dict], por_item: dict[int, list[str]], existem: set[int]
) -> tuple[dict[str, list[int]], int]:
    ids: dict[str, list[int]] = {m["nome"]: [] for m in ms}
    fora = 0
    for i in sorted(por_item):
        for n in por_item[i]:
            if i in existem:
                ids[n].append(i)
            else:
                fora += 1
    return ids, fora


def previa(conn: sqlite3.Connection, arquivo: dict[str, Any]) -> dict:
    """O que o arquivo faria: cada marcador com a ação sugerida (criar se é novo, juntar se o caso já tem o nome)."""
    ms, por_item = ler(arquivo, conn)
    existem = _ids_do_caso(conn, list(por_item))
    ids, fora = _por_marcador(ms, por_item, existem)
    no_caso = {m["nome"]: m for m in mk.listar(conn)}
    saida = []
    for m in ms:
        final = mk.normalizar(m["nome"])
        ja = no_caso.get(final)
        marcados = {i for i in ids[m["nome"]] if ja and i in _com_marcador(conn, final)} if ja else set()
        saida.append(
            {
                "nome": m["nome"],
                "cor": m["cor"],
                "nome_no_caso": final,
                "existe": ja is not None,
                "itens": len(ids[m["nome"]]),
                "ja_marcados": len(marcados),
                "acao_sugerida": "juntar" if ja else "criar",
            }
        )
    return {"marcadores": saida, "itens_fora_do_caso": fora, "pacote": str(arquivo.get("pacote") or "")}


def _com_marcador(conn: sqlite3.Connection, nome: str) -> set[int]:
    return {r[0] for r in conn.execute("SELECT audio_id FROM audio_tags WHERE tag = ?", (nome,))}


def aplicar(conn: sqlite3.Connection, arquivo: dict[str, Any], decisoes: dict[str, dict], login: str) -> dict:
    """Aplica as decisões. ``decisoes[nome] = {"acao": criar|juntar|renomear|pular, "novo_nome": ...}``; sem
    decisão é pulado. Devolve o que mudou, por marcador, para o Desfazer e a auditoria."""
    ms, por_item = ler(arquivo, conn)
    existem = _ids_do_caso(conn, list(por_item))
    ids, fora = _por_marcador(ms, por_item, existem)
    pacote, gerado = str(arquivo.get("pacote") or "?")[:40], str(arquivo.get("gerado_em") or "?")[:19]
    de = "levadas do kinsight" if pacote == PACOTE_DO_CASO else f"do pacote {pacote}"
    origem = f"Importado de marcas {de} (gerado {gerado})"
    # Primeiro confere tudo (nada é gravado se uma decisão não vale); depois grava.
    plano: list[tuple[dict, str, str | None]] = []  # (marcador do arquivo, ação, nome final)
    novos: set[str] = set()
    for m in ms:
        d = decisoes.get(m["nome"]) or {"acao": "pular"}
        acao = d.get("acao")
        if acao not in ACOES:
            raise ArquivoInvalido(f"Ação inválida para {m['nome']!r}: {acao!r}.")
        if acao == "pular":
            plano.append((m, acao, None))
            continue
        try:
            final = mk.normalizar(d.get("novo_nome") if acao == "renomear" and d.get("novo_nome") else m["nome"])
        except mk.MarcadorInvalido as e:
            raise ArquivoInvalido(str(e)) from None
        existe = mk._existe(conn, final) or final in novos
        if acao in ("criar", "renomear") and existe:
            raise ArquivoInvalido(f"Já existe o marcador {final!r}: escolha juntar ou outro nome.")
        if acao == "juntar" and not existe:
            raise ArquivoInvalido(f"Não há marcador {final!r} para juntar: escolha criar.")
        if acao != "juntar":
            novos.add(final)
        plano.append((m, acao, final))
    feitos: list[dict] = []
    for m, acao, final in plano:
        if final is None:
            feitos.append({"nome": m["nome"], "marcador": None, "acao": acao, "criado": False, "ids": []})
            continue
        criado = acao != "juntar"
        if criado:
            mk.criar(conn, final, login, m["cor"], origem)
        mudaram = mk.aplicar(conn, ids[m["nome"]], [final], False, login) if ids[m["nome"]] else []
        feitos.append({"nome": m["nome"], "marcador": final, "acao": acao, "criado": criado, "ids": mudaram})
    return {"marcadores": feitos, "itens_fora_do_caso": fora}
