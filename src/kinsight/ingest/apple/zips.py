"""Diretório central de um zip do retorno da Apple, sem extrair nada.

Os zips vêm "stored" (sem compressão): o dado de um membro é um intervalo de bytes do próprio zip, então basta
saber onde começa. Os nomes sem a flag UTF-8 estão em CP850 (``m╞e`` = ``mãe``), não no CP437 que o zipfile supõe;
com a flag, são UTF-8. A decisão é por membro, porque o mesmo zip mistura os dois (3 membros do ICLOUDDRIVE)."""

from __future__ import annotations

import os
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PurePosixPath


class ZipIlegivel(Exception):
    """Zip truncado, corrompido ou sem permissão de leitura."""


@dataclass(frozen=True)
class Membro:
    nome: str  # decodificado (UTF-8 ou CP850)
    nome_bruto: str  # como o zipfile o entregou (para reencontrar o membro)
    deslocamento: int | None  # início do dado dentro do zip; None se não foi pedido
    tamanho: int
    crc: int
    stored: bool
    utf8: bool


@dataclass
class ResumoZip:
    membros: int = 0
    bytes: int = 0
    nao_stored: int = 0
    extensoes: Counter = field(default_factory=Counter)

    def mais_comuns(self, n: int = 5) -> list[tuple[str, int]]:
        # Desempate pelo nome: a mesma pasta dá sempre a mesma saída.
        return sorted(self.extensoes.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def decodificar_nome(bruto: str, flag_bits: int) -> tuple[str, bool]:
    """Nome certo do membro e se veio com a flag UTF-8."""
    if flag_bits & 0x800:
        return bruto, True
    try:
        return bruto.encode("cp437").decode("cp850"), False
    except UnicodeError:  # não deveria: o zipfile decodificou em CP437
        return bruto, False


def _abrir(caminho: str | os.PathLike) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(caminho)
    except (zipfile.BadZipFile, OSError, EOFError, NotImplementedError, ValueError) as e:
        raise ZipIlegivel(f"{os.path.basename(caminho)}: {e}") from e


def _deslocamento(f, header_offset: int) -> int:
    """Início do dado: cabeçalho local (30 bytes) + nome + extra, lidos do próprio cabeçalho, nunca supostos."""
    f.seek(header_offset)
    cab = f.read(30)
    if len(cab) < 30 or cab[:4] != b"PK\x03\x04":
        raise ZipIlegivel(f"cabeçalho local inválido em {header_offset}")
    return header_offset + 30 + int.from_bytes(cab[26:28], "little") + int.from_bytes(cab[28:30], "little")


def ler_zip(caminho: str | os.PathLike, *, com_deslocamento: bool = False) -> list[Membro]:
    """Membros (sem pastas) do zip. ``com_deslocamento`` lê um cabeçalho local por membro: é um acesso aleatório
    por arquivo (milhares por zip do BACKUP), então a varredura de inventário não o pede."""
    with _abrir(caminho) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        saida = []
        try:
            with open(caminho, "rb") as f:
                for i in infos:
                    nome, utf8 = decodificar_nome(i.orig_filename, i.flag_bits)
                    desl = _deslocamento(f, i.header_offset) if com_deslocamento else None
                    saida.append(
                        Membro(
                            nome, i.orig_filename, desl, i.file_size, i.CRC, i.compress_type == zipfile.ZIP_STORED, utf8
                        )
                    )
        except OSError as e:
            raise ZipIlegivel(f"{os.path.basename(caminho)}: {e}") from e
        return saida


def resumir_zip(caminho: str | os.PathLike) -> ResumoZip:
    """Contagens do zip lendo só o diretório central (segundos, mesmo com dezenas de GB)."""
    r = ResumoZip()
    with _abrir(caminho) as z:
        for i in z.infolist():
            if i.is_dir():
                continue
            r.membros += 1
            r.bytes += i.file_size
            r.nao_stored += i.compress_type != zipfile.ZIP_STORED
            ext = PurePosixPath(i.orig_filename).suffix.lower()
            r.extensoes[ext or "(sem extensão)"] += 1
    return r
