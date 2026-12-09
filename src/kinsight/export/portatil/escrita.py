"""Caso portátil: escrita dos arquivos de dados (.js), hashes, manifesto e ZIP.

Os dados saem como arquivos ``.js`` que se registram numa variável global, e não como ``.json``: ``fetch`` e módulos
ES não funcionam numa página aberta do disco (``file://``), mas ``<script src>`` funciona em qualquer navegador."""

from __future__ import annotations

import json
import re
from pathlib import Path

from kinsight.export.comum import zipar_pasta
from kinsight.ingest import sha256_arquivo

VERSAO_FORMATO = 2

_SEPARADORES_LINHA = re.compile("[  ]")


def literal(dados: object) -> str:
    """JSON como literal JavaScript seguro para ir dentro de um ``<script>``: ``<`` vira ``\\u003c`` (nenhum texto de
    mensagem fecha o script nem abre um comentário HTML) e os separadores de linha do Unicode também são escapados."""
    bruto = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return _SEPARADORES_LINHA.sub(lambda m: f"\\u{ord(m.group()):04x}", bruto)


class Escritor:
    """Grava os arquivos do pacote numa pasta. Tudo o que é gravado por aqui entra no SHA256SUMS. Com ``cofre`` (pacote
    com senha), todo ``dados/*.js`` sai cifrado (``cofre.py``), menos o que descreve como decifrar."""

    def __init__(self, pasta: Path, cofre=None) -> None:
        self.pasta = pasta
        self.cofre = cofre
        self.bytes_dados = 0

    def texto(self, relativo: str, conteudo: str) -> Path:
        if (
            self.cofre is not None
            and relativo.startswith("dados/")
            and relativo.endswith(".js")
            and relativo != "dados/cofre.js"
        ):
            conteudo = self.cofre.embrulhar(relativo, conteudo)
        destino = self.pasta / relativo
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8", newline="\n")
        self.bytes_dados += destino.stat().st_size
        return destino

    def dado(self, relativo: str, atribuicao: str, dados: object) -> Path:
        """``dados/…js`` com ``<atribuicao> = <dados>;`` (ex.: ``window.LEITOR_FRAG.c["12"]``)."""
        return self.texto(relativo, f"{atribuicao}={literal(dados)};\n")


def dados_js(dados: dict[str, object]) -> str:
    """Arquivo de dados da casca: cada chave (a rota que a página pede) → a resposta, em ordem estável."""
    return "window.K=window.K||{dados:{}};\n" + "".join(
        f"window.K.dados[{literal(k)}]={literal(v)};\n" for k, v in sorted(dados.items())
    )


def carga_js(carga: dict[str, str]) -> str:
    """Chaves cujo dado está em arquivo à parte, carregado só quando a página o pede (ver adaptador.ts)."""
    return f"window.K=window.K||{{dados:{{}}}};window.K.carga=Object.assign(window.K.carga||{{}},{literal(carga)});\n"


def hashes(pasta: Path, excluir: tuple[str, ...] = ("SHA256SUMS", "manifesto.json")) -> list[dict]:
    """SHA-256 e tamanho de todos os arquivos do pacote, em ordem estável."""
    return [
        {"arquivo": p.relative_to(pasta).as_posix(), "sha256": sha256_arquivo(p), "bytes": p.stat().st_size}
        for p in sorted(pasta.rglob("*"), key=lambda p: p.relative_to(pasta).as_posix())
        if p.is_file() and p.relative_to(pasta).as_posix() not in excluir
    ]


def gravar_sums(pasta: Path, lista: list[dict]) -> None:
    (pasta / "SHA256SUMS").write_text("".join(f"{h['sha256']}  {h['arquivo']}\n" for h in lista), encoding="utf-8")


def gravar_manifesto(pasta: Path, manifesto: dict) -> str:
    """``manifesto.json`` (fora do SHA256SUMS, que ele mesmo descreve); devolve o SHA-256 dele, que vai para a
    auditoria do caso e pode ser conferido por quem recebeu o pacote."""
    destino = pasta / "manifesto.json"
    destino.write_text(json.dumps(manifesto, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return sha256_arquivo(destino)


def zipar(pasta: Path, destino: Path) -> Path:
    # pela cadeia do caminho relativo (e não por partes), para o zip sair igual byte a byte em qualquer pasta
    return zipar_pasta(pasta, destino, lambda p: p.relative_to(pasta).as_posix())
