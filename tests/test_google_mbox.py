"""Gmail, etapa 3: corte do mbox, índice de 2º nível e anexo aberto por ``anexos_io``."""

from __future__ import annotations

import functools
import hashlib
import io
import random
import zipfile

import pytest

from kinsight.anexos_io import ArquivoIndisponivel, Origem
from kinsight.ingest.google import acesso, mbox
from tests.google_sintetico import PDF_ANEXO, email_bytes, mbox_bytes, texto_grande, zip_bytes

PASSO = 64 * 1024
INTERNO = "x.1.Mail.Messages_001.zip"
MEMBRO = "Mail/All mail.mbox"


@functools.cache
def emails() -> list[tuple[int, bytes]]:
    grandes = [(100 + i, email_bytes(100 + i, "Inbox", corpo=texto_grande(i, 60_000).decode())) for i in range(12)]
    return (
        (1, email_bytes(1, "Inbox", corpo="linha\n>From alguém\nfim")),
        *grandes,
        (2, email_bytes(2, "Sent", anexos=True)),
    )


@pytest.fixture
def retorno(tmp_path):
    conteudo = mbox_bytes(list(emails()))
    interno = zip_bytes({MEMBRO: conteudo})
    externo = tmp_path / "e.zip"
    externo.write_bytes(zip_bytes({INTERNO: interno}))
    sha_interno = hashlib.sha512(interno).hexdigest()
    return externo, sha_interno, conteudo, tmp_path / "caso"


def passada(retorno, passo=PASSO):
    externo, sha_interno, _, caso = retorno
    achados = []
    li = acesso.abrir_interno(externo, INTERNO, caso, sha_interno)
    with li:
        (info,) = mbox.membros_mbox(li)
        indice, avisos = mbox.passar(li, info, achados.append, passo)
    mbox.gravar_indice(caso, indice)
    return indice, achados, avisos


def test_passada_corta_os_emails_e_indexa(retorno):
    indice, achados, avisos = passada(retorno)
    conteudo = retorno[2]
    assert not avisos and len(indice.pontos) > 3
    assert indice.sha512 == hashlib.sha512(conteudo).hexdigest()
    assert [(int(e.server_id), e.dados) for e in achados] == list(emails())
    for e in achados:
        assert conteudo[e.inicio : e.inicio + len(e.dados)] == e.dados
    assert achados[0].data.isoformat() == "2025-06-03T13:00:05+00:00"


@pytest.mark.parametrize("pedaco", [1, 7, 4096])
def test_cortador_nao_depende_do_tamanho_dos_pedacos(pedaco):
    conteudo = b"lixo\r\n" + mbox_bytes([(1, b"Subject: a\r\n\r\nFrom nada\r\n"), (2, b"Subject: b\r\n\r\nfim")])[:-2]
    achados = []
    c = mbox.Cortador(achados.append)
    for i in range(0, len(conteudo), pedaco):
        c(conteudo[i : i + pedaco])
    avisos = c.concluir()
    assert [(e.server_id, e.dados) for e in achados] == [
        ("1", b"Subject: a\r\n\r\nFrom nada\r\n"),
        ("2", b"Subject: b\r\n\r\nfim"),
    ]
    assert len(avisos) == 2  # cortado no fim e lixo antes do primeiro


def test_abrir_aninhado_le_no_meio_e_refaz_indice(retorno):
    indice, _, _ = passada(retorno)
    externo, sha_interno, conteudo, caso = retorno

    def abrir(sha=indice.sha512):
        return acesso.abrir_aninhado(externo, INTERNO, MEMBRO, caso, sha_interno, sha)

    r = random.Random(1)
    with abrir() as f:
        for _ in range(30):
            ini, n = r.randrange(len(conteudo)), r.randrange(1, 5000)
            f.seek(ini)
            assert f.read(n) == conteudo[ini : ini + n]
    destino = acesso.caminho_indice(caso, indice.sha512)
    destino.write_bytes(b"estragado")
    with abrir() as f:
        assert f.read() == conteudo
    assert acesso.ler_indice(destino, indice.sha512)
    with pytest.raises(acesso.FluxoCorrompido):
        abrir("0" * 128)


def test_origem_aninhada_abre_o_anexo_com_sha256_conferido(retorno):
    indice, achados, _ = passada(retorno)
    externo, sha_interno, _, caso = retorno
    ultimo = achados[-1]
    origem = Origem(
        zip=str(externo),
        offset=ultimo.inicio,
        tamanho=len(ultimo.dados),
        tamanho_zip=externo.stat().st_size,
        cache=str(caso / "cache_anexos"),
        parte="0",
        sha256_parte=hashlib.sha256(PDF_ANEXO).hexdigest(),
        aninhado=(INTERNO, sha_interno, MEMBRO, indice.sha512),
    )
    with origem.abrir() as f:
        assert f.read() == PDF_ANEXO
    with origem.caminho_real() as p:
        assert p.read_bytes() == PDF_ANEXO
    externo.write_bytes(externo.read_bytes() + b"x")
    with pytest.raises(ArquivoIndisponivel):
        origem.abrir()


def test_membro_sem_deflate_e_recusado(tmp_path):
    b = io.BytesIO(zip_bytes({MEMBRO: b"x"}, zipfile.ZIP_STORED))
    (info,) = mbox.membros_mbox(b)
    with pytest.raises(acesso.FluxoCorrompido):
        mbox.passar(b, info, lambda e: None)
