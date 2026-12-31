"""O e-mail original, aberto com segurança: bytes conferidos pelo SHA-256 do item, cabeçalhos completos e o HTML
higienizado para um ``iframe`` isolado (``sandbox="allow-same-origin"`` sem script, CSP sem rede).

O HTML de um e-mail apreendido é conteúdo hostil por definição: pode ter script, formulário, ``<img>`` de rastreio que
avisaria o remetente de que o e-mail foi aberto, CSS que busca fonte ou imagem. Aqui ele passa por uma lista de
permissões (só o que serve para ler), imagem remota **nunca** carrega (sem opção) e imagem ``cid:`` vira ``data:`` a
partir da própria parte do e-mail. O iframe do navegador ainda recebe uma CSP ``default-src 'none'``: se a lista falhar,
a rede continua fechada. A origem do quadro é a da página (``allow-same-origin``) só para ela medir a altura do e-mail e
repassar as teclas; script continua impossível (sem ``allow-scripts``, CSP e lista de permissões)."""

from __future__ import annotations

import base64
import email
import email.header
import email.policy
import hashlib
import html
import json
import re
import sqlite3
import zipfile
import zlib
from dataclasses import dataclass, field
from html.parser import HTMLParser

from kinsight.anexos_io import ArquivoIndisponivel, referencia
from kinsight.ingest.apple.zips import ler_zip

CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'"
_MAX_IMAGEM = 8 << 20  # imagem embutida maior que isto fica de fora (o srcdoc cresceria 4/3 dela)


class SemOriginal(Exception):
    """O e-mail não tem original a abrir (só cabeçalho, arquivo ausente ou zip alterado)."""


class OriginalDivergente(Exception):
    """Os bytes lidos não batem com o SHA-256 gravado na importação: nada é mostrado."""


def _bytes_apple_no_zip(conn: sqlite3.Connection, item_id: int) -> bytes:
    """E-mail da Apple em zip **comprimido** (ou sem ponteiro): lê o membro pelo nome, no diretório central."""
    a = conn.execute("SELECT fonte_id, container, path FROM audios WHERE id = ?", (item_id,)).fetchone()
    z = conn.execute(
        "SELECT zip_caminho FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (a["fonte_id"], a["container"])
    ).fetchone()
    if z is None:
        raise SemOriginal("O zip do e-mail não está cadastrado no caso.")
    try:
        membros = {m.nome: m for m in ler_zip(z["zip_caminho"], com_deslocamento=False)}
        m = membros.get(a["path"])
        if m is None:
            raise SemOriginal("O e-mail não está mais no zip.")
        with zipfile.ZipFile(z["zip_caminho"]) as zf:
            return zf.read(m.nome_bruto)
    except (OSError, zipfile.BadZipFile, KeyError) as e:
        raise SemOriginal(f"Zip indisponível: {e}") from e


def ler_bytes(conn: sqlite3.Connection, item_id: int) -> tuple[bytes, str]:
    """(bytes do .eml, SHA-256 do item). Confere o SHA-256 antes de entregar qualquer coisa."""
    r = conn.execute(
        "SELECT e.so_cabecalho, a.sha256, a.origem FROM emails e JOIN audios a ON a.id = e.item_id WHERE e.item_id = ?",
        (item_id,),
    ).fetchone()
    if r is None:
        raise SemOriginal("E-mail não encontrado.")
    if r["origem"] == "ufdr":
        raise SemOriginal("O relatório do Cellebrite não traz o arquivo .eml: só o corpo, que abre no leitor.")
    if r["so_cabecalho"]:
        raise SemOriginal("A origem entregou só o cabeçalho deste e-mail: não há original.")
    dados = None
    origem = referencia(conn, item_id, "emails")
    if origem:
        try:
            with origem.abrir() as f:
                dados = f.read()
        except ArquivoIndisponivel as e:
            if r["origem"] == "google":
                raise SemOriginal(str(e)) from e
    if dados is None:
        if r["origem"] == "google":
            raise SemOriginal("O e-mail não tem ponteiro para o mbox (rode Montar fios dos e-mails).")
        dados = _bytes_apple_no_zip(conn, item_id)
    sha = (r["sha256"] or "").upper()
    if hashlib.sha256(dados).hexdigest().upper() != sha:
        raise OriginalDivergente("O e-mail lido não confere com o SHA-256 gravado na importação.")
    return dados, sha


