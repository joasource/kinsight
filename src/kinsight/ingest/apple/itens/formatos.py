"""Leitores dos formatos do retorno da Apple: e-mail (.eml), vCard e iCalendar. Só texto → estruturas; nada de banco.

vCard e iCalendar compartilham a sintaxe de linhas dobradas (a continuação começa com espaço ou tab) e de
parâmetros (``DTSTART;TZID=America/Sao_Paulo:2021…``), por isso um leitor de "linhas de conteúdo" serve aos dois."""

from __future__ import annotations

import email
import email.policy
import email.utils
import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from kinsight.emails.fios import ids_de_mensagem
from kinsight.ingest.apple import mime

# ─── linhas de conteúdo (vCard / iCalendar) ──────────────────────────────────


@dataclass(frozen=True)
class Linha:
    nome: str  # em maiúsculas, sem o prefixo de grupo (``item1.TEL`` → ``TEL``)
    params: dict[str, str]
    valor: str  # ainda com os escapes do formato


def desdobrar(texto: str) -> list[str]:
    """Junta as linhas dobradas (RFC 5545/6350): continuação = linha que começa com espaço ou tab."""
    saida: list[str] = []
    for ln in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if ln[:1] in (" ", "\t") and saida:
            saida[-1] += ln[1:]
        else:
            saida.append(ln)
    return [ln for ln in saida if ln.strip()]


def _cortar_fora_de_aspas(s: str, sep: str) -> int:
    aspas = False
    for i, c in enumerate(s):
        if c == '"':
            aspas = not aspas
        elif c == sep and not aspas:
            return i
    return -1


def ler_linha(ln: str) -> Linha | None:
    i = _cortar_fora_de_aspas(ln, ":")
    if i < 0:
        return None
    chave, valor = ln[:i], ln[i + 1 :]
    partes, params, ini = [], {}, 0
    while (j := _cortar_fora_de_aspas(chave[ini:], ";")) >= 0:
        partes.append(chave[ini : ini + j])
        ini += j + 1
    partes.append(chave[ini:])
    nome = partes[0].rsplit(".", 1)[-1].upper()
    for p in partes[1:]:
        k, igual, v = p.partition("=")
        # vCard 2.1 traz "TEL;CELL" sem "TYPE="; 3.0 repete TYPE (CELL,VOICE ou TYPE=CELL;TYPE=VOICE)
        k, v = (k.upper(), v.strip('"')) if igual else ("TYPE", k)
        params[k] = f"{params[k]},{v}" if k in params else v
    return Linha(nome, params, valor)


def desescapar(v: str) -> str:
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v)


def blocos(texto: str, tipo: str) -> list[list[Linha]]:
    """Linhas de cada ``BEGIN:<tipo>`` … ``END:<tipo>`` (sem as que pertencem a blocos internos, como o VALARM)."""
    saida: list[list[Linha]] = []
    atual: list[Linha] | None = None
    fundo = 0
    for ln in desdobrar(texto):
        ln = ler_linha(ln)
        if ln is None:
            continue
        if ln.nome == "BEGIN":
            if ln.valor.upper() == tipo and atual is None:
                atual, fundo = [], 0
            elif atual is not None:
                fundo += 1
        elif ln.nome == "END":
            if atual is not None and fundo:
                fundo -= 1
            elif atual is not None and ln.valor.upper() == tipo:
                saida.append(atual)
                atual = None
        elif atual is not None and not fundo:
            atual.append(ln)
    return saida


def _primeiro(linhas: list[Linha], nome: str) -> Linha | None:
    return next((ln for ln in linhas if ln.nome == nome), None)


# ─── vCard ───────────────────────────────────────────────────────────────────


@dataclass
class Contato:
    nome: str | None
    ids: list[tuple[str, str, str | None]] = field(default_factory=list)  # (tipo, valor, categoria)
    organizacao: str | None = None
    nota: str | None = None
    aniversario: str | None = None
    atualizado: str | None = None


def _tipos(ln: Linha) -> str | None:
    t = ",".join(x.lower() for x in ln.params.get("TYPE", "").split(",") if x and x.lower() not in ("pref", "voice"))
    return t or None


