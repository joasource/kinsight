"""Certidão de recebimento do retorno de dados cadastrais do Google e a seção do relatório que sai do mesmo texto.

Um gerador só: a janela da certidão (texto que o analista ajusta e copia) e o relatório (seção no "Material
examinado", anexo técnico) usam as mesmas frases, para os dois nunca divergirem. O texto é simples, uma linha por
parágrafo; o negrito e a fonte monoespaçada dos hashes saem de ``estilo_da_linha``, regra que a interface repete em
TypeScript (``web/src/lib/certidao.ts``) sobre o texto editado, conferida pelos mesmos casos
(``web/src/lib/certidao.casos.json``). Nada da IA entra.

Contagens (docs/google-cadastrais.md, item 5.1): arquivos produzidos = zips internos, com os números da Integridade
(``retornos.custodia``); consultas contadas uma vez por (tipo, valor), para o preservado e o IMEI pedido em dois
ofícios não dobrarem; contas = as que têm o cadastro (SubscriberInfo) num dos ofícios escolhidos, não as alcançadas
por IMEI; sem registro = consultas ``nao_localizado``."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from zoneinfo import ZoneInfo

from kinsight.ingest.google.conta import lista_logins
from kinsight.ingest.google.retornos import custodia
from kinsight.versao import VERSAO_COMPLETA

TITULO = "CERTIDÃO DE RECEBIMENTO DE DADOS CADASTRAIS — GOOGLE LLC"
MEIO_PADRAO = "plataforma LERS (Law Enforcement Request System) da Google LLC"
SEM_REGISTROS = "There are no responsive records"

# ─── números por extenso e datas (o contêiner pode não ter o locale pt_BR) ────

_UNIDADES = [
    "zero",
    "um",
    "dois",
    "três",
    "quatro",
    "cinco",
    "seis",
    "sete",
    "oito",
    "nove",
    "dez",
    "onze",
    "doze",
    "treze",
    "quatorze",
    "quinze",
    "dezesseis",
    "dezessete",
    "dezoito",
    "dezenove",
]
_DEZENAS = ["_", "_", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
_CENTENAS = [
    "_",
    "cento",
    "duzentos",
    "trezentos",
    "quatrocentos",
    "quinhentos",
    "seiscentos",
    "setecentos",
    "oitocentos",
    "novecentos",
]
MESES = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]


def _ate_mil(n: int, fem: bool) -> str:
    """1 a 999."""
    partes = []
    c, resto = divmod(n, 100)
    if c:
        if n == 100:
            return "cem"
        nome = _CENTENAS[c]
        partes.append(nome[:-2] + "as" if fem and c > 1 else nome)
    if resto:
        if resto < 20:
            u = _UNIDADES[resto]
            partes.append({"um": "uma", "dois": "duas"}.get(u, u) if fem else u)
        else:
            d, u = divmod(resto, 10)
            partes.append(_DEZENAS[d] + (f" e {_ate_mil(u, fem)}" if u else ""))
    return " e ".join(partes)


def extenso(n: int, feminino: bool = False) -> str:
    """Número inteiro por extenso, com gênero ("duas contas", "dois arquivos"); até 999.999.999."""
    if n < 0 or n >= 1_000_000_000:
        return str(n)
    if n == 0:
        return "zero"
    milhoes, resto = divmod(n, 1_000_000)
    milhares, unidades = divmod(resto, 1000)
    grupos = []
    if milhoes:
        grupos.append(("um milhão" if milhoes == 1 else f"{_ate_mil(milhoes, False)} milhões", 1_000_000))
    if milhares:
        grupos.append(("mil" if milhares == 1 else f"{_ate_mil(milhares, feminino)} mil", 1000))
    if unidades:
        grupos.append((_ate_mil(unidades, feminino), 1))
    texto = grupos[0][0]
    for i, (nome, _) in enumerate(grupos[1:], 1):
        # "e" antes do último grupo quando ele é redondo ou menor que cem ("mil e duzentos", "dois mil e trinta");
        # nos demais, só o espaço ("mil duzentos e trinta e quatro")
        ultimo = i == len(grupos) - 1
        valor = unidades if grupos[i][1] == 1 else milhares * 1000
        texto += " e " if ultimo and (valor < 100 or valor % 100 == 0) else " "
        texto += nome
    return texto


def numero(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def cont(n: int, um: str, varios: str, feminino: bool = False) -> str:
    """ "1 (uma) conta", "3 (três) arquivos"."""
    return f"{numero(n)} ({extenso(n, feminino)}) {um if n == 1 else varios}"


def lista_e(itens: list[str]) -> str:
    """ "a", "a e b", "a, b e c"."""
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1] if itens else ""


def data_extenso(d: date) -> str:
    return f"{d.day:02d} de {MESES[d.month - 1]} de {d.year}"


def rotulo_fuso(fuso: str | None) -> str:
    if not fuso or fuso == "UTC":
        return "UTC"
    if fuso == "America/Sao_Paulo":
        return "horário de Brasília"
    return f"fuso {fuso}"


class Relogio:
    """Instantes gravados em UTC (``…Z``) mostrados no fuso escolhido; ``None`` = o original, em UTC."""

    def __init__(self, fuso: str | None):
        self.fuso = None if not fuso or fuso == "UTC" else fuso
        self.tz = ZoneInfo(self.fuso) if self.fuso else ZoneInfo("UTC")
        self.rotulo = rotulo_fuso(self.fuso)

    def instante(self, v: str | None) -> datetime | None:
        if not v:
            return None
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        return d.astimezone(self.tz) if d.tzinfo else d

    def dia(self, v: str | None) -> str | None:
        d = self.instante(v)
        return d.strftime("%d/%m/%Y") if d else (v or None)

    def hora(self, v: str | None, segundos: bool = False) -> str | None:
        d = self.instante(v)
        return d.strftime("%d/%m/%Y %H:%M:%S" if segundos else "%d/%m/%Y %H:%M") if d else (v or None)

    def periodo(self, inicio: str | None, fim: str | None) -> str | None:
        """O período do ExportSummary: só as datas quando, no fuso escolhido, vai do começo ao fim de dias inteiros
        (o caso comum no horário de Brasília); senão com a hora, porque em UTC "01/01/2026 02:59:59" ainda é o dia
        31/12/2025 no Brasil e a data sozinha erraria o fim do período."""
        a, b = self.instante(inicio), self.instante(fim)
        if not a or not b:
            return None
        if (a.hour, a.minute, a.second) == (0, 0, 0) and (b.hour, b.minute, b.second) == (23, 59, 59):
            return f"de {a:%d/%m/%Y} a {b:%d/%m/%Y}"
        return f"de {a:%d/%m/%Y %H:%M:%S} a {b:%d/%m/%Y %H:%M:%S}"


# ─── estilo de cada linha (o mesmo na interface) ─────────────────────────────

_ALINEA = re.compile(r"^([a-z]\) [A-ZÀ-Ý][A-ZÀ-Ý ]*:)")
_ANEXO = re.compile(r"^ANEXO [IVXLC]+\b")
_HASH = re.compile(r"^[0-9a-f]{64}(?:[0-9a-f]{64})?\b")


def estilo_da_linha(linha: str) -> dict:
    """Como a linha vai para o Word: ``estilo`` (titulo | anexo | alinea | hash | normal), ``recuo`` (espaços no
    começo) e ``negrito`` (o trecho do começo da linha que vai em negrito; vazio = nenhum)."""
    texto = linha.lstrip(" ")
    recuo = len(linha) - len(texto)
    texto = texto.rstrip()
    if not texto:
        return {"estilo": "normal", "recuo": 0, "negrito": ""}
    if _ANEXO.match(texto):
        return {"estilo": "anexo", "recuo": recuo, "negrito": texto}
    if recuo == 0 and texto.startswith("CERTIDÃO") and texto == texto.upper():
        return {"estilo": "titulo", "recuo": 0, "negrito": texto}
    if m := _ALINEA.match(texto):
        return {"estilo": "alinea", "recuo": recuo, "negrito": m.group(1)}
    if _HASH.match(texto):
        return {"estilo": "hash", "recuo": recuo, "negrito": ""}
    return {"estilo": "normal", "recuo": recuo, "negrito": ""}


# ─── dados ───────────────────────────────────────────────────────────────────


@dataclass
class Certidao:
    """O texto em partes: ``abertura`` e ``alineas`` formam o corpo; ``fecho`` é data e assinatura (só na
    certidão); cada anexo é (título, linhas)."""

    titulo: str
    abertura: list[str]
    alineas: list[str]
    fecho: list[str]
    anexos: list[tuple[str, list[str]]] = field(default_factory=list)
    oficios: list[dict] = field(default_factory=list)

    @property
    def corpo(self) -> list[str]:
        return [*self.abertura, *self.alineas]

    def texto(self, *, fecho: bool = True, titulo: bool = True) -> str:
        blocos = ([self.titulo] if titulo else []) + self.corpo + (self.fecho if fecho else [])
        for nome, linhas in self.anexos:
            blocos += [nome, "\n".join(linhas)]
        return "\n\n".join(blocos) + "\n"


def _json(v: str | None, padrao):
    try:
        return json.loads(v) if v else padrao
    except ValueError:
        return padrao


def _nome_oficio(rotulo: str, ref: str) -> str:
    """ "OF-001-2026 - Google 100000001" → "Ofício OF-001-2026"; rótulo editado fica como está."""
    m = re.match(r"^(.*?)\s*-\s*Google\s+\S+\s*$", rotulo)
    nome = (m.group(1) if m else rotulo).strip() or ref
    return nome if nome.lower().startswith("ofício") else f"Ofício {nome}"


def _ordem_natural(texto: str) -> tuple:
    """ "OF-9" antes de "OF-10": os números comparados como números."""
    return tuple((0, int(x), "") if x.isdigit() else (1, 0, x.lower()) for x in re.split(r"(\d+)", texto) if x)


_TIPO_PEDIDO = {"imei": "IMEI", "email": "e-mail", "conta": "e-mail", "android_id": "Android ID"}


def oficios_do_caso(conn: sqlite3.Connection, ids: Iterable[int] | None = None) -> list[sqlite3.Row]:
    """Os ofícios escolhidos (todos se ``ids`` é None), na ordem da página. Id que não existe é erro: a certidão
    não pode cobrir em silêncio menos ofícios do que o analista marcou."""
    # Na ordem dos ofícios (OF-9 antes de OF-10), não na da ref. interna do Google, que não segue a do envio.
    linhas = sorted(
        conn.execute("SELECT * FROM retornos_google").fetchall(),
        key=lambda r: (_ordem_natural(r["rotulo"] or r["ref_interna"]), r["ref_interna"]),
    )
    if ids is None:
        return linhas
    pedidos = set(ids)
    faltam = pedidos - {r["id"] for r in linhas}
    if faltam:
        raise KeyError(f"Ofício não encontrado no caso: {', '.join(map(str, sorted(faltam)))}.")
    return [r for r in linhas if r["id"] in pedidos]


def _contas(conn: sqlite3.Connection, ids: list[int], so_ativas: bool) -> list[dict]:
    """Contas com o cadastro (SubscriberInfo) num dos ofícios: a fonte e os parâmetros dela."""
    if not ids:
        return []
    marcas = ",".join("?" * len(ids))
    ativa = "AND f.fora_em IS NULL" if so_ativas else ""
    return [
        {"fonte_id": r["id"], "parametros": _json(r["parametros"], {})}
        for r in conn.execute(
            f"SELECT DISTINCT f.id, f.parametros FROM retorno_arquivos x "
            f"JOIN fonte_arquivos fa ON fa.id = x.fonte_arquivo_id JOIN fontes f ON f.id = fa.fonte_id "
            f"WHERE x.retorno_id IN ({marcas}) AND x.nome LIKE '%.GoogleAccount.SubscriberInfo%' {ativa} "
            f"ORDER BY json_extract(f.parametros, '$.email'), f.id",
            ids,
        )
    ]


def _consultas(conn: sqlite3.Connection, ids: list[int]) -> list[sqlite3.Row]:
    if not ids:
        return []
    marcas = ",".join("?" * len(ids))
    return conn.execute(
        f"SELECT c.*, r.ref_interna FROM consultas_google c JOIN retornos_google r ON r.id = c.retorno_id "
        f"WHERE c.retorno_id IN ({marcas}) ORDER BY r.ref_interna, c.tipo, c.valor, coalesce(c.preservado, 0), c.id",
        ids,
    ).fetchall()


def _arquivos(conn: sqlite3.Connection, retorno_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM retorno_arquivos WHERE retorno_id = ? ORDER BY contentor_pai_id IS NOT NULL, nome",
        (retorno_id,),
    ).fetchall()


# ─── texto ───────────────────────────────────────────────────────────────────


def _alinea_integridade(cust: list[dict], ref: str, varias_cartas: bool) -> str | None:
    n = sum(c["internos"] for c in cust)
    if not n:
        return None
    iguais = sum(c["iguais"] for c in cust)
    divergentes = [d for c in cust for d in c["divergentes"]]
    sem_carta = sum(c["sem_hash_carta"] for c in cust)
    pendentes = sum(c["pendentes"] for c in cust)
    carta = "de cada carta" if varias_cartas else "da carta"
    quem = (
        "do 1 (um) arquivo produzido foi calculado e comparado com o informado"
        if n == 1
        else f"dos {cont(n, 'arquivo produzido', 'arquivos produzidos')} foi calculado e comparado com os informados"
    )
    texto = (
        f"INTEGRIDADE: o valor de hash SHA-512 {quem} pela Google LLC na seção “Valores de Hash dos Arquivos "
        f"Produzidos” {carta}"
    )
    if iguais == n:
        return f"{texto}, sendo {'coincidente' if n == 1 else 'todos coincidentes'} (relação no {ref})"
    partes = []
    if iguais:
        partes.append(f"{numero(iguais)} ({extenso(iguais)}) {'coincidente' if iguais == 1 else 'coincidentes'}")
    if divergentes:
        partes.append(f"divergência em {cont(len(divergentes), 'arquivo', 'arquivos')} ({', '.join(divergentes)})")
    if sem_carta:
        partes.append(f"{cont(sem_carta, 'arquivo', 'arquivos')} sem o valor de hash na carta")
    if pendentes:
        nao = "ainda não conferido" if pendentes == 1 else "ainda não conferidos"
        partes.append(f"{cont(pendentes, 'arquivo', 'arquivos')} {nao} (hash não calculado)")
    return f"{texto}, com o seguinte resultado: {'; '.join(partes)} (relação no {ref})"


def _alinea_periodo(oficios: list[sqlite3.Row], relogio: Relogio) -> str | None:
    faixas = [(o, relogio.periodo(o["inicio"], o["fim"])) for o in oficios]
    faixas = [(o, f) for o, f in faixas if f]
    if not faixas:
        return None
    distintas = list(dict.fromkeys(f for _, f in faixas))
    if len(distintas) == 1:
        um = len(oficios) == 1
        return (
            f"PERÍODO: os dados abrangem o período {distintas[0]} ({relogio.rotulo}), conforme o resumo de exportação "
            f"{'dos arquivos' if um else 'de cada arquivo'}"
        )
    itens = [f"  - {_nome_oficio(o['rotulo'] or o['ref_interna'], o['ref_interna'])}: {f};" for o, f in faixas]
    return (
        f"PERÍODO: conforme o resumo de exportação de cada arquivo, os dados abrangem os seguintes períodos "
        f"({relogio.rotulo}):\n" + "\n".join(itens)
    )


def _sms(v: str) -> str:
    return re.sub(r"\s*\[[A-Z]{2}\]$", "", v.strip())


def _alinea_contas(contas: list[dict], relogio: Relogio) -> str | None:
    if not contas:
        return None
    linhas = []
    for c in contas:
        p = c["parametros"]
        conta = p.get("conta") or {}
        email = p.get("email") or conta.get("email") or "—"
        gaia = p.get("gaia") or conta.get("id")
        partes = [f"{email} (ID {gaia})" if gaia else email]
        if conta.get("nome"):
            partes.append(f"em nome de {conta['nome']}")
        if conta.get("criacao"):
            partes.append(f"criada em {relogio.dia(conta['criacao'])}")
        if conta.get("email_recuperacao"):
            partes.append(f"e-mail de recuperação {conta['email_recuperacao']}")
        if conta.get("sms_recuperacao"):
            partes.append(f"SMS de recuperação {_sms(conta['sms_recuperacao'])}")
        logins = [relogio.hora(x) for x in lista_logins(conta.get("ultimos_logins"))]
        if logins := [x for x in logins if x]:
            partes.append(f"{'último acesso em' if len(logins) == 1 else 'últimos acessos em'} {lista_e(logins)}")
        if conta.get("exclusao"):
            partes.append(f"conta excluída em {relogio.dia(conta['exclusao'])}")
        primeiro = partes[0] + (f", {partes[1]}" if len(partes) > 1 and partes[1].startswith("em nome") else "")
        resto = partes[2:] if len(partes) > 1 and partes[1].startswith("em nome") else partes[1:]
        linhas.append("  - " + "; ".join([primeiro, *resto]) + ";")
    n = len(contas)
    return (
        f"CONTAS: foram fornecidos dados cadastrais de "
        f"{cont(n, 'conta Google', 'contas Google', True)} (datas em {relogio.rotulo}):\n" + "\n".join(linhas)
    )


def _alinea_aparelhos(consultas: list[sqlite3.Row]) -> str | None:
    """Os aparelhos alcançados (Android ID distintos), com os IMEIs e as contas que levaram a cada um."""
    alcancadas = [c for c in consultas if c["android_id"] and c["resultado"] != "nao_localizado"]
    if not alcancadas:
        return None
    por_aparelho: dict[str, dict] = {}
    for c in alcancadas:
        a = por_aparelho.setdefault(c["android_id"], {"imeis": [], "contas": [], "com": False})
        if c["tipo"] == "imei":
            if c["valor"] not in a["imeis"]:
                a["imeis"].append(c["valor"])
        elif c["valor"] not in a["contas"]:
            a["contas"].append(c["valor"])
        a["com"] = a["com"] or c["resultado"] == "com_registros"
    imeis = {c["valor"] for c in alcancadas if c["tipo"] == "imei"}
    contas = {c["valor"] for c in alcancadas if c["tipo"] != "imei"}
    origens = []
    if imeis:
        origens.append(cont(len(imeis), "IMEI", "IMEIs"))
    if contas:
        origens.append(cont(len(contas), "conta", "contas", True))
    n = len(por_aparelho)
    com = sum(a["com"] for a in por_aparelho.values())
    if not com:
        resultado = (
            "com a indicação do Google de inexistência de registros no período"
            if n == 1
            else "todos com a indicação do Google de inexistência de registros no período"
        ) + f" (“{SEM_REGISTROS}”)"
    elif com == n:
        resultado = "com registros fornecidos" if n == 1 else "todos com registros fornecidos"
    else:
        resultado = (
            f"{cont(com, 'com registros fornecidos', 'com registros fornecidos')} e "
            f"{numero(n - com)} ({extenso(n - com)}) com a indicação do Google de inexistência de registros "
            f"no período"
        )
    alcancou = "o pedido alcançou" if len(alcancadas) == 1 else "os pedidos alcançaram"
    linhas = []
    for android, a in sorted(por_aparelho.items()):
        via = [f"IMEI {x}" for x in a["imeis"]] + [f"conta {x}" for x in a["contas"]]
        linhas.append(f"  - Android ID {android}: {lista_e(via)}; {'com registros' if a['com'] else 'sem registros'};")
    return (
        f"APARELHOS: {alcancou} {cont(n, 'aparelho Android', 'aparelhos Android')} (por Android ID), a partir de "
        f"{lista_e(origens)}, {resultado}:\n" + "\n".join(linhas)
    )


_ROTULO_TIPO = {
    "imei": ("IMEI", "IMEIs", False),
    "email": ("conta", "contas", True),
    "conta": ("conta", "contas", True),
}


def _rotulo_identificador(tipo: str, valor: str) -> str:
    return f"{_ROTULO_TIPO.get(tipo, ('identificador',))[0]} {valor}"


def _alinea_sem_registro(consultas: list[sqlite3.Row], ref: str) -> str | None:
    nao = list(dict.fromkeys((c["tipo"], c["valor"]) for c in consultas if c["resultado"] == "nao_localizado"))
    if not nao:
        return None
    por_tipo: dict[str, int] = {}
    for tipo, _ in nao:
        chave = tipo if tipo in _ROTULO_TIPO else "outro"
        chave = "email" if chave == "conta" else chave
        por_tipo[chave] = por_tipo.get(chave, 0) + 1
    ordem = [t for t in ("imei", "email", "outro") if t in por_tipo]
    detalhe = []
    for t in ordem:
        um, varios, _fem = _ROTULO_TIPO.get(t, ("outro identificador", "outros identificadores", False))
        detalhe.append(f"{numero(por_tipo[t])} {um if por_tipo[t] == 1 else varios}")
    n = len(nao)
    relacao = "relacionado" if n == 1 else "relacionados"
    if len(ordem) == 1 and ordem[0] != "outro":  # um tipo só: "2 (dois) IMEIs", sem repetir entre parênteses
        um, varios, fem = _ROTULO_TIPO[ordem[0]]
        quem = cont(n, um, varios, fem)
    else:
        quem = f"{cont(n, 'identificador', 'identificadores')} ({lista_e(detalhe)})"
    return (
        f"SEM REGISTRO: a Google LLC informou não ter localizado registros, no período pedido, para {quem}, "
        f"{relacao} no {ref}"
    )


def _versao() -> str:
    """ "0.9.0 (abc1234)" → "0.9.0, commit abc1234": parênteses dentro de parênteses no texto da alínea."""
    return re.sub(r" \((.+)\)$", r", commit \1", VERSAO_COMPLETA)


def _alinea_preservacao(oficios: list[sqlite3.Row], caso: str, relogio: Relogio) -> str:
    dias = sorted(
        {relogio.dia(o["importado_em"]) for o in oficios if o["importado_em"]}, key=lambda d: d[6:] + d[3:5] + d[:2]
    )
    quem = sorted({o["importado_por"] for o in oficios if o["importado_por"]})
    quando = f"em {dias[0]}" if len(dias) == 1 else f"entre {dias[0]} e {dias[-1]}" if dias else ""
    texto = (
        f"PRESERVAÇÃO: os arquivos originais foram mantidos sem alteração e registrados no caso “{caso}” da "
        f"ferramenta kinsight (versão {_versao()})"
    )
    if quando:
        texto += f" {quando}"
    if quem:
        texto += f", por {lista_e(quem)}"
    return texto


def _anexo_hashes(conn: sqlite3.Connection, oficios: list[sqlite3.Row]) -> list[str]:
    linhas: list[str] = []
    custodia_sha256: list[str] = []
    for o in oficios:
        nome = _nome_oficio(o["rotulo"] or o["ref_interna"], o["ref_interna"])
        linhas.append(f"{nome} (Ref. Interna {o['ref_interna']})")
        arquivos = _arquivos(conn, o["id"])
        for a in arquivos:
            if a["contentor_pai_id"] is None:
                continue
            linhas.append(f"  {a['nome']}")
            if not a["sha512"]:
                linhas.append("    (não conferido: hash não calculado)")
            elif not a["sha512_google"]:
                linhas.append(f"    {a['sha512']} — sem valor na carta")
            elif a["sha512"] == a["sha512_google"]:
                linhas.append(f"    {a['sha512']} — confere")
            else:
                linhas.append(f"    {a['sha512']} — DIVERGE da carta")
                linhas.append("    na carta:")
                linhas.append(f"    {a['sha512_google']}")
        for rotulo, n, sha in (
            ("Carta", o["carta_nome"], o["carta_sha256"]),
            ("Anexo", o["anexo_nome"], o["anexo_sha256"]),
        ):
            if n:
                custodia_sha256.append(f"  {n} ({rotulo.lower()} do {nome}):")
                custodia_sha256.append(f"    {sha or '(SHA-256 não calculado)'}")
        for a in arquivos:
            if a["contentor_pai_id"] is None:
                custodia_sha256.append(f"  {a['nome']} (zip entregue, {numero(a['tamanho'] or 0)} bytes):")
                custodia_sha256.append(f"    {a['sha256'] or '(SHA-256 não calculado)'}")
    if custodia_sha256:
        linhas += ["Arquivos de custódia (SHA-256)", *custodia_sha256]
    return linhas


def _anexo_sem_registro(oficios: list[sqlite3.Row], consultas: list[sqlite3.Row]) -> list[str]:
    linhas = []
    for o in oficios:
        nao = [
            _rotulo_identificador(c["tipo"], c["valor"])
            for c in consultas
            if c["retorno_id"] == o["id"] and c["resultado"] == "nao_localizado"
        ]
        if nao:
            linhas.append(f"{_nome_oficio(o['rotulo'] or o['ref_interna'], o['ref_interna'])}: {'; '.join(nao)}")
    return linhas


_ROMANOS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII")


def gerar(
    conn: sqlite3.Connection,
    *,
    caso: str,
    procedimento: str | None = None,
    ids: Iterable[int] | None = None,
    fuso: str | None = None,
    recebimento: date | None = None,
    meio: str | None = None,
    certificante: dict | None = None,
    hoje: date | None = None,
    relatorio: bool = False,
    so_ativas: bool = False,
    anexos: tuple[str, str] | None = None,
) -> Certidao:
    """A certidão (ou, com ``relatorio``, o texto da seção do relatório: sem "certifico", sem fecho).

    ``fuso``: None/"UTC" = como o Google entrega; senão um fuso IANA, aplicado a todos os instantes do texto.
    ``anexos``: nomes dos dois anexos (hashes, sem registro); no relatório "Anexo I" e "Anexo II" já são outras
    coisas, e quem chama escolhe como citá-los."""
    oficios = oficios_do_caso(conn, ids)
    if not oficios:
        raise KeyError("Nenhum ofício de dados cadastrais do Google neste caso.")
    relogio = Relogio(fuso)
    ids_ = [o["id"] for o in oficios]
    consultas = _consultas(conn, ids_)
    cust = custodia(conn, ids_, limite=None)
    contas = _contas(conn, ids_, so_ativas)

    nomes_anexos = list(anexos or ())
    anexo_hashes = _anexo_hashes(conn, oficios)
    anexo_sem = _anexo_sem_registro(oficios, consultas)
    tem = [x for x in (("hashes", anexo_hashes), ("sem", anexo_sem)) if any(1 for _ in x[1])]
    rotulos = {}
    for i, (chave, _) in enumerate(tem):
        rotulos[chave] = nomes_anexos[i] if i < len(nomes_anexos) else f"Anexo {_ROMANOS[i]}"

    def ref(chave: str) -> str:
        return rotulos.get(chave, "anexo")

    autos = list(dict.fromkeys(o["autos"] for o in oficios if o["autos"]))
    abertura = []
    if not relatorio:
        abertura.append(f"Procedimento: {procedimento or '[PROCEDIMENTO]'}")
    if autos:
        abertura.append(f"Referência citada pelo Google: Autos n. {lista_e(autos)}")
    abertura = ["\n".join(abertura)] if abertura else []
    datas_carta = sorted(o["data_carta"] for o in oficios if o["data_carta"])
    quando = recebimento or (date.fromisoformat(datas_carta[-1]) if datas_carta else None)
    quando_txt = quando.strftime("%d/%m/%Y") if quando else "[DATA]"
    meio = (meio or "").strip() or MEIO_PADRAO
    um = len(oficios) == 1
    alvo = "ao seguinte ofício" if um else "aos seguintes ofícios"
    if relatorio:
        frase = (
            f"Em {quando_txt} foram recebidos, por meio da {meio}, os dados cadastrais produzidos em resposta {alvo}:"
        )
    else:
        frase = (
            f"Certifico, para os devidos fins, que em {quando_txt} foram recebidos, por meio da {meio}, os dados "
            f"cadastrais produzidos em resposta {alvo}:"
        )
    itens = []
    for i, o in enumerate(oficios, 1):
        tipos = list(
            dict.fromkeys(
                _TIPO_PEDIDO.get(c["tipo"], "outro identificador") for c in consultas if c["retorno_id"] == o["id"]
            )
        )
        tipos.sort(key=lambda t: ("IMEI", "e-mail", "Android ID", "outro identificador").index(t))
        partes = [
            _nome_oficio(o["rotulo"] or o["ref_interna"], o["ref_interna"]),
            f"Ref. Interna Google {o['ref_interna']}",
        ]
        if tipos:
            partes.append(f"consulta por {lista_e(tipos)}")
        if o["data_carta"]:
            partes.append(f"carta de {date.fromisoformat(o['data_carta']):%d/%m/%Y}")
        else:
            partes.append("sem carta na pasta")
        itens.append(f"  {i}. " + " — ".join(partes) + ("." if i == len(oficios) else ";"))
    abertura.append(frase + "\n\n" + "\n".join(itens))
    abertura.append("Quanto ao conteúdo:" if relatorio else "Certifico, ainda, que:")

    corpos = [
        _alinea_integridade(cust, ref("hashes"), not um),
        _alinea_periodo(oficios, relogio),
        _alinea_contas(contas, relogio),
        _alinea_aparelhos(consultas),
        _alinea_sem_registro(consultas, ref("sem")),
        _alinea_preservacao(oficios, caso, relogio),
    ]
    corpos = [c for c in corpos if c]
    alineas = []
    for i, c in enumerate(corpos):
        fim = "." if i == len(corpos) - 1 else ";"
        texto = f"{chr(ord('a') + i)}) {c}"
        if texto.endswith(";"):  # lista: a pontuação vai na última linha dela
            texto = texto[:-1]
        alineas.append(texto + fim)

    cert = certificante or {}

    def campo(chave: str, marca: str) -> str:
        v = (cert.get(chave) or "").strip()
        return v or marca

    fecho = []
    if not relatorio:
        hoje = hoje or datetime.now(relogio.tz).date()
        fecho = [
            f"{campo('cidade', '[Cidade]')}, {data_extenso(hoje)}.",
            "\n".join(
                [
                    campo("nome", "[NOME]"),
                    f"{campo('cargo', '[CARGO]')} — Matrícula {campo('matricula', '[Nº]')}",
                    campo("lotacao", "[LOTAÇÃO]"),
                ]
            ),
        ]
    titulos = {
        "hashes": "Valores de hash (SHA-512) dos arquivos produzidos",
        "sem": "Identificadores pedidos sem registro (conforme a carta do Google)",
    }
    lista_anexos = [(f"{rotulos[chave].upper()} — {titulos[chave]}", linhas) for chave, linhas in tem]
    return Certidao(
        titulo=TITULO,
        abertura=abertura,
        alineas=alineas,
        fecho=fecho,
        anexos=lista_anexos,
        oficios=[
            {"id": o["id"], "ref_interna": o["ref_interna"], "rotulo": o["rotulo"] or o["ref_interna"]} for o in oficios
        ],
    )


def para_relatorio(conn: sqlite3.Connection, caso: str) -> dict | None:
    """A seção do relatório (período em UTC, como o Google entrega; só contas de fontes ativas) e as linhas da aba
    da planilha. None sem retorno de dados cadastrais."""
    if not conn.execute("SELECT 1 FROM retornos_google LIMIT 1").fetchone():
        return None
    c = gerar(
        conn,
        caso=caso,
        relatorio=True,
        so_ativas=True,
        anexos=(
            "anexo técnico, “Dados cadastrais do Google”",
            "anexo técnico, “Dados cadastrais do Google”",
        ),
    )
    return {
        "corpo": c.corpo,
        "anexos": [(nome.split(" — ", 1)[-1], linhas) for nome, linhas in c.anexos],
        "linhas": linhas_planilha(conn),
        "fontes_cadastrais": [
            r[0]
            for r in conn.execute(
                "SELECT id FROM fontes WHERE tipo = 'google_telematico' "
                "AND json_extract(parametros, '$.modalidade') = 'cadastral'"
            )
        ],
    }


def linhas_planilha(conn: sqlite3.Connection) -> list[dict]:
    """Uma linha por identificador consultado, com o zip, os hashes e a conferência. Período em UTC (colunas
    ``_utc``: a planilha converteria as demais para o fuso do caso)."""
    saida = []
    for c in conn.execute(
        "SELECT c.*, r.ref_interna, coalesce(r.rotulo, r.ref_interna) AS oficio, a.nome AS arquivo, a.sha512, "
        "a.sha512_google, json_extract(f.parametros, '$.email') AS email FROM consultas_google c "
        "JOIN retornos_google r ON r.id = c.retorno_id LEFT JOIN retorno_arquivos a ON a.id = c.arquivo_id "
        "LEFT JOIN fontes f ON f.id = c.fonte_id "
        "ORDER BY r.ref_interna, c.tipo, c.valor, coalesce(c.preservado, 0), c.id"
    ):
        if c["arquivo"] is None:
            conferencia = None
        elif not c["sha512"]:
            conferencia = "não calculado"
        elif not c["sha512_google"]:
            conferencia = "sem valor na carta"
        else:
            conferencia = "confere" if c["sha512"] == c["sha512_google"] else "DIVERGE"
        saida.append(
            {
                "oficio": c["oficio"],
                "ref_interna": c["ref_interna"],
                "tipo": c["tipo"],
                "identificador": c["valor"],
                "android_id": c["android_id"],
                "id_conta_google": c["gaia"],
                "resultado": {"com_registros": "com registros", "sem_registros": "sem registros"}.get(
                    c["resultado"], "não localizado (carta)"
                ),
                "preservado": c["preservado"],
                "conta_no_caso": c["email"],
                "fonte": c["fonte_id"],
                "inicio_utc": c["inicio"],
                "fim_utc": c["fim"],
                "zip_interno": c["arquivo"],
                "sha512_calculado": c["sha512"],
                "sha512_carta": c["sha512_google"],
                "conferencia": conferencia,
            }
        )
    return saida