# ---------------------------------------------------------------- HTML higienizado
_PERMITIDAS = {
    "a", "abbr", "b", "big", "blockquote", "br", "caption", "center", "cite", "code", "col", "colgroup", "dd", "del",
    "div", "dl", "dt", "em", "font", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img", "ins", "li", "ol", "p",
    "pre", "q", "s", "small", "span", "strike", "strong", "sub", "sup", "table", "tbody", "td", "tfoot", "th",
    "thead", "tr", "tt", "u", "ul",
}  # fmt: skip
_VAZIAS = {"br", "hr", "img", "col"}
# some com o conteúdo: não tem nada que se leia nele
_DESCARTADAS = {
    "script", "iframe", "frame", "frameset", "object", "embed", "applet", "noscript", "template", "svg", "math",
    "title", "audio", "video", "canvas",
}  # fmt: skip
# sem fechamento no HTML: sai só a marca (esperar o fim dela esconderia o resto do e-mail)
_DESCARTADAS_SEM_FIM = {"embed", "frame"}
_ATRIBUTOS = {
    "align", "valign", "width", "height", "colspan", "rowspan", "bgcolor", "color", "face", "size", "border",
    "cellpadding", "cellspacing", "dir", "lang", "alt", "title", "class", "style", "nowrap", "start", "type",
}  # fmt: skip
_URL_CSS = re.compile(r"url\s*\(\s*(['\"]?)\s*([^)'\"]*)\1\s*\)", re.I)
_PERIGOSO_CSS = re.compile(r"@import[^;]*;?|expression\s*\([^)]*\)|behavior\s*:[^;]*|-moz-binding\s*:[^;]*", re.I)


@dataclass
class _Saida:
    bloqueadas: int = 0
    embutidas: int = 0
    pecas: list[str] = field(default_factory=list)


def _css(texto: str, saida: _Saida) -> str:
    """CSS sem ``@import``/``expression`` e sem ``url()`` que não seja ``data:`` (2ª trava: a CSP já impede)."""

    def url(m: re.Match) -> str:
        if m.group(2).strip().lower().startswith("data:image/"):
            return m.group(0)
        saida.bloqueadas += 1
        return "none"

    return _PERIGOSO_CSS.sub("", _URL_CSS.sub(url, texto))


class _Higienizador(HTMLParser):
    def __init__(self, cids: dict[str, str]):
        super().__init__(convert_charrefs=True)
        self.cids = cids
        self.saida = _Saida()
        self._pular: str | None = None
        self._prof = 0
        self._estilo = False

    # -- marcas
    def handle_starttag(self, tag: str, attrs: list) -> None:
        if self._pular:
            if tag == self._pular:
                self._prof += 1
            return
        if tag in _DESCARTADAS:
            if tag not in _DESCARTADAS_SEM_FIM:
                self._pular, self._prof = tag, 1
            return
        if tag == "style":
            self._estilo = True
            self.saida.pecas.append("<style>")
            return
        if tag not in _PERMITIDAS:
            return  # a marca some, o texto fica (form, button, label, html, body…)
        partes = []
        href = None
        for nome, valor in attrs:
            valor = valor or ""
            if tag == "a" and nome == "href":
                href = valor
            elif tag == "img" and nome == "src":
                novo = self._imagem(valor)
                if novo is None:
                    self.saida.pecas.append('<span class="bloqueada">[imagem bloqueada]</span>')
                    return
                partes.append(f'src="{novo}"')
            elif nome == "style":
                partes.append(f'style="{html.escape(_css(valor, self.saida), quote=True)}"')
            elif nome in _ATRIBUTOS and not (tag == "a" and nome == "title"):
                partes.append(f'{nome}="{html.escape(valor, quote=True)}"')
        # O link não navega (iframe sem popups): o endereço fica à vista para o analista conferir, no lugar do ``title``
        # que o e-mail trouxe (o navegador mostraria o primeiro, e o remetente escolheria o que se lê).
        if href and href.strip().lower().startswith(("http://", "https://", "mailto:")):
            partes.append(f'title="{html.escape(href, quote=True)}"')
        elif tag == "a" and (titulo := dict(attrs).get("title")):
            partes.append(f'title="{html.escape(titulo, quote=True)}"')
        self.saida.pecas.append(f"<{tag}{(' ' + ' '.join(partes)) if partes else ''}>")

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VAZIAS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if self._pular:
            if tag == self._pular:
                self._prof -= 1
                if self._prof == 0:
                    self._pular = None
            return
        if tag == "style":
            self._estilo = False
            self.saida.pecas.append("</style>")
        elif tag in _PERMITIDAS and tag not in _VAZIAS:
            self.saida.pecas.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self._pular:
            return
        if self._estilo:
            self.saida.pecas.append(_css(data, self.saida).replace("</", "<\\/"))
        else:
            self.saida.pecas.append(html.escape(data, quote=False))

    # comentários, declarações e instruções são descartados (handle_comment/decl/pi não fazem nada)

    def _imagem(self, src: str) -> str | None:
        s = src.strip()
        baixa = s.lower()
        if baixa.startswith("cid:"):
            uri = self.cids.get(s[4:].strip().strip("<>").lower())
            if uri:
                self.saida.embutidas += 1
                return html.escape(uri, quote=True)  # o tipo vem do cabeçalho da parte: não é confiável
            return None
        if baixa.startswith("data:image/") and "svg" not in baixa.split(",", 1)[0]:
            return html.escape(s, quote=True)
        self.saida.bloqueadas += 1  # http(s), //, ftp, caminho relativo…: tudo é rede ou nada
        return None


