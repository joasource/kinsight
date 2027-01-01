"""Cruzamento entre as fontes de um caso (depois de importadas).

Responde, para um caso com mais de uma fonte (aparelhos, backups):

- **entre os aparelhos**: as conversas de um titular com o outro, vistas de cada lado — quantas mensagens cada
  lado tem, quantas são as mesmas e quantas **só um lado tem** (pode ser mensagem apagada no outro aparelho ou
  período fora da outra extração; o período de cada lado acompanha);
- **grupos em comum**: o mesmo grupo extraído de mais de um aparelho, com a mesma conta de cada lado;
- **contas diferentes no mesmo aparelho**: a conversa ou o grupo visto por duas contas que estão só num aparelho
  (dois WhatsApps no mesmo celular) não é cruzamento entre aparelhos e vai numa lista à parte;
- **números em comum**: terceiros que aparecem em mais de uma fonte, com o nome que cada aparelho dá a eles
  (agenda, perfil, participante), as conversas e os grupos de cada lado;
- **arquivos em comum**: o mesmo arquivo (SHA-256) em fontes diferentes fora da mesma mensagem (não são
  duplicatas: circulou entre os aparelhos ou chegou aos dois por outro caminho).

Só as fontes ativas entram (a fonte deixada fora do caso some do cruzamento; ver ``kinsight.fontes_ativas``).

Telefones são comparados por ``chave_telefone`` (com/sem DDI, com/sem o nono dígito).
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from itertools import combinations

from kinsight.ingest.duplicatas import origem_das_fontes, sql_origem
from kinsight.ingest.google.cruzar import aparelhos_google, dados_google
from kinsight.ingest.paths import format_phone
from kinsight.ingest.sobreposicao import chave_telefone, telefone_da_conta
from kinsight.query import ativa, principal

LIMITE_NUMEROS = 3000
LIMITE_ARQUIVOS = 200

# Caso portátil: com ``pacote=True`` o cruzamento vale só para os itens da tabela temporária ``temp.portatil_itens``
# (export/portatil/itens_pacote.py), sem nada do que o recorte tirou. Sem ``pacote`` o resultado é o de sempre.
_NO_PACOTE = "SELECT id FROM temp.portatil_itens"


def _so_pacote(pacote: bool, alias: str = "a") -> str:
    return f" AND {alias}.id IN ({_NO_PACOTE})" if pacote else ""


def _principal(pacote: bool) -> str:
    """A cópia só some quando a principal também está no pacote (senão ela é a única que o pacote tem da mensagem)."""
    if not pacote:
        return principal()
    return f"(a.duplicata_de IS NULL OR a.duplicata_de NOT IN ({_NO_PACOTE}))"


def _fontes(conn: sqlite3.Connection, pacote: bool = False) -> list[dict]:
    out = []
    # No pacote: só as fontes que têm item nele, com a contagem do que o pacote leva.
    itens = f"(SELECT count(*) FROM audios a WHERE a.fonte_id = f.id{_so_pacote(True)})" if pacote else "f.itens"
    so_com_item = f" AND EXISTS (SELECT 1 FROM audios a WHERE a.fonte_id = f.id{_so_pacote(True)})" if pacote else ""
    for f in conn.execute(
        f"SELECT f.id, f.tipo, f.rotulo, {itens} AS itens, ap.modelo, ap.nome AS aparelho, ap.imei "
        f"FROM fontes f LEFT JOIN aparelhos ap ON ap.fonte_id = f.id WHERE f.fora_em IS NULL{so_com_item} "
        "ORDER BY f.id"
    ):
        d = dict(f)
        d["titulares"] = [
            dict(
                numero=r["numero"], telefone=format_phone(telefone_da_conta(r["numero"])), nome=r["nome"], app=r["app"]
            )
            for r in conn.execute(
                "SELECT DISTINCT k.numero, coalesce(k.rotulo, k.nome) AS nome, k.app FROM audios a "
                "JOIN contas k ON k.id = a.conta_id WHERE a.fonte_id = ? AND coalesce(k.app, "
                f"'whatsapp') IN ('whatsapp', 'telefone', 'sms'){_so_pacote(pacote)} ORDER BY k.numero",
                (f["id"],),
            )
            if telefone_da_conta(r["numero"])
        ]
        out.append(d)
    return out


def _aparelhos(conn: sqlite3.Connection) -> dict[int, str]:
    """Fonte ativa do caso → aparelho (IMEI; sem ele a própria fonte): duas extrações do mesmo celular são um só."""
    origem = origem_das_fontes(conn)
    return {
        r["id"]: r["imei"] or f"fonte {origem.get(r['id'], r['id'])}"
        for r in conn.execute(
            "SELECT f.id, ap.imei FROM fontes f LEFT JOIN aparelhos ap ON ap.fonte_id = f.id WHERE f.fora_em IS NULL"
        )
    }


def _fontes_das_conversas(conn: sqlite3.Connection, conversas: list[int], pacote: bool = False) -> list[int]:
    """Fontes ativas com qualquer item (avisos de sistema inclusive) nas conversas."""
    marcas = ",".join("?" * len(conversas))
    return [
        r[0]
        for r in conn.execute(
            f"SELECT DISTINCT a.fonte_id FROM audios a WHERE a.conversa_id IN ({marcas}) AND a.fonte_id IS NOT NULL "
            f"AND {ativa()}{_so_pacote(pacote)} ORDER BY a.fonte_id",
            conversas,
        )
    ]


def _lados(conn: sqlite3.Connection, dialogo_id: int, aparelho: dict[int, str], pacote: bool = False) -> dict:
    """Cada conversa do diálogo, com o que só ela tem (mensagem sem a mesma do outro lado).

    No pacote, "a mesma do outro lado" é decidida pelo caso (a cópia existe mesmo que o recorte a tenha tirado): do
    contrário a mensagem cuja cópia ficou de fora apareceria como "só neste lado", que a tela explica como apagada no
    outro aparelho. As contagens, o período e as apagadas são só do que o pacote leva.

    ``so_no_periodo`` é a parte de ``so_neste`` cujo horário cai entre a primeira e a última mensagem de outro lado,
    em outro aparelho: só ela pode indicar apagamento (fora disso a outra extração pode simplesmente não cobrir a
    data). Sem horário não conta. No pacote, o período do outro lado é o do caso, pela mesma razão acima."""
    conversas = [
        dict(r)
        for r in conn.execute(
            """
        SELECT c.id, c.jid, c.tipo, coalesce(c.rotulo, c.nome) AS nome, k.numero AS conta,
               coalesce(k.rotulo, k.nome) AS conta_nome
        FROM conversas c LEFT JOIN contas k ON k.id = c.conta_id WHERE c.dialogo_id = ? ORDER BY c.id""",
            (dialogo_id,),
        )
    ]
    onde: dict[int, set[int]] = defaultdict(set)  # mensagem (principal) → conversas que a têm, no caso todo
    no_pacote: dict[int, set[int]] = defaultdict(set)  # mensagem → conversas em que o pacote a leva
    por_conv: dict[int, dict] = {}
    horarios: dict[int, list[int]] = defaultdict(list)  # mensagem → horários dos registros dela
    aparelhos: dict[int, set[str]] = defaultdict(set)  # mensagem → aparelhos que a têm
    periodo: dict[tuple[int, str], tuple[int, int]] = {}  # (conversa, aparelho) → primeiro e último horário
    for c in conversas:
        r = conn.execute(
            "SELECT count(*) AS n, min(ts_local) AS de, max(ts_local) AS ate, "
            "group_concat(DISTINCT fonte_id) AS fontes, sum(deleted = 1 OR carved = 1) AS apagadas "
            f"FROM audios a WHERE conversa_id = ? AND tipo != 'sistema' AND {ativa()}{_so_pacote(pacote)}",
            (c["id"],),
        ).fetchone()
        por_conv[c["id"]] = dict(r)
        marca = f", (a.id IN ({_NO_PACOTE}))" if pacote else ", 1"
        for k, dentro, fonte, ts in conn.execute(
            f"SELECT coalesce(duplicata_de, id){marca}, fonte_id, ts_epoch FROM audios a WHERE conversa_id = ? "
            f"AND tipo != 'sistema' AND {ativa()}",
            (c["id"],),
        ):
            onde[k].add(c["id"])
            onde_esta = aparelho.get(fonte, f"fonte {fonte}")
            aparelhos[k].add(onde_esta)
            if ts is not None:
                horarios[k].append(ts)
                de, ate = periodo.get((c["id"], onde_esta), (ts, ts))
                periodo[c["id"], onde_esta] = (min(de, ts), max(ate, ts))
            if dentro:
                no_pacote[k].add(c["id"])
    so: dict[int, int] = defaultdict(int)
    so_periodo: dict[int, int] = defaultdict(int)
    comuns = 0
    for k, convs in onde.items():
        if not no_pacote[k]:
            continue
        if len(convs) == 1:
            conversa = next(iter(convs))
            so[conversa] += 1
            so_periodo[conversa] += any(
                de <= ts <= ate
                for (outra, ap), (de, ate) in periodo.items()
                if outra != conversa and ap not in aparelhos[k]
                for ts in horarios[k]
            )
        else:
            comuns += 1
    for c in conversas:
        r = por_conv[c["id"]]
        c.update(
            itens=r["n"],
            de=r["de"],
            ate=r["ate"],
            apagadas=r["apagadas"] or 0,
            so_neste=so[c["id"]],
            so_no_periodo=so_periodo[c["id"]],
            fontes=sorted(int(x) for x in str(r["fontes"]).split(",")) if r["fontes"] else [],
            conta_telefone=format_phone(telefone_da_conta(c["conta"])) or c["conta"],
        )
    return {"comuns": comuns, "lados": conversas}


def _numeros(
    conn: sqlite3.Connection, titulares: set[str], aparelho: dict[int, str], pacote: bool = False, agenda: bool = True
) -> list[dict]:
    """Terceiros vistos em mais de um aparelho, com o que cada fonte sabe deles (duas extrações do mesmo
    aparelho têm a mesma agenda: isso não é "em comum").

    No pacote só contam as conversas e os grupos que ele leva; a agenda do aparelho descreve o caso, não o recorte,
    e no pacote parcial fica de fora (``agenda=False``), como nos módulos Contatos e Pessoas.

    Devolve a lista inteira: o corte em ``LIMITE_NUMEROS`` é de quem chama, depois de contar os pares de fontes."""
    por: dict[str, dict[int, dict]] = defaultdict(dict)
    exibir: dict[str, str] = {}

    def no(tel: str | None, fonte: int) -> dict | None:
        k = chave_telefone(tel)
        if not k or k in titulares:
            return None
        exibir.setdefault(k, tel)
        return por[k].setdefault(
            fonte, {"nomes": set(), "conversas": set(), "grupos": set(), "itens": 0, "contato": False}
        )

    for r in conn.execute(f"""
            SELECT a.fonte_id, c.id, c.numero, coalesce(c.rotulo, c.nome) AS nome, count(*) AS n
            FROM audios a JOIN conversas c ON c.id = a.conversa_id
            WHERE c.tipo = 'individual' AND c.numero IS NOT NULL AND {_principal(pacote)} AND {ativa()}
              {_so_pacote(pacote)}
            GROUP BY a.fonte_id, c.id"""):
        if d := no(r["numero"], r["fonte_id"]):
            d["conversas"].add(r["id"])
            d["itens"] += r["n"]
            if r["nome"]:
                d["nomes"].add(r["nome"])
    dos_grupos = (
        " AND m.conversa_id IN (SELECT DISTINCT a.conversa_id FROM audios a "
        f"WHERE a.conversa_id IS NOT NULL{_so_pacote(True)})"
        if pacote
        else ""
    )
    for r in conn.execute(
        "SELECT fonte_id, conversa_id, telefone, nome FROM conversa_membros m "
        f"WHERE telefone IS NOT NULL AND fonte_id IS NOT NULL AND {ativa('m.fonte_id')}{dos_grupos}"
    ):
        if d := no(r["telefone"], r["fonte_id"]):
            d["grupos"].add(r["conversa_id"])
            if r["nome"]:
                d["nomes"].add(r["nome"])
    for r in (
        ()
        if not agenda
        else conn.execute(
            "SELECT c.fonte_id, c.nome, i.valor_norm FROM contato_ids i "
            "JOIN contatos c ON c.id = i.contato_id "
            f"WHERE i.tipo = 'telefone' AND {ativa('c.fonte_id')}"
        )
    ):
        if d := no(r["valor_norm"], r["fonte_id"]):
            d["contato"] = True
            if r["nome"]:
                d["nomes"].add(r["nome"].strip())
    rotulos = {
        chave_telefone(r["numero"]): r["rotulo"]
        for r in conn.execute("SELECT numero, rotulo FROM conversas WHERE rotulo IS NOT NULL AND numero IS NOT NULL")
    }
    lista = []
    for k, fontes in por.items():
        if len({aparelho.get(f, f) for f in fontes}) < 2:
            continue
        lista.append(
            {
                "telefone": format_phone(exibir[k]),
                "numero": exibir[k],
                "rotulo": rotulos.get(k),
                "por_fonte": {
                    f: {
                        "nomes": sorted(d["nomes"])[:6],
                        "conversas": sorted(d["conversas"]),
                        "grupos": len(d["grupos"]),
                        "itens": d["itens"],
                        "contato": d["contato"],
                    }
                    for f, d in sorted(fontes.items())
                },
                "conversas": sorted({c for d in fontes.values() for c in d["conversas"]}),
                "fontes_com_conversa": sum(1 for d in fontes.values() if d["conversas"]),
                "itens": sum(d["itens"] for d in fontes.values()),
            }
        )
    # Mais relevante: conversa direta em mais fontes, depois volume, depois presença em grupos (desempate: número).
    lista.sort(
        key=lambda x: (
            -x["fontes_com_conversa"],
            -x["itens"],
            -sum(v["grupos"] for v in x["por_fonte"].values()),
            x["numero"],
        )
    )
    return lista


def _ocorrencia_de_arquivo(pacote: bool) -> str:
    """O que conta como ocorrência de um arquivo (a contagem e a lista mostrada usam a mesma regra)."""
    return (
        f"{_principal(pacote)} AND {ativa()} AND a.tipo NOT IN ('figurinha', 'sistema') "
        f"AND coalesce(a.tamanho, 1) > 0 AND coalesce(a.app, '') != 'aparelho'{_so_pacote(pacote)}"
    )


def _arquivos(conn: sqlite3.Connection, pacote: bool = False) -> tuple[int, list[dict]]:
    """O mesmo arquivo em fontes diferentes, fora da mesma mensagem (as duplicatas não entram)."""
    de_origem = sql_origem("a.fonte_id", origem_das_fontes(conn))
    rows = conn.execute(f"""
        SELECT upper(x.sha256) AS sha, count(DISTINCT x.fonte_id) AS fontes, count(*) AS n, max(x.tipo) AS tipo
        FROM (SELECT a.sha256, a.fonte_id, a.tipo, coalesce(nullif(ap.imei, ''), 'fonte ' || {de_origem}) AS aparelho
              FROM audios a LEFT JOIN aparelhos ap ON ap.fonte_id = a.fonte_id
              WHERE a.sha256 IS NOT NULL AND {_ocorrencia_de_arquivo(pacote)}) x
        GROUP BY upper(x.sha256) HAVING count(DISTINCT x.aparelho) > 1 ORDER BY n DESC, sha""").fetchall()
    out = []
    for r in rows[:LIMITE_ARQUIVOS]:
        itens = [
            dict(i)
            for i in conn.execute(
                "SELECT a.id, a.fonte_id, a.conversa_id, a.ts_local, a.tipo, "
                "coalesce(c.rotulo, c.nome, c.numero, c.jid) AS conversa "
                "FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id WHERE upper(a.sha256) = ? AND "
                f"{_ocorrencia_de_arquivo(pacote)} ORDER BY a.ts_epoch, a.id",
                (r["sha"],),
            )
        ]
        out.append({"sha256": r["sha"], "tipo": r["tipo"], "fontes": r["fontes"], "itens": itens})
    return len(rows), out


def _pares(
    conn: sqlite3.Connection,
    aparelho: dict[int, str],
    fontes: list[int],
    numeros: list[dict],
    grupos: list[dict],
    entre: list[dict],
    pacote: bool = False,
) -> list[dict]:
    """O que cada par de fontes de aparelhos diferentes tem em comum (o mapa da página), sobre as listas inteiras."""
    arquivos: dict[str, set[int]] = defaultdict(set)
    for sha, fonte in conn.execute(
        "SELECT DISTINCT upper(a.sha256), a.fonte_id FROM audios a WHERE a.sha256 IS NOT NULL AND "
        f"{_ocorrencia_de_arquivo(pacote)}"
    ):
        arquivos[sha].add(fonte)
    out = []
    for a, b in combinations(sorted(fontes), 2):
        if aparelho[a] == aparelho[b]:
            continue
        nos_dois = [n["por_fonte"] for n in numeros if a in n["por_fonte"] and b in n["por_fonte"]]
        out.append(
            {
                "a": a,
                "b": b,
                "numeros": len(nos_dois),
                "numeros_com_conversa": sum(1 for p in nos_dois if p[a]["conversas"] and p[b]["conversas"]),
                "grupos": sum(1 for d in grupos if a in d["fontes"] and b in d["fontes"]),
                "entre": sum(1 for d in entre if a in d["fontes"] and b in d["fontes"]),
                "arquivos": sum(1 for f in arquivos.values() if a in f and b in f),
            }
        )
    return out


def _emails_em_contas(conn: sqlite3.Connection) -> list[dict]:
    """E-mails marcados com ``tambem_nas_contas`` (mesmo Message-ID em contas diferentes), um grupo por Message-ID."""
    grupos: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT a.id, a.fonte_id, a.msg_uid, a.nome, a.ts_local, k.email FROM audios a "
        "LEFT JOIN contas k ON k.id = a.conta_id WHERE a.app = 'email' AND a.msg_uid IN ("
        "SELECT msg_uid FROM audios WHERE app = 'email' AND json_extract(detalhes, '$.tambem_nas_contas') IS NOT NULL) "
        f"AND {ativa()} ORDER BY a.ts_epoch, a.msg_uid, a.id LIMIT 600"
    ):
        g = grupos.setdefault(r["msg_uid"], {"assunto": r["nome"], "ts_local": r["ts_local"], "contas": []})
        g["contas"].append({"item_id": r["id"], "fonte_id": r["fonte_id"], "conta": r["email"]})
    return [g for g in grupos.values() if len({c["conta"] for c in g["contas"]}) > 1][:LIMITE_ARQUIVOS]


def cruzamento(conn: sqlite3.Connection, pacote: bool = False, agenda: bool = True) -> dict:
    """``pacote=True``: só o que os itens de ``temp.portatil_itens`` mostram (Caso portátil; ver o topo do módulo);
    ``agenda=False`` tira a agenda do aparelho dos números em comum (pacote parcial)."""
    fontes = _fontes(conn, pacote)
    out: dict = {"fontes": fontes, "varias": len(fontes) > 1}
    if not pacote and any(f["tipo"] == "google_telematico" for f in fontes):
        # só os aparelhos com algo a dizer: o mesmo IMEI no caso ou outra conta no mesmo aparelho
        achados = [a for a in aparelhos_google(conn) if a["mesmo_aparelho"] or a["citado"] or a["outras_contas"]]
        out["aparelhos_google"] = achados
    # o ofício só de IMEI não cria fonte: o IMEI dele que é de um aparelho do UFDR também é aviso (fora do pacote)
    if not pacote and (
        any(f["tipo"] == "google_telematico" for f in fontes)
        or conn.execute("SELECT 1 FROM consultas_google LIMIT 1").fetchone()
    ):
        d = dados_google(conn)
        if d["imeis_ufdr"] or d["recuperacao"]:
            out["dados_google"] = d
    # contas diferentes, não necessariamente fontes diferentes (fora do pacote, como os aparelhos)
    if not pacote and (emails := _emails_em_contas(conn)):
        out["emails_em_contas"] = emails
    if len(fontes) < 2:
        return out
    titulares = {chave_telefone(telefone_da_conta(t["numero"])) for f in fontes for t in f["titulares"]}
    titulares.discard(None)
    aparelho = _aparelhos(conn)
    entre, grupos, mesmo_aparelho = [], [], []
    for did, tipo, jid in conn.execute(
        "SELECT dialogo_id, max(tipo), max(jid) FROM conversas WHERE dialogo_id IS NOT NULL "
        "GROUP BY dialogo_id ORDER BY dialogo_id"
    ):
        d = _lados(conn, did, aparelho, pacote) | {"dialogo_id": did}
        if pacote:  # só o lado que o pacote leva; com menos de dois não há o que cruzar
            d["lados"] = [lado for lado in d["lados"] if lado["itens"]]
            if len(d["lados"]) < 2:
                continue
        # ``dialogo_id`` liga conversas de contas diferentes; "entre aparelhos" exige que sejam aparelhos diferentes
        d["fontes"] = _fontes_das_conversas(conn, [lado["id"] for lado in d["lados"]], pacote)
        if not d["fontes"]:
            continue
        if tipo == "grupo":
            nome = next((lado["nome"] for lado in d["lados"] if lado["nome"]), None)
            d |= {"jid": jid, "nome": nome}
        if len({aparelho[f] for f in d["fontes"]}) < 2:
            mesmo_aparelho.append(d)
        else:
            (grupos if tipo == "grupo" else entre).append(d)
    grupos.sort(key=lambda g: (-sum(lado["itens"] for lado in g["lados"]), g["dialogo_id"]))
    out["entre_aparelhos"] = entre
    out["grupos"] = grupos
    if mesmo_aparelho:
        out["mesmo_aparelho"] = mesmo_aparelho
    numeros = _numeros(conn, titulares, aparelho, pacote, agenda)
    out["numeros_total"], out["numeros"] = len(numeros), numeros[:LIMITE_NUMEROS]
    out["arquivos_total"], out["arquivos"] = _arquivos(conn, pacote)
    ids = [f["id"] for f in fontes]
    if len({aparelho[f] for f in ids}) > 2:  # com dois aparelhos haveria um par só: a página já o mostra
        out["pares"] = _pares(conn, aparelho, ids, numeros, grupos, entre, pacote)
    out["duplicatas"] = {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT coalesce(duplicata_criterio, '?'), count(*) FROM audios a WHERE duplicata_de IS NOT NULL "
            f"AND {ativa()}{_so_pacote(pacote)} GROUP BY duplicata_criterio"
        )
    }
    return out
