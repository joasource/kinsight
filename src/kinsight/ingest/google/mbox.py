"""O mbox do Gmail (CRLF, um e-mail por linha ``From <server_id>@xxx <data>``) lido numa passada só, que também gera o
índice de acesso e o SHA-256/SHA-512 do arquivo. Os e-mails saem um a um, com o intervalo deles no mbox.

O intervalo não inclui a linha ``From`` nem a linha em branco que separa do e-mail seguinte: assim o mesmo e-mail em
outra posição (a parte repetida da exportação vem em outra ordem) tem os mesmos bytes e o mesmo SHA-256. Linhas
``>From `` do corpo (mboxrd) ficam como estão."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from kinsight.ingest.google import acesso

# o corte é só no padrão medido: ``From `` + dígitos + ``@xxx`` no começo da linha
_FROM = re.compile(rb"^From (\d+)@xxx ?([^\r\n]*)\r?\n", re.MULTILINE)
_DATAS = ("%a %b %d %H:%M:%S %z %Y", "%a %b %d %H:%M:%S %Y")


class Email(NamedTuple):
    server_id: str
    data: datetime | None  # a da linha ``From``, em UTC
    inicio: int  # no mbox descomprimido
    dados: bytes


def _data(texto: bytes) -> datetime | None:
    s = " ".join(texto.decode("ascii", errors="replace").split())
    for formato in _DATAS:
        try:
            d = datetime.strptime(s, formato)
        except ValueError:
            continue
        return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(UTC)
    return None


class Cortador:
    """Recebe o mbox em pedaços e entrega cada e-mail completo a ``ao_email``."""

    def __init__(self, ao_email: Callable[[Email], None]):
        self.ao_email = ao_email
        self.buf = bytearray()
        self.base = 0  # posição de ``buf[0]`` no mbox
        self.visto = 0  # até onde (em ``buf``, começo de linha) já se procurou
        self.atual: tuple[str, datetime | None] | None = None  # o e-mail aberto começa em ``buf[0]``
        self.sobra = 0  # bytes antes do primeiro e-mail
        self.ultimo = b""
        self.emails = 0

    def __call__(self, pedaco: bytes) -> None:
        self.ultimo = pedaco[-1:] or self.ultimo
        self.buf += pedaco
        fim = self.buf.rfind(b"\n") + 1
        if fim <= self.visto:
            return
        achados = [(m.start(), m.end(), bytes(m[1]), bytes(m[2])) for m in _FROM.finditer(self.buf, self.visto, fim)]
        corte = 0
        for inicio, depois, server_id, data in achados:
            self._fechar(corte, inicio)
            self.atual = (server_id.decode(), _data(data))
            corte = depois
        if self.atual is None:
            self.sobra += fim
            corte = fim
        if corte:
            del self.buf[:corte]
            self.base += corte
        self.visto = fim - corte

    def _fechar(self, de: int, ate: int) -> None:
        if self.atual is None:
            self.sobra += ate - de
            return
        dados = bytes(self.buf[de:ate])
        if dados.endswith(b"\r\n\r\n"):
            dados = dados[:-2]
        elif dados.endswith(b"\n\n"):
            dados = dados[:-1]
        self.emails += 1
        self.ao_email(Email(*self.atual, self.base + de, dados))

    def concluir(self) -> list[str]:
        """Entrega o último e-mail e devolve os avisos."""
        avisos = []
        if self.atual is not None:
            self._fechar(0, len(self.buf))
            if self.ultimo != b"\n":
                avisos.append("o último e-mail está cortado no fim do arquivo")
        else:
            self.sobra += len(self.buf)
        if self.sobra:
            avisos.append(f"{self.sobra} bytes antes do primeiro e-mail não foram reconhecidos")
        self.buf.clear()
        return avisos


def membros_mbox(interno: io.IOBase) -> list[zipfile.ZipInfo]:
    with zipfile.ZipFile(interno) as z:
        return sorted((i for i in z.infolist() if i.filename.lower().endswith(".mbox")), key=lambda i: i.filename)


def passar(
    interno: io.IOBase,
    info: zipfile.ZipInfo,
    ao_email: Callable[[Email], None],
    passo: int = acesso.PASSO,
) -> tuple[acesso.Indice, list[str]]:
    """Uma passada no membro ``info`` do zip interno já aberto: (índice de 2º nível, avisos)."""
    if info.compress_type != zipfile.ZIP_DEFLATED:
        raise acesso.FluxoCorrompido(f"{info.filename}: não está em deflate (formato não previsto)")
    cortador = Cortador(ao_email)
    indice = acesso.indexar(interno, info, passo, cortador)
    return indice, cortador.concluir()


def gravar_indice(pasta_caso: Path, indice: acesso.Indice) -> None:
    acesso.gravar_indice(acesso.caminho_indice(pasta_caso, indice.sha512), indice)
