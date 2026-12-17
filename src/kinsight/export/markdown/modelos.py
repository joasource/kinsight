"""Modelos salvos de seleção do pacote de markdown.

Ficam na tabela ``meta`` do caso (chave ``markdown_modelos``, JSON ``{nome: parâmetros}``): não sobe o esquema, vão
junto no backup e no pacote do caso e valem para todos os analistas dele. Pouca coisa e gravada raramente, então não
justifica tabela própria.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight.db import get_meta, set_meta, transaction
from kinsight.export.markdown.selecao import ParamsMarkdown

CHAVE = "markdown_modelos"
MAX_MODELOS = 50
MAX_NOME = 80
MAX_BYTES = 64 * 1024
# O destino não faz parte do modelo: cada geração declara o seu, para um modelo salvo nunca liberar envio externo.
_FORA_DO_MODELO = ("destino", "pasta_destino")


def _ler(conn: sqlite3.Connection) -> dict[str, dict]:
    bruto = get_meta(conn, CHAVE)
    try:
        d = json.loads(bruto) if bruto else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def listar(conn: sqlite3.Connection) -> list[dict]:
    """Os modelos por nome, com os parâmetros completos (campos novos ganham o padrão; chaves que já não existem
    são ignoradas, para um modelo antigo continuar abrindo)."""
    campos = set(ParamsMarkdown.model_fields)
    out = []
    for nome in sorted(_ler(conn), key=str.casefold):
        bruto = {k: v for k, v in _ler(conn)[nome].items() if k in campos}
        try:
            params = ParamsMarkdown.model_validate(bruto)
        except ValueError:
            continue
        out.append({"nome": nome, "parametros": params.model_dump(mode="json", exclude=set(_FORA_DO_MODELO))})
    return out


def salvar(conn: sqlite3.Connection, nome: str, params: ParamsMarkdown) -> None:
    nome = " ".join(nome.split())
    if not nome:
        raise ValueError("Dê um nome ao modelo.")
    if len(nome) > MAX_NOME:
        raise ValueError(f"O nome do modelo passa de {MAX_NOME} caracteres.")
    with transaction(conn):
        todos = _ler(conn)
        if nome not in todos and len(todos) >= MAX_MODELOS:
            raise ValueError(f"O caso já tem {MAX_MODELOS} modelos: apague algum antes.")
        todos[nome] = params.model_dump(mode="json", exclude=set(_FORA_DO_MODELO))
        bruto = json.dumps(todos, ensure_ascii=False, sort_keys=True)
        if len(bruto.encode("utf-8")) > MAX_BYTES:
            raise ValueError("Os modelos salvos passaram do tamanho permitido: apague algum antes.")
        set_meta(conn, CHAVE, bruto)


def apagar(conn: sqlite3.Connection, nome: str) -> None:
    with transaction(conn):
        todos = _ler(conn)
        if nome not in todos:
            raise KeyError("Modelo não encontrado.")
        del todos[nome]
        set_meta(conn, CHAVE, json.dumps(todos, ensure_ascii=False, sort_keys=True))
