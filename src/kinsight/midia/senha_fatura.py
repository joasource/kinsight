"""Senha deduzida da regra que o e-mail da fatura explica ("os 4 primeiros dígitos do seu CPF", data de nascimento…),
aplicada aos documentos já conhecidos do caso. Só gera candidatos, por regra de texto e sem IA: quem confere é
``midia.dicionario.atacar``, abrindo o arquivo de verdade. Por isso uma regra lida errado não faz mal, só gasta
algumas tentativas.

Os candidatos são senhas em potencial feitas de CPF: nunca vão para log, prévia, resultado ou parâmetro gravado."""

from __future__ import annotations

import datetime
import re
import sqlite3
import unicodedata
from collections.abc import Iterable, Iterator
from typing import NamedTuple

from kinsight.identificadores.extrair import extrair

TAMANHOS = {"cpf": 11, "cnpj": 14}


class Regra(NamedTuple):
    campo: str  # cpf | cnpj | nascimento
    parte: str = "todo"  # todo | inicio | fim
    n: int = 0


_PALAVRAS = {"dois": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9}
_N = r"(?P<n>\d{1,2}|" + "|".join(_PALAVRAS) + r")(?:\s*\([^)]{1,12}\))?"
_UNIDADE = r"(?:digitos|numeros|algarismos|caracteres)"
_LADO = r"(?P<lado>primeiros|iniciais|ultimos|finais)"
_RECORTES = [
    re.compile(rf"\b{_N}\s+{_LADO}\b"),  # "4 primeiros dígitos"
    re.compile(rf"\b{_LADO}\s+{_N}\s+{_UNIDADE}"),  # "primeiros quatro dígitos"
    re.compile(rf"\b{_N}\s+{_UNIDADE}\s+{_LADO}\b"),  # "4 dígitos iniciais"
]
_GENERICOS = (("inicio", 3), ("inicio", 4), ("inicio", 5), ("inicio", 6), ("fim", 4))


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento.casefold())


def regras(texto: str | None) -> list[Regra]:
    """As regras de senha que o texto descreve, na ordem em que aparecem. Só olha o entorno da palavra "senha": um
    rodapé que cita o CPF do cliente, sozinho, não é regra."""
    t = _normalizar(texto or "")
    achadas: dict[Regra, None] = {}
    for m in re.finditer(r"\bsenha\b", t):
        janela = t[max(0, m.start() - 200) : m.end() + 250]
        campos = [c for c in TAMANHOS if re.search(rf"\b{c}\b", janela)]
        recortes = []
        for padrao in _RECORTES:
            for r in padrao.finditer(janela):
                n = _PALAVRAS.get(r["n"]) or int(r["n"])
                recortes.append((r.start(), "fim" if r["lado"] in ("ultimos", "finais") else "inicio", n))
        for campo in campos:
            uteis = [(parte, n) for _, parte, n in sorted(recortes) if 0 < n < TAMANHOS[campo]]
            for parte, n in uteis or [("todo", 0)]:
                achadas[Regra(campo, parte, n)] = None
        if "data de nascimento" in janela or "data do nascimento" in janela:
            achadas[Regra("nascimento")] = None
    return list(achadas)


def regras_do_anexo(conn: sqlite3.Connection, anexo_id: int, sha256: str | None) -> list[Regra]:
    """Regras dos e-mails que trouxeram este conteúdo: o mesmo PDF repassado por WhatsApp herda a regra do e-mail."""
    onde, valor = ("x.sha256 = ?", sha256) if sha256 else ("x.id = ?", anexo_id)
    linhas = conn.execute(
        f"SELECT a.texto, e.assunto_norm FROM anexos x JOIN audios a ON a.id = x.audio_id "
        f"JOIN emails e ON e.item_id = a.id WHERE {onde} ORDER BY a.id",
        (valor,),
    )
    achadas: dict[Regra, None] = {}
    for texto, assunto in linhas:
        achadas.update(dict.fromkeys(regras(f"{assunto or ''}\n{texto or ''}")))
    return list(achadas)


