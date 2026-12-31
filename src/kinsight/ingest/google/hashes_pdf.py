"""O PDF "Valores de Hash" que o Google entrega: SHA-512 de cada arquivo de dentro dos zips externos.

O texto vem com nomes e hashes quebrados em várias linhas, cabeçalhos de página no meio e, às vezes, sem o hífen de
``SHA512-``. Tiradas as linhas de cabeçalho, tudo é juntado sem separador: cada trecho depois de um ``SHA512`` começa
com os 128 hexadecimais daquele arquivo e segue com o nome do próximo, até os dois-pontos.

O retorno de dados cadastrais traz os hashes na própria **carta** do Google (``Carta <ref>.pdf``), na seção "Valores de
Hash dos Arquivos Produzidos": ``nome.zip:`` seguido dos 128 hexadecimais, sem a marca ``SHA512``. Ver ``ler_carta``."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

_CABECALHO = re.compile(
    r"^(Google LLC.*|Parkw.*|94043.*|www\.google\.com.*|Mountain View.*|Autos n.*|Ref\. Interna.*"
    r"|Valores de Hash.*|P[áa]gina \d{1,3}( (de|of) \d{1,3})?|\d{1,3} (de|of) \d{1,3})$",
    re.IGNORECASE,
)
_NUMERO = re.compile(r"^\d{1,3}$")  # número de página, ou um pedaço de hash só com dígitos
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
        if self.primeiro.endswith(alvo):
            return self.primeiro_hash
        # O pdftotext sem -raw apaga o hífen que cai no fim da linha ("fulano-\nde-tal@" vira "fulanode-tal@"): só
        # aceita a equivalência sem hífen se ela não deixa dúvida entre dois nomes.
        sem = alvo.replace("-", "")
        achados = [h for n, h in self.hashes.items() if n.replace("-", "") == sem]
        return achados[0] if len(achados) == 1 else None

    @property
    def total(self) -> int:
        return len(self.hashes) + (self.primeiro_hash is not None)

    def sem_arquivo(self, nomes: set[str]) -> list[str]:
        """Arquivos que o PDF lista e a entrega não tem."""
        tem = {"".join(n.split()) for n in nomes}
        sem_hifen = {n.replace("-", "") for n in tem}
        return sorted(n for n in set(self.hashes) - tem if n.replace("-", "") not in sem_hifen)


def _juntar(texto: str) -> str:
    """O texto sem cabeçalhos, rodapés e espaços. Um número sozinho na linha é o da página quando está na borda dela;
    no meio, é um pedaço do hash se falta completar os 128 caracteres."""
    junto = ""
    for pagina in texto.split("\f"):
        linhas = [x for x in (ln.strip() for ln in pagina.split("\n")) if x and not _CABECALHO.match(x)]
        while linhas and _NUMERO.match(linhas[0]):
            linhas.pop(0)
        while linhas and _NUMERO.match(linhas[-1]):
            linhas.pop()
        for ln in linhas:
            if _NUMERO.match(ln):
                _antes, marca, resto = junto.rpartition("SHA512")
                if not marca or not re.fullmatch(r"-?[0-9a-fA-F]{0,127}", resto):
                    continue
            junto += "".join(ln.split())
    return junto


def interpretar(texto: str) -> HashesPdf:
    junto = _juntar(texto)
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


# ─── carta do retorno de dados cadastrais ────────────────────────────────────

_SECAO_HASHES = "Valores de Hash dos Arquivos Produzidos"
# Linhas do cabeçalho que se repete em cada página da carta (no -raw, uma por linha).
_CABECALHO_CARTA = re.compile(
    r"^(Google LLC|1600 Amphitheatre Parkway|Mountain View, .*|www\.google\.com|Autos n\..*|Ref\. Interna.*"
    r"|Valores de Hash dos Arquivos Produzidos|P[áa]gina \d+( (de|of) \d+)?)$",
    re.IGNORECASE,
)
_PAR = re.compile(r"([^:]+?\.[A-Za-z0-9]+):([0-9a-fA-F]{128})")
_DATA = re.compile(r"Mountain View,\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*\(MM/DD/AAAA\)", re.IGNORECASE)
_AUTOS = re.compile(r"^Autos n\.?\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
_REF = re.compile(r"^Ref\. Interna:?\s*(\S+)\s*$", re.IGNORECASE | re.MULTILINE)
_NAO_LOCALIZADOS = re.compile(
    r"N[ãa]o pudemos localizar nenhum registro ou atividade para as conta\(s\) Google (.*?),?\s*dentro do per[íi]odo",
    re.IGNORECASE | re.DOTALL,
)


@dataclass
class Carta:
    hashes: HashesPdf
    data: str | None = None  # AAAA-MM-DD (a carta escreve MM/DD/AAAA)
    autos: str | None = None
    ref_interna: str | None = None
    nao_localizados: list[str] = field(default_factory=list)  # pedidos sem registro, como a carta os escreve
    sem_secao: bool = False  # a carta não tem a seção de hashes


def interpretar_carta(texto: str) -> Carta:
    """Texto do ``pdftotext -raw`` da carta. Na seção de hashes, cada nome e cada hash vêm quebrados em linhas (o nome
    em qualquer ponto, inclusive depois de um hífen dele mesmo) e o cabeçalho da página aparece no meio: tiradas as
    linhas de cabeçalho, junta-se tudo sem separador e cada par é ``nome.ext:`` + exatamente 128 hexadecimais."""
    texto = texto.replace("\f", "\n")
    antes, achou, depois = texto.partition(_SECAO_HASHES)
    hashes = HashesPdf()
    if achou:
        linhas = (ln.strip() for ln in depois.split("\n"))
        junto = "".join("".join(ln.split()) for ln in linhas if ln and not _CABECALHO_CARTA.match(ln))
        fim = 0
        for m in _PAR.finditer(junto):
            if junto[fim : m.start()].strip():
                hashes.ilegiveis += 1
            hashes.hashes[m[1]] = m[2].lower()
            fim = m.end()
        if junto[fim:].strip():
            hashes.ilegiveis += 1
    carta = Carta(hashes, sem_secao=not achou)
    if m := _DATA.search(antes or texto):
        mes, dia, ano = int(m[1]), int(m[2]), int(m[3])
        if 1 <= mes <= 12 and 1 <= dia <= 31:
            carta.data = f"{ano:04d}-{mes:02d}-{dia:02d}"
    if m := _AUTOS.search(texto):
        carta.autos = m[1]
    if m := _REF.search(texto):
        carta.ref_interna = m[1]
    if m := _NAO_LOCALIZADOS.search(" ".join(texto.split())):
        carta.nao_localizados = [x.strip() for x in m[1].split(",") if x.strip()]
    return carta


def achar_carta(pasta: str | os.PathLike) -> str | None:
    """A carta do Google na pasta do ofício (``Carta <ref>.pdf``)."""
    nomes = sorted(n for n in os.listdir(pasta) if n.lower().endswith(".pdf") and n.lower().startswith("carta"))
    return os.path.join(pasta, nomes[0]) if nomes else None


def achar_anexo(pasta: str | os.PathLike) -> str | None:
    """O anexo da carta (``Anexo <ref>.pdf``): texto padrão do Google, guardado só pelo SHA-256."""
    nomes = sorted(n for n in os.listdir(pasta) if n.lower().endswith(".pdf") and n.lower().startswith("anexo"))
    return os.path.join(pasta, nomes[0]) if nomes else None


def ler_carta(caminho: str | os.PathLike) -> Carta:
    # -raw: o modo padrão apaga o hífen que cai no fim da linha, e o nome do arquivo deixaria de bater com o do zip
    if not shutil.which("pdftotext"):
        raise RuntimeError("Falta o pdftotext (poppler-utils) para ler a carta do Google.")
    r = subprocess.run(["pdftotext", "-raw", str(caminho), "-"], capture_output=True, timeout=120)
    if r.returncode:
        raise RuntimeError(f"Não foi possível ler {os.path.basename(caminho)}: {r.stderr.decode(errors='replace')}")
    return interpretar_carta(r.stdout.decode("utf-8", errors="replace"))