def higienizar(html_bruto: str, cids: dict[str, str] | None = None) -> tuple[str, int, int]:
    """(HTML seguro, imagens remotas bloqueadas, imagens ``cid:`` embutidas). Não é um documento: só o miolo."""
    h = _Higienizador(cids or {})
    h.feed(html_bruto)
    h.close()
    return "".join(h.saida.pecas), h.saida.bloqueadas, h.saida.embutidas


_ESTILO_BASE = (
    "body{font:14px/1.45 system-ui,sans-serif;margin:10px;overflow-wrap:anywhere;color:#111;background:#fff}"
    "img{max-width:100%;height:auto}table{max-width:100%}.bloqueada{color:#888;font-size:12px}"
)


def documento(miolo: str) -> str:
    """O documento do ``srcdoc``: a CSP vem antes de qualquer conteúdo do e-mail."""
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
        f"<style>{_ESTILO_BASE}</style></head><body>{miolo}</body></html>"
    )


# ---------------------------------------------------------------- o e-mail inteiro
def _decodificar(v) -> str:
    try:
        return str(email.header.make_header(email.header.decode_header(str(v)))).strip()
    except Exception:  # cabeçalho malformado: o bruto vale mais que nada
        return " ".join(str(v).split())


def cabecalhos(msg) -> list[list[str]]:
    """Todos os cabeçalhos do nível mais alto, na ordem e repetidos como vieram (Received, X-…)."""
    return [[nome, _decodificar(v)] for nome, v in msg.items()]


def _cids(msg) -> dict[str, str]:
    mapa: dict[str, str] = {}
    for p in msg.walk():
        cid = p.get("Content-ID")
        if not cid or p.get_content_maintype() != "image" or p.get_content_subtype().lower() == "svg+xml":
            continue
        try:
            dados = p.get_payload(decode=True) or b""
        except Exception:
            continue
        if 0 < len(dados) <= _MAX_IMAGEM:
            chave = str(cid).strip().strip("<>").lower()
            mapa.setdefault(chave, f"data:{p.get_content_type()};base64,{base64.b64encode(dados).decode()}")
    return mapa


def _parte_html(msg) -> str | None:
    try:
        corpo = msg.get_body(preferencelist=("html",))
    except Exception:
        return None
    if corpo is None or corpo.get_content_type() != "text/html":
        return None
    try:
        return corpo.get_content()
    except Exception:  # charset desconhecido
        return (corpo.get_payload(decode=True) or b"").decode("utf-8", errors="replace")


