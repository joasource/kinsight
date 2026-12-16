"""Caso portátil: as páginas do pacote (a casca com o menu dos módulos, o leitor e o LEIA-ME)."""

from __future__ import annotations

import html
from pathlib import Path

from kinsight.export.leitor.pagina import PASTA as PASTA_LEITOR
from kinsight.export.leitor.pagina import csp_pacote, texto_arquivo

PASTA = Path(__file__).parent
PASTA_WEB = PASTA / "web"  # o visualizador compilado (npm run build); fora do git

# Dados e código do visualizador são arquivos locais (.js) carregados por <script src>: ``file:`` cobre o pacote
# aberto do disco (o 'self' de uma página file:// muda de navegador para navegador). Script injetado no meio de um
# texto de mensagem (inline) continua barrado: não há 'unsafe-inline' em script-src. Nada sai da máquina.
CSP_CASCA = "; ".join(
    (
        "default-src 'none'",
        "script-src 'self' file:",
        "style-src 'self' file: 'unsafe-inline'",
        "font-src 'self' file: data:",
        "img-src 'self' file: data: blob:",
        "media-src 'self' file: blob:",
        "connect-src 'none'",
        "base-uri 'none'",
        "form-action 'none'",
    )
)


def visualizador_compilado() -> bool:
    return (PASTA_WEB / "portatil.html").is_file() and (PASTA_WEB / "app" / "portatil.js").is_file()


def exigir_visualizador() -> None:
    if not visualizador_compilado():
        raise ValueError(
            "O visualizador do Caso portátil ainda não foi compilado nesta instalação "
            "(rode `kinsight build-web`, ou `npm run build` na pasta web)."
        )


# Pacote com senha: o cofre (app/cofre.js) decifra os dados na memória e os executa como script de blob:, então a CSP
# passa a aceitar ``blob:`` em script-src (só o que o próprio cofre cria, de arquivo que o GCM autenticou).
ARQUIVO_COFRE_JS = PASTA / "cofre.js"
SCRIPTS_COFRE = ["dados/cofre.js", "app/cofre.js"]


def casca(scripts: list[str] | None = None, cofre: bool = False) -> str:
    """``index.html``: o visualizador compilado (React, um só script clássico) com a CSP e os dados dos módulos."""
    base = (PASTA_WEB / "portatil.html").read_text(encoding="utf-8")
    csp = CSP_CASCA.replace("script-src 'self' file:", "script-src 'self' file: blob:") if cofre else CSP_CASCA
    meta = f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
    todos = [*(SCRIPTS_COFRE if cofre else []), "dados/manifesto-modulos.js", *(scripts or [])]
    dados = "\n    ".join(f'<script src="{s}"></script>' for s in todos)
    # o dado precisa existir antes do visualizador: <script> comum (síncrono) vem antes do <script defer> dele
    saida = base.replace("<title>", f"{meta}\n    <title>", 1)
    marca = "<script defer"
    assert marca in saida, "portatil.html compilado sem o script do visualizador"
    return saida.replace(marca, f"{dados}\n    {marca}", 1)


def leitor(cofre: bool = False) -> str:
    """``conversas.html``: o leitor de conversas com o código embutido (pelo hash) e os dados em arquivos ao lado.
    Com ``cofre`` o código só começa depois que a senha abriu os dados (``Cofre.pronto``)."""
    modelo = (PASTA_LEITOR / "leitor.html").read_text(encoding="utf-8")
    js = "\n" + texto_arquivo("leitor.js")
    if cofre:
        js = "\n(async () => {\nawait window.Cofre.pronto;" + js + "\n})();\n"
    css = texto_arquivo("leitor.css")
    liberar = "file: blob: " if cofre else "file: "
    csp = csp_pacote(js).replace("script-src ", f"script-src {liberar}", 1)  # dados/*.js: carregados sob demanda
    dados = "".join(f'<script src="{s}"></script>' for s in SCRIPTS_COFRE) if cofre else ""
    return (
        modelo.replace("<!--CSP-->", f'<meta http-equiv="Content-Security-Policy" content="{csp}">')
        .replace("<!--CSS-->", f"<style>\n{css}</style>")
        .replace("<!--DADOS-->", dados + '<script src="dados/leitor-base.js"></script>')
        .replace("<!--JS-->", f"<script>{js}</script>")
    )


def leia_me_cofre() -> str:
    """``LEIA-ME.html`` do pacote com senha: nada do caso (nem o nome), só como abrir."""
    return """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LEIA-ME · pacote protegido</title>
<style>
body{font:16px/1.55 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#1b2333}
code{background:#eef1f6;padding:.1em .35em;border-radius:4px}
h1{font-size:1.5rem}h2{font-size:1.1rem;margin-top:1.6rem}
</style></head>
<body>
<h1>Caso portátil · pacote protegido por senha</h1>
<p>Material sigiloso. Este pacote é de <b>somente leitura</b> e o conteúdo dele está cifrado (AES-256-GCM): sem a senha,
nenhum arquivo daqui diz nada sobre o caso.</p>
<h2>Como abrir</h2>
<p>Dê dois cliques em <code>index.html</code> (qualquer navegador atual: Chrome, Edge ou Firefox) e digite a
senha. Se veio em <code>.zip</code>, extraia tudo antes. A senha não fica gravada em lugar nenhum; sem ela o
conteúdo não pode ser recuperado.</p>
<h2>Integridade</h2>
<p><code>python verificar.py</code> confere os arquivos pelo <code>SHA256SUMS</code> sem precisar da senha.</p>
<p>Por segurança, um pacote com senha não leva mídias (fotos, vídeos, áudios e documentos).</p>
</body></html>
"""


