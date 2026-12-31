"""Acesso aleatório a um membro deflate (o zip interno, dentro do externo) por índice de pontos de retomada.

É a técnica de ``examples/zran.c`` do zlib: numa passada pelo fluxo comprimido guarda-se, a cada ``passo`` bytes de
saída, a posição numa fronteira de bloco e os últimos 32 KB (a janela). Para ler no meio, volta-se ao ponto anterior
e infla-se dali. Via ctypes porque o ``zlib`` do Python não expõe ``inflatePrime`` (bits que sobraram do byte)."""

from __future__ import annotations

import bisect
import ctypes
import ctypes.util
import hashlib
import io
import json
import os
import struct
import threading
import zipfile
import zlib
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import BinaryIO

PASSO = 8 * 1024 * 1024
JANELA = 32 * 1024
_ENTRADA = 1 << 20
_SAIDA = 1 << 18
_OK, _FIM, _SEM_PROGRESSO, _BLOCO, _SEM_FLUSH = 0, 1, -5, 5, 0
_MAGICA = b"KGIX1\n"
_PONTO = struct.Struct("<QQBI")  # saída, entrada, bits, tamanho da janela


class FluxoCorrompido(zlib.error):  # quem lê em lote já trata zlib.error
    """O membro comprimido não infla, ou o que saiu não confere (tamanho ou CRC-32)."""


class IndiceInvalido(Exception):
    """Arquivo de índice ausente, truncado, de outro conteúdo ou de outra versão."""


class _ZStream(ctypes.Structure):
    _fields_ = [
        ("next_in", ctypes.c_void_p),
        ("avail_in", ctypes.c_uint),
        ("total_in", ctypes.c_ulong),
        ("next_out", ctypes.c_void_p),
        ("avail_out", ctypes.c_uint),
        ("total_out", ctypes.c_ulong),
        ("msg", ctypes.c_char_p),
        ("state", ctypes.c_void_p),
        ("zalloc", ctypes.c_void_p),
        ("zfree", ctypes.c_void_p),
        ("opaque", ctypes.c_void_p),
        ("data_type", ctypes.c_int),
        ("adler", ctypes.c_ulong),
        ("reserved", ctypes.c_ulong),
    ]


