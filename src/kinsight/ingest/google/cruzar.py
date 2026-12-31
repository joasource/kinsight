"""Cruzamentos dos dados do Google: o aparelho (IMEI) que também veio num UFDR, as contas que estão no mesmo aparelho,
os IPs usados por contas diferentes e a recuperação das contas (telefone e e-mail) que aparece no resto do caso. São
avisos para o analista: nada é juntado."""

from __future__ import annotations

import contextlib
import ipaddress
import json
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass

from kinsight.ingest.duplicatas import origem_das_fontes, sem_repetidos
from kinsight.ingest.sobreposicao import chave_telefone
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


def fontes_google(conn: sqlite3.Connection) -> list[tuple[sqlite3.Row, dict]]:
    """As fontes Google ativas (cadastrais e telemáticas), em ordem, com os parâmetros lidos."""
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
    fontes = fontes_google(conn)
    por_email: dict[str, int] = {}
    for f, par in fontes:
        por_email.setdefault(par.get("email") or "", f["id"])
    saida, origem, vistos = [], origem_das_fontes(conn), set()
    for f, par in fontes:
        for ap in par.get("aparelhos") or []:
            chave = (origem.get(f["id"], f["id"]), ap["android_id"])
            if f["id"] in origem and chave in vistos:
                continue  # o mesmo aparelho na outra entrega da conta
            vistos.add(chave)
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


# ─── Recuperação das contas e IMEIs consultados ──────────────────────────────
#
# Um só lugar para o que identifica cada conta Google do caso (o e-mail dela, os e-mails de recuperação, de contato e
# alternativos, o telefone de recuperação e os da conta) e para os IMEIs consultados nos ofícios: os identificadores
# citados, a aba Conta, o Cruzamento e Retornos do Google leem daqui e não podem discordar entre si. Cadastral e
# telemática entram iguais (o SubscriberInfo das duas tem os mesmos campos). Só fontes ativas.

# Do mais ao menos específico: o mesmo valor em dois papéis da mesma conta (o telefone da conta que também é o de
# recuperação, caso comum) aparece uma vez, pelo primeiro.
PAPEIS = {
    "email_conta": "é a conta Google {conta}",
    "email_recuperacao": "e-mail de recuperação da conta Google {conta}",
    "email_contato": "e-mail de contato da conta Google {conta}",
    "email_alternativo": "e-mail alternativo da conta Google {conta}",
    "sms_recuperacao": "telefone de recuperação da conta Google {conta}",
    "telefone": "telefone da conta Google {conta}",
}
RESULTADOS = {"sem_registros": "sem registros", "com_registros": "com registros", "nao_localizado": "não localizado"}


@dataclass(frozen=True)
class ValorConta:
    fonte_id: int
    conta: str  # e-mail da conta (o rótulo da fonte, se faltar)
    tipo: str  # "telefone" | "email", como em ``identificadores``
    chave: str  # o ``valor_norm`` dos identificadores: ``chave_telefone`` ou o e-mail em casefold
    papel: str  # chave de ``PAPEIS``
    valor: str  # como o Google escreveu

    @property
    def rotulo(self) -> str:
        return PAPEIS[self.papel].format(conta=self.conta)


def sem_pais(texto: str | None) -> str:
    """``+5527900000001 [BR]`` → ``+5527900000001``: o Google acrescenta o país ao telefone de recuperação."""
    return re.sub(r"\s*\[[^\]]*\]\s*$", "", texto or "").strip()


def valores_contas(conn: sqlite3.Connection) -> list[ValorConta]:
    """Telefones e e-mails de cada conta Google ativa, normalizados como os identificadores citados (telefone por
    ``chave_telefone``, e-mail em casefold, comparação exata). Ordem: fonte, tipo, chave."""
    ordem = list(PAPEIS)
    melhor: dict[tuple[int, str, str], ValorConta] = {}
    for f, par in fontes_google(conn):
        c = par.get("conta") or {}
        conta = par.get("email") or c.get("email") or f["rotulo"] or f"Fonte {f['id']}"
        candidatos = [
            ("email", "email_conta", par.get("email") or c.get("email")),
            ("email", "email_recuperacao", c.get("email_recuperacao")),
            ("email", "email_contato", c.get("email_contato")),
            *(("email", "email_alternativo", e) for e in c.get("emails_alternativos") or []),
            ("telefone", "sms_recuperacao", sem_pais(c.get("sms_recuperacao"))),
            *(("telefone", "telefone", t.get("numero")) for t in c.get("telefones") or [] if isinstance(t, dict)),
        ]
        for tipo, papel, valor in candidatos:
            if not isinstance(valor, str) or not valor.strip():
                continue
            # e-mail: comparação exata em casefold, como o ``valor_norm`` dos identificadores
            chave = chave_telefone(valor) if tipo == "telefone" else ("@" in valor and valor.strip().casefold())
            if not chave:
                continue
            v = ValorConta(f["id"], conta, tipo, chave, papel, valor.strip())
            atual = melhor.get((f["id"], tipo, chave))
            if atual is None or ordem.index(papel) < ordem.index(atual.papel):
                melhor[(f["id"], tipo, chave)] = v
    return [melhor[k] for k in sorted(melhor)]


