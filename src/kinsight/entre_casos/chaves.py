"""Leitura do que o analista digita e o jeito como cada caso grava uma chave."""

from __future__ import annotations

import json
import re
import sqlite3

from kinsight.identificadores.extrair import ROTULOS, cnpj_valido, cpf_valido, extrair, luhn
from kinsight.identificadores.extrair import TIPOS as TIPOS_CITADOS
from kinsight.identificadores.extrair import exibir as _exibir
from kinsight.ingest.google.cruzar import imei14
from kinsight.ingest.sobreposicao import chave_telefone

TIPOS = (*TIPOS_CITADOS, "grupo", "arquivo")
LIMITE_GRAVADOS = 3
_HEX64 = re.compile(r"[0-9a-fA-F]{64}")
_UUID = re.compile(r"(?i)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_PLACA = re.compile(r"(?i)[a-z]{3}-?\d[a-z0-9]\d{2}")
_RASTREIO = re.compile(r"(?i)[a-z]{2}\d{9}[a-z]{2}")


def exibir(tipo: str, chave: str) -> str:
    return _exibir(tipo, chave) if tipo in ROTULOS else chave


def _como(tipo: str, valor: str) -> str | None:
    """``valor`` na forma da chave do índice para aquele ``tipo``; None se não serve."""
    v = valor.strip()
    d = re.sub(r"\D", "", v)
    if tipo == "telefone":
        return chave_telefone(v.split("@")[0])
    if tipo in ("cpf", "cnpj"):
        return d if len(d) == (11 if tipo == "cpf" else 14) else None
    if tipo == "email":
        return v.casefold() if "@" in v else None
    if tipo == "placa":
        p = re.sub(r"[\s-]", "", v).upper()
        return p if len(p) == 7 else None
    if tipo == "imei":
        return imei14(v)
    if tipo == "arquivo":
        return v.upper() if _HEX64.fullmatch(v) else None
    if tipo == "grupo":
        return v.lower() if v.lower().endswith("@g.us") else None
    if tipo == "chave_aleatoria":
        return v.lower() if _UUID.fullmatch(v) else None
    if tipo == "rastreio":
        return v.upper() or None
    if tipo == "link":
        url = v if re.match(r"(?i)https?://|www\.", v) else f"https://{v}"
        return next((a.valor_norm for a in extrair(url) if a.tipo == "link"), None)
    return None


def _candidatos(v: str) -> tuple[str, ...]:
    """Os tipos que um valor sem ``tipo:`` pode ser. Onze dígitos podem ser CPF e telefone: vão os dois."""
    if _HEX64.fullmatch(v):
        return ("arquivo",)
    if _UUID.fullmatch(v):
        return ("chave_aleatoria",)
    if v.lower().endswith("@g.us"):
        return ("grupo",)
    if v.lower().endswith(("@s.whatsapp.net", "@c.us")):
        return ("telefone",)
    if re.match(r"(?i)https?://|www\.", v):
        return ("link",)
    if "@" in v:
        return ("email",)
    if _PLACA.fullmatch(v):
        return ("placa",)
    if _RASTREIO.fullmatch(v):
        return ("rastreio",)
    if re.fullmatch(r"\d{3}\.\d{3}\.\d{3}-\d{2}", v):
        return ("cpf",)
    if re.fullmatch(r"\d{2}\.?\d{3}\.?\d{3}/\d{4}-?\d{2}", v):
        return ("cnpj",)
    if not re.fullmatch(r"\+?[\d\s().-]+", v):
        return ()
    d = re.sub(r"\D", "", v)
    achados = []
    if cpf_valido(d) and not v.startswith(("+", "(")):
        achados.append("cpf")
    if cnpj_valido(d):
        achados.append("cnpj")
    if len(d) == 15 and luhn(d):
        return ("imei",)
    if len(d) == 14 and not achados:
        achados.append("imei")
    if 8 <= len(d) <= 13:
        achados.append("telefone")
    return tuple(achados)


def ler_chave(texto: str) -> list[tuple[str, str]]:
    """``tipo:valor`` (ou só o valor, com o tipo deduzido) → as chaves do índice que isso pode ser."""
    v = (texto or "").strip()
    tipo, sep, resto = v.partition(":")
    tipo = tipo.strip().lower()
    if sep and tipo in TIPOS:
        chave = _como(tipo, resto)
        if not chave:
            raise ValueError(f"Valor inválido para {tipo}: {resto.strip()!r}.")
        return [(tipo, chave)]
    achados = [(t, c) for t in _candidatos(v) if (c := _como(t, v))]
    if not achados:
        raise ValueError(f"Não reconheci o tipo de {v!r}. Escreva como tipo:valor ({', '.join(TIPOS)}).")
    return achados


def uma_chave(texto: str) -> tuple[str, str]:
    """Para gravar (ignorar, decidir): o valor não pode ser ambíguo."""
    achados = ler_chave(texto)
    if len(achados) > 1:
        opcoes = " ou ".join(f"{t}:{texto.strip()}" for t, _ in achados)
        raise ValueError(f"O valor pode ser de mais de um tipo; escreva {opcoes}.")
    return achados[0]


def gravados(conn: sqlite3.Connection, tipo: str, chaves: list[str]) -> dict[str, list[str]]:
    """Como o caso escreve cada chave (a chave do telefone perde o nono dígito, o grupo é só o id): até três formas
    por chave. ``conn`` precisa das funções do índice (``cruz_tel``, ``cruz_conta``)."""
    alvo = "(SELECT value FROM json_each(?1))"
    if tipo == "telefone":
        consultas = [
            f"SELECT cruz_tel(cruz_conta(numero)), cruz_conta(numero) FROM contas WHERE cruz_tel(cruz_conta(numero)) "
            f"IN {alvo}",
            f"SELECT cruz_tel(numero), numero FROM conversas WHERE tipo = 'individual' AND cruz_tel(numero) IN {alvo}",
            f"SELECT cruz_tel(telefone), telefone FROM conversa_membros WHERE cruz_tel(telefone) IN {alvo}",
            f"SELECT cruz_tel(valor_norm), valor FROM contato_ids WHERE tipo = 'telefone' AND cruz_tel(valor_norm) "
            f"IN {alvo}",
            f"SELECT valor_norm, valor FROM identificadores WHERE tipo = 'telefone' AND valor_norm IN {alvo}",
            f"SELECT cruz_tel(numero), numero FROM pix_chaves WHERE cruz_tel(numero) IN {alvo}",
        ]
    elif tipo == "grupo":
        consultas = [f"SELECT jid, coalesce(rotulo, nome) FROM conversas WHERE jid IN {alvo} ORDER BY id"]
    elif tipo == "arquivo":
        chaves = [*chaves, *(c.lower() for c in chaves)]  # o hash é gravado como a fonte o trouxe
        consultas = [
            f"SELECT upper(sha256), nome FROM audios WHERE sha256 IN {alvo} ORDER BY id",
            f"SELECT upper(sha256), nome FROM anexos WHERE sha256 IN {alvo} ORDER BY id",
        ]
    else:
        return {}
    out: dict[str, list[str]] = {}
    for sql in consultas:
        for chave, valor in conn.execute(sql, (json.dumps(chaves),)):
            lista = out.setdefault(chave, [])
            if valor and valor not in lista and len(lista) < LIMITE_GRAVADOS:
                lista.append(valor)
    return out