@cache
def _libz() -> ctypes.CDLL:
    z = ctypes.CDLL(ctypes.util.find_library("z") or "libz.so.1")
    z.zlibVersion.restype = ctypes.c_char_p
    p = ctypes.POINTER(_ZStream)
    z.inflateInit2_.argtypes = [p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    z.inflate.argtypes = [p, ctypes.c_int]
    z.inflateEnd.argtypes = [p]
    z.inflatePrime.argtypes = [p, ctypes.c_int, ctypes.c_int]
    z.inflateSetDictionary.argtypes = [p, ctypes.c_char_p, ctypes.c_uint]
    return z


class _Inflador:
    """Um ``z_stream`` de deflate cru, com os buffers de entrada e saída."""

    def __init__(self):
        self.z = _libz()
        self.s = _ZStream()
        r = self.z.inflateInit2_(ctypes.byref(self.s), -15, self.z.zlibVersion(), ctypes.sizeof(self.s))
        if r != _OK:
            raise RuntimeError(f"inflateInit2 falhou ({r})")
        self.ent = ctypes.create_string_buffer(_ENTRADA)
        self.sai = ctypes.create_string_buffer(_SAIDA)
        self.fim = False

    def carregar(self, dados: bytes) -> None:
        ctypes.memmove(self.ent, dados, len(dados))
        self.s.next_in = ctypes.addressof(self.ent)
        self.s.avail_in = len(dados)

    def inflar(self, maximo: int, flush: int = _SEM_FLUSH) -> bytes:
        self.s.next_out = ctypes.addressof(self.sai)
        self.s.avail_out = min(maximo, _SAIDA)
        pedido = self.s.avail_out
        r = self.z.inflate(ctypes.byref(self.s), flush)
        if r == _FIM:
            self.fim = True
        elif r not in (_OK, _SEM_PROGRESSO):
            raise FluxoCorrompido(f"fluxo deflate inválido (zlib {r})")
        return ctypes.string_at(ctypes.addressof(self.sai), pedido - self.s.avail_out)

    def fechar(self) -> None:
        if self.z is not None:
            self.z.inflateEnd(ctypes.byref(self.s))
            self.z = None

    def __del__(self):
        if getattr(self, "z", None) is not None:
            self.fechar()


@dataclass
class Indice:
    tamanho: int  # descomprimido
    comprimido: int
    sha256: str  # do conteúdo descomprimido
    sha512: str
    passo: int
    pontos: list[tuple[int, int, int, bytes]] = field(default_factory=list)  # saída, entrada, bits, janela


class Indexador:
    """Recebe o fluxo comprimido em pedaços (``alimentar``), para a mesma leitura do disco servir também ao SHA-256 do
    zip externo; ``concluir`` confere tamanho e CRC-32 e devolve o índice."""

    def __init__(self, passo: int = PASSO, observador: Callable[[bytes], None] | None = None):
        """``observador`` recebe cada pedaço descomprimido: a mesma passada que indexa também lê o conteúdo."""
        self.observador = observador
        self.passo = passo
        self.inf = _Inflador()
        self.sha256, self.sha512, self.crc = hashlib.sha256(), hashlib.sha512(), 0
        self.janela = b""
        self.pontos: list[tuple[int, int, int, bytes]] = [(0, 0, 0, b"")]
        self.saida = 0
        self.comprimido = 0

    def alimentar(self, dados: bytes) -> None:
        self.comprimido += len(dados)
        for i in range(0, len(dados), _ENTRADA):
            if self.inf.fim:
                return
            self.inf.carregar(dados[i : i + _ENTRADA])
            while True:
                antes = self.inf.s.avail_in
                b = self.inf.inflar(_SAIDA, _BLOCO)
                if b:
                    self.sha256.update(b)
                    self.sha512.update(b)
                    self.crc = zlib.crc32(b, self.crc)
                    self.janela = b[-JANELA:] if len(b) >= JANELA else (self.janela + b)[-JANELA:]
                    self.saida += len(b)
                    if self.observador:
                        self.observador(b)
                if self.inf.fim:
                    return
                s = self.inf.s
                # fronteira de bloco (bit 7), que não seja a do último (bit 6)
                if (s.data_type & 128) and not (s.data_type & 64) and self.saida - self.pontos[-1][0] >= self.passo:
                    self.pontos.append((self.saida, s.total_in, s.data_type & 7, self.janela))
                if not b and s.avail_in == antes:
                    break  # precisa de mais entrada

    def concluir(self, tamanho: int, crc: int) -> Indice:
        fim = self.inf.fim
        self.inf.fechar()
        if not fim or self.saida != tamanho or self.crc != crc:
            raise FluxoCorrompido("o conteúdo descomprimido não confere com o diretório do zip (tamanho ou CRC-32)")
        return Indice(
            self.saida, self.comprimido, self.sha256.hexdigest(), self.sha512.hexdigest(), self.passo, self.pontos
        )


def deslocamento_dado(f, header_offset: int) -> int:
    """Início dos bytes do membro: cabeçalho local (30 bytes) + nome + extra, lidos dele, nunca supostos."""
    f.seek(header_offset)
    h = f.read(30)
    if len(h) < 30 or h[:4] != b"PK\x03\x04":
        raise FluxoCorrompido(f"cabeçalho local inválido em {header_offset}")
    return header_offset + 30 + int.from_bytes(h[26:28], "little") + int.from_bytes(h[28:30], "little")


def indexar(
    externo: str | os.PathLike | BinaryIO,
    info: zipfile.ZipInfo,
    passo: int = PASSO,
    observador: Callable[[bytes], None] | None = None,
) -> Indice:
    """Índice de um membro só. ``externo``: o caminho do zip ou um arquivo já aberto (o zip interno, no 2º nível)."""
    ix = Indexador(passo, observador)
    f = open(externo, "rb") if isinstance(externo, str | os.PathLike) else externo  # noqa: SIM115
    try:
        f.seek(deslocamento_dado(f, info.header_offset))
        resta = info.compress_size
        while resta:
            d = f.read(min(_ENTRADA, resta))
            if not d:
                raise FluxoCorrompido("zip externo truncado")
            resta -= len(d)
            ix.alimentar(d)
    finally:
        if f is not externo:
            f.close()
    return ix.concluir(info.file_size, info.CRC)


def gravar_indice(caminho: Path, ix: Indice) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    cab = {
        "tamanho": ix.tamanho,
        "comprimido": ix.comprimido,
        "sha256": ix.sha256,
        "sha512": ix.sha512,
        "passo": ix.passo,
        "pontos": len(ix.pontos),
    }
    corpo = [_MAGICA, json.dumps(cab).encode() + b"\n"]
    for saida, entrada, bits, janela in ix.pontos:
        corpo += [_PONTO.pack(saida, entrada, bits, len(janela)), janela]
    dados = b"".join(corpo)
    # Um temporário por gravação: várias leituras podem refazer o mesmo índice ao mesmo tempo.
    tmp = caminho.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.write_bytes(dados + hashlib.sha256(dados).digest())
    os.replace(tmp, caminho)


def ler_indice(caminho: Path, sha512: str | None = None) -> Indice:
    try:
        bruto = Path(caminho).read_bytes()
        dados, selo = bruto[:-32], bruto[-32:]
        if not dados.startswith(_MAGICA) or hashlib.sha256(dados).digest() != selo:
            raise IndiceInvalido("índice truncado ou alterado")
        fim = dados.index(b"\n", len(_MAGICA))
        cab = json.loads(dados[len(_MAGICA) : fim])
        pos, pontos = fim + 1, []
        for _ in range(cab.pop("pontos")):
            saida, entrada, bits, n = _PONTO.unpack_from(dados, pos)
            pos += _PONTO.size
            pontos.append((saida, entrada, bits, dados[pos : pos + n]))
            pos += n
        ix = Indice(**cab, pontos=pontos)
    except (OSError, ValueError, KeyError, TypeError, struct.error) as e:
        raise IndiceInvalido(str(e)) from e
    if sha512 and ix.sha512 != sha512:
        raise IndiceInvalido("índice de outro conteúdo")
    return ix


class Leitor(io.RawIOBase):
    """Arquivo só de leitura, com ``seek``, sobre o membro comprimido: ``zipfile.ZipFile(Leitor(...))`` funciona."""

    def __init__(self, externo: str | os.PathLike | BinaryIO, inicio: int, indice: Indice):
        """``inicio``: onde começam, no externo, os bytes comprimidos do membro (``deslocamento_dado``). ``externo``
        é o caminho ou um arquivo já aberto (outro ``Leitor``, no 2º nível), que passa a ser fechado junto."""
        super().__init__()
        if isinstance(externo, str | os.PathLike):
            self.f = open(externo, "rb", buffering=0)  # noqa: SIM115 — fechado em close()
        else:
            self.f = externo
        self.inicio, self.ix = inicio, indice
        self.chaves = [p[0] for p in indice.pontos]
        self.pos = 0
        self.inf: _Inflador | None = None
        self.spos = 0  # posição de saída do fluxo ativo

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, off: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.ix.tamanho}[whence]
        if base + off < 0:
            raise ValueError("posição negativa")
        self.pos = base + off
        return self.pos

    def close(self) -> None:
        if not self.closed:
            if self.inf:
                self.inf.fechar()
            self.f.close()
        super().close()

    def _reiniciar(self, i: int) -> None:
        saida, entrada, bits, janela = self.ix.pontos[i]
        if self.inf:
            self.inf.fechar()
        self.inf = _Inflador()
        self.f.seek(self.inicio + entrada - (1 if bits else 0))
        if bits:
            c = self.f.read(1)[0]
            self.inf.z.inflatePrime(ctypes.byref(self.inf.s), bits, c >> (8 - bits))
        if janela:
            self.inf.z.inflateSetDictionary(ctypes.byref(self.inf.s), janela, len(janela))
        self.spos = saida

    def _inflar(self, n: int) -> bytes:
        partes, falta = [], n
        while falta and not self.inf.fim:
            acabou = False
            if not self.inf.s.avail_in:
                d = self.f.read(_ENTRADA)
                if d:
                    self.inf.carregar(d)
                else:
                    acabou = True
            b = self.inf.inflar(falta)
            if not b and acabou and not self.inf.fim:
                raise FluxoCorrompido("zip externo truncado")
            partes.append(b)
            falta -= len(b)
        dados = b"".join(partes)
        self.spos += len(dados)
        return dados

    def read(self, n: int = -1) -> bytes:
        resta = max(0, self.ix.tamanho - self.pos)
        n = resta if n is None or n < 0 else min(n, resta)
        if not n:
            return b""
        i = bisect.bisect_right(self.chaves, self.pos) - 1
        # segue o fluxo ativo se o alvo está à frente e não há ponto mais perto
        if self.inf is None or self.pos < self.spos or self.chaves[i] > self.spos:
            self._reiniciar(i)
        while self.spos < self.pos:
            if not self._inflar(min(_SAIDA, self.pos - self.spos)):
                raise FluxoCorrompido("o fluxo acabou antes da posição pedida")
        dados = self._inflar(n)
        self.pos += len(dados)
        return dados

    def readinto(self, b) -> int:
        d = self.read(len(b))
        b[: len(d)] = d
        return len(d)


