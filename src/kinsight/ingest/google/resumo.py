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
