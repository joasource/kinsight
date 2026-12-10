"""Cruzamentos dos dados do Google: o aparelho (IMEI) que também veio num UFDR, as contas que estão no mesmo aparelho e
os IPs usados por contas diferentes. São avisos para o analista: nada é juntado."""

from __future__ import annotations

import contextlib
import ipaddress
import json
import re
import sqlite3
from collections import defaultdict

from kinsight.query import FONTES_FORA, ativa, principal


def imei14(texto: str | None) -> str | None:
    """Os 14 primeiros dígitos (TAC + série): o 15º é verificador e às vezes falta ou vem recalculado."""
    d = re.sub(r"\D", "", texto or "")
    return d[:14] if 14 <= len(d) <= 17 else None


def _imeis_no_json(o, dentro: bool = False) -> list[str]:
    """Todo valor sob uma chave com "imei" no nome (o UFDR guarda os demais metadados do aparelho soltos)."""
    if isinstance(o, dict):
        return [x for k, v in o.items() for x in _imeis_no_json(v, dentro or "imei" in str(k).lower())]
    if isinstance(o, list):
        return [x for v in o for x in _imeis_no_json(v, dentro)]
    return re.findall(r"(?<!\d)\d{14,17}(?!\d)", str(o)) if dentro else []


def imeis_ufdr(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    """IMEI (14 dígitos) → fontes ativas de extração de aparelho que o têm."""
    saida: dict[str, dict[int, dict]] = defaultdict(dict)
    for r in conn.execute(
        "SELECT f.id, f.rotulo, ap.modelo, ap.imei, ap.detalhes FROM aparelhos ap JOIN fontes f ON f.id = ap.fonte_id "
        "WHERE f.fora_em IS NULL ORDER BY f.id"
    ):
        valores = re.split(r"[,;/]", r["imei"] or "")
        with contextlib.suppress(ValueError):
            valores += _imeis_no_json(json.loads(r["detalhes"] or "{}"))
        for v in valores:
            if chave := imei14(v):
                saida[chave][r["id"]] = {"fonte_id": r["id"], "rotulo": r["rotulo"], "modelo": r["modelo"]}
    return {k: list(v.values()) for k, v in sorted(saida.items())}


def _fontes_google(conn: sqlite3.Connection) -> list[tuple[sqlite3.Row, dict]]:
    return [
        (f, json.loads(f["parametros"] or "{}"))
        for f in conn.execute(
            "SELECT id, rotulo, parametros FROM fontes WHERE tipo = 'google_telematico' AND fora_em IS NULL ORDER BY id"
        )
    ]


def _citacoes(conn: sqlite3.Connection, chave: str) -> tuple[int, str | None]:
    """Quantos itens citam o IMEI no texto, e o valor como está no filtro ``identificador=imei:…``."""
    r = conn.execute(
        "SELECT count(DISTINCT i.audio_id), min(i.valor_norm) FROM identificadores i "
        "JOIN audios a ON a.id = i.audio_id WHERE i.tipo = 'imei' AND substr(i.valor_norm, 1, 14) = ? "
        f"AND {ativa()} AND {principal()}",
        (chave,),
    ).fetchone()
    return r[0], r[1]


def citacoes_imei(conn: sqlite3.Connection, chave: str) -> tuple[int, str | None]:
    """Quantos itens citam o IMEI (14 dígitos) e o valor como está no filtro ``identificador=imei:…``."""
    return _citacoes(conn, chave)


def aparelhos_google(conn: sqlite3.Connection) -> list[dict]:
    """Cada aparelho de cada fonte Google ativa, com o que se achou dele no resto do caso."""
    ufdr = imeis_ufdr(conn)
    fontes = _fontes_google(conn)
    por_email: dict[str, int] = {}
    for f, par in fontes:
        por_email.setdefault(par.get("email") or "", f["id"])
    saida = []
    for f, par in fontes:
        for ap in par.get("aparelhos") or []:
            chaves = sorted({c for i in ap.get("imeis") or [] if (c := imei14(i))})
            mesmo = {x["fonte_id"]: x | {"imei": c} for c in chaves for x in ufdr.get(c, [])}
            citado = [(n, v) for c in chaves for n, v in [_citacoes(conn, c)] if n]
            saida.append(
                {
                    "fonte_id": f["id"],
                    "email": par.get("email"),
                    "android_id": ap["android_id"],
                    "modelo": ap.get("modelo"),
                    "mesmo_aparelho": [mesmo[k] for k in sorted(mesmo)],
                    "citado": [{"valor": v, "itens": n} for n, v in citado],
                    "outras_contas": [
                        {"email": e, "fonte_id": por_email.get(e)}
                        for e in ap.get("contas") or []
                        if e != par.get("email")
                    ],
                }
            )
    return saida


def _rede64(ip: str) -> str | None:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if a.version != 6 or a.ipv4_mapped:
        return None
    return str(ipaddress.ip_network(f"{ip}/64", strict=False))


def ips_comuns(conn: sqlite3.Connection) -> list[dict]:
    """IPs presentes em acessos de contas (fontes) diferentes. IPv4 só igual (atrás de CGNAT e sem porta, nem o igual
    individualiza). IPv6 também pela rede /64, mostrada à parte: só quando junta endereços diferentes."""
    emails = {f["id"]: par.get("email") for f, par in _fontes_google(conn)}
    por_ip: dict[str, dict[int, list]] = defaultdict(dict)
    for r in conn.execute(
        "SELECT ip, fonte_id, count(*) AS n, min(ts_utc) AS primeiro, max(ts_utc) AS ultimo FROM acessos_conta "
        f"WHERE fonte_id NOT IN {FONTES_FORA} GROUP BY ip, fonte_id ORDER BY ip, fonte_id"
    ):
        por_ip[r["ip"]][r["fonte_id"]] = [r["n"], r["primeiro"], r["ultimo"]]

    def linha(tipo: str, ip: str, fontes: dict[int, list], ips: list[str]) -> dict:
        return {
            "tipo": tipo,
            "ip": ip,
            "ips": ips,
            "acessos": sum(v[0] for v in fontes.values()),
            "fontes": [
                {"fonte_id": i, "email": emails.get(i), "acessos": v[0], "primeiro": v[1], "ultimo": v[2]}
                for i, v in sorted(fontes.items())
            ],
        }

    saida = [linha("ip", ip, f, [ip]) for ip, f in sorted(por_ip.items()) if len(f) > 1]
    redes: dict[str, list[str]] = defaultdict(list)
    for ip in sorted(por_ip):
        if rede := _rede64(ip):
            redes[rede].append(ip)
    for rede, ips in sorted(redes.items()):
        juntas: dict[int, list] = {}
        for ip in ips:
            for fid, (n, ini, fim) in por_ip[ip].items():
                v = juntas.setdefault(fid, [0, ini, fim])
                v[0], v[1], v[2] = v[0] + n, min(v[1], ini), max(v[2], fim)
        if len(ips) > 1 and len(juntas) > 1:
            saida.append(linha("rede", rede, juntas, ips))
    saida.sort(key=lambda x: (x["tipo"] != "ip", -len(x["fontes"]), -x["acessos"], x["ip"]))
    return saida
