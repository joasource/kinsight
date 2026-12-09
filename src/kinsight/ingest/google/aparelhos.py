"""``AndroidDeviceConfigurationService`` (a ficha de cada aparelho, em HTML) e ``Timeline/Settings.json`` (histórico de
localização: ligado, apagado, quem reportava). Só texto → estruturas."""

from __future__ import annotations

import json

from kinsight.ingest.google import datas
from kinsight.ingest.google.html import Linha, blocos

_CAMPOS = {
    "android id": "android_id",
    "imei(s)": "imeis",
    "meid(s)": "meids",
    "serial number(s)": "seriais",
    "mac addresses": "macs",
    "users": "contas",
    "friendly name": "nome_amigavel",
    "locale": "idioma",
    "timezone": "fuso",
    "model": "modelo",
    "brand": "marca",
    "manufacturer": "fabricante",
    "device sub-type": "tipo",
    "device": "codinome",
    "product": "produto",
    "android sdk version": "sdk",
    "os build fingerprint": "build",
    "os build timestamp": "build_data",
    "security patch level": "patch",
    "last carrier id": "operadora",
    "current sim operator(mcc+mnc)": "sim_mccmnc",
    "registration time": "cadastro",
    "first data connection time": "primeira_conexao",
    "time of last data connection": "ultima_conexao",
    "ip address from last data connection": "ultimo_ip",
}
_LISTAS = ("imeis", "meids", "seriais", "macs", "contas")
_DATAS = ("build_data", "cadastro", "primeira_conexao", "ultima_conexao")


def ler_ficha(dados: bytes) -> dict:
    """Vazio quando o HTML não traz o Android ID (não é uma ficha de aparelho)."""
    a: dict = {}
    for b in blocos(dados):
        if not isinstance(b, Linha):
            continue
        rotulo, dois_pontos, valor = b.texto.partition(":")
        chave = _CAMPOS.get(rotulo.strip().lower())
        valor = valor.strip()
        if not dois_pontos or not chave or not valor or chave in a:
            continue
        if chave in _LISTAS:
            v = [x.strip() for x in valor.split(",") if x.strip()]
            a[chave] = sorted({x.lower() for x in v}) if chave == "contas" else v
        elif chave in _DATAS:
            a[chave] = datas.iso(valor) or valor
        else:
            a[chave] = valor
    if not a.get("android_id", "").isdigit():
        return {}
    a["android_hex"] = f"{int(a['android_id']):016x}"
    return a


def ler_timeline(dados: bytes) -> dict:
    j = json.loads(dados.decode("utf-8-sig"))
    if not isinstance(j, dict):
        raise ValueError("Settings.json da Linha do tempo não é um objeto")

    def quando(v) -> str | None:
        return datas.iso(v) or v or None

    aparelhos = []
    for d in j.get("deviceSettings") or []:
        spec = d.get("deviceSpec") or {}
        mudanca = d.get("latestLocationReportingSettingChange") or {}
        aparelhos.append(
            {
                "nome": d.get("devicePrettyName"),
                "plataforma": d.get("platformType"),
                "modelo": spec.get("model") or spec.get("device"),
                "fabricante": spec.get("manufacturer"),
                "cadastro": quando(d.get("deviceCreationTime")),
                "reportava": d.get("reportingEnabled"),
                "mudou_em": quando(mudanca.get("reportingEnabledModificationTime")),
                "tem_dados": (d.get("deviceActiveness") or {}).get("hasSavedTimelineData"),
            }
        )
    retencao = j.get("retentionControl") or {}
    r = {
        "ligada": j.get("timelineEnabled"),
        "criada": quando(j.get("createdTime")),
        "modificada": quando(j.get("modifiedTime")),
        "apagada_em": quando(j.get("timelineDeletionTime")),
        "retencao_dias": retencao.get("retentionWindowDays"),
        "reportou_localizacao": j.get("hasReportedLocations"),
        "aparelhos": [{k: v for k, v in a.items() if v is not None} for a in aparelhos],
    }
    return {k: v for k, v in r.items() if v is not None}


def _igual(a: str | None, b: str | None) -> bool:
    return bool(a and b) and a.strip().lower() == b.strip().lower()


def unir(fichas: list[dict], localizacao: dict | None) -> tuple[list[dict], dict | None]:
    """Um aparelho por Android ID (a ficha com a conexão mais recente). O que a Linha do tempo diz de um aparelho entra
    nele quando o nome ou o modelo aponta um só; senão continua em ``localizacao.aparelhos``."""
    por_id: dict[str, dict] = {}
    for f in sorted(fichas, key=lambda a: (a["android_id"], a.get("ultima_conexao") or "", a.get("zip") or "")):
        por_id[f["android_id"]] = f
    aparelhos = [dict(por_id[k]) for k in sorted(por_id)]
    if not localizacao:
        return aparelhos, localizacao
    sobram = []
    for d in localizacao.get("aparelhos") or []:
        alvo = [a for a in aparelhos if _igual(a.get("nome_amigavel"), d.get("nome"))] or [
            a for a in aparelhos if _igual(a.get("modelo"), d.get("modelo"))
        ]
        if len(alvo) == 1 and "localizacao" not in alvo[0]:
            alvo[0]["localizacao"] = d
        else:
            sobram.append(d)
    return aparelhos, localizacao | {"aparelhos": sobram}
