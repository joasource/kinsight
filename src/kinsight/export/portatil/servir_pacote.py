#!/usr/bin/env python3
"""Abre um pacote do Caso portátil por um servidor local mínimo, sem o kinsight.

Uso:  python servir.py [pasta do pacote] [--porta N] [--sem-navegador]   (sem argumento: a pasta deste arquivo)

O pacote continua abrindo do disco (``index.html``, ``file://``) sem nada disto; o servidor só existe para quem
prefere abrir por ``http://127.0.0.1`` (alguns navegadores e políticas de empresa tratam melhor) e é a base do
binário da equipe. Só usa a biblioteca padrão do Python 3.8+. Regras:

- escuta **só** em 127.0.0.1, numa porta livre sorteada (nada na rede, nada de fora da máquina);
- aceita só GET e HEAD, só arquivos de dentro da pasta do pacote (nunca ``..``), nada de listagem de pastas;
- o que veio do aparelho (anexos, mídias) é servido em sandbox: não roda script nem enxerga o resto do pacote;
- recusa pedido cujo ``Host`` não seja o endereço local (contra DNS rebinding) e cujo token não seja o da sessão
  (o token vai na URL que o programa abre e vira cookie ``SameSite=Strict``; outro programa da máquina que adivinhe
  a porta não lê o pacote);
- **busca de rosto** (só se existir o arquivo ``<pasta>.vetores`` ao lado da pasta do pacote, gerado na predefinição
  Equipe): ``POST /api/portatil/buscar-rostos`` procura, entre os rostos do pacote, os parecidos com um rosto ou com um
  grupo dele. É a única escrita aceita (cookie da sessão e cabeçalho ``X-Kinsight``), não grava nada no pacote e cada
  busca vira uma linha do ``auditoria.log``. Usa numpy se houver; sem ele faz a conta em Python puro, só mais devagar;
- grava ``auditoria.log`` (texto, só acréscimo) ao lado deste arquivo: quando o servidor abriu e fechou e, se um dia
  houver pedido que não seja só ler um arquivo do pacote, quem pediu e o quê."""

from __future__ import annotations

import argparse
import getpass
import hmac
import json
import mimetypes
import re
import secrets
import struct
import sys
import threading
import webbrowser
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from operator import mul
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

try:  # opcional: o servidor funciona sem ele
    import numpy as np
except Exception:  # pragma: no cover - depende da máquina
    np = None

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


