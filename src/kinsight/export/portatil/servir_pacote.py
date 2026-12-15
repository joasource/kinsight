#!/usr/bin/env python3
"""Abre um pacote do Caso portátil por um servidor local mínimo, sem o kinsight.

Uso:  python servir.py [pasta do pacote] [--porta N] [--sem-navegador]   (sem argumento: a pasta deste arquivo)

O pacote continua abrindo do disco (``index.html``, ``file://``) sem nada disto; o servidor só existe para quem
prefere abrir por ``http://127.0.0.1`` (alguns navegadores e políticas de empresa tratam melhor) e é a base do
binário da equipe. Só usa a biblioteca padrão do Python 3.8+. Regras:

- escuta **só** em 127.0.0.1, numa porta livre sorteada (nada na rede, nada de fora da máquina);
- aceita só GET e HEAD, só arquivos de dentro da pasta do pacote (nunca ``..``), nada de listagem de pastas;
- recusa pedido cujo ``Host`` não seja o endereço local (contra DNS rebinding) e cujo token não seja o da sessão
  (o token vai na URL que o programa abre e vira cookie ``SameSite=Strict``; outro programa da máquina que adivinhe
  a porta não lê o pacote);
- grava ``auditoria.log`` (texto, só acréscimo) ao lado deste arquivo: quando o servidor abriu e fechou e, se um dia
  houver pedido que não seja só ler um arquivo do pacote, quem pediu e o quê."""

from __future__ import annotations

import argparse
import getpass
import hmac
import mimetypes
import secrets
import sys
import threading
import webbrowser
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

COOKIE = "kinsight_pacote"
TIPOS = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json",
}


def agora() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Auditoria:
    """Um arquivo de texto, só com acréscimo de linhas: ``data  usuário  ação  detalhe``."""

    def __init__(self, caminho: Path) -> None:
        self.caminho = caminho
        self._trava = threading.Lock()
        try:
            self.usuario = getpass.getuser()
        except Exception:
            self.usuario = "desconhecido"

    def registrar(self, acao: str, detalhe: str = "") -> None:
        linha = f"{agora()}  {self.usuario}  {acao}  {detalhe}".rstrip() + "\n"
        with self._trava, self.caminho.open("a", encoding="utf-8") as f:
            f.write(linha)


def tipo_do_arquivo(caminho: Path) -> str:
    return TIPOS.get(caminho.suffix.lower()) or mimetypes.guess_type(caminho.name)[0] or "application/octet-stream"


def resolver(pasta: Path, caminho_url: str) -> Path | None:
    """O arquivo do pacote que o endereço pede, ou ``None`` (fora da pasta, não é arquivo). ``/`` é o index.html."""
    relativo = unquote(urlsplit(caminho_url).path).lstrip("/") or "index.html"
    destino = (pasta / relativo).resolve()
    try:
        destino.relative_to(pasta)
    except ValueError:
        return None
    return destino if destino.is_file() else None


def criar_servidor(pasta: Path, porta: int = 0, auditoria: Auditoria | None = None) -> tuple[ThreadingHTTPServer, str]:
    """(servidor ainda parado, token da sessão). ``porta`` 0 sorteia uma livre."""
    pasta = pasta.resolve()
    token = secrets.token_urlsafe(24)
    log = auditoria

    class Manipulador(BaseHTTPRequestHandler):
        server_version = "kinsight-pacote"
        sys_version = ""

        def log_message(self, formato, *args) -> None:
            return

        def _hosts_validos(self) -> set[str]:
            p = self.server.server_address[1]
            return {f"127.0.0.1:{p}", f"localhost:{p}"}

        def _recusar(self, codigo: HTTPStatus, texto: str) -> None:
            corpo = texto.encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            if codigo == HTTPStatus.METHOD_NOT_ALLOWED:
                self.send_header("Allow", "GET, HEAD")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corpo)

        def _cookie(self) -> str | None:
            for parte in (self.headers.get("Cookie") or "").split(";"):
                nome, _, valor = parte.strip().partition("=")
                if nome == COOKIE:
                    return valor
            return None

        def _servir(self) -> None:
            if (self.headers.get("Host") or "").lower() not in self._hosts_validos():
                return self._recusar(HTTPStatus.FORBIDDEN, "Endereço não permitido.")
            url = urlsplit(self.path)
            enviado = (parse_qs(url.query).get("t") or [None])[0]
            cookie = self._cookie()
            if not any(t and hmac.compare_digest(t, token) for t in (enviado, cookie)):
                return self._recusar(HTTPStatus.FORBIDDEN, "Abra o pacote pelo endereço que o programa mostrou.")
            if self.command not in ("GET", "HEAD"):
                return self._recusar(HTTPStatus.METHOD_NOT_ALLOWED, "Só leitura.")
            arquivo = resolver(pasta, url.path)
            if arquivo is None:
                return self._recusar(HTTPStatus.NOT_FOUND, "Não encontrado.")
            tamanho = arquivo.stat().st_size
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", tipo_do_arquivo(arquivo))
            self.send_header("Content-Length", str(tamanho))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if enviado and not (cookie and hmac.compare_digest(cookie, token)):
                self.send_header("Set-Cookie", f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict")
            self.end_headers()
            if self.command == "HEAD":
                return
            with arquivo.open("rb") as f:
                while bloco := f.read(1 << 20):
                    self.wfile.write(bloco)

        do_GET = do_HEAD = _servir

        def _outro_metodo(self) -> None:
            if log:
                log.registrar("recusado", f"{self.command} {self.path.split('?')[0]}")
            self._servir()

        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _outro_metodo

    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Manipulador)
    servidor.daemon_threads = True
    return servidor, token


def pasta_padrao() -> Path:
    """Onde está o pacote quando não se diz: ao lado deste arquivo ou, no binário (PyInstaller extrai o código numa
    pasta temporária), ao lado do executável."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Abre o pacote do Caso portátil num servidor local (só 127.0.0.1).")
    ap.add_argument("pasta", nargs="?", default=None, help="pasta do pacote (padrão: a deste arquivo)")
    ap.add_argument("--porta", type=int, default=0, help="porta (padrão: uma livre, sorteada)")
    ap.add_argument("--sem-navegador", action="store_true", help="só mostra o endereço, sem abrir o navegador")
    args = ap.parse_args(argv)
    pasta = Path(args.pasta).resolve() if args.pasta else pasta_padrao()
    if not (pasta / "index.html").is_file():
        print("Esta não é a pasta de um pacote (falta o index.html).", file=sys.stderr)
        return 2
    auditoria = Auditoria(pasta / "auditoria.log")
    servidor, token = criar_servidor(pasta, args.porta, auditoria)
    endereco = f"http://127.0.0.1:{servidor.server_address[1]}/?t={token}"
    print(f"Pacote aberto em {endereco}\nCtrl+C encerra. Só esta máquina enxerga este endereço.", flush=True)
    auditoria.registrar("abriu", f"porta {servidor.server_address[1]}")
    if not args.sem_navegador:
        threading.Timer(0.3, webbrowser.open, args=(endereco,)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
        auditoria.registrar("fechou")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
