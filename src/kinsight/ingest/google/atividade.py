"""``My Activity/<Produto>/MyActivity.html``: um bloco ``outer-cell`` por atividade registrada na conta. Só texto →
estruturas; nada de banco.

Cada bloco tem a ação em inglês ("Searched for", "Visited", "Used"…), o link e a data em UTC ao segundo; o Gemini põe a
resposta depois da data. O arquivo repete o mesmo bloco muitas vezes (o Play Store, o mesmo "Used" no mesmo segundo):
quem grava conta as cópias."""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from kinsight.ingest.google import datas

# grupos: o que decide o texto, a conversa e o que vai para a triagem da IA (query.SQL_ATIVIDADE_FORA)
PESQUISA, NAVEGACAO, VIDEO, MAPS, APP, VOZ, OUTRA, AVISO = (
    "pesquisa",
    "navegacao",
    "video",
    "maps",
    "app",
    "voz",
    "outra",
    "aviso",
)

PRODUTOS = {
    "Ads": "Anúncios",
    "Android TV": "Android TV",
    "Assistant": "Assistente",
    "Chrome": "Chrome",
    "Discover": "Discover",
    "Drive": "Drive",
    "Entertainment Space": "Entertainment Space",
    "Flights": "Voos",
    "Gemini Apps": "Gemini",
    "Gmail": "Gmail",
    "Google Analytics": "Google Analytics",
    "Google Play Games": "Play Games",
    "Google Play Store": "Play Store",
    "Help": "Ajuda",
    "Hotels": "Hotéis",
    "Image Search": "Pesquisa de imagens",
    "Maps": "Maps",
    "My Ad Center": "Central de anúncios",
    "Search": "Pesquisa",
    "Shopping": "Shopping",
    "Video Search": "Pesquisa de vídeos",
    "Voice Match": "Voice Match",
    "YouTube": "YouTube",
}

_NAVEGADORES = {"Chrome", "Ads", "Google Analytics", "Discover"}

_DATA = re.compile(r"^[A-Z][a-z]{2} \d{1,2}, \d{4}, \d{1,2}:\d\d:\d\d\s*[AP]M\s*UTC$")
_FECHOS = re.compile(r"(?:</div>|\s)+$")
# só a explicação do Google: o Chrome lista a mesma visita duas vezes, com e sem ela
_PORQUE = re.compile(r"<b>Why is this here\?</b>.*?(?=<b>|</div>|$)", re.DOTALL)
_BR = re.compile(r"<br\s*/?>")
_MARCAS = re.compile(r"<[^>]+>")
_LINK = re.compile(r'<a\s[^>]*?href="([^"]*)"')
_FONTE = re.compile(r'\ssrc="([^"]+)"')
_FIM_DE_PARAGRAFO = re.compile(r"</(?:p|li|h\d|tr)>|<br\s*/?>")
_AT = re.compile(r"[@=](-?\d{1,2}\.\d{3,}),(-?\d{1,3}\.\d{3,})")
_PAR = re.compile(r"(?<![\d.])(-?\d{1,2}\.\d{4,}),\s?(-?\d{1,3}\.\d{4,})")
_AVISOS = re.compile(
    r"^(?:\d+ notifications?$|\d+ cards? in your feed|Displayed |Received (?:a |\d+ )?[\"“]?.*notifications?|"
    r".* notification shown$)"
)
_NUMERO_APPS = re.compile(r"^Used (?!an Assistant feature)(.+)$", re.DOTALL)


@dataclass
class Atividade:
    produto: str  # nome da pasta, em inglês (o que o Google chama de produto)
    ident: str  # hash do bloco sem o "Why is this here?": o mesmo em outra parte da exportação é a mesma atividade
    ts: datetime | None
    grupo: str
    texto: str
    original: str  # primeira linha, como veio
    url: str | None = None
    dominio: str | None = None
    canal: str | None = None
    detalhes: list[str] = field(default_factory=list)
    local: dict | None = None  # lugar consultado (não é a posição do aparelho)
    arquivos: list[str] = field(default_factory=list)  # citados no bloco (gravação do Voice Match)
    porque: bool = False  # o bloco trouxe o "Why is this here?"


def _texto(trecho: str) -> str:
    return " ".join(html.unescape(_MARCAS.sub("", trecho)).split())


def _paragrafos(trecho: str) -> str:
    linhas = (_texto(x) for x in _FIM_DE_PARAGRAFO.split(trecho))
    return "\n".join(x for x in linhas if x)


def desembrulhar(url: str) -> str:
    """``google.com/url?q=<endereço>`` → o endereço real."""
    try:
        p = urlsplit(url)
        if p.path == "/url" and (p.hostname or "").removeprefix("www.").startswith("google."):
            q = parse_qs(p.query)
            return next(iter(q.get("q") or q.get("url") or []), url)
    except ValueError:
        pass
    return url


def _dominio(url: str | None) -> str | None:
    try:
        host = urlsplit(url or "").hostname
    except ValueError:
        return None
    return host.removeprefix("www.") if host else None


def _coordenadas(url: str | None, linhas: list[str]) -> dict | None:
    achado = _AT.search(url or "")
    if not achado:
        achado = next((m for x in linhas if (m := _PAR.search(x))), None)
    if not achado:
        return None
    lat, lon = float(achado[1]), float(achado[2])
    return {"lat": lat, "lon": lon} if abs(lat) <= 90 and abs(lon) <= 180 else None


