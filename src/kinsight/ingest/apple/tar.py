"""Percorre um ``.tar`` guardado dentro de um zip "stored" sem extrair nada.

O backup do WhatsApp no iCloud Drive (``Media.tar``, ``Document.tar``, ``Thumbnail.tar``…) vem como tar sem compressão
dentro do zip, que também é "stored". Logo o dado de um arquivo do tar é um intervalo de bytes do zip:
``offset do .tar no zip + offset_data do cabeçalho tar``. Com dezenas de milhares de áudios num alvo não dá para extrair
(duplicaria o disco) nem ignorar; o item guarda o intervalo (``audios.contentor_*``) e é lido como qualquer anexo.

Só tar sem compressão: gzip/bz2/xz tornariam o deslocamento inútil. Nomes longos e cabeçalhos pax ficam por conta do
``tarfile`` do Python, que já entrega ``offset_data`` certo."""

from __future__ import annotations

import io
import os
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass

from kinsight.anexos_io import Fatia


class TarIlegivel(Exception):
    """Tar truncado, comprimido ou que não é tar."""


@dataclass(frozen=True)
class MembroTar:
    nome: str  # caminho dentro do tar (UTF-8)
    deslocamento: int  # início do dado dentro do ZIP (offset do tar + offset_data)
    tamanho: int
    mtime: int  # segundos desde 1970 do cabeçalho: a única data que o backup guarda


def membros_do_tar(zip_caminho: str | os.PathLike, offset_tar: int, tamanho_tar: int) -> Iterator[MembroTar]:
    """Os arquivos regulares do tar que está em ``[offset_tar, offset_tar + tamanho_tar)`` do zip, na ordem do tar.

    Diretórios, links e arquivos especiais são ignorados. Levanta ``TarIlegivel`` se não for um tar sem compressão."""
    with open(zip_caminho, "rb") as bruto:
        fatia = io.BufferedReader(Fatia(bruto, offset_tar, tamanho_tar), 1 << 16)
        try:
            with tarfile.open(fileobj=fatia, mode="r:") as t:
                for m in t:
                    if m.isreg():
                        yield MembroTar(m.name, offset_tar + m.offset_data, m.size, int(m.mtime))
        except (tarfile.TarError, EOFError) as e:
            raise TarIlegivel(f"{os.path.basename(zip_caminho)}: {e}") from e