def ler_vcards(texto: str) -> list[Contato]:
    saida = []
    for ls in blocos(texto, "VCARD"):
        fn = _primeiro(ls, "FN")
        nome = desescapar(fn.valor).strip() if fn else ""
        n = _primeiro(ls, "N")
        if not nome and n:  # N = sobrenome;nome;adicionais;prefixo;sufixo
            p = [desescapar(x).strip() for x in n.valor.split(";")]
            nome = " ".join(x for x in (p[3:4] + p[1:2] + p[2:3] + p[0:1] + p[4:5]) if x)
        org = _primeiro(ls, "ORG")
        organizacao = " ".join(x.strip() for x in desescapar(org.valor).split(";") if x.strip()) if org else None
        if not nome:
            nome = organizacao or ""
        c = Contato(nome or None, organizacao=organizacao or None)
        for ln in ls:
            v = desescapar(ln.valor).strip()
            if not v:
                continue
            if ln.nome == "TEL":
                c.ids.append(("telefone", v, _tipos(ln)))
            elif ln.nome == "EMAIL":
                c.ids.append(("email", v, _tipos(ln)))
            elif ln.nome == "URL":
                c.ids.append(("site", v, _tipos(ln)))
            elif ln.nome == "NOTE":
                c.nota = v
            elif ln.nome == "BDAY":
                c.aniversario = v
            elif ln.nome == "REV":
                c.atualizado = v
        saida.append(c)
    return saida


# ─── iCalendar ───────────────────────────────────────────────────────────────


@dataclass
class Evento:
    uid: str | None
    titulo: str | None
    inicio: datetime | None  # UTC
    fim: datetime | None
    dia_inteiro: bool
    local: str | None
    descricao: str | None
    organizador: str | None
    participantes: list[str]
    repete: str | None
    criado: str | None
    alterado: str | None
    status: str | None


def _zona(nome: str | None):
    try:
        return ZoneInfo(nome) if nome else None
    except (ZoneInfoNotFoundError, ValueError):
        return None


def data_ics(ln: Linha | None, tz_padrao: ZoneInfo) -> tuple[datetime | None, bool]:
    """(instante em UTC, dia inteiro). ``…Z`` é UTC; com TZID vale a zona; sem nada (ou data solta), o fuso do caso."""
    if ln is None:
        return None, False
    v = ln.valor.strip()
    try:
        if len(v) == 8 or ln.params.get("VALUE", "").upper() == "DATE":
            d = datetime.strptime(v[:8], "%Y%m%d")
            return d.replace(tzinfo=tz_padrao).astimezone(UTC), True
        d = datetime.strptime(v.rstrip("Z"), "%Y%m%dT%H%M%S")
        if v.endswith("Z"):
            return d.replace(tzinfo=UTC), False
        z = _zona(ln.params.get("TZID")) or tz_padrao
        return d.replace(tzinfo=z).astimezone(UTC), False
    except (ValueError, OverflowError):  # inclui o ano 9999, que não cabe depois do fuso
        return None, False


def _txt(ls: list[Linha], nome: str) -> str | None:
    ln = _primeiro(ls, nome)
    v = desescapar(ln.valor).strip() if ln else ""
    return v or None


def ler_eventos(texto: str, tz_padrao: ZoneInfo) -> list[Evento]:
    saida = []
    for ls in blocos(texto, "VEVENT"):
        ini, dia = data_ics(_primeiro(ls, "DTSTART"), tz_padrao)
        fim, _ = data_ics(_primeiro(ls, "DTEND"), tz_padrao)
        org = _primeiro(ls, "ORGANIZER")
        saida.append(
            Evento(
                uid=_txt(ls, "UID"),
                titulo=_txt(ls, "SUMMARY"),
                inicio=ini,
                fim=fim,
                dia_inteiro=dia,
                local=_txt(ls, "LOCATION"),
                descricao=_txt(ls, "DESCRIPTION"),
                organizador=(org.params.get("CN") or org.valor.removeprefix("mailto:")) if org else None,
                participantes=[
                    ln.params.get("CN") or ln.valor.removeprefix("mailto:") for ln in ls if ln.nome == "ATTENDEE"
                ],
                repete=_txt(ls, "RRULE"),
                criado=_txt(ls, "CREATED"),
                alterado=_txt(ls, "LAST-MODIFIED"),
                status=_txt(ls, "STATUS"),
            )
        )
    return saida


# ─── e-mail ──────────────────────────────────────────────────────────────────


@dataclass
class Email:
    assunto: str | None
    remetente: str | None  # endereço, em minúsculas
    remetente_nome: str | None
    para: list[str]
    cc: list[str]
    data: datetime | None  # UTC
    message_id: str | None
    corpo: str
    anexos: list[dict]  # indice, nome, mime, tamanho, inline, sha256 do conteúdo decodificado
    so_cabecalho: bool = False
    cco: list[str] = field(default_factory=list)  # só no que a própria conta enviou ou rascunhou
    in_reply_to: str | None = None
    references: list[str] = field(default_factory=list)


