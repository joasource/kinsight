"""O que uma fonte nova tem em comum com o caso (pré-visualização, sem gravar nada).

A "assinatura" da fonte reúne os identificadores que permitem cruzar: titulares, conversas, grupos, números
de terceiros (com os nomes que a fonte dá a eles), identificadores de mensagens e hashes de arquivos. Ela é
colhida na mesma leitura que a pré-visualização do UFDR já faz (``ler_relatorio(..., ao_modelo=...)``) e comparada
com o banco do caso por ``sobreposicao``.

Telefones são comparados por uma chave que tolera as grafias comuns (com/sem DDI 55, com/sem o nono dígito
do celular, que o WhatsApp às vezes omite no JID): ``chave_telefone``.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

from kinsight.ingest.paths import format_phone
from kinsight.ingest.ufdr import NS, app_da_fonte, telefone_do_id

LIMITE_LISTA = 60


def chave_telefone(digitos: str | None) -> str | None:
    """Chave de comparação de telefone: brasileiros viram 55 + DDD + 8 últimos dígitos."""
    d = re.sub(r"\D", "", digitos or "")
    if len(d) in (10, 11) and d[0] != "0":
        d = "55" + d
    if d.startswith("55") and len(d) in (12, 13):
        return d[:4] + d[-8:]
    return d if len(d) >= 8 else None


def telefone_da_conta(numero: str | None) -> str | None:
    """O telefone de uma conta (``contas.numero``: dígitos do WhatsApp ou ``tel:<dígitos>``); None para as
    contas sem telefone (``messenger:…``, ``telefone:aparelho:<IMEI>``, ``aparelho:…``)."""
    n = (numero or "").removeprefix("tel:")
    return n if n.isdigit() else None


@dataclass
class Pessoa:
    exibir: str  # número como a fonte grafou (dígitos)
    nomes: Counter = field(default_factory=Counter)
    individual: int = 0  # conversas individuais com o número
    grupos: int = 0  # grupos em que aparece
    ligacoes: int = 0
    contato: bool = False  # está na agenda / contatos de algum aplicativo


@dataclass
class Assinatura:
    imei: str | None = None
    titulares: dict[str, str] = field(default_factory=dict)  # chave → número exibido
    conversas: set[tuple[str | None, str]] = field(default_factory=set)  # (chave do titular, jid)
    grupos: dict[str, str | None] = field(default_factory=dict)  # jid → nome
    pessoas: dict[str, Pessoa] = field(default_factory=dict)  # chave → pessoa
    uids: set[str] = field(default_factory=set)  # identificadores de mensagens
    shas: set[str] = field(default_factory=set)  # SHA-256 (maiúsculas)

    def titular(self, ident: str | None) -> str | None:
        tel = telefone_do_id(ident)
        k = chave_telefone(tel)
        if k:
            self.titulares.setdefault(k, tel)
        return k

    def pessoa(self, ident: str | None, nome: str | None = None) -> Pessoa | None:
        tel = telefone_do_id(ident)
        k = chave_telefone(tel)
        if not k:
            return None
        p = self.pessoas.setdefault(k, Pessoa(exibir=tel))
        nome = (nome or "").strip()
        if nome and nome != "System Message" and re.sub(r"\D", "", nome) != re.sub(r"\D", "", tel or ""):
            p.nomes[nome] += 1
        return p


# ─── coleta no UFDR ──────────────────────────────────────────────────────────


def _campo(el: ET.Element, nome: str) -> str | None:
    v = el.find(f"{NS}field[@name='{nome}']/{NS}value")
    return (v.text or "").strip() or None if v is not None else None


def _submodelos(el: ET.Element, nome: str) -> list[ET.Element]:
    return el.findall(f"{NS}multiModelField[@name='{nome}']/{NS}model")


def _dono(p: ET.Element) -> bool:
    return (_campo(p, "IsPhoneOwner") or "").lower() == "true"


def coletor_ufdr(a: Assinatura):
    """Função para ``ler_relatorio(ao_modelo=...)``: colhe a assinatura de cada modelo de primeiro nível."""

    def ao_modelo(el: ET.Element) -> None:
        t = el.get("type")
        if t == "Chat":
            _chat(a, el)
        elif t == "Contact":
            nome = _campo(el, "Name")
            for e in _submodelos(el, "Entries"):
                if e.get("type") in ("PhoneNumber", "UserID"):
                    p = a.pessoa(_campo(e, "Value"), nome)
                    if p:
                        p.contato = True
        elif t == "Call":
            if _campo(el, "Account"):
                a.titular(_campo(el, "Account"))
            for pt in _submodelos(el, "Parties"):
                if _dono(pt):
                    a.titular(_campo(pt, "Identifier"))
                elif p := a.pessoa(_campo(pt, "Identifier"), _campo(pt, "Name")):
                    p.ligacoes += 1

    return ao_modelo


def _chat(a: Assinatura, el: ET.Element) -> None:
    jid = _campo(el, "Id")
    partes = _submodelos(el, "Participants")
    titular = a.titular(_campo(el, "Account")) if _campo(el, "Account") else None
    outros = []
    for pt in partes:
        if _dono(pt):
            titular = titular or a.titular(_campo(pt, "Identifier"))
        else:
            outros.append(pt)
    app = app_da_fonte(_campo(el, "Source"))
    grupo = bool(jid and jid.endswith("@g.us")) or len(partes) > 2
    if jid:
        a.conversas.add((titular, jid))
        if grupo and app == "whatsapp":
            a.grupos[jid] = _campo(el, "Name")
    if grupo:
        for pt in outros:
            if p := a.pessoa(_campo(pt, "Identifier"), _campo(pt, "Name")):
                p.grupos += 1
    else:
        alvo = next((pt for pt in outros if telefone_do_id(_campo(pt, "Identifier"))), None)
        p = a.pessoa(_campo(alvo, "Identifier"), _campo(alvo, "Name")) if alvo is not None else a.pessoa(jid)
        if p:
            p.individual += 1
    for m in _submodelos(el, "Messages"):
        uid = _campo(m, "Identifier")
        if uid:
            a.uids.add(uid)


# ─── comparação com o caso ───────────────────────────────────────────────────


@dataclass
class _NoCaso:
    exibir: str
    nomes: set[str] = field(default_factory=set)
    titular: bool = False
    individual: int = 0
    grupos: int = 0
    itens: int = 0
    contato: bool = False


def _indice_do_caso(conn: sqlite3.Connection, excluir: int | None = None) -> dict[str, _NoCaso]:
    """Números do caso; ``excluir``: fonte que não conta (a própria, quando é o mesmo arquivo)."""
    idx: dict[str, _NoCaso] = {}

    def no(tel: str | None) -> _NoCaso | None:
        k = chave_telefone(tel)
        return idx.setdefault(k, _NoCaso(exibir=re.sub(r"\D", "", tel or ""))) if k else None

    for r in conn.execute(
        "SELECT numero, rotulo, nome FROM contas WHERE coalesce(app, 'whatsapp') IN ('whatsapp', 'telefone', 'sms') "
        "AND (? IS NULL OR id IN (SELECT conta_id FROM audios WHERE fonte_id IS NOT ?))",
        (excluir, excluir),
    ):
        if n := no(telefone_da_conta(r["numero"])):
            n.titular = True
            n.nomes.update(x for x in (r["rotulo"], r["nome"]) if x)
    for r in conn.execute(
        """
            SELECT c.numero, c.rotulo, c.nome, count(a.id) AS itens FROM conversas c
            LEFT JOIN audios a ON a.conversa_id = c.id AND a.fonte_id IS NOT ?
            WHERE c.tipo = 'individual' AND c.numero IS NOT NULL GROUP BY c.id
            HAVING ? IS NULL OR count(a.id) > 0""",
        (excluir, excluir),
    ):
        if n := no(r["numero"]):
            n.individual += 1
            n.itens += r["itens"]
            n.nomes.update(x for x in (r["rotulo"], r["nome"]) if x)
    for r in conn.execute(
        "SELECT telefone, count(DISTINCT conversa_id) AS g, max(nome) AS nome "
        "FROM conversa_membros WHERE telefone IS NOT NULL AND fonte_id IS NOT ? GROUP BY telefone",
        (excluir,),
    ):
        if n := no(r["telefone"]):
            n.grupos += r["g"]
            if r["nome"]:
                n.nomes.add(r["nome"])
    for r in conn.execute(
        "SELECT i.valor_norm, c.nome FROM contato_ids i JOIN contatos c ON c.id = i.contato_id "
        "WHERE i.tipo = 'telefone' AND c.fonte_id IS NOT ?",
        (excluir,),
    ):
        if n := no(r["valor_norm"]):
            n.contato = True
            if r["nome"]:
                n.nomes.add(r["nome"])
    # nomes_fonte junta todas as fontes: com uma fonte a excluir, ficam só os nomes vindos das outras (acima).
    for r in conn.execute("SELECT chave, nome_fonte FROM nomes_fonte WHERE ? IS NULL", (excluir,)):
        k = chave_telefone(r["chave"]) if r["chave"].isdigit() else None
        if k and k in idx:
            idx[k].nomes.add(r["nome_fonte"])
    return idx


def _contar_em(conn: sqlite3.Connection, valores: set[str], sql: str, params: tuple = ()) -> int:
    """Quantos ``valores`` aparecem no resultado de ``sql`` (que lê a tabela temporária _cmp(v))."""
    if not valores:
        return 0
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _cmp(v TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM _cmp")
    conn.executemany("INSERT OR IGNORE INTO _cmp(v) VALUES (?)", ((v,) for v in valores))
    try:
        return conn.execute(sql, params).fetchone()[0]
    finally:
        conn.execute("DELETE FROM _cmp")


def fontes_do_caso(conn: sqlite3.Connection, excluir: int | None = None) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT f.id, f.tipo, f.rotulo, f.caminho, f.itens, ap.modelo, ap.nome AS aparelho, ap.imei "
            "FROM fontes f LEFT JOIN aparelhos ap ON ap.fonte_id = f.id WHERE f.id IS NOT ? ORDER BY f.id",
            (excluir,),
        )
    ]


def sobreposicao(conn: sqlite3.Connection, a: Assinatura, *, excluir_fonte: int | None = None) -> dict:
    """Compara a assinatura com o caso. ``excluir_fonte``: a própria fonte, quando é o mesmo arquivo."""
    fontes = fontes_do_caso(conn, excluir_fonte)
    out: dict = {"fontes": fontes, "avisos": []}
    if not fontes:
        return out
    caso = _indice_do_caso(conn, excluir_fonte)

    mesmo = [f for f in fontes if a.imei and f["imei"] and f["imei"] == a.imei]
    out["mesmo_aparelho"] = mesmo

    contas = [
        {"numero": a.titulares[k], "telefone": format_phone(a.titulares[k])}
        for k in a.titulares
        if k in caso and caso[k].titular
    ]
    out["contas_em_comum"] = contas

    # Conversas entre os aparelhos: o titular de um lado é interlocutor do outro.
    entre = []
    for k, tel in a.titulares.items():
        n = caso.get(k)
        if n and not n.titular and (n.individual or n.grupos):
            entre.append(
                {
                    "telefone": format_phone(tel),
                    "sentido": "titular_novo_no_caso",
                    "nomes": sorted(n.nomes)[:5],
                    "individual": n.individual,
                    "grupos": n.grupos,
                    "itens": n.itens,
                }
            )
    for k, n in caso.items():
        p = a.pessoas.get(k)
        if n.titular and p and k not in a.titulares:
            entre.append(
                {
                    "telefone": format_phone(n.exibir),
                    "sentido": "titular_do_caso_na_fonte",
                    "nomes": [x for x, _ in p.nomes.most_common(5)],
                    "individual": p.individual,
                    "grupos": p.grupos,
                    "ligacoes": p.ligacoes,
                    "contato": p.contato,
                }
            )
    out["entre_aparelhos"] = entre

    numeros = []
    for k, p in a.pessoas.items():
        n = caso.get(k)
        if n is None or k in a.titulares or n.titular:
            continue
        numeros.append(
            {
                "telefone": format_phone(p.exibir or n.exibir),
                "nomes_fonte": [x for x, _ in p.nomes.most_common(4)],
                "nomes_caso": sorted(n.nomes)[:4],
                "fonte": {"individual": p.individual, "grupos": p.grupos, "ligacoes": p.ligacoes, "contato": p.contato},
                "caso": {"individual": n.individual, "grupos": n.grupos, "itens": n.itens, "contato": n.contato},
            }
        )
    # Mais relevante primeiro: conversa direta dos dois lados, depois grupos, depois só agenda.
    numeros.sort(
        key=lambda x: (
            -(x["fonte"]["individual"] > 0 and x["caso"]["individual"] > 0),
            -(x["fonte"]["individual"] + x["fonte"]["ligacoes"] > 0 or x["caso"]["individual"] > 0),
            -x["caso"]["itens"],
            -(x["fonte"]["grupos"] + x["caso"]["grupos"]),
        )
    )
    out["numeros_em_comum"] = len(numeros)
    out["numeros"] = numeros[:LIMITE_LISTA]
    out["numeros_com_conversa"] = sum(1 for x in numeros if x["fonte"]["individual"] or x["caso"]["individual"])

    grupos_caso = {
        r["jid"]: dict(r)
        for r in conn.execute(
            "SELECT c.jid, coalesce(c.rotulo, c.nome) AS nome, count(a.id) AS itens FROM conversas c "
            "LEFT JOIN audios a ON a.conversa_id = c.id AND a.fonte_id IS NOT ? WHERE c.tipo = 'grupo' "
            "GROUP BY c.id HAVING ? IS NULL OR count(a.id) > 0",
            (excluir_fonte, excluir_fonte),
        )
    }
    grupos = [
        {"jid": j, "nome": a.grupos[j] or grupos_caso[j]["nome"], "itens_no_caso": grupos_caso[j]["itens"]}
        for j in a.grupos
        if j in grupos_caso
    ]
    grupos.sort(key=lambda g: -g["itens_no_caso"])
    out["grupos_em_comum"] = grupos

    contas_caso = {
        chave_telefone(telefone_da_conta(r["numero"])): r["id"] for r in conn.execute("SELECT id, numero FROM contas")
    }
    contas_caso.pop(None, None)
    ja = {
        (r["conta_id"], r["jid"])
        for r in conn.execute(
            "SELECT conta_id, jid FROM conversas c WHERE ? IS NULL OR EXISTS "
            "(SELECT 1 FROM audios a WHERE a.conversa_id = c.id AND a.fonte_id IS NOT ?)",
            (excluir_fonte, excluir_fonte),
        )
    }
    out["conversas_em_comum"] = sum(1 for t, j in a.conversas if t and (contas_caso.get(t), j) in ja)

    out["mensagens"] = len(a.uids)
    out["mensagens_em_comum"] = _contar_em(
        conn,
        a.uids,
        "SELECT count(*) FROM _cmp WHERE v IN (SELECT msg_uid FROM audios WHERE msg_uid IS NOT NULL "
        "AND fonte_id IS NOT ?)",
        (excluir_fonte,),
    )
    out["arquivos"] = len(a.shas)
    out["arquivos_em_comum"] = _contar_em(
        conn,
        a.shas,
        "SELECT count(*) FROM _cmp WHERE v IN (SELECT upper(n.sha256) FROM anexos n JOIN audios a ON "
        "a.id = n.audio_id WHERE n.sha256 IS NOT NULL AND n.tipo != 'figurinha' AND a.fonte_id IS NOT ? "
        "UNION SELECT upper(sha256) FROM audios WHERE sha256 IS NOT NULL AND tipo != 'figurinha' "
        "AND fonte_id IS NOT ?)",
        (excluir_fonte, excluir_fonte),
    )

    if mesmo and len(mesmo) == len(fontes):
        # Nova extração do mesmo aparelho (e nenhum outro no caso): a agenda e as conversas são as mesmas; "em
        # comum" aqui não diz nada sobre ligação entre pessoas.
        out.update(entre_aparelhos=[], numeros=[], numeros_em_comum=0, numeros_com_conversa=0)
    av = out["avisos"]
    for f in mesmo:
        av.append(
            f"Mesmo aparelho (IMEI {a.imei}) da fonte #{f['id']}"
            + (f" ({f['rotulo']})" if f["rotulo"] else "")
            + ": parece uma nova extração. As duas fontes ficam no caso, e cada uma guarda a sua origem."
        )
    if out["mensagens_em_comum"]:
        av.append(
            f"{out['mensagens_em_comum']} mensagens desta fonte já estão no caso (mesmo identificador da "
            f"mensagem), vindas de outra fonte."
        )
    return out