def documentos(conn: sqlite3.Connection, briefing: str | None, informados: Iterable[str] = ()) -> dict[str, list[str]]:
    """CPFs e CNPJs (só dígitos) na ordem de tentativa: os informados pelo analista, os confirmados, os do briefing,
    os de chaves PIX e os citados no caso, do mais citado ao menos. Os descartados pelo analista ficam de fora, menos
    o que ele mesmo digitar agora."""
    saida: dict[str, list[str]] = {}
    do_briefing = [(a.tipo, a.valor_norm) for a in extrair(briefing) if a.tipo in TAMANHOS]
    informados = [re.sub(r"\D", "", d) for d in informados]
    for campo, tamanho in TAMANHOS.items():
        decisoes = dict(
            conn.execute("SELECT valor_norm, decisao FROM identificadores_decisoes WHERE tipo = ?", (campo,))
        )
        confirmados = sorted(v for v, d in decisoes.items() if d == "confirmado")
        pix = [
            re.sub(r"\D", "", r[0]) for r in conn.execute("SELECT cpf_cnpj FROM pix_chaves ORDER BY cpf_cnpj") if r[0]
        ]
        citados = [
            r[0]
            for r in conn.execute(
                "SELECT valor_norm FROM identificadores WHERE tipo = ? "
                "GROUP BY valor_norm ORDER BY COUNT(*) DESC, valor_norm",
                (campo,),
            )
        ]
        digitados = [d for d in informados if len(d) == tamanho]
        automaticos = [
            *confirmados,
            *(v for t, v in do_briefing if t == campo),
            *(d for d in pix if len(d) == tamanho),
            *citados,
        ]
        validos = [d for d in automaticos if decisoes.get(d) != "descartado"]
        saida[campo] = list(dict.fromkeys(digitados + validos))
    return saida


def formas_de_data(datas: Iterable[str]) -> list[str]:
    """As formas usadas em senha de cada "dd/mm/aaaa" informada; o que não tiver esse jeito é ignorado."""
    formas: dict[str, None] = {}
    for d in datas:
        if m := re.fullmatch(r"\s*(\d{1,2})\D(\d{1,2})\D(\d{4})\s*", d):
            try:
                datetime.date(int(m[3]), int(m[2]), int(m[1]))
            except ValueError:
                continue
            dia, mes, ano = m[1].zfill(2), m[2].zfill(2), m[3]
            for forma in (dia + mes + ano, dia + mes + ano[2:], ano + mes + dia, dia + mes, ano):
                formas[forma] = None
    return list(formas)


def _pontuado(d: str) -> str:
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


def _recortar(d: str, parte: str, n: int) -> Iterator[str]:
    if parte == "inicio":
        yield d[:n]
    elif parte == "fim":
        yield d[-n:]
    else:
        yield d
        yield _pontuado(d)


def candidatos(do_arquivo: list[Regra], docs: dict[str, list[str]], datas: list[str]) -> Iterator[str]:
    """Primeiro o que as regras do e-mail pedem; depois, para arquivo sem e-mail ou regra não entendida, os recortes
    mais comuns. Sem repetir e sempre na mesma ordem."""

    def todos() -> Iterator[str]:
        for r in do_arquivo:
            if r.campo == "nascimento":
                yield from datas
            else:
                for d in docs.get(r.campo, []):
                    yield from _recortar(d, r.parte, r.n)
        yield from datas
        for lista in docs.values():
            for d in lista:
                yield from _recortar(d, "todo", 0)
        for parte, n in _GENERICOS:
            for lista in docs.values():
                for d in lista:
                    yield from _recortar(d, parte, n)

    vistos: set[str] = set()
    for c in todos():
        if c not in vistos:
            vistos.add(c)
            yield c