def imeis_consultados(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    """IMEI (14 dígitos) → as consultas por IMEI dos ofícios, com o resultado e a conta a que chegaram (só se a fonte
    dela está ativa). Uma por ofício e resultado (o preservado repete o pedido); ordem do ofício."""
    saida: dict[str, list[dict]] = defaultdict(list)
    for r in conn.execute(
        "SELECT c.valor, c.resultado, c.android_id, coalesce(r.rotulo, r.ref_interna) AS oficio, r.ref_interna, "
        "CASE WHEN f.fora_em IS NULL THEN f.id END AS fonte_id, "
        "CASE WHEN f.fora_em IS NULL THEN json_extract(f.parametros, '$.email') END AS email "
        "FROM consultas_google c JOIN retornos_google r ON r.id = c.retorno_id LEFT JOIN fontes f ON f.id = c.fonte_id "
        "WHERE c.tipo = 'imei' ORDER BY r.ref_interna, c.valor, coalesce(c.preservado, 0), c.id"
    ):
        if not (chave := imei14(r["valor"])):
            continue
        d = {
            "valor": r["valor"],
            "oficio": r["oficio"],
            "ref_interna": r["ref_interna"],
            "resultado": r["resultado"],
            "android_id": r["android_id"],
            "fonte_id": r["fonte_id"],
            "email": r["email"],
        }
        if not any(x["oficio"] == d["oficio"] and x["resultado"] == d["resultado"] for x in saida[chave]):
            saida[chave].append(d)
    return dict(sorted(saida.items()))


def rotulo_consulta(c: dict) -> str:
    """ "IMEI consultado no ofício X (sem registros), aparelho da conta Google Y"."""
    txt = f"IMEI consultado no ofício {c['oficio']} ({RESULTADOS.get(c['resultado'], c['resultado'])})"
    return txt + (f", aparelho da conta Google {c['email']}" if c["email"] else "")


def rotulo_ufdr(x: dict) -> str:
    return f"aparelho extraído em {x['rotulo'] or 'Fonte ' + str(x['fonte_id'])}" + (
        f" ({x['modelo']})" if x.get("modelo") else ""
    )


def dados_google(conn: sqlite3.Connection) -> dict:
    """O quadro "Dados do Google" do Cruzamento de fontes:

    - ``imeis_ufdr``: IMEI consultado num ofício que é de um aparelho extraído por UFDR no caso;
    - ``recuperacao``: o mesmo telefone ou e-mail em duas contas Google — de recuperação nas duas
      (``e_conta`` falso) ou a recuperação de uma que é o próprio e-mail da outra (``e_conta`` verdadeiro).

    Avisos, nada é juntado. Ordem determinística (IMEI; tipo e chave)."""
    ufdr = imeis_ufdr(conn)
    imeis = []
    for chave, consultas in imeis_consultados(conn).items():
        if chave in ufdr:
            imeis.append({"imei": consultas[0]["valor"], "consultas": consultas, "ufdr": ufdr[chave]})
    por_valor: dict[tuple[str, str], list[ValorConta]] = defaultdict(list)
    for v in valores_contas(conn):
        por_valor[(v.tipo, v.chave)].append(v)
    recuperacao, origem = [], origem_das_fontes(conn)
    for (tipo, chave), vs in sorted(por_valor.items()):
        # entregas da mesma conta são a mesma conta: cada papel uma vez, o da entrega mais antiga
        unicos: dict[tuple, ValorConta] = {}
        for v in sorted(vs, key=lambda v: v.fonte_id):
            unicos.setdefault((origem.get(v.fonte_id, v.fonte_id), v.papel), v)
        vs = [v for v in vs if unicos[(origem.get(v.fonte_id, v.fonte_id), v.papel)] is v]
        if len({origem.get(v.fonte_id, v.fonte_id) for v in vs}) < 2:
            continue
        recuperacao.append(
            {
                "tipo": tipo,
                "chave": chave,
                "valor": vs[0].valor,
                "e_conta": any(v.papel == "email_conta" for v in vs),
                "contas": [
                    {"fonte_id": v.fonte_id, "conta": v.conta, "papel": v.papel, "rotulo": v.rotulo} for v in vs
                ],
            }
        )
    return {"imeis_ufdr": imeis, "recuperacao": recuperacao}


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
    emails = {f["id"]: par.get("email") for f, par in fontes_google(conn)}
    por_ip: dict[str, dict[int, list]] = defaultdict(dict)
    for r in conn.execute(
        "SELECT ip, fonte_id, count(*) AS n, min(ts_utc) AS primeiro, max(ts_utc) AS ultimo FROM acessos_conta x "
        f"WHERE fonte_id NOT IN {FONTES_FORA} AND {sem_repetidos(conn)} GROUP BY ip, fonte_id ORDER BY ip, fonte_id"
    ):
        por_ip[r["ip"]][r["fonte_id"]] = [r["n"], r["primeiro"], r["ultimo"]]

    origem = origem_das_fontes(conn)

    def contas(fontes) -> int:
        return len({origem.get(i, i) for i in fontes})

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

    saida = [linha("ip", ip, f, [ip]) for ip, f in sorted(por_ip.items()) if contas(f) > 1]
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
        if len(ips) > 1 and contas(juntas) > 1:
            saida.append(linha("rede", rede, juntas, ips))
    saida.sort(key=lambda x: (x["tipo"] != "ip", -len(x["fontes"]), -x["acessos"], x["ip"]))
    return saida