def caminho_indice(pasta_caso: Path, sha512: str) -> Path:
    return Path(pasta_caso) / "indices_google" / f"{sha512[:16]}.idx"


def abrir_interno(externo: str | os.PathLike, membro: str, pasta_caso: Path, sha512: str) -> Leitor:
    """O zip interno como arquivo. Índice ausente ou corrompido é refeito numa passada, e o SHA-512 é conferido de
    novo: conteúdo diferente do cadastrado não é aberto."""
    with zipfile.ZipFile(externo) as z:
        info = z.getinfo(membro)
    destino = caminho_indice(pasta_caso, sha512)
    try:
        ix = ler_indice(destino, sha512)
    except IndiceInvalido:
        ix = indexar(externo, info)
        if ix.sha512 != sha512:
            raise FluxoCorrompido(f"{membro}: o SHA-512 não é mais o cadastrado") from None
        gravar_indice(destino, ix)
    with open(externo, "rb") as f:
        inicio = deslocamento_dado(f, info.header_offset)
    return Leitor(externo, inicio, ix)


@contextmanager
def zip_do_interno(linha: Mapping, pasta_caso: Path) -> Iterator[zipfile.ZipFile]:
    """O zip interno de uma linha de ``fonte_arquivos``, aberto pelo índice e pronto para listar os membros."""
    with (
        abrir_interno(linha["zip_caminho"], linha["zip_nome"], pasta_caso, linha["sha512"]) as f,
        zipfile.ZipFile(f) as z,
    ):
        yield z


