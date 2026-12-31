"""Etapa 6.1: áudio dentro de um .tar dentro de um zip "stored" (backup do WhatsApp no iCloud Drive), lido por
deslocamento pelas colunas ``audios.contentor_*`` (v36), sem extrair."""

from __future__ import annotations

import io
import sqlite3
import tarfile
from pathlib import Path

import pytest

from kinsight.anexos_io import ArquivoIndisponivel, abrir_anexo, caminho_real, existe, referencia, tem_arquivo_sql
from kinsight.db import SCHEMA_VERSION, init_db
from kinsight.ingest.apple.tar import TarIlegivel, membros_do_tar
from kinsight.query import Filtros
from tests.apple_sintetico import zip_stored

OPUS1 = b"OggS" + bytes(range(256)) * 3
OPUS2 = b"OggS" + bytes(reversed(range(256))) * 5
JPG = b"\xff\xd8\xff" + b"j" * 100
NOME_LONGO = "Media/5527999990000@s.whatsapp.net/a/b/" + "x" * 140 + ".opus"  # > 100 bytes: cabeçalho pax/GNU


def _tar(membros: list[tuple[str, bytes, int]]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as t:
        for nome, dados, mtime in membros:
            ti = tarfile.TarInfo(nome)
            ti.size, ti.mtime = len(dados), mtime
            t.addfile(ti, io.BytesIO(dados))
        d = tarfile.TarInfo("Media/pasta")
        d.type = tarfile.DIRTYPE
        t.addfile(d)
    return buf.getvalue()


@pytest.fixture
def tar_no_zip(tmp_path):
    corpo = _tar(
        [
            ("Media/5527999990000@s.whatsapp.net/a/b/um.opus", OPUS1, 1_700_000_000),
            ("Media/120363000000@g.us/c/d/dois.opus", OPUS2, 1_700_000_100),
            ("Media/120363000000@g.us/c/d/foto.jpg", JPG, 1_700_000_200),
            (NOME_LONGO, OPUS1 + b"longo", 1_700_000_300),
        ]
    )
    zp = tmp_path / "1234567-ICLOUDDRIVE-1.zip"
    zip_stored(zp, {"x/antes.txt": b"antes", "x/Media.tar": corpo, "x/depois.txt": b"depois"})
    import zipfile

    with zipfile.ZipFile(zp) as z, open(zp, "rb") as f:
        i = z.getinfo("x/Media.tar")
        f.seek(i.header_offset + 26)
        n, m = int.from_bytes(f.read(2), "little"), int.from_bytes(f.read(2), "little")
        return zp, i.header_offset + 30 + n + m, i.file_size


def _gravar(conn, tar_no_zip, **extra):
    """Um item de áudio por arquivo .opus do tar, apontando para o intervalo dentro do zip."""
    zp, off, tam = tar_no_zip
    fonte = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('apple_telematico', '/x', 'agora')"
    ).lastrowid
    contentor = conn.execute(
        "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho, tamanho) VALUES (?, ?, ?, ?)",
        (fonte, zp.name, str(zp), zp.stat().st_size),
    ).lastrowid
    conversa = conn.execute(
        "INSERT INTO conversas(jid, tipo) VALUES ('5527999990000@s.whatsapp.net', 'individual')"
    ).lastrowid
    ids = {}
    for m in membros_do_tar(zp, off, tam):
        if not m.nome.endswith(".opus"):
            continue
        cur = conn.execute(
            "INSERT INTO audios(fonte_id, nome, ext, tipo, tamanho, contentor_id, contentor_offset, contentor_tamanho, "
            "ts_epoch, ts_fonte, conversa_id, sessao, origem) "
            "VALUES (?, ?, 'opus', 'audio', ?, ?, ?, ?, ?, 'mtime_backup', ?, 1, 'midia')",
            (fonte, m.nome.rsplit("/", 1)[-1], m.tamanho, contentor, m.deslocamento, m.tamanho, m.mtime, conversa),
        )
        ids[m.nome] = cur.lastrowid
    conn.commit()
    return ids


def test_percorre_o_tar_pelo_zip(tar_no_zip):
    zp, off, tam = tar_no_zip
    achados = {m.nome: m for m in membros_do_tar(zp, off, tam)}
    assert set(achados) == {
        "Media/5527999990000@s.whatsapp.net/a/b/um.opus",
        "Media/120363000000@g.us/c/d/dois.opus",
        "Media/120363000000@g.us/c/d/foto.jpg",
        NOME_LONGO,  # nome longo (pax) e o diretório ignorado
    }
    dados = zp.read_bytes()
    um = achados["Media/5527999990000@s.whatsapp.net/a/b/um.opus"]
    assert dados[um.deslocamento : um.deslocamento + um.tamanho] == OPUS1 and um.mtime == 1_700_000_000
    longo = achados[NOME_LONGO]
    assert dados[longo.deslocamento : longo.deslocamento + longo.tamanho] == OPUS1 + b"longo"


