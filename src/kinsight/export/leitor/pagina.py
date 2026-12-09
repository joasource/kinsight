"""Leitor: a página HTML (ao vivo ou com os dados embutidos)."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

PASTA = Path(__file__).parent
ARQUIVOS_PAGINA = ("leitor.css", "leitor.js")
_PARTES = {"leitor.css": ("css", "*.css"), "leitor.js": ("js", "*.js")}


def texto_arquivo(arquivo: str) -> str:
    """Texto de ``leitor.css``/``leitor.js``: as partes de ``css/`` e ``js/`` coladas na ordem do prefixo numérico,
    com uma linha em branco entre elas (cada parte termina sem linha em branco, como o prettier quer). Seguem sendo
    um único script/estilo (mesmo escopo, sem módulos), então a CSP por hash vale sobre o texto final."""
    pasta, padrao = _PARTES[arquivo]
    return "\n".join(f.read_text(encoding="utf-8") for f in sorted((PASTA / pasta).glob(padrao)))


def _hash_csp(script: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode() + "'"


def csp_pacote(*scripts: str) -> str:
    """CSP do pacote, que abre fora do kinsight (sem o cabeçalho do servidor): só rodam os scripts embutidos
    (pelo hash), e nada sai da máquina. O texto das mensagens vem de terceiros (o celular apreendido); se um escape
    for esquecido, um script injetado não roda, e mesmo um que rodasse não teria para onde mandar os dados.

    Mídias e fotos ficam em caminhos relativos (``midia/``, ``fotos/``): ``'self'`` cobre o pacote servido por
    HTTP, e ``file:`` o pacote aberto do disco (o ``'self'`` de uma página em ``file://`` muda de navegador para
    navegador). ``connect-src``: o "Copiar para o Word" busca as imagens para embuti-las. Estilo inline: a página
    tem atributos ``style=``."""
    local = "'self' file:"
    return "; ".join(
        (
            "default-src 'none'",
            "script-src " + " ".join(_hash_csp(s) for s in scripts),
            "style-src 'unsafe-inline'",
            f"img-src {local} data: blob:",
            f"media-src {local} blob:",
            f"connect-src {local}",
            "base-uri 'none'",
            "form-action 'none'",
        )
    )


def pagina(dados: dict | None = None) -> str:
    """HTML do leitor. Sem ``dados``: ao vivo (CSS e JS servidos pelo kinsight, que exige script externo). Com
    ``dados``: pacote autossuficiente (CSS, dados e JS embutidos)."""
    html = (PASTA / "leitor.html").read_text(encoding="utf-8")
    if dados is None:  # versão no endereço: um proxy com cache (Cloudflare) não serve CSS/JS antigos
        v = {a: hashlib.sha256(texto_arquivo(a).encode("utf-8")).hexdigest()[:12] for a in ARQUIVOS_PAGINA}
        return (
            html.replace("<!--CSP-->", "")  # ao vivo, a CSP vem no cabeçalho (SEGURANCA, em api/app.py)
            .replace("<!--CSS-->", f'<link rel="stylesheet" href="/leitor/leitor.css?v={v["leitor.css"]}">')
            .replace("<!--DADOS-->", "")
            .replace("<!--JS-->", f'<script src="/leitor/leitor.js?v={v["leitor.js"]}"></script>')
        )
    css = texto_arquivo("leitor.css")
    js = "\n" + texto_arquivo("leitor.js")
    # "<" só aparece dentro das strings do JSON. Como \u003c, nenhum texto de mensagem fecha o <script> ("</script>"),
    # muda o modo do parser ("<!--<script>") ou casa com os marcadores <!--…--> da página.
    bruto = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    dados_js = f"window.LEITOR = {bruto};"
    csp = csp_pacote(dados_js, js)
    return (
        html.replace("<!--CSP-->", f'<meta http-equiv="Content-Security-Policy" content="{csp}">')
        .replace("<!--CSS-->", f"<style>\n{css}</style>")
        .replace("<!--JS-->", f"<script>{js}</script>")
        .replace("<!--DADOS-->", f"<script>{dados_js}</script>")
    )