def _classificar(produto: str, primeira: str, extras: list[str]) -> tuple[str, str]:
    """``(grupo, texto em português)``. O que não se reconhece fica como veio, em "outra"."""
    if _AVISOS.match(primeira):
        return AVISO, primeira

    def resto(prefixo: str) -> str | None:
        return primeira[len(prefixo) :].strip() if primeira.startswith(prefixo) else None

    if (x := resto("Searched for ")) is not None:
        return PESQUISA, f"Pesquisou: {x}"
    if (x := resto("Defined ")) is not None:
        return PESQUISA, f"Buscou a definição de: {x}"
    if (x := resto("Directions to ")) is not None:
        origem = extras[0] if extras else None
        origem = "local atual" if origem == "Current location" else origem
        return PESQUISA, f"Rota até: {x}" + (f" (de: {origem})" if origem else "")
    if (x := resto("Said ")) is not None:
        return PESQUISA, f"Disse ao Assistente: {x}"
    if (x := resto("Prompted ")) is not None:
        return PESQUISA, f"Perguntou ao Gemini: {x}"
    if primeira == "Trained voice model":
        return VOZ, "Treinou o modelo de voz (Voice Match)"
    if primeira == "Used an Assistant feature":
        return APP, "Usou um recurso do Assistente"
    if m := _NUMERO_APPS.match(primeira):
        return APP, f"Usou o app: {m[1]}"
    if (x := resto("Watched ")) is not None:
        return VIDEO, f"Assistiu: {x}"
    if (x := resto("Visited ")) is not None:
        # nos demais produtos é um resultado aberto (Pesquisa, Play Store, Ajuda…), não o histórico de navegação
        return (NAVEGACAO if produto in _NAVEGADORES else OUTRA), f"Visitou: {x}"
    if (x := resto("Viewed area around ")) is not None:
        return MAPS, f"Viu no mapa a área de {x}"
    if (x := resto("Viewed image from ")) is not None:
        return OUTRA, f"Viu uma imagem de {x}"
    if (x := resto("Viewed ")) is not None:
        return (MAPS if produto == "Maps" else OUTRA), f"Viu: {x}"
    if (x := resto("Subscribed to ")) is not None:
        return OUTRA, f"Inscreveu-se em: {x}"
    if (x := resto("Liked ")) is not None:
        return OUTRA, f"Curtiu: {x}"
    if (x := resto("Read ")) is not None:
        return OUTRA, f"Leu: {x}"
    if produto == "Maps":
        if primeira == "Explored on Google Maps":
            return MAPS, "Explorou no Google Maps"
        return MAPS, f"Abriu no Maps: {primeira}"
    return OUTRA, primeira


def _bloco(produto: str, bruto: str) -> Atividade | None:
    celulas = bruto.split('<div class="content-cell')[1:]
    if not celulas:
        return None
    corpo = celulas[0].partition(">")[2].removesuffix("</div>")
    pedacos = _BR.split(corpo)
    n = next((i for i, x in enumerate(pedacos) if _DATA.match(_texto(x))), None)
    antes = pedacos[:n] if n is not None else pedacos
    linhas = [t for x in antes if (t := _texto(x))]
    if not linhas:
        return None
    ts = datas.instante(_texto(pedacos[n])) if n is not None else None
    resposta = _paragrafos("<br>".join(pedacos[n + 1 :])) if n is not None else ""
    primeira, extras = linhas[0], linhas[1:]
    grupo, texto = _classificar(produto, primeira, extras)
    link = _LINK.search("<br>".join(antes))
    url = desembrulhar(html.unescape(link[1])) if link else None
    dominio = _dominio(url)
    canal = None
    if grupo == VIDEO and extras:
        canal = extras[0]
        texto += f" (canal: {canal})"
    elif primeira.startswith("Visited ") and dominio and dominio not in texto:
        texto += f" — {dominio}"
    if resposta:
        texto += f"\n\nResposta:\n{resposta}"
    legenda = celulas[2] if len(celulas) > 2 else ""
    detalhes = []
    if m := re.search(r"<b>Details:</b>(.*?)(?=<b>|</div>|$)", legenda, re.DOTALL):
        detalhes = [t for x in _BR.split(m[1]) if (t := _texto(x))]
    direita = celulas[1] if len(celulas) > 1 else ""
    # só o que não é link para fora: nome de arquivo ao lado do HTML
    arquivos = [html.unescape(s) for s in _FONTE.findall(direita) if "://" not in s]
    # idêntico = o bloco inteiro, rodapé incluído ("Products", "Why is this here?")
    # o último bloco da página leva junto os fechos dela: não contam
    # "idêntico" ignora só o "Why is this here?"; "Products" e "Details" diferentes são outro registro
    sem_porque, porques = _PORQUE.subn("", bruto)
    ident = hashlib.sha256(_FECHOS.sub("", sem_porque).encode()).hexdigest()[:24]
    local = None
    if grupo != AVISO and produto in ("Maps", "Search", "Hotels", "Flights"):
        local = _coordenadas(url, linhas)
    return Atividade(
        produto,
        ident,
        ts,
        grupo,
        texto,
        primeira,
        url,
        dominio,
        canal,
        detalhes,
        local,
        arquivos=arquivos,
        porque=porques > 0,
    )


def blocos(produto: str, dados: bytes):
    """As atividades de um ``MyActivity.html``, na ordem do arquivo, com as cópias (quem grava as conta)."""
    texto = dados.decode("utf-8-sig", errors="replace")
    for bruto in texto.split('<div class="outer-cell')[1:]:
        # o último bloco leva o fecho da página junto
        bruto = bruto.partition("</body>")[0]
        if a := _bloco(produto, bruto):
            yield a