def membro_deflate(z: zipfile.ZipFile, membro: str) -> zipfile.ZipInfo:
    info = z.getinfo(membro)
    if info.compress_type != zipfile.ZIP_DEFLATED:
        raise FluxoCorrompido(f"{membro}: não está em deflate (formato não previsto)")
    return info


def abrir_aninhado(
    externo: str | os.PathLike,
    interno: str,
    membro: str,
    pasta_caso: Path,
    sha512_interno: str,
    sha512_membro: str,
) -> Leitor:
    """Um membro do zip interno (o mbox) como arquivo: índice de 1º nível para o interno e de 2º para o membro. Índice
    ausente ou corrompido é refeito numa passada, e o SHA-512 do membro é conferido."""
    li = abrir_interno(externo, interno, pasta_caso, sha512_interno)
    try:
        with zipfile.ZipFile(li) as z:
            info = membro_deflate(z, membro)
        destino = caminho_indice(pasta_caso, sha512_membro)
        try:
            ix = ler_indice(destino, sha512_membro)
        except IndiceInvalido:
            ix = indexar(li, info)
            if ix.sha512 != sha512_membro:
                raise FluxoCorrompido(f"{membro}: o SHA-512 não é mais o cadastrado") from None
            gravar_indice(destino, ix)
        return Leitor(li, deslocamento_dado(li, info.header_offset), ix)
    except BaseException:
        li.close()
        raise


# Diretórios centrais de zips internos já lidos (o do backup do WhatsApp tem milhares de entradas: lê-lo é quase todo o
# tempo de abrir um arquivo). Só os dados das entradas ficam guardados; cada abertura tem o seu próprio leitor.
_DIRETORIOS: OrderedDict[tuple, dict[str, zipfile.ZipInfo]] = OrderedDict()
_TRAVA = threading.Lock()
_MAX_DIRETORIOS = 160  # o Google Fotos de uma conta pode ter mais de cem partes


def abrir_membro(
    externo: str | os.PathLike, interno: str, membro: str, pasta_caso: Path, sha512_interno: str
) -> zipfile.ZipExtFile:
    """Um arquivo de dentro do zip interno, com ``seek`` (voltar relê o membro do começo). O CRC-32 é conferido ao
    ler até o fim."""
    leitor = abrir_interno(externo, interno, pasta_caso, sha512_interno)
    try:
        chave = (os.fspath(externo), interno, sha512_interno)
        with _TRAVA:
            diretorio = _DIRETORIOS.get(chave)
            if diretorio is not None:
                _DIRETORIOS.move_to_end(chave)
        if diretorio is None:
            with zipfile.ZipFile(leitor) as z:
                diretorio = {i.filename: i for i in z.infolist()}
            with _TRAVA:
                _DIRETORIOS[chave] = diretorio
                while len(_DIRETORIOS) > _MAX_DIRETORIOS:
                    _DIRETORIOS.popitem(last=False)
        info = diretorio[membro]
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or info.flag_bits & 0x1:
            raise FluxoCorrompido(f"{membro}: compressão ou cifra não prevista")
        leitor.seek(deslocamento_dado(leitor, info.header_offset))
        return zipfile.ZipExtFile(leitor, "r", info, None, True)
    except BaseException:
        leitor.close()
        raise
