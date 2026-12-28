"""Extratores dos identificadores citados no texto: só regras, nada de IA, nada sai da máquina.

Cada extrator devolve ``Achado(tipo, valor, valor_norm, inicio, fim)``: o valor como aparece no texto, a forma
normalizada que serve para cruzar (o mesmo telefone escrito de três jeitos vira a mesma chave) e a posição no
campo, para o destaque na tela.

O cuidado é com o falso positivo — conversa de celular é cheia de números: valores em reais, datas, horários,
protocolos, linhas digitáveis de boleto, códigos de pedido. Por isso:

- **CPF, CNPJ e IMEI** só com o dígito verificador conferido (IMEI pelo Luhn, e com a palavra "IMEI" perto);
- **telefone** só com DDD que existe; fixo só quando vem formatado (com parênteses, espaço ou hífen) — dez
  dígitos colados são mais vezes conta ou protocolo; celular colado vale (começa por 9 depois do DDD);
- **placa** em maiúsculas ou com hífen, ou com "placa"/"carro"/"moto"/"veículo" logo antes (em minúsculas e
  colada, "abc1234" é mais vezes senha ou código). O miolo de **selo digital de cartório**
  (``123456.ABC1234.56789``, lido por OCR em certidões) tem o desenho de uma placa e não é uma;
- **chave aleatória** (UUID) fora de link;
- nenhum número colado em outro número (``(?<!\\d)``/``(?!\\d)``) e nada dentro de um link além do próprio link —
  menos o ``wa.me/<número>``, que é um telefone;
- endereço interno do WhatsApp (``5527…@s.whatsapp.net``, ``…@g.us``, ``…@lid``) não é e-mail: o de telefone vira
  telefone, os outros ficam de fora (sem isso, quase todos os "e-mails" achados seriam eles, de mensagens de sistema).

Mudou alguma regra: subir ``VERSAO`` (os itens são lidos de novo).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from kinsight.ingest.paths import format_phone, uf_from_number
from kinsight.ingest.sobreposicao import chave_telefone

VERSAO = "3"

TIPOS = ("telefone", "cpf", "cnpj", "chave_aleatoria", "email", "placa", "rastreio", "link", "imei")
ROTULOS = {
    "telefone": "Telefone",
    "cpf": "CPF",
    "cnpj": "CNPJ",
    "chave_aleatoria": "Chave PIX aleatória",
    "email": "E-mail",
    "placa": "Placa",
    "rastreio": "Código de rastreio",
    "link": "Link",
    "imei": "IMEI",
}


@dataclass(frozen=True)
class Achado:
    tipo: str
    valor: str
    valor_norm: str
    inicio: int
    fim: int


# ─── Dígitos verificadores ────────────────────────────────────────────────────


def cpf_valido(d: str) -> bool:
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for n in (9, 10):
        soma = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != int(d[n]):
            return False
    return True


def cnpj_valido(d: str) -> bool:
    if len(d) != 14 or len(set(d)) == 1:
        return False
    for n in (12, 13):
        pesos = list(range(n - 7, 1, -1)) + list(range(9, 1, -1))
        soma = sum(int(d[i]) * pesos[i] for i in range(n))
        dv = 11 - soma % 11
        if (0 if dv >= 10 else dv) != int(d[n]):
            return False
    return True


def luhn(d: str) -> bool:
    soma = 0
    for i, c in enumerate(reversed(d)):
        x = int(c) * (2 if i % 2 else 1)
        soma += x - 9 if x > 9 else x
    return soma % 10 == 0


# ─── Formatação para exibir ───────────────────────────────────────────────────


def exibir(tipo: str, valor_norm: str) -> str:
    """O valor normalizado na forma de ler (a lista agrupa pelo normalizado)."""
    if tipo == "telefone":
        # a chave guarda 55 + DDD + 8 últimos dígitos (casa com e sem o nono dígito); celular volta com o 9
        v = valor_norm
        if len(v) == 12 and v.startswith("55") and v[4] in "6789":
            v = v[:4] + "9" + v[4:]
        return format_phone(v) or valor_norm
    if tipo == "cpf":
        d = valor_norm
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if tipo == "cnpj":
        d = valor_norm
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if tipo == "placa":
        return f"{valor_norm[:3]}-{valor_norm[3:]}" if valor_norm[4].isdigit() else valor_norm
    return valor_norm


# ─── Regras ───────────────────────────────────────────────────────────────────

_LINK = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"']+")
_WAME = re.compile(r"(?i)(?:wa\.me/|api\.whatsapp\.com/send\?phone=)\+?(\d{10,13})")
_JID = re.compile(r"(?i)(?<![\w.+-])(\d{10,15})@(?:s\.whatsapp\.net|c\.us)(?![\w-])")
_DOMINIOS_WHATSAPP = ("whatsapp.net", "g.us", "c.us", "lid", "broadcast", "newsletter", "status")
_EMAIL = re.compile(r"(?i)(?<![\w.+-])[a-z0-9][a-z0-9._%+-]{0,63}@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24}(?![\w-])")
_UUID = re.compile(r"(?i)(?<![0-9a-f-])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f-])")
_CNPJ = re.compile(r"(?<![\d./-])(\d{2})\.?(\d{3})\.?(\d{3})/?(\d{4})-?(\d{2})(?![\d/-]|\.\d)")
_CPF = re.compile(r"(?<![\d./-])(\d{3})(\.?)(\d{3})\2(\d{3})(-?)(\d{2})(?![\d/-]|\.\d)")
_TEL = re.compile(
    r"(?<![\d/.,-])(?:(\+?55)[\s.-]?)?(\(?)([1-9]{2})(\)?)([\s.-]?)(9?\d{4})([\s.-]?)(\d{4})(?![\d/-]|[.,]\d)"
)
_PLACA = re.compile(r"(?i)(?<![\w-])([a-z]{3})(-?)(\d[a-z0-9]\d{2})(?![\w-])")
_CONTEXTO_PLACA = re.compile(r"(?i)(placa|carro|moto|ve[ií]culo|caminh[aã]o|pickup|picape)\W{0,3}(\w+\W+){0,2}$")
# Selo digital: número e ponto antes, pontuação e número depois. Vírgula antes não serve de sinal, nem só espaço:
# as listas de autuações e de pátio trazem placas de verdade entre outros números. Quando o OCR quebra o formato
# (ponto perdido, final cortado), vale a palavra "selo" pouco antes com um número colado ao trecho.
_SELO_ANTES = re.compile(r"\d ?\. ?$")
_SELO_DEPOIS = re.compile(r" ?[.,] ?\d{3}")
_CONTEXTO_SELO = re.compile(r"(?i)\bselo\b")
_NUMERO_ANTES = re.compile(r"\d[^\w\n]{0,3}$")
_NUMERO_DEPOIS = re.compile(r"[^\w\n]{0,3}\d")
_RASTREIO = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2}\d{9}[A-Z]{2})(?![A-Za-z0-9])")
_IMEI = re.compile(r"(?<![\d-])(\d{2})[\s-]?(\d{6})[\s-]?(\d{6})[\s-]?(\d)(?![\d-])")
_CONTEXTO_IMEI = re.compile(r"(?i)imei\W{0,5}(\w+\W+){0,2}$")


def _fora(spans: list[tuple[int, int]], ini: int, fim: int) -> bool:
    return all(fim <= a or ini >= b for a, b in spans)


def _link_norm(url: str) -> str:
    url = url.rstrip(".,;:!?)]}*'\"")
    sem = re.sub(r"(?i)^https?://", "", url)
    host, _, resto = sem.partition("/")
    host = host.lower().removeprefix("www.")
    return host + ("/" + resto if resto else "")


def _telefone(m: re.Match) -> str | None:
    ddi, abre, ddd, fecha, sep1, parte1, sep2, parte2 = m.groups()
    if bool(abre) != bool(fecha) or not uf_from_number("55" + ddd + "00000000"):
        return None
    numero = parte1 + parte2
    formatado = bool(abre or sep1 or sep2 or ddi)
    if len(numero) == 9:
        if numero[0] != "9":
            return None
    elif numero[0] not in "2345" or not formatado:  # fixo: só formatado
        return None
    return chave_telefone("55" + ddd + numero)


def _selo_de_cartorio(texto: str, ini: int, fim: int) -> bool:
    antes = texto[max(0, ini - 60) : ini]
    if _SELO_ANTES.search(antes) and _SELO_DEPOIS.match(texto, fim):
        return True
    return bool(_CONTEXTO_SELO.search(antes) and (_NUMERO_ANTES.search(antes) or _NUMERO_DEPOIS.match(texto, fim)))


def extrair(texto: str | None) -> list[Achado]:
    """Todos os identificadores do texto, na ordem em que aparecem (desempate pelo tipo)."""
    if not texto:
        return []
    out: list[Achado] = []
    links: list[tuple[int, int]] = []
    for m in _LINK.finditer(texto):
        bruto = m.group(0).rstrip(".,;:!?)]}*'\"")
        links.append((m.start(), m.start() + len(bruto)))
        out.append(Achado("link", bruto, _link_norm(bruto), m.start(), m.start() + len(bruto)))
        for w in _WAME.finditer(bruto):
            if chave := chave_telefone(w.group(1)):
                out.append(Achado("telefone", w.group(1), chave, m.start() + w.start(1), m.start() + w.end(1)))
    for m in _JID.finditer(texto):
        if _fora(links, *m.span()) and (chave := chave_telefone(m.group(1))):
            links.append(m.span())
            out.append(Achado("telefone", m.group(1), chave, *m.span(1)))
    emails: list[tuple[int, int]] = []
    for m in _EMAIL.finditer(texto):
        dominio = m.group(0).rsplit("@", 1)[1].lower()
        if dominio.endswith(_DOMINIOS_WHATSAPP):
            continue
        if _fora(links, m.start(), m.end()):
            emails.append(m.span())
            out.append(Achado("email", m.group(0), m.group(0).casefold(), *m.span()))
    ocupado = links + emails
    for m in _UUID.finditer(texto):
        if _fora(ocupado, *m.span()):
            out.append(Achado("chave_aleatoria", m.group(0), m.group(0).lower(), *m.span()))
    docs: list[tuple[int, int]] = []
    for m in _CNPJ.finditer(texto):
        d = "".join(m.groups())
        if _fora(ocupado, *m.span()) and cnpj_valido(d):
            docs.append(m.span())
            out.append(Achado("cnpj", m.group(0), d, *m.span()))
    for m in _CPF.finditer(texto):
        d = m.group(1) + m.group(3) + m.group(4) + m.group(6)
        if _fora(ocupado + docs, *m.span()) and cpf_valido(d):
            # formatado como CPF (pontos ou hífen) não é telefone; só dígitos pode ser os dois
            if m.group(2) or m.group(5):
                docs.append(m.span())
            out.append(Achado("cpf", m.group(0), d, *m.span()))
    for m in _IMEI.finditer(texto):
        d = "".join(m.groups())
        if _fora(ocupado, *m.span()) and luhn(d) and _CONTEXTO_IMEI.search(texto[max(0, m.start() - 40) : m.start()]):
            docs.append(m.span())
            out.append(Achado("imei", m.group(0), d, *m.span()))
    for m in _TEL.finditer(texto):
        if _fora(ocupado + docs, *m.span()) and (chave := _telefone(m)):
            out.append(Achado("telefone", m.group(0), chave, *m.span()))
    for m in _PLACA.finditer(texto):
        bruto = m.group(0)
        if not _fora(ocupado, *m.span()):
            continue
        maiuscula = m.group(1).isupper() and m.group(3).upper() == m.group(3)
        contexto = _CONTEXTO_PLACA.search(texto[max(0, m.start() - 40) : m.start()])
        if contexto or ((maiuscula or m.group(2)) and not _selo_de_cartorio(texto, *m.span())):
            out.append(Achado("placa", bruto, (m.group(1) + m.group(3)).upper(), *m.span()))
    for m in _RASTREIO.finditer(texto):
        if _fora(ocupado, *m.span()):
            out.append(Achado("rastreio", m.group(1), m.group(1), *m.span()))
    out.sort(key=lambda a: (a.inicio, TIPOS.index(a.tipo), a.fim))
    # o mesmo valor no mesmo lugar uma vez só
    vistos: set[tuple] = set()
    unicos = []
    for a in out:
        k = (a.tipo, a.valor_norm, a.inicio)
        if k not in vistos:
            vistos.add(k)
            unicos.append(a)
    return unicos
