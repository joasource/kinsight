"""O PDF "Valores de Hash" que o Google entrega: SHA-512 de cada arquivo de dentro dos zips externos.

O texto vem com nomes e hashes quebrados em várias linhas, cabeçalhos de página no meio e, às vezes, sem o hífen de
``SHA512-``. Tiradas as linhas de cabeçalho, tudo é juntado sem separador: cada trecho depois de um ``SHA512`` começa
com os 128 hexadecimais daquele arquivo e segue com o nome do próximo, até os dois-pontos."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

_CABECALHO = re.compile(
    r"^(Google LLC.*|Parkw.*|94043.*|www\.google\.com.*|Mountain View.*|Autos n.*|Ref\. Interna.*"
    r"|Valores de Hash.*|(P[áa]gina )?\d{1,3}( (de|of) \d{1,3})?)$",
    re.IGNORECASE,
)
_MARCA = re.compile(r"SHA512-?")
_HEX = re.compile(r"^[0-9a-fA-F]{128}")


@dataclass
class HashesPdf:
    hashes: dict[str, str] = field(default_factory=dict)  # nome do arquivo → SHA-512 (minúsculas)
    primeiro: str = ""  # texto antes do primeiro hash: o nome do primeiro arquivo vem grudado no preâmbulo
    primeiro_hash: str | None = None
    ilegiveis: int = 0  # marcas de SHA-512 sem 128 hexadecimais depois

    def de(self, nome: str) -> str | None:
        alvo = "".join(nome.split())
        if alvo in self.hashes:
            return self.hashes[alvo]
        return self.primeiro_hash if self.primeiro.endswith(alvo) else None

    @property
    def total(self) -> int:
        return len(self.hashes) + (self.primeiro_hash is not None)

    def sem_arquivo(self, nomes: set[str]) -> list[str]:
        """Arquivos que o PDF lista e a entrega não tem."""
        return sorted(set(self.hashes) - {"".join(n.split()) for n in nomes})


def interpretar(texto: str) -> HashesPdf:
    linhas = (ln.strip() for ln in texto.replace("\f", "\n").split("\n"))
    junto = "".join("".join(ln.split()) for ln in linhas if ln and not _CABECALHO.match(ln))
    pedacos = _MARCA.split(junto)
    r = HashesPdf()
    nome = pedacos[0].rstrip(":")
    for i, p in enumerate(pedacos[1:]):
        m = _HEX.match(p)
        if not m:
            r.ilegiveis += 1
            nome = p.rsplit(":", 1)[0]
            continue
        sha = m[0].lower()
        if i == 0:
            r.primeiro, r.primeiro_hash = nome, sha
        else:
            r.hashes[nome] = sha
        nome = p[128:].rstrip(":")
    return r


def achar_pdf(pasta: str | os.PathLike) -> str | None:
    """O PDF de hashes na pasta da entrega (``Valores de Hash <protocolo>.pdf``)."""
    nomes = sorted(n for n in os.listdir(pasta) if n.lower().endswith(".pdf") and "hash" in n.lower())
    return os.path.join(pasta, nomes[0]) if nomes else None


def ler_pdf(caminho: str | os.PathLike) -> HashesPdf:
    if not shutil.which("pdftotext"):
        raise RuntimeError("Falta o pdftotext (poppler-utils) para ler o PDF de hashes do Google.")
    r = subprocess.run(["pdftotext", str(caminho), "-"], capture_output=True, timeout=120)
    if r.returncode:
        raise RuntimeError(f"Não foi possível ler {os.path.basename(caminho)}: {r.stderr.decode(errors='replace')}")
    return interpretar(r.stdout.decode("utf-8", errors="replace"))