def test_tar_comprimido_e_recusado(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        ti = tarfile.TarInfo("a.opus")
        ti.size = 3
        t.addfile(ti, io.BytesIO(b"abc"))
    zp = tmp_path / "z.zip"
    zip_stored(zp, {"Media.tar": buf.getvalue()})
    with pytest.raises(TarIlegivel):
        list(membros_do_tar(zp, 0, zp.stat().st_size))


def test_audio_abre_pela_referencia(conn, tar_no_zip):
    ids = _gravar(conn, tar_no_zip)
    um = ids["Media/5527999990000@s.whatsapp.net/a/b/um.opus"]
    assert referencia(conn, um, "audios")
    with abrir_anexo(conn, um, "audios") as f:
        assert f.read() == OPUS1
    with caminho_real(conn, um, "audios") as p:
        assert p.suffix == ".opus" and p.read_bytes() == OPUS1
    assert not p.exists()  # a cópia temporária some ao sair
    assert existe(conn, um, "audios")


def test_zip_de_outro_tamanho_e_recusado(conn, tar_no_zip):
    ids = _gravar(conn, tar_no_zip)
    um = ids["Media/5527999990000@s.whatsapp.net/a/b/um.opus"]
    with open(tar_no_zip[0], "ab") as f:
        f.write(b"x")
    assert not existe(conn, um, "audios")
    with pytest.raises(ArquivoIndisponivel):
        abrir_anexo(conn, um, "audios")


def test_localizado_conta_o_audio_no_zip(conn, tar_no_zip):
    _gravar(conn, tar_no_zip)
    assert (
        conn.execute(
            f"SELECT count(*) FROM audios a WHERE {tem_arquivo_sql('a', 'audios')} AND a.contentor_id IS NOT NULL"
        ).fetchone()[0]
        == 3
    )
    w, p = Filtros(localizado=True).sql("America/Sao_Paulo")
    from kinsight.query import BASE_FROM

    assert conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {w}", p).fetchone()[0] == 3
    w, p = Filtros(localizado=False).sql("America/Sao_Paulo")
    assert conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {w}", p).fetchone()[0] == 0


def test_transcricao_seleciona_e_transcreve_do_zip(conn, tar_no_zip):
    from kinsight.transcricao import Resultado, selecionar, transcrever

    ids = _gravar(conn, tar_no_zip)
    sel = selecionar(conn)
    assert set(sel) == set(ids.values())

    visto = []

    class Falso:
        versao = "falso"
        parametros = {}  # noqa: RUF012

        def transcrever(self, caminho):
            visto.append(Path(caminho).read_bytes())
            return Resultado("ola", [], "pt", 0.9, 0.9, None, 0.0)

    st = transcrever(conn, Falso(), sel)
    assert st.transcritos == 3 and st.sem_arquivo == 0 and st.falhas == 0
    assert visto and all(v.startswith(b"OggS") for v in visto)  # o programa recebeu os bytes do intervalo do zip


def test_central_conta_audio_no_zip(conn, tar_no_zip):
    from kinsight.processamento import _transcricao

    _gravar(conn, tar_no_zip)
    r = _transcricao(conn, None)(None)
    assert r["sem_arquivo"] == 0 and r["pendentes"] == 3


def test_migracao_v35_acrescenta_contentor_em_audios(conn):
    conn.execute("DROP TRIGGER audios_fmt_au")  # v38: banco antigo não tinha
    conn.execute("DROP INDEX IF EXISTS ix_audios_contentor")
    conn.execute("DROP INDEX ix_audios_contagens")  # v50
    for col in ("contentor_id", "contentor_offset", "contentor_tamanho"):
        conn.execute(f"ALTER TABLE audios DROP COLUMN {col}")
    conn.execute("PRAGMA user_version = 35")
    conn.commit()
    init_db(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(audios)")}
    assert {"contentor_id", "contentor_offset", "contentor_tamanho"} <= cols
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION >= 36
    assert isinstance(conn, sqlite3.Connection)


def test_api_serve_o_audio_do_zip_com_range(api, conn, tar_no_zip):
    ids = _gravar(api_conn(api, conn), tar_no_zip)
    um = ids["Media/5527999990000@s.whatsapp.net/a/b/um.opus"]
    r = api.get(f"/api/audios/{um}/arquivo")
    assert r.status_code == 200 and r.content == OPUS1
    faixa = api.get(f"/api/audios/{um}/arquivo", headers={"Range": "bytes=4-9"})
    assert faixa.status_code == 206 and faixa.content == OPUS1[4:10]
    assert faixa.headers["Content-Range"] == f"bytes 4-9/{len(OPUS1)}"
    assert api.get(f"/api/audios/{um}/arquivo", headers={"Range": f"bytes={len(OPUS1) + 5}-"}).status_code == 416
    item = api.get(f"/api/audios/{um}")
    assert item.status_code == 200 and item.json()["tem_arquivo"] is True


def api_conn(api, conn):
    """A fixture ``api`` usa o mesmo banco do caso; devolve a conexão de escrita do teste."""
    return conn


def test_leitor_marca_o_audio_do_zip_como_tocavel(conn, tar_no_zip):
    from kinsight.export.leitor.itens import conversa

    ids = _gravar(conn, tar_no_zip)
    cid = conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (next(iter(ids.values())),)).fetchone()[0]
    itens = conversa(conn, cid)["itens"]
    assert len(itens) == 3 and all(it["tem_arquivo"] and it["fmt"] for it in itens)


def test_integridade_conta_o_audio_do_zip(conn, tar_no_zip):
    from kinsight.stats.painel.integridade import custodia

    _gravar(conn, tar_no_zip)
    h = custodia(conn, [], True)["hashes"]["itens"]
    assert h["sem_arquivo"] == 0 and h["total"] == 3


def test_relatorio_copia_o_audio_do_zip(conn, tar_no_zip, tmp_path):
    from types import SimpleNamespace

    from kinsight.export.relatorio.coleta import _audios
    from kinsight.export.relatorio.copias import copiar_audios

    ids = _gravar(conn, tar_no_zip)
    um = ids["Media/5527999990000@s.whatsapp.net/a/b/um.opus"]
    d = SimpleNamespace(audios=_audios(conn, {um}))
    cp = copiar_audios(d, tmp_path / "audios")[um]
    assert cp["arquivo"] and (tmp_path / cp["arquivo"]).read_bytes() == OPUS1
    assert cp["situacao"].startswith("sem hash")  # o item sintético não tem SHA-256 de referência