def intervalo(cabecalho: str | None, total: int) -> tuple[int, int] | None:
    """(início, fim inclusive) do cabeçalho ``Range``, ou ``None`` (sem ele, malformado ou com vários intervalos: vai o
    arquivo inteiro). ``ValueError``: o intervalo está fora do arquivo. Sem isto o navegador não avança um vídeo."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (cabecalho or "").strip())
    if not m or not (m[1] or m[2]):
        return None
    if not m[1]:  # os últimos N bytes
        if not int(m[2]) or not total:
            raise ValueError
        return max(total - int(m[2]), 0), total - 1
    ini, fim = int(m[1]), int(m[2]) if m[2] else total - 1
    if m[2] and fim < ini:
        return None
    if ini >= total:
        raise ValueError
    return ini, min(fim, total - 1)


MAGIA_VETORES = b"KVET1\n"
LIMITE_RESULTADOS = 2000
MINIMO_PADRAO = 0.35


class Vetores:
    """Os vetores dos rostos do pacote (arquivo ao lado da pasta; formato em ``vetores_pacote.py``), em memória."""

    def __init__(self, caminho: Path) -> None:
        b = caminho.read_bytes()
        if not b.startswith(MAGIA_VETORES):
            raise ValueError("Arquivo de vetores inválido.")
        fim = b.index(b"\n", len(MAGIA_VETORES))
        cab = json.loads(b[len(MAGIA_VETORES) : fim])
        self.n, self.dim, pos = int(cab["n"]), int(cab["dim"]), fim + 1
        campos = []
        for _ in range(4):
            campos.append(list(struct.unpack(f"<{self.n}i", b[pos : pos + 4 * self.n])))
            pos += 4 * self.n
        self.rosto, self.anexo, self.item, self.grupo = campos
        bruto = b[pos : pos + self.n * self.dim]
        if len(bruto) != self.n * self.dim:
            raise ValueError("Arquivo de vetores cortado.")
        self.motor = "numpy" if np is not None else "python"
        if np is not None:
            self.matriz = np.frombuffer(bruto, np.int8).reshape(self.n, self.dim).astype(np.float32) / 127.0
        else:
            # Sem numpy os vetores ficam como bytes (uma lista de listas de inteiros gastaria gigabytes com dezenas de
            # milhares de rostos): cada linha é lida como int8 só na hora da conta.
            self.bruto = memoryview(bruto).cast("b")

    def _linha(self, i: int) -> list[int]:
        return self.bruto[i * self.dim : (i + 1) * self.dim].tolist()

    def _referencia(self, rosto_id: int | None, grupo_id: int | None) -> tuple[list[float], set[int]] | None:
        """(vetor de busca de norma 1, rostos que ficam fora do resultado) ou None se não há o que procurar."""
        if rosto_id is not None:
            quais = [i for i, r in enumerate(self.rosto) if r == rosto_id][:1]
        else:
            quais = [i for i, g in enumerate(self.grupo) if g == grupo_id]
        if not quais:
            return None
        soma = [0.0] * self.dim
        for i in quais:
            linha = self.matriz[i].tolist() if np is not None else [x / 127.0 for x in self._linha(i)]
            soma = [soma[k] + linha[k] for k in range(self.dim)]
        norma = sum(x * x for x in soma) ** 0.5 or 1.0
        fora = {self.rosto[i] for i in quais}
        return [x / norma for x in soma], fora

    def buscar(
        self, rosto_id: int | None, grupo_id: int | None, minimo: float, limite: int = LIMITE_RESULTADOS
    ) -> list[dict] | None:
        """Linhas (rosto, anexo, item) mais parecidas do que ``minimo``, da mais à menos parecida; empate pelo número
        do rosto e do anexo (a ordem é sempre a mesma). ``None``: o rosto ou o grupo não está no pacote."""
        ref = self._referencia(rosto_id, grupo_id)
        if ref is None:
            return None
        vetor, fora = ref
        if np is not None:
            sims = (self.matriz @ np.asarray(vetor, np.float32)).tolist()
        else:
            ref = [round(x * 127) for x in vetor]  # a conta em inteiros é bem mais rápida em Python puro
            d = self.dim
            sims = [sum(map(mul, self.bruto[i * d : (i + 1) * d], ref)) / (127.0 * 127.0) for i in range(self.n)]
        achados = [
            {
                "rosto_id": self.rosto[i],
                "anexo_id": self.anexo[i],
                "item_id": self.item[i],
                "grupo_id": self.grupo[i] if self.grupo[i] >= 0 else None,
                "similaridade": round(float(s), 4),
            }
            for i, s in enumerate(sims)
            if s >= minimo and self.rosto[i] not in fora
        ]
        achados.sort(key=lambda x: (-x["similaridade"], x["rosto_id"], x["anexo_id"]))
        return achados[:limite]


def carregar_vetores(pasta: Path) -> Vetores | None:
    """O arquivo de vetores ao lado da pasta do pacote, ou None (sem ele, sem busca de rosto)."""
    caminho = pasta.parent / f"{pasta.name}.vetores"
    if not caminho.is_file():
        return None
    try:
        return Vetores(caminho)
    except (OSError, ValueError, struct.error):
        return None


def pagina_servida(pasta: Path, arquivo: Path, com_busca: bool) -> bytes | None:
    """O HTML como vai por HTTP, ou ``None`` (vai como está no disco). Só as duas páginas do próprio pacote mudam: um
    ``.html`` que veio do aparelho apreendido nunca ganha permissão. O arquivo em disco segue como foi gerado.

    - ``conversas.html`` só aceita script de ``file:``; por HTTP o navegador bloqueava os dados e o leitor não abria.
    - ``index.html`` fecha ``connect-src``; com a busca de rosto ele precisa falar com este servidor (e só com ele)."""
    if arquivo == pasta / "conversas.html":
        return arquivo.read_bytes().replace(b"script-src file:", b"script-src 'self' file:", 1)
    if arquivo == pasta / "index.html" and com_busca:
        return arquivo.read_bytes().replace(b"connect-src 'none'", b"connect-src 'self'", 1)
    return None


def em_sandbox(pasta: Path, arquivo: Path) -> bool:
    """O arquivo vai com ``Content-Security-Policy: sandbox``? Um ``.html`` ou ``.svg`` do aparelho apreendido, aberto
    por HTTP, estaria no endereço do pacote e com o cookie da sessão: o script dele leria o pacote inteiro e pediria
    buscas de rosto. Vale para tudo, menos o que é do próprio pacote (as três páginas e o código de ``app/`` e
    ``dados/``) e o PDF, que o visualizador do navegador não abre em sandbox e cujo script ele já isola."""
    relativo = arquivo.relative_to(pasta)
    partes, sufixo = relativo.parts, arquivo.suffix.lower()
    if len(partes) == 1 and partes[0] in ("index.html", "conversas.html", "LEIA-ME.html"):
        return False
    if partes[0] in ("app", "dados") and sufixo in (".js", ".mjs", ".css", ".wasm"):
        return False
    return sufixo != ".pdf"


def criar_servidor(pasta: Path, porta: int = 0, auditoria: Auditoria | None = None) -> tuple[ThreadingHTTPServer, str]:
    """(servidor ainda parado, token da sessão). ``porta`` 0 sorteia uma livre."""
    pasta = pasta.resolve()
    vetores = carregar_vetores(pasta)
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
            if url.path == "/api/portatil/capacidades" and self.command == "GET":
                return self._json({"busca_rosto": vetores is not None, "motor": vetores.motor if vetores else None})
            if url.path == "/api/portatil/buscar-rostos" and self.command == "POST":
                return self._buscar(vetores, cookie)
            if self.command not in ("GET", "HEAD"):
                return self._recusar(HTTPStatus.METHOD_NOT_ALLOWED, "Só leitura.")
            arquivo = resolver(pasta, url.path)
            if arquivo is None:
                return self._recusar(HTTPStatus.NOT_FOUND, "Não encontrado.")
            corpo_html = pagina_servida(pasta, arquivo, vetores is not None)
            total = len(corpo_html) if corpo_html is not None else arquivo.stat().st_size
            faixa, fora = None, False
            if corpo_html is None:
                try:
                    faixa = intervalo(self.headers.get("Range"), total)
                except ValueError:
                    fora = True
            inicio, fim = faixa or (0, total - 1)
            tamanho = 0 if fora else fim - inicio + 1
            if fora:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{total}")
            elif faixa:
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Range", f"bytes {inicio}-{fim}/{total}")
            else:
                self.send_response(HTTPStatus.OK)
            if corpo_html is None:
                self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Type", tipo_do_arquivo(arquivo))
            self.send_header("Content-Length", str(tamanho))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if em_sandbox(pasta, arquivo):
                self.send_header("Content-Security-Policy", "sandbox")
            self.send_header("Referrer-Policy", "no-referrer")
            if enviado and not (cookie and hmac.compare_digest(cookie, token)):
                self.send_header("Set-Cookie", f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict")
            self.end_headers()
            if self.command == "HEAD":
                return
            if corpo_html is not None:
                self.wfile.write(corpo_html)
                return
            with arquivo.open("rb") as f:
                f.seek(inicio)
                resta = tamanho
                try:
                    while resta > 0 and (bloco := f.read(min(1 << 20, resta))):
                        self.wfile.write(bloco)
                        resta -= len(bloco)
                except (BrokenPipeError, ConnectionError):
                    return  # o navegador larga o pedido ao avançar o vídeo

        def _json(self, dados: object, codigo: HTTPStatus = HTTPStatus.OK) -> None:
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corpo)

        def _buscar(self, vet: Vetores | None, cookie: str | None) -> None:
            """``POST /api/portatil/buscar-rostos``: {rosto_id | grupo_id, minimo, motivo}. Só com o cookie da sessão (o
            token da URL não basta) e o cabeçalho ``X-Kinsight``, que um site de fora não consegue mandar."""
            if not (cookie and hmac.compare_digest(cookie, token)) or self.headers.get("X-Kinsight") != "1":
                return self._recusar(HTTPStatus.FORBIDDEN, "Pedido não permitido.")
            if vet is None:
                return self._json({"detail": "Este pacote não tem o arquivo de vetores ao lado."}, HTTPStatus.NOT_FOUND)
            try:
                tamanho = int(self.headers.get("Content-Length") or 0)
                if not 0 < tamanho <= 8192:
                    raise ValueError
                corpo = json.loads(self.rfile.read(tamanho))
                rosto = corpo.get("rosto_id")
                grupo = corpo.get("grupo_id")
                minimo = float(corpo.get("minimo", MINIMO_PADRAO))
                motivo = str(corpo.get("motivo") or "")[:500]
                if (rosto is None) == (grupo is None) or not 0 < minimo < 1:
                    raise ValueError
                rosto = None if rosto is None else int(rosto)
                grupo = None if grupo is None else int(grupo)
            except (ValueError, TypeError, AttributeError):
                return self._json({"detail": "Pedido inválido."}, HTTPStatus.UNPROCESSABLE_ENTITY)
            achados = vet.buscar(rosto, grupo, minimo)
            if achados is None:
                return self._json({"detail": "Este rosto ou grupo não está no pacote."}, HTTPStatus.NOT_FOUND)
            if log:
                alvo = f"rosto {rosto}" if rosto is not None else f"grupo {grupo}"
                resumo = f"{alvo} mínimo {minimo:g} resultados {len(achados)}"
                log.registrar("busca-rosto", resumo + (f" motivo {motivo!r}" if motivo else ""))
            self._json({"resultados": achados, "cortado": len(achados) >= LIMITE_RESULTADOS})

        do_GET = do_HEAD = _servir

        def _outro_metodo(self) -> None:
            caminho = self.path.split("?")[0]
            if log and caminho != "/api/portatil/buscar-rostos":  # a busca de rosto tem a linha dela
                log.registrar("recusado", f"{self.command} {caminho}")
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