def ja_aberto_na_sessao(conn: sqlite3.Connection, login: str, item_id: int, inicio: str | None) -> bool:
    """Este usuário já abriu este original com sucesso desde ``inicio`` (começo da sessão)? Sem ``inicio``, não."""
    if not inicio:
        return False
    return (
        conn.execute(
            "SELECT 1 FROM auditoria WHERE ts >= ? AND acao = 'abrir_email_original' AND usuario = ? AND alvo = ? "
            "AND json_extract(detalhes, '$.falhou') IS NULL LIMIT 1",
            (inicio, login, str(item_id)),
        ).fetchone()
        is not None
    )


_PARECE_HTML = re.compile(r"<\s*(html|body|div|table|p|br|span|a|center|font|img|head|style)\b", re.I)


def _abrir_ufdr(conn: sqlite3.Connection, item_id: int) -> dict:
    """E-mail do relatório do Cellebrite: não há ``.eml``; o corpo está em ``emails_corpo`` com o SHA-256 do que veio no
    ``report.xml``, conferido aqui. Os "cabeçalhos" são os campos do relatório, não os do protocolo."""
    r = conn.execute(
        "SELECT c.html, c.sha256, a.nome, a.remetente, a.remetente_nome, a.ts_utc, a.detalhes, e.pasta FROM emails e "
        "JOIN audios a ON a.id = e.item_id LEFT JOIN emails_corpo c ON c.item_id = e.item_id WHERE e.item_id = ?",
        (item_id,),
    ).fetchone()
    if r is None or r["html"] is None:
        raise SemOriginal("O relatório do Cellebrite não trouxe o corpo deste e-mail.")
    try:
        bruto = zlib.decompress(r["html"])
    except zlib.error as e:
        raise OriginalDivergente("O corpo gravado está corrompido.") from e
    if hashlib.sha256(bruto).hexdigest().upper() != (r["sha256"] or "").upper():
        raise OriginalDivergente("O corpo lido não confere com o SHA-256 gravado na importação.")
    texto = bruto.decode("utf-8")
    doc = bloq = emb = None
    if _PARECE_HTML.search(texto):
        miolo, bloq, emb = higienizar(texto, {})
        doc = documento(miolo)
    d = json.loads(r["detalhes"] or "{}")
    campos = [
        ("Assunto", r["nome"]),
        ("De", f"{r['remetente_nome']} <{r['remetente']}>" if r["remetente_nome"] else r["remetente"]),
        ("Para", ", ".join(d.get("para") or [])),
        ("Cc", ", ".join(d.get("cc") or [])),
        ("Data (UTC)", r["ts_utc"]),
        ("Pasta no aplicativo", d.get("pasta_original")),
        ("Situação", d.get("status_email")),
        ("Prioridade", d.get("prioridade")),
        ("Aplicativo", d.get("email_ufdr")),
    ]
    return {
        "item_id": item_id,
        "sha256": r["sha256"].upper(),
        "tamanho": len(bruto),
        "tem_html": doc is not None,
        "html": doc,
        "imagens_bloqueadas": bloq or 0,
        "imagens_embutidas": emb or 0,
        "cabecalhos": [[k, str(v)] for k, v in campos if v],
    }


def abrir(conn: sqlite3.Connection, item_id: int, lido: tuple[bytes, str] | None = None) -> dict:
    """``lido``: o que ``ler_bytes`` já devolveu para este item (o Caso portátil grava o .eml e o HTML de uma leitura
    só)."""
    if (conn.execute("SELECT origem FROM audios WHERE id = ?", (item_id,)).fetchone() or [None])[0] == "ufdr":
        return _abrir_ufdr(conn, item_id)
    dados, sha = lido or ler_bytes(conn, item_id)
    msg = email.message_from_bytes(dados, policy=email.policy.default)
    bruto = _parte_html(msg)
    doc = bloq = emb = None
    if bruto is not None:
        miolo, bloq, emb = higienizar(bruto, _cids(msg))
        doc = documento(miolo)
    return {
        "item_id": item_id,
        "sha256": sha,
        "tamanho": len(dados),
        "tem_html": doc is not None,
        "html": doc,
        "imagens_bloqueadas": bloq or 0,
        "imagens_embutidas": emb or 0,
        # compat32 não recusa cabeçalho malformado
        "cabecalhos": cabecalhos(email.message_from_bytes(dados)),
    }
