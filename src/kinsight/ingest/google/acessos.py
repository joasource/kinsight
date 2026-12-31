"""Consulta dos acessos às contas Google (tabela ``acessos_conta``), para a janela, a planilha, o "No mesmo momento" e
o relatório. Só fontes ativas. O horário é o do registro do Google."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from kinsight.export import _limpa_xlsx
from kinsight.ingest.duplicatas import origem_das_fontes, sem_repetidos
from kinsight.ingest.google.conta import lista_logins
from kinsight.query import FONTES_FORA

AVISO = (
    "O Google não informa a porta lógica de origem. Um endereço IPv4 compartilhado (CGNAT) pode atender muitos "
    "assinantes ao mesmo tempo: sem a porta, ele não individualiza o usuário junto à operadora."
)
TIPOS = {
    "login": "Login",
    "logout": "Logout",
    "falha": "Falha de login",
    "outro": "Outro",
    "email": "Ação no Gmail",
    "drive": "Ação no Drive",
    "fotos": "Envio ao Google Fotos",
}

_NAVEGADORES = (
    ("Edg", "Edge"),
    ("OPR", "Opera"),
    ("SamsungBrowser", "Samsung Internet"),
    ("Firefox", "Firefox"),
    ("CriOS", "Chrome"),
    ("Chrome", "Chrome"),
    ("Safari", "Safari"),
)
_SISTEMAS = (
    ("Android", "Android"),
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("iOS", "iOS"),
    ("Windows", "Windows"),
    ("Mac OS", "macOS"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
)


def resumir_agente(ua: str | None) -> str | None:
    """ "Chrome no Windows", "app no Android": só para a leitura rápida; o texto do Google fica ao lado."""
    if not ua:
        return None
    sistema = next((nome for marca, nome in _SISTEMAS if re.search(rf"\b{marca}\b", ua, re.IGNORECASE)), None)
    navegador = None
    if ua.startswith("Mozilla/"):
        navegador = next((nome for marca, nome in _NAVEGADORES if f"{marca}/" in ua), None)
    quem = navegador or "app"
    return f"{quem} no {sistema}" if sistema else (navegador or ua[:60])


def aparelhos_por_id(conn: sqlite3.Connection, fontes: set[int] | None = None) -> dict[str, dict]:
    """Android ID → ficha, de qualquer fonte Google ativa (o login de uma conta no aparelho da ficha de outra).
    ``fontes``: só as fichas destas (o pacote não leva o aparelho nem o IMEI da fonte que ficou de fora)."""
    saida: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT parametros, id FROM fontes WHERE tipo = 'google_telematico' AND fora_em IS NULL ORDER BY id"
    ):
        if fontes is not None and r[1] not in fontes:
            continue
        for ap in json.loads(r[0] or "{}").get("aparelhos") or []:
            saida.setdefault(ap["android_id"], ap)
    return saida


def _epoch_do_dia(dia: str, tz: ZoneInfo, *, fim: bool = False) -> int:
    d = date.fromisoformat(dia) + timedelta(days=1 if fim else 0)
    return int(datetime.combine(d, time(), tz).timestamp()) - (1 if fim else 0)


def _onde(
    tz: ZoneInfo,
    *,
    fonte: int | None = None,
    tipo: str | None = None,
    ip: str | None = None,
    aparelho: str | None = None,
    de: str | None = None,
    ate: str | None = None,
    de_epoch: int | None = None,
    ate_epoch: int | None = None,
) -> tuple[str, list]:
    """``de``/``ate``: dias (AAAA-MM-DD) no fuso do caso."""
    sql, p = [f"x.fonte_id NOT IN {FONTES_FORA}"], []
    for coluna, valor in (("x.fonte_id", fonte), ("x.tipo", tipo), ("x.android_id", aparelho)):
        if valor not in (None, ""):
            sql.append(f"{coluna} = ?")
            p.append(valor)
    if ip:
        sql.append("x.ip LIKE ? ESCAPE '\\'")
        # termina em "*": começa com (a rede de um IPv6, o começo de um IPv4)
        base = ip.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        p.append(base[:-1] + "%" if base.endswith("*") else base)
    if de:
        de_epoch = _epoch_do_dia(de, tz)
    if ate:
        ate_epoch = _epoch_do_dia(ate, tz, fim=True)
    if de_epoch is not None:
        sql.append("x.ts_epoch >= ?")
        p.append(de_epoch)
    if ate_epoch is not None:
        sql.append("x.ts_epoch <= ?")
        p.append(ate_epoch)
    return " AND ".join(sql), p


def listar(
    conn: sqlite3.Connection,
    tz: ZoneInfo,
    *,
    limite: int | None = None,
    inicio: int = 0,
    fichas_de: set[int] | None = None,
    **filtros,
) -> tuple[int, list[dict]]:
    """``(total, linhas)`` em ordem de horário (desempate pelo id)."""
    onde, p = _onde(tz, **filtros)
    if not filtros.get("fonte"):
        onde += f" AND {sem_repetidos(conn)}"
    total = conn.execute(f"SELECT count(*) FROM acessos_conta x WHERE {onde}", p).fetchone()[0]
    sql = (
        "SELECT x.*, k.email AS conta, f.rotulo AS fonte_rotulo, a.zip_nome AS arquivo FROM acessos_conta x "
        "JOIN fontes f ON f.id = x.fonte_id LEFT JOIN contas k ON k.id = x.conta_id "
        f"LEFT JOIN fonte_arquivos a ON a.id = x.arquivo_id WHERE {onde} ORDER BY x.ts_epoch, x.id"
    )
    if limite is not None:
        sql += " LIMIT ? OFFSET ?"
        p = [*p, limite, inicio]
    fichas = aparelhos_por_id(conn, fichas_de)
    linhas = []
    for r in conn.execute(sql, p):
        ficha = fichas.get(r["android_id"]) or {}
        aid = r["android_id"]
        linhas.append(
            {
                "id": r["id"],
                "fonte_id": r["fonte_id"],
                "fonte_rotulo": r["fonte_rotulo"],
                "conta": r["conta"],
                "ts_utc": r["ts_utc"],
                "ts_local": datetime.fromtimestamp(r["ts_epoch"], UTC).astimezone(tz).strftime("%Y-%m-%d %H:%M:%S"),
                "tipo": r["tipo"],
                "tipo_original": r["tipo_original"],
                "ip": r["ip"],
                "android_id": aid,
                "android_hex": f"{int(aid):016x}" if aid and aid.isdigit() else None,
                "aparelho": ficha.get("modelo"),
                "imeis": ficha.get("imeis") or [],
                "idfv": r["idfv"],
                "user_agent": r["user_agent"],
                "agente": resumir_agente(r["user_agent"]),
                "arquivo": r["arquivo"],
                "item_id": r["item_id"],
            }
        )
    return total, linhas


def ultimos_logins(
    conn: sqlite3.Connection, tz: ZoneInfo, *, de_epoch: int | None = None, ate_epoch: int | None = None
) -> list[dict]:
    """Os últimos acessos que o cadastro da conta informa (``Last Logins``), de todas as contas Google ativas, em ordem
    de horário (desempate pela fonte). Só o instante: sem IP nem aparelho, por isso não vão para ``acessos_conta`` (a
    tabela, a planilha e os IPs em comum são dos registros com IP). Valor que não é data e hora fica de fora."""
    saida = []
    origem, vistos = origem_das_fontes(conn), set()
    for r in conn.execute(
        "SELECT id, rotulo, parametros FROM fontes WHERE tipo = 'google_telematico' AND fora_em IS NULL ORDER BY id"
    ):
        par = json.loads(r["parametros"] or "{}")
        conta = par.get("conta") or {}
        email = par.get("email") or conta.get("email") or r["rotulo"] or f"Fonte {r['id']}"
        for v in lista_logins(conta.get("ultimos_logins")):
            try:
                d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            except ValueError:
                continue
            if d.tzinfo is None:
                continue
            ts = int(d.timestamp())
            if (de_epoch is not None and ts < de_epoch) or (ate_epoch is not None and ts > ate_epoch):
                continue
            chave = (origem.get(r["id"], r["id"]), ts)
            if r["id"] in origem and chave in vistos:
                continue
            vistos.add(chave)
            saida.append(
                (
                    ts,
                    r["id"],
                    {
                        "fonte_id": r["id"],
                        "conta": email,
                        "ts_utc": d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "ts_local": d.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S"),
                    },
                )
            )
    return [x for _, _, x in sorted(saida, key=lambda t: (t[0], t[1], t[2]["ts_utc"]))]


def opcoes(conn: sqlite3.Connection) -> dict:
    """As fontes e os aparelhos que aparecem nos acessos, para os filtros."""
    fichas = aparelhos_por_id(conn)
    fontes = [
        dict(r)
        for r in conn.execute(
            "SELECT f.id, f.rotulo, json_extract(f.parametros, '$.email') AS email, count(*) AS acessos "
            "FROM acessos_conta x JOIN fontes f ON f.id = x.fonte_id WHERE f.fora_em IS NULL "
            "GROUP BY f.id ORDER BY f.id"
        )
    ]
    aparelhos = [
        {"android_id": r[0], "modelo": (fichas.get(r[0]) or {}).get("modelo"), "acessos": r[1]}
        for r in conn.execute(
            "SELECT android_id, count(*) FROM acessos_conta x WHERE android_id IS NOT NULL "
            f"AND fonte_id NOT IN {FONTES_FORA} AND {sem_repetidos(conn)} GROUP BY android_id ORDER BY android_id"
        )
    ]
    return {"fontes": fontes, "aparelhos": aparelhos}


def resumo(conn: sqlite3.Connection, tz: ZoneInfo, fonte_id: int) -> dict:
    """Para o relatório: total por tipo, período (no fuso do caso), IPs distintos e falhas de login. Contadas à parte,
    porque não são logins: ações no Gmail e no Drive (``acoes_email``, ``acoes_drive``) e envios ao Google Fotos
    (``envios_fotos``)."""
    por_tipo = dict(
        conn.execute(
            "SELECT tipo, count(*) FROM acessos_conta WHERE fonte_id = ? GROUP BY tipo ORDER BY tipo", (fonte_id,)
        ).fetchall()
    )
    acoes_email = por_tipo.pop("email", 0)
    acoes_drive = por_tipo.pop("drive", 0)
    envios_fotos = por_tipo.pop("fotos", 0)
    ini, fim, ips = conn.execute(
        "SELECT min(ts_epoch), max(ts_epoch), count(DISTINCT ip) FROM acessos_conta WHERE fonte_id = ? "
        "AND tipo NOT IN ('email', 'drive', 'fotos')",
        (fonte_id,),
    ).fetchone()

    def local(ts: int | None) -> str | None:
        return None if ts is None else datetime.fromtimestamp(ts, UTC).astimezone(tz).strftime("%d/%m/%Y %H:%M:%S")

    return {
        "total": sum(por_tipo.values()),
        "por_tipo": por_tipo,
        "falhas": por_tipo.get("falha", 0),
        "inicio": local(ini),
        "fim": local(fim),
        "ips": ips,
        "acoes_email": acoes_email,
        "acoes_drive": acoes_drive,
        "envios_fotos": envios_fotos,
    }


def linhas_planilha(linhas: list[dict], fuso: str) -> list[dict]:
    return [
        {
            "Data e hora (UTC)": x["ts_utc"].replace("T", " ").rstrip("Z"),
            f"Data e hora ({fuso})": x["ts_local"],
            "Conta": x["conta"],
            "Fonte": x["fonte_id"],
            "Tipo": TIPOS[x["tipo"]],
            "Registro do Google": x["tipo_original"],
            "IP": x["ip"],
            "Aparelho": x["aparelho"],
            "Android ID": x["android_id"],
            "Android ID (hex)": x["android_hex"],
            "IMEI": ", ".join(x["imeis"]),
            "IDFV (Apple)": x["idfv"],
            "User agent": x["user_agent"],
            "Arquivo de origem": x["arquivo"],
            "E-mail (item)": x["item_id"],
        }
        for x in linhas
    ]


def gravar_xlsx(conn: sqlite3.Connection, tz: ZoneInfo, destino: str | Path, **filtros) -> int:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    total, linhas = listar(conn, tz, **filtros)
    dados = linhas_planilha(linhas, tz.key)
    wb = Workbook()
    ws = wb.active
    ws.title = "Acessos"
    if dados:
        ws.append(list(dados[0]))
        for i, nome in enumerate(dados[0], 1):
            ws.cell(row=1, column=i).font = Font(bold=True)
            ws.column_dimensions[get_column_letter(i)].width = 60 if nome in ("User agent", "Arquivo de origem") else 22
        for d in dados:
            ws.append([texto_celula(v) for v in d.values()])
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    else:
        ws.append(["(sem acessos)"])
    nota = wb.create_sheet("Leia-me")
    nota.column_dimensions["A"].width = 120
    nota.append([AVISO])
    nota.append([f"Horários em UTC, como o Google registrou, e no fuso do caso ({tz.key})."])
    wb.save(destino)
    return total


def texto_celula(v):
    """Nada que veio do arquivo vira fórmula na planilha."""
    v = _limpa_xlsx(v)
    return "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