def leia_me(manifesto: dict) -> str:
    """``LEIA-ME.html``: como abrir, o que contém e como conferir. Sem script nenhum."""
    e = html.escape
    recorte = manifesto.get("recorte", {}).get("descricao") or []
    c = manifesto.get("conteudo", {})
    linhas = "".join(f"<li>{e(x)}</li>" for x in recorte) or "<li>Caso inteiro, sem recorte.</li>"
    minis = c.get("miniaturas", 0)
    so_mini = c.get("midia") == "miniaturas"
    nota_mini = (
        (
            f"<p><b>{minis} miniatura(s)</b> (imagens reduzidas, quadros de vídeo, capas de PDF) feitas pelo kinsight: "
            "<b>não são os arquivos originais</b>"
            + (
                " e este pacote <b>não contém os originais</b>, então não serve de prova das mídias; os originais e "
                "o SHA-256 deles estão no caso."
                if so_mini
                else "; os originais seguem no pacote, com o SHA-256 conferido."
            )
            + "</p>"
        )
        if minis
        else ""
    )
    com_leitor = any(m.get("chave") == "conversas" and m.get("presente") for m in manifesto.get("modulos", []))
    abrir_conversas = "As conversas abrem em <code>conversas.html</code>. " if com_leitor else ""
    com_emails = any(m.get("chave") == "emails" and m.get("presente") for m in manifesto.get("modulos", []))
    emails = manifesto.get("emails") or {}
    abrir_emails = (
        f"Os {emails.get('emails', 0)} e-mail(s) abrem em <b>E-mails</b>, no menu de <code>index.html</code>: "
        "o texto de cada um"
        + (" e o HTML original higienizado (sem script e sem imagem remota)" if emails.get("html") else "")
        + (
            f"; {emails.get('anexos', 0)} arquivo(s) de anexo em <code>midia/</code> (o que o navegador executaria, "
            "como HTML, vai com o nome terminado em .txt ou .bin, sem mudar o conteúdo)"
            if emails.get("com_anexos")
            else "; os anexos só com nome, tamanho e SHA-256 (o arquivo não vai neste pacote)"
        )
        + (
            f"; {emails.get('eml', 0)} arquivo(s) .eml em <code>emails/</code>. "
            if emails.get("com_eml")
            else "; o .eml não vai neste pacote. "
        )
        if com_emails
        else ""
    )
    conteudo_de = (
        ""
        if com_leitor
        else "Sem a página de conversas: "
        if com_emails
        else "Só as mídias, sem o texto das mensagens: "
    )
    lacunas = ": as lacunas aparecem nas conversas." if com_leitor else "."
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LEIA-ME · {e(manifesto.get("caso", ""))}</title>
<style>
body{{font:16px/1.55 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#1b2333}}
code{{background:#eef1f6;padding:.1em .35em;border-radius:4px}}
h1{{font-size:1.5rem}}h2{{font-size:1.1rem;margin-top:1.6rem}}
</style></head>
<body>
<h1>Caso portátil · {e(manifesto.get("caso", ""))}</h1>
<p>Material sigiloso. Pacote de <b>somente leitura</b>, gerado em {e(str(manifesto.get("gerado_em", "")))} pela versão
{e(str(manifesto.get("versao_kinsight", "")))} do kinsight. Não precisa de instalação nem de internet.</p>
<h2>Como abrir</h2>
<p>Dê dois cliques em <code>index.html</code> (qualquer navegador atual: Chrome, Edge ou Firefox).
{abrir_conversas}{abrir_emails}Se o pacote veio em <code>.zip</code>, extraia tudo antes (não abra de dentro do
zip).</p>
<h2>O que contém</h2>
<p>{conteudo_de}{c.get("conversas", 0)} conversa(s), {c.get("itens", 0)} item(ns),
{c.get("arquivos_copiados", 0)} arquivo(s) de mídia.</p>
{nota_mini}<ul>{linhas}</ul>
<p>O que ficou fora do recorte <b>não está no pacote</b>{lacunas}</p>
<h2>Como conferir que nada mudou</h2>
<p>Com o Python 3 instalado: <code>python verificar.py</code>, na pasta do pacote. Ele recalcula o SHA-256 de cada
arquivo e compara com <code>SHA256SUMS</code>. O SHA-256 do <code>manifesto.json</code> está registrado na auditoria
do caso.</p>
<h2>Abrir por um servidor local (opcional)</h2>
<p><code>python servir.py</code> abre o pacote em <code>http://127.0.0.1</code>, só nesta máquina, com um endereço
próprio da sessão, e grava <code>auditoria.log</code>. Não é necessário: dois cliques em <code>index.html</code>
continuam abrindo o pacote. Se o arquivo <code>.vetores</code> (gerado na predefinição Equipe) estiver ao lado
da pasta do pacote, o servidor também procura rostos parecidos entre os rostos do pacote; ele é da equipe e não
vai dentro do pacote.</p>
<h2>Conteúdo de IA</h2>
<p>O que foi gerado por IA é sugestão: só o que o analista confirmou conta como achado. Onde aparece, vem
marcado como IA.</p>
</body></html>
"""
