"""Acesso único aos bytes de um anexo, esteja ele solto numa pasta do caso ou dentro de um zip lido in-place.

Até a v32 todo anexo era um arquivo em ``arquivo_local``. Com o retorno telemático da Apple (centenas de zips
"stored", centenas de GB) extrair tudo duplicaria o disco e perderia a custódia pelo SHA-256 do zip; por isso o
anexo pode apontar para um intervalo de bytes de um zip (``contentor_id`` + ``contentor_offset`` +
``contentor_tamanho``,
cadastrado em ``fonte_arquivos``). Quem precisa dos bytes usa:

* ``abrir_anexo`` — objeto de arquivo *seekable* (soltos: o próprio arquivo; no zip: uma fatia, sem copiar);
* ``caminho_real`` — um ``Path`` de arquivo de verdade (programas externos como ffmpeg e tesseract não leem fatias):
  o caminho solto, ou uma cópia temporária (``<caso>/cache_anexos/``) apagada ao sair.

Anexo de e-mail da Apple (etapa 3b) não é um intervalo de bytes: está em base64 dentro do ``.eml``. Ali o intervalo do
zip é o do próprio ``.eml`` e ``contentor_parte`` diz qual parte decodificar (``ingest/apple/mime.py``); o SHA-256 do
conteúdo decodificado é conferido a cada abertura.

Anexo do Gmail é uma parte de um e-mail dentro de um mbox, que é um membro do zip interno, que é um membro do externo
(retorno do Google): o contentor é a linha do mbox em ``fonte_arquivos``, o intervalo é o do e-mail no mbox
descomprimido, e a ``Origem`` "aninhada" abre a cadeia pelos índices de ``ingest/google/acesso.py``.

Arquivo do Drive ou do backup de celular (retorno do Google) é um membro comprimido do zip interno: o contentor é a
linha do zip interno e ``contentor_membro`` o nome do membro (offset 0, tamanho descomprimido).

Os mesmos nomes valem para ``audios`` e ``fotos_perfil`` (``tabela=``). ``audios`` também pode apontar para o zip
(v36: ``Media.tar`` do WhatsApp no iCloud Drive, o intervalo do arquivo dentro do tar dentro do zip); ``fotos_perfil``
só tem arquivo solto.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

TABELAS = ("anexos", "audios", "fotos_perfil", "emails")


def tem_arquivo_sql(alias: str = "a", tabela: str = "anexos") -> str:
    """Condição SQL "tem os bytes" (solto ou dentro de um zip); ``alias`` é o da tabela na consulta."""
    base = f"{alias}.arquivo_local IS NOT NULL"
    if tabela == "emails":  # o e-mail inteiro nunca é arquivo solto
        return f"{alias}.contentor_id IS NOT NULL"
    return f"({base} OR {alias}.contentor_id IS NOT NULL)" if tabela in ("anexos", "audios") else base


class ArquivoIndisponivel(OSError):
    """O anexo não tem arquivo (nunca foi localizado) ou o arquivo/zip sumiu ou mudou."""


class Fatia(io.RawIOBase):
    """Leitura de ``[inicio, inicio + tamanho)`` de um arquivo aberto, com ``seek``/``tell`` relativos à fatia."""

    def __init__(self, f: BinaryIO, inicio: int, tamanho: int):
        super().__init__()
        self._f, self._ini, self._tam = f, inicio, tamanho
        self._pos = 0

    def readinto(self, b) -> int:
        n = min(len(b), self._tam - self._pos)
        if n <= 0:
            return 0
        try:
            self._f.seek(self._ini + self._pos)
            dados = self._f.read(n)
        except (zipfile.BadZipFile, zlib.error) as e:  # chega como OSError a quem lê
            raise ArquivoIndisponivel(f"conteúdo do zip corrompido: {e}") from e
        b[: len(dados)] = dados
        self._pos += len(dados)
        return len(dados)

    def seek(self, deslocamento: int, whence: int = os.SEEK_SET) -> int:
        base = {os.SEEK_SET: 0, os.SEEK_CUR: self._pos, os.SEEK_END: self._tam}[whence]
        self._pos = max(0, min(self._tam, base + deslocamento))
        return self._pos

    def tell(self) -> int:
        return self._pos

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def close(self) -> None:
        if not self.closed:
            self._f.close()
        super().close()


@dataclass(frozen=True)
class Origem:
    """Onde estão os bytes de um anexo, já resolvido no banco: serve a quem roda fora da conexão (threads de
    trabalho da visão, transcrição, rostos…), que recebe a ``Origem`` pronta em vez do ``arquivo_local``."""

    arquivo: str | None = None  # arquivo solto
    zip: str | None = None  # ou: zip lido in-place…
    offset: int = 0
    tamanho: int = 0
    tamanho_zip: int | None = None  # tamanho do zip na importação (zip mudado = membro recusado)
    sufixo: str = ""  # extensão da cópia temporária (os programas decidem o tipo por ela)
    cache: str | None = None  # pasta das cópias temporárias
    parte: str | None = None  # anexo de e-mail: índice da parte MIME dentro do .eml que a fatia do zip contém
    sha256_parte: str | None = None  # SHA-256 (conferido na abertura) do conteúdo decodificado da parte
    # SHA-256 da fatia inteira, conferido na abertura: o e-mail tirado de um mbox só tem o índice para achá-lo
    sha256_fatia: str | None = None
    # mbox dentro de zip dentro de zip (Gmail): (zip interno, SHA-512 dele, membro, SHA-512 do membro); ``zip`` é o
    # externo e ``offset``/``tamanho`` valem no membro descomprimido
    aninhado: tuple[str, str, str, str] | None = None
    # membro de zip dentro de zip (Drive e backups do Google): (zip interno, SHA-512 dele, membro); ``zip`` é o externo
    membro: tuple[str, str, str] | None = None

    def __bool__(self) -> bool:
        return self.arquivo is not None or self.zip is not None

    def disponivel(self) -> bool:
        try:
            self.abrir().close()
        except OSError:
            return False
        return True

    def abrir(self) -> BinaryIO:
        if self.arquivo:
            p = Path(self.arquivo)
            if not p.is_file():
                raise ArquivoIndisponivel(f"arquivo não encontrado: {p}")
            return open(p, "rb")
        if self.zip is None:
            raise ArquivoIndisponivel("anexo sem arquivo")
        z = Path(self.zip)
        try:
            # recusa membro cujo zip mudou de tamanho depois da importação (o deslocamento já não vale)
            if self.tamanho_zip is not None and z.stat().st_size != self.tamanho_zip:
                raise ArquivoIndisponivel(f"zip alterado desde a importação: {z}")
            if self.membro:
                f = self._abrir_membro(z)
            elif self.aninhado:
                f = self._abrir_aninhado(z)
            else:
                f = open(z, "rb")  # noqa: SIM115
            fatia = Fatia(f, self.offset, self.tamanho)  # fechada por quem recebe
        except FileNotFoundError as e:
            raise ArquivoIndisponivel(f"zip não encontrado: {z}") from e
        if self.sha256_fatia:
            fatia = self._conferir_fatia(fatia)
        return fatia if self.parte is None else self._abrir_parte(fatia)

    def _conferir_fatia(self, fatia: BinaryIO) -> BinaryIO:
        with fatia:
            dados = fatia.read()
        if hashlib.sha256(dados).hexdigest().upper() != self.sha256_fatia.upper():
            raise ArquivoIndisponivel("o e-mail lido não confere com o SHA-256 da importação")
        return io.BytesIO(dados)

    def _abrir_aninhado(self, externo: Path) -> BinaryIO:
        from kinsight.ingest.google import acesso

        if not self.cache:
            raise ArquivoIndisponivel("sem a pasta do caso para abrir o mbox")
        interno, sha_interno, membro, sha_membro = self.aninhado
        try:
            return acesso.abrir_aninhado(externo, interno, membro, Path(self.cache).parent, sha_interno, sha_membro)
        except (acesso.FluxoCorrompido, zipfile.BadZipFile, KeyError) as e:
            raise ArquivoIndisponivel(f"{interno} › {membro}: {e}") from e

    def _abrir_membro(self, externo: Path) -> BinaryIO:
        from kinsight.ingest.google import acesso

        if not self.cache:
            raise ArquivoIndisponivel("sem a pasta do caso para abrir o arquivo")
        interno, sha_interno, membro = self.membro
        try:
            f = acesso.abrir_membro(externo, interno, membro, Path(self.cache).parent, sha_interno)
        except (acesso.FluxoCorrompido, zipfile.BadZipFile, KeyError) as e:
            raise ArquivoIndisponivel(f"{interno} › {membro}: {e}") from e
        if f.seek(0, os.SEEK_END) != self.tamanho:
            f.close()
            raise ArquivoIndisponivel(f"{interno} › {membro}: tamanho diferente do gravado")
        f.seek(0)
        return f

    def _abrir_parte(self, eml: BinaryIO) -> BinaryIO:
        """Decodifica a parte do e-mail e só a entrega se o conteúdo bate com o SHA-256 gravado na importação."""
        from kinsight.ingest.apple.mime import conteudo_da_parte

        with eml:
            dados = conteudo_da_parte(eml.read(), int(self.parte or 0))
        if dados is None:
            raise ArquivoIndisponivel("a parte do anexo não existe mais no e-mail")
        if self.sha256_parte and hashlib.sha256(dados).hexdigest().upper() != self.sha256_parte.upper():
            raise ArquivoIndisponivel("o anexo do e-mail não confere com o SHA-256 da importação")
        return io.BytesIO(dados)

    @contextlib.contextmanager
    def caminho_real(self, legivel: bool = False) -> Iterator[Path]:
        """O caminho solto (nada é copiado nem apagado) ou uma cópia temporária apagada ao sair.

        ``legivel=True`` é para quem decodifica imagem pelo ffmpeg (OCR, visão, rostos, miniatura): se o conteúdo for
        HEIC/HEIF (pela assinatura, não pela extensão), devolve um JPEG convertido; o resto segue como sempre. Hash,
        cópias de prova e download usam ``legivel=False`` e continuam lendo os bytes originais."""
        if legivel:
            from kinsight.midia.legivel import caminho_legivel

            with self.abrir() as f, caminho_legivel(f, self.cache) as jpg:
                if jpg is not None:
                    yield jpg
                    return
        if self.arquivo:
            p = Path(self.arquivo)
            if not p.is_file():
                raise ArquivoIndisponivel(f"arquivo não encontrado: {p}")
            yield p
            return
        with self.abrir() as origem:
            pasta = Path(self.cache) if self.cache else None
            if pasta is not None:
                pasta.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(suffix=self.sufixo, prefix="anexo-", dir=pasta)
            try:
                with os.fdopen(fd, "wb") as destino:
                    shutil.copyfileobj(origem, destino, 1 << 20)
                yield Path(tmp)
            finally:
                Path(tmp).unlink(missing_ok=True)

    def sha256(self, bloco: int = 1 << 20) -> str:
        """SHA-256 (maiúsculas, como ``ingest.sha256_arquivo``) dos bytes do anexo."""
        h = hashlib.sha256()
        with self.abrir() as f:
            while pedaco := f.read(bloco):
                h.update(pedaco)
        return h.hexdigest().upper()


def origem_da_linha(r, cache: str | None = None) -> Origem:
    """``Origem`` de uma linha que já traz ``arquivo_local``, ``contentor_offset``/``_tamanho``, ``zip_caminho``
    e ``zip_tamanho`` (consultas em lote, que evitam uma ida ao banco por anexo)."""
    if r["arquivo_local"]:
        return Origem(arquivo=r["arquivo_local"])
    if r["zip_caminho"]:
        chaves = r.keys()
        cache = cache or (r["cache_anexos"] if "cache_anexos" in chaves else None)
        aninhado, tamanho_zip = _aninhado(r["aninhado"] if "aninhado" in chaves else None, r["zip_tamanho"])
        membro = None
        if "contentor_membro" in chaves and r["contentor_membro"]:
            membro, tamanho_zip = _membro(r["interno"], r["contentor_membro"])
        parte = r["contentor_parte"] if "contentor_parte" in chaves else None  # só anexos têm parte MIME
        return Origem(
            zip=r["zip_caminho"],
            offset=r["contentor_offset"] or 0,
            tamanho=r["contentor_tamanho"] or 0,
            tamanho_zip=tamanho_zip,
            aninhado=aninhado,
            membro=membro,
            sufixo=Path(r["nome"]).suffix if r["nome"] else "",
            cache=cache,
            parte=parte,
            sha256_parte=r["sha256"] if parte is not None else None,
        )
    return Origem()


def aninhado_sql(fa: str = "fa") -> str:
    """Colunas ``interno`` e ``aninhado`` (JSON) do contentor ``fa``.

    ``aninhado``: quando é um membro de zip dentro de zip (o mbox do Gmail), o pai dele (zip interno) tem pai
    (externo); NULL nos demais. ``interno``: o próprio ``fa`` como zip interno, para quem tem ``contentor_membro``."""
    return (
        f"json_array({fa}.zip_nome, {fa}.sha512, (SELECT e.tamanho FROM fonte_arquivos e "
        f"WHERE e.id = {fa}.contentor_pai_id)) AS interno, "
        f"(SELECT json_array(p.zip_nome, p.sha512, e.tamanho, {fa}.zip_nome, {fa}.sha512) FROM fonte_arquivos p "
        f"JOIN fonte_arquivos e ON e.id = p.contentor_pai_id WHERE p.id = {fa}.contentor_pai_id) AS aninhado"
    )


def _aninhado(bruto: str | None, tamanho_zip: int | None) -> tuple[tuple[str, str, str, str] | None, int | None]:
    """(``Origem.aninhado``, tamanho do zip no disco). No aninhado, o tamanho da linha do mbox é o dele; o do arquivo
    no disco é o do externo."""
    if not bruto:
        return None, tamanho_zip
    interno, sha_interno, tamanho_externo, nome, sha_membro = json.loads(bruto)
    return (interno, sha_interno, nome.removeprefix(interno + "/"), sha_membro), tamanho_externo


def _membro(interno: str, membro: str) -> tuple[tuple[str, str, str], int | None]:
    """(``Origem.membro``, tamanho do zip externo no disco)."""
    nome, sha512, tamanho_externo = json.loads(interno)
    return (nome, sha512, membro), tamanho_externo


# Colunas e junção para ``origem_da_linha`` numa consulta sobre ``anexos x``.
COLUNAS_ORIGEM = (
    "x.arquivo_local, x.contentor_offset, x.contentor_tamanho, x.contentor_parte, x.contentor_membro, "
    f"fa.zip_caminho, fa.tamanho AS zip_tamanho, {aninhado_sql()}"
)
JUNCAO_ORIGEM = "LEFT JOIN fonte_arquivos fa ON fa.id = x.contentor_id"


def pasta_cache(conn: sqlite3.Connection) -> str | None:
    p = _pasta_cache(conn)
    return str(p) if p else None


def referencia(conn: sqlite3.Connection, item_id: int, tabela: str = "anexos") -> Origem:
    """Resolve no banco onde estão os bytes (``Origem`` vazia, de ``bool`` falso, se não há arquivo algum)."""
    if tabela not in TABELAS:
        raise ValueError(f"tabela sem arquivos: {tabela}")
    if tabela == "fotos_perfil":
        r = conn.execute(f"SELECT arquivo_local FROM {tabela} WHERE id = ?", (item_id,)).fetchone()
        return Origem(arquivo=r[0]) if r is not None and r[0] else Origem()
    # ``audios`` não tem parte MIME: a coluna fixa em NULL mantém uma só consulta para as duas tabelas.
    parte = "contentor_parte" if tabela == "anexos" else "NULL"
    sql = (
        f"SELECT arquivo_local, contentor_id, contentor_offset, contentor_tamanho, nome, {parte}, sha256, "
        f"contentor_membro FROM {tabela} WHERE id = ?"
    )
    if tabela == "emails":  # ``item_id`` é o do item; o SHA-256 dele é o do e-mail inteiro
        sql = (
            "SELECT NULL, e.contentor_id, e.contentor_offset, e.contentor_tamanho, 'email.eml', NULL, a.sha256, "
            "e.contentor_membro FROM emails e JOIN audios a ON a.id = e.item_id WHERE e.item_id = ?"
        )
    r = conn.execute(sql, (item_id,)).fetchone()
    if r is None:
        return Origem()
    if r[0]:
        return Origem(arquivo=r[0], cache=pasta_cache(conn))  # o cache serve à cópia JPEG do HEIC solto
    if r[1] is None:
        return Origem()
    z = conn.execute(
        f"SELECT fa.zip_caminho, fa.tamanho, {aninhado_sql()} FROM fonte_arquivos fa WHERE fa.id = ?", (r[1],)
    ).fetchone()
    if z is None:
        return Origem()
    aninhado, tamanho_zip = _aninhado(z["aninhado"], z["tamanho"])
    membro = None
    if r[7]:
        membro, tamanho_zip = _membro(z["interno"], r[7])
    return Origem(
        zip=z[0],
        offset=r[2] or 0,
        tamanho=r[3] or 0,
        tamanho_zip=tamanho_zip,
        aninhado=aninhado,
        membro=membro,
        sufixo=Path(r[4]).suffix if r[4] else "",
        cache=str(_pasta_cache(conn)) if _pasta_cache(conn) else None,
        parte=r[5],
        sha256_parte=r[6] if r[5] is not None else None,
        sha256_fatia=r[6] if tabela == "emails" and aninhado else None,
    )


def referencia_da_linha(conn: sqlite3.Connection, r, tabela: str = "anexos") -> Origem:
    """``referencia`` para quem já tem a linha de ``anexos``/``audios`` (``SELECT *``): sem ir ao banco se o arquivo é
    solto."""
    if r["arquivo_local"]:
        return Origem(arquivo=r["arquivo_local"])
    return referencia(conn, r["id"], tabela) if r["contentor_id"] is not None else Origem()


def abrir_anexo(conn: sqlite3.Connection, item_id: int, tabela: str = "anexos") -> BinaryIO:
    """Abre os bytes do anexo para leitura (``rb``). Levanta ``ArquivoIndisponivel`` se não houver arquivo."""
    return referencia(conn, item_id, tabela).abrir()


def existe(conn: sqlite3.Connection, item_id: int, tabela: str = "anexos") -> bool:
    """Os bytes do anexo estão acessíveis agora (arquivo solto presente, ou zip presente com o mesmo tamanho)."""
    return referencia(conn, item_id, tabela).disponivel()


def _pasta_cache(conn: sqlite3.Connection) -> Path | None:
    for r in conn.execute("PRAGMA database_list"):
        if r[1] == "main" and r[2]:
            return Path(r[2]).parent / "cache_anexos"
    return None


@contextlib.contextmanager
def caminho_real(
    conn: sqlite3.Connection, item_id: int, tabela: str = "anexos", legivel: bool = False
) -> Iterator[Path]:
    """Um ``Path`` de arquivo real com os bytes do anexo (programas externos não leem fatias de zip). Solto: o próprio
    caminho. Dentro de um zip: cópia em ``<caso>/cache_anexos/``, apagada ao sair. Levanta ``ArquivoIndisponivel``."""
    with referencia(conn, item_id, tabela).caminho_real(legivel) as p:
        yield p
