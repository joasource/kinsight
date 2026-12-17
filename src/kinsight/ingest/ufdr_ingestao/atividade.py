"""Atividade do aparelho no UFDR: ligar/desligar, abrir app, notificação, Bluetooth e tráfego de rede.

Esses modelos do ``report.xml`` (``PoweringEvent``, ``DeviceEvent``, ``AppsUsageLog``, ``Notification``,
``DeviceConnectivity``, ``NetworkUsage``, ``WirelessNetwork``) não são mensagens: vão para a tabela própria
``atividade_aparelho`` (v47), longe de ``audios``, das contagens e da triagem da IA. O mesmo evento costuma vir por dois
caminhos (o desligamento aparece como ``PoweringEvent`` e como ``DeviceEvent``), então a linha é única por
tipo, instante, ação, app e rede.

O que cada tipo diz e o que não diz: o registro de uso (Digital Wellbeing, KnowledgeC) guarda poucas semanas e falha em
economia de bateria, e o tráfego de rede vem em janelas de horas, com bytes por app, não é prova de que alguém abriu o
app. Quem mostra os dados precisa dizer isso (ver ``kinsight.atividade_aparelho``)."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from collections.abc import Callable
from datetime import datetime
from typing import Any

from kinsight.db import now_iso
from kinsight.ingest.ufdr import modelos

ATIVIDADE_MODELOS = {
    "PoweringEvent",
    "DeviceEvent",
    "AppsUsageLog",
    "Notification",
    "DeviceConnectivity",
    "NetworkUsage",
    "WirelessNetwork",
}
COLUNAS = [
    "tipo",
    "ts_epoch",
    "ts_utc",
    "fim_epoch",
    "app",
    "origem",
    "acao",
    "valor",
    "rede",
    "bytes_rx",
    "bytes_tx",
    "modo",
    "detalhes",
    "modelo_id",
]


def _epoch(d: Any) -> int | None:
    return int(d.timestamp()) if isinstance(d, datetime) else None


def _utc(d: Any) -> str | None:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if isinstance(d, datetime) else None


def _txt(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, list):
        v = "; ".join(str(x) for x in v if x not in (None, ""))
    v = str(v).strip()
    return v or None


def _bool(v: Any) -> bool:
    return v if isinstance(v, bool) else str(v).strip().lower() == "true"


def _int(v: Any) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _energia(texto: str | None) -> str | None:
    """ "Off", "Power off", "Shutdown" → desligou; "On", "Power on", "Boot" → ligou; o resto fica como veio."""
    if not texto:
        return None
    t = texto.lower()
    if "off" in t or "shut" in t:
        return "desligou"
    if t.split()[-1] == "on" or "boot" in t or "start" in t:
        return "ligou"
    return texto


def _linha(m: dict, tipo: str, **c: Any) -> dict:
    d = {k: None for k in COLUNAS} | {"tipo": tipo, "modelo_id": m.get("_id")}
    ini = c.pop("inicio", None)
    d |= c | {"ts_epoch": _epoch(ini), "ts_utc": _utc(ini)}
    if isinstance(d.get("detalhes"), dict):
        extra = {k: v for k, v in d["detalhes"].items() if v not in (None, "", [], False)}
        d["detalhes"] = json.dumps(extra, ensure_ascii=False, sort_keys=True) if extra else None
    return d


def linha_do_modelo(m: dict) -> dict | None:
    """O modelo do relatório como linha de ``atividade_aparelho`` (chaves de ``COLUNAS``); ``None`` se não for útil."""
    t = m.get("_tipo")
    origem = _txt(m.get("Source"))
    if t == "PoweringEvent":
        evento = _txt(m.get("Event"))
        return _linha(
            m,
            "energia",
            inicio=m.get("TimeStamp"),
            origem=origem,
            acao=_energia(evento),
            valor=f"{_txt(m.get('Element')) or 'Aparelho'}: {evento}" if evento else None,
        )
    if t == "DeviceEvent":
        tipo_ev, valor = _txt(m.get("EventType")), _txt(m.get("Value"))
        if tipo_ev == "PowerEvent":
            return _linha(m, "energia", inicio=m.get("StartTime"), origem=origem, acao=_energia(valor), valor=valor)
        return _linha(m, "evento", inicio=m.get("StartTime"), origem=origem, acao=tipo_ev, valor=valor)
    if t == "AppsUsageLog":
        return _linha(
            m,
            "app",
            inicio=m.get("StartTime"),
            origem=origem,
            app=_txt(m.get("Identifier")),
            acao=_txt(m.get("Action")),
            detalhes={"informacao": _txt(m.get("AdditionalInfo"))},
        )
    if t == "Notification":
        notas = _txt(m.get("Notes"))
        app = notas.split("Notification From:", 1)[1].strip() if notas and "Notification From:" in notas else None
        return _linha(
            m,
            "notificacao",
            inicio=m.get("TimeStamp"),
            origem=origem,
            app=app,
            valor=_txt(m.get("Title")) or notas,
            detalhes={"corpo": _txt(m.get("Body"))},
        )
    if t == "DeviceConnectivity":
        metodo, natureza = _txt(m.get("ConnectivityMethod")), _txt(m.get("ConnectivityNature"))
        return _linha(
            m,
            "conexao",
            inicio=m.get("StartTime"),
            origem=origem,
            acao=" ".join(x for x in (metodo, natureza) if x) or None,
            valor=_txt(m.get("DeviceName")),
            detalhes={"tipo_dispositivo": _txt(m.get("DeviceType"))},
        )
    if t == "NetworkUsage":
        return _linha(
            m,
            "rede",
            inicio=m.get("DateStarted"),
            fim_epoch=_epoch(m.get("DateEnded")),
            origem=origem,
            app=_txt(m.get("ApplicationId")),
            rede=_txt(m.get("SSId")),
            bytes_rx=_int(m.get("NumberOfBytesReceived")),
            bytes_tx=_int(m.get("NumberOfBytesSent")),
            modo=_txt(m.get("UsageMode")),
            detalhes={"roaming": _bool(m.get("IsRoaming")), "conexao": _txt(m.get("NetworkConnectionType"))},
        )
    if t == "WirelessNetwork":
        return _linha(
            m,
            "wifi",
            inicio=m.get("LastConnection"),
            origem=origem,
            rede=_txt(m.get("SSId")),
            detalhes={"seguranca": _txt(m.get("SecurityMode")), "bssid": _txt(m.get("BSSId"))},
        )
    return None


class Coletor:
    """Junta as linhas de uma fonte sem repetir o mesmo evento e as grava de uma vez."""

    def __init__(self) -> None:
        self._vistas: set[tuple] = set()
        self.linhas: list[dict] = []

    def somar(self, m: dict) -> None:
        d = linha_do_modelo(m)
        if d is None:
            return
        if d["tipo"] == "energia" and d["acao"] in ("ligou", "desligou"):
            chave = (d["tipo"], d["ts_epoch"], d["acao"])  # PoweringEvent e DeviceEvent contam o mesmo desligamento
        else:
            chave = tuple(d[c] for c in COLUNAS if c not in ("origem", "detalhes", "modelo_id", "ts_utc"))
        if chave in self._vistas:
            return
        self._vistas.add(chave)
        self.linhas.append(d)

    def gravar(self, conn: sqlite3.Connection, fonte_id: int) -> dict[str, int]:
        """Troca o que a fonte tinha (reimportar não duplica) e devolve quantas linhas entraram por tipo."""
        conn.execute("DELETE FROM atividade_aparelho WHERE fonte_id = ?", (fonte_id,))
        ordem = sorted(
            self.linhas, key=lambda d: (d["ts_epoch"] is None, d["ts_epoch"] or 0, d["tipo"], d["modelo_id"] or "")
        )
        marcas = ", ".join("?" * (len(COLUNAS) + 1))
        conn.executemany(
            f"INSERT INTO atividade_aparelho(fonte_id, {', '.join(COLUNAS)}) VALUES ({marcas})",
            [(fonte_id, *(d[c] for c in COLUNAS)) for d in ordem],
        )
        por_tipo: dict[str, int] = {}
        for d in ordem:
            por_tipo[d["tipo"]] = por_tipo.get(d["tipo"], 0) + 1
        return dict(sorted(por_tipo.items()))


def importar_de_ufdr(
    conn: sqlite3.Connection, caminho: str, fonte_id: int, progresso: Callable[[int], None] | None = None
) -> dict[str, int]:
    """Lê só os modelos de atividade do UFDR (fonte já importada) e os grava; não mexe nas mensagens."""
    col = Coletor()
    with zipfile.ZipFile(caminho) as zf:
        for n, m in enumerate(modelos(zf, ATIVIDADE_MODELOS), 1):
            col.somar(m)
            if progresso and n % 500 == 0:
                progresso(n)
    por_tipo = col.gravar(conn, fonte_id)
    registrar(conn, fonte_id, por_tipo)
    return por_tipo


def registrar(conn: sqlite3.Connection, fonte_id: int, por_tipo: dict[str, int]) -> None:
    """Anota na fonte que a atividade foi lida (e quando), para a interface saber que "zero" é resultado."""
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    par["atividade_aparelho"] = {"lido_em": now_iso(), "por_tipo": por_tipo}
    conn.execute("UPDATE fontes SET parametros = ? WHERE id = ?", (json.dumps(par, ensure_ascii=False), fonte_id))