class _SemTags(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes: list[str] = []
        self._pular = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._pular += 1
        elif tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "table"):
            self.partes.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self._pular:
            self._pular -= 1

    def handle_data(self, data):
        if not self._pular:
            self.partes.append(data)


def html_para_texto(html: str) -> str:
    p = _SemTags()
    try:
        p.feed(html)
        p.close()
    except Exception:  # HTML quebrado: o que deu para ler já está em partes
        pass
    linhas = [" ".join(ln.split()) for ln in "".join(p.partes).splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()


def _enderecos(valor) -> list[tuple[str, str]]:
    try:
        return [(n, a.lower()) for n, a in email.utils.getaddresses([str(valor)]) if a] if valor else []
    except Exception:
        return []


def _limpo(texto: str) -> str:
    """Sem os substitutos soltos (UTF-7 ou cabeçalho codificado malformado), que o SQLite não grava."""
    return texto.encode("utf-8", "replace").decode("utf-8")


def _corpo(msg) -> str:
    try:
        parte = msg.get_body(preferencelist=("plain", "html"))
    except Exception:
        parte = None
    if parte is None:
        return ""
    try:
        t = parte.get_content()
    except Exception:  # charset desconhecido: cai para bytes com substituição
        t = (parte.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
    return html_para_texto(t) if parte.get_content_type() == "text/html" else t.strip()


@dataclass
class Encadeamento:
    cco: list[str]
    in_reply_to: str | None
    references: list[str]


def ler_encadeamento(dados: bytes) -> Encadeamento:
    """Só o que liga o e-mail a outros e quem foi em cópia oculta, sem ler corpo nem anexos."""
    msg = email.parser.BytesHeaderParser(policy=email.policy.default).parsebytes(dados)
    return Encadeamento(**_encadeamento(msg))


def _encadeamento(msg) -> dict:
    def cab(nome: str) -> str:
        try:
            return " ".join(str(msg[nome] or "").split())
        except Exception:  # cabeçalho malformado
            return ""

    return {
        "cco": [a for _, a in _enderecos(cab("Bcc"))],
        "in_reply_to": next(iter(ids_de_mensagem(cab("In-Reply-To"))), None),
        "references": ids_de_mensagem(cab("References")),
    }


def descrever_anexo(parte, indice: int, *, com_md5: bool = False) -> dict:
    """A ficha de um anexo como fica em ``detalhes.anexos_do_email`` (a importação e a releitura gravam igual)."""
    conteudo = mime.conteudo(parte)
    desc = {**mime.descrever(parte, indice, conteudo), "sha256": hashlib.sha256(conteudo).hexdigest().upper()}
    if com_md5:
        desc["md5"] = hashlib.md5(conteudo, usedforsecurity=False).hexdigest().upper()
    return {k: _limpo(v) if isinstance(v, str) else v for k, v in desc.items()}


def ler_email(dados: bytes, *, so_cabecalho: bool = False, com_md5: bool = False) -> Email:
    msg = email.message_from_bytes(dados, policy=email.policy.default)

    def cab(nome: str) -> str | None:
        try:
            v = msg[nome]
        except Exception:  # cabeçalho malformado que o policy.default não aceita
            v = None
        return _limpo(str(v).strip()) if v is not None else None

    de = _enderecos(cab("From"))
    data = None
    if d := cab("Date"):
        try:
            dt = email.utils.parsedate_to_datetime(d)
            data = (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(UTC)
        except (TypeError, ValueError, IndexError, OverflowError):
            data = None
    anexos = []
    if not so_cabecalho:
        anexos = [descrever_anexo(p, i, com_md5=com_md5) for i, p in enumerate(mime.partes_anexas(msg))]
    return Email(
        assunto=cab("Subject") or None,
        remetente=de[0][1] if de else None,
        remetente_nome=(de[0][0] or None) if de else None,
        para=[a for _, a in _enderecos(cab("To"))],
        cc=[a for _, a in _enderecos(cab("Cc"))],
        data=data,
        message_id=cab("Message-ID"),
        corpo="" if so_cabecalho else _limpo(_corpo(msg)),
        anexos=anexos,
        so_cabecalho=so_cabecalho,
        **_encadeamento(msg),
    )


__all__ = [
    "Contato",
    "Email",
    "Evento",
    "Linha",
    "blocos",
    "data_ics",
    "desdobrar",
    "html_para_texto",
    "ler_email",
    "ler_encadeamento",
    "ler_eventos",
    "ler_vcards",
]
