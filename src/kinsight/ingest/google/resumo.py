"""``*.ExportSummary.txt`` (o que cada zip interno cobre) e o CSV do Waze."""

from __future__ import annotations

import csv
import io

from kinsight.ingest.google import datas


def ler_export_summary(dados: bytes) -> dict | None:
    """``{produto, recurso, id, tipo_id, inicio, fim}``; sem período quando o Google diz "Date range not specified"."""
    campos: dict[str, str] = {}
    for ln in dados.decode("utf-8-sig", errors="replace").splitlines():
        k, dois_pontos, v = ln.partition(":")
        if dois_pontos and v.strip():
            campos[k.strip().lower()] = v.strip()
    if "resolved identifier" not in campos:
        return None
    ident, _, tipo = campos["resolved identifier"].partition("[")
    r = {
        "id": ident.strip(),
        "tipo_id": tipo.strip("] ") or None,
        "inicio": datas.iso(campos.get("start of date range")),
        "fim": datas.iso(campos.get("end of date range")),
    }
    return {k: v for k, v in r.items() if v}


def _identificador(texto: str) -> tuple[str, str | None]:
    """``"351111110000017 [IMEI]"`` → ``("351111110000017", "IMEI")``."""
    valor, _, tipo = texto.partition("[")
    return valor.strip(), tipo.strip("] ") or None


def ler_resolucao(dados: bytes) -> dict | None:
    """O que o pedido pediu e onde o Google chegou: ``{origem, tipo_origem, resolvido, tipo_resolvido, caminho,
    email_conta, inicio, fim}``; ``caminho`` é a lista ``[[valor, tipo], ...]`` de "Resolution Path" (IMEI → Android
    ID; e-mail → ID da conta → Android ID). Vale mesmo quando o zip só tem ``NoRecords.txt``: é o resumo que diz a que
    aparelho o IMEI pedido chegou."""
    campos: dict[str, str] = {}
    for ln in dados.decode("utf-8-sig", errors="replace").splitlines():
        k, dois_pontos, v = ln.partition(":")
        if dois_pontos and v.strip():
            campos.setdefault(k.strip().lower(), v.strip())
    if "originating identifier" not in campos and "resolved identifier" not in campos:
        return None
    origem, tipo_origem = _identificador(campos.get("originating identifier", ""))
    resolvido, tipo_resolvido = _identificador(campos.get("resolved identifier", ""))
    caminho = [list(_identificador(p)) for p in campos.get("resolution path", "").split("->") if p.strip()]
    r = {
        "origem": origem,
        "tipo_origem": tipo_origem,
        "resolvido": resolvido,
        "tipo_resolvido": tipo_resolvido,
        "caminho": caminho,
        "email_conta": campos.get("email address associated with google account id"),
        "inicio": datas.iso(campos.get("start of date range")),
        "fim": datas.iso(campos.get("end of date range")),
    }
    return {k: v for k, v in r.items() if v}


_WAZE = {
    "email": "email",
    "entry date": "cadastro",
    "first name": "nome_proprio",
    "full name": "nome",
    "last name": "sobrenome",
    "last login": "ultimo_login",
}


def ler_waze(dados: bytes) -> dict:
    """O CSV é em seções (título, linhas, linha em branco): ``General info`` e ``Connected accounts`` interessam."""
    secao = None
    nova = True
    r: dict = {}
    for ln in csv.reader(io.StringIO(dados.decode("utf-8-sig", errors="replace"))):
        if not any(c.strip() for c in ln):
            nova = True
            continue
        if nova:
            secao, nova = ln[0].strip().lower(), False
            continue
        chave, valor = ln[0].strip(), ",".join(ln[1:]).strip().rstrip(",")
        if secao == "general info" and valor and (campo := _WAZE.get(chave.lower())):
            r[campo] = (datas.iso(valor) or valor) if campo in ("cadastro", "ultimo_login") else valor
        elif secao == "connected accounts" and chave:
            r.setdefault("contas_conectadas", []).append(f"{chave}: {valor}" if valor else chave)
    return r
