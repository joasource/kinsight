"""Etapa 6.2/6.3: iCloud Drive (arquivos por pasta) e mídias do backup do WhatsApp lidos de dentro dos zips."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.anexos_io import abrir_anexo, referencia
from tests.anexos_preservados import conferir_releitura
from tests.apple_sintetico import ALVO, APPLE_ID, gerar_retorno, zip_stored

FONE = "5527999990000"
OPUS1, OPUS2 = b"OggS" + b"1" * 300, b"OggS" + b"2" * 200
JPG = b"\xff\xd8\xff\xe0" + b"j" * 120
WEBP = b"RIFF\x10\x00\x00\x00WEBP" + b"w" * 40
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"v" * 64
PDF = b"%PDF-1.4 " + b"p" * 90
THUMB1, THUMB2 = b"\xff\xd8\xff\xe0" + b"t" * 30, b"\xff\xd8\xff\xe0" + b"u" * 31
MTIME = 1_700_000_000  # 2023-11-14T22:13:20Z
INTERNO = b"PK\x03\x04 um zip do proprio usuario, nunca aberto"
UUID = "ABCD1234-0000-0000-0000-000000000001"


def _tar(membros: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as t:
        for i, (nome, dados) in enumerate(membros):
            ti = tarfile.TarInfo(nome)
            ti.size, ti.mtime = len(dados), MTIME + i
            t.addfile(ti, io.BytesIO(dados))
    return buf.getvalue()


def _drive(pasta: Path, *, com_whatsapp: bool = True, com_thumbs: bool = True) -> dict[str, bytes]:
    """Troca o ICLOUDDRIVE do retorno sintético por um com arquivos do Drive e o backup do WhatsApp."""
    pref = f"{ALVO}/{APPLE_ID}-{ALVO}/iclouddrive"
    wa = f"{pref}/57T9237FN3~net~whatsapp~WhatsApp_Data/Accounts/{FONE}/backup"
    membros: dict[str, bytes] = {
        f"{pref}/Documentos/contrato.pdf": PDF,
        f"{pref}/Documentos/instalador.zip": INTERNO,
        f"{pref}/Documentos/app.dmg": b"dmg-do-usuario",
        f"{pref}/Documentos/.DS_Store": b"lixo",
        f"{pref}/foto.jpg": JPG,
        f"{pref}/voz.m4a": b"\x00\x00\x00\x20ftypM4A " + b"a" * 50,
    }
    if com_whatsapp:
        membros[f"{wa}/Media.tar"] = _tar(
            [
                (f"Media/{FONE[:4]}1111@s.whatsapp.net/a/b/{UUID}.opus", OPUS1),
                ("Media/120363000000@g.us/c/d/grupo.opus", OPUS2),
                (f"Media/{FONE[:4]}1111@s.whatsapp.net/a/b/{UUID[:-1]}2.jpg", JPG + b"2"),
                (f"Media/{FONE[:4]}1111@s.whatsapp.net/a/b/{UUID[:-1]}3.webp", WEBP),
                ("Media/111222@lid/e/f/video.mp4", MP4),
                ("Media/120363111@broadcast/g/h/lista.jpg", JPG + b"3"),
                ("Media/status@broadcast/i/j/story.jpg", JPG + b"4"),
            ]
        )
        membros[f"{wa}/Document.tar"] = _tar([(f"Media/{FONE[:4]}1111@s.whatsapp.net/a/b/doc.pdf", PDF + b"d")])
        membros[f"{wa}/Stickers.tar"] = _tar([("Stickers/abc123.webp", WEBP + b"s")])
        membros[f"{wa}/ChatStorage.sqlite.enc"] = b"cifrado-1"
        membros[f"{wa}/Labels.sqlite.enc"] = b"cifrado-2"
        if com_thumbs:
            membros[f"{wa}/Thumbnail.tar"] = _tar(
                [
                    (f"Media/{FONE[:4]}1111@s.whatsapp.net/a/b/{UUID[:-1]}2.thumb", THUMB1),  # a mídia veio
                    ("Media/120363000000@g.us/z/z/semmidia.thumb", THUMB2),  # a mídia não veio
                ]
            )
    zip_stored(pasta / f"{ALVO}-ICLOUDDRIVE-104.zip", membros)
    return membros


def _rodar(cfg, inst, caso, conn, nome="importar_apple", **params):
    t = tarefas.criar(inst, caso, conn, nome, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


@pytest.fixture
def lido(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    _drive(pasta)
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida", t
    return pasta, t["resultado"]["fontes"][0]["itens"]


def _itens(conn, app):
    return conn.execute("SELECT * FROM audios WHERE app = ? ORDER BY id", (app,)).fetchall()


def test_contagens_do_resultado(lido):
    _, r = lido
    assert r["drive_arquivos"] == 5  # pdf, zip, dmg, jpg e m4a; o .DS_Store fica de fora
    assert r["drive_ignorados"] == 1
    assert r["whatsapp_itens"] == 9 and r["whatsapp_audios"] == 2
    assert r["miniaturas_sem_midia"] == 1 and r["miniaturas_apoio"] == 1
    assert r["enc_cifrados"] == 2 and len(r["enc_nomes"]) == 2
    assert r["recusados"] == []


def test_conversa_em_varios_zips_e_contada_uma_vez(cfg, inst, caso, conn, tmp_path):
    """As mídias de uma conversa se espalham por vários zips: a conversa conta uma vez só."""
    pasta = gerar_retorno(tmp_path / "r")
    _drive(pasta)
    outro = f"{ALVO}/{APPLE_ID}-{ALVO}/iclouddrive/Accounts/{FONE}/backup/Media.tar"
    zip_stored(
        pasta / f"{ALVO}-ICLOUDDRIVE-106.zip", {outro: _tar([("Media/120363000000@g.us/c/d/outro.opus", OPUS1 + b"3")])}
    )
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida", t
    n = conn.execute("SELECT count(DISTINCT conversa_id) FROM audios WHERE app = 'whatsapp'").fetchone()[0]
    assert t["resultado"]["fontes"][0]["itens"]["whatsapp_conversas"] == n


def test_drive_vira_conversa_por_pasta_e_nada_e_aberto(lido, conn):
    arquivos = _itens(conn, "icloud_drive")
    assert {a["nome"] for a in arquivos} == {"contrato.pdf", "instalador.zip", "app.dmg", "foto.jpg", "voz.m4a"}
    conv = {r["jid"]: r for r in conn.execute("SELECT * FROM conversas WHERE app = 'icloud_drive'")}
    assert set(conv) == {"drive:Documentos", "drive:"} and all(c["tipo"] == "arquivos" for c in conv.values())
    assert conv["drive:"]["nome"] == "iCloud Drive" and conv["drive:Documentos"]["nome"] == "iCloud Drive › Documentos"
    zipe = next(a for a in arquivos if a["nome"] == "instalador.zip")
    assert zipe["tipo"] == "documento" and zipe["sha256"] == hashlib.sha256(INTERNO).hexdigest().upper()
    x = conn.execute("SELECT * FROM anexos WHERE audio_id = ?", (zipe["id"],)).fetchone()
    with abrir_anexo(conn, x["id"]) as f:
        assert f.read() == INTERNO  # só lido como bytes; nada foi extraído nem executado
    assert zipe["ts_fonte"] == "data_no_zip" and zipe["hash_ok"] == 1 and zipe["de_titular"] == 1


def test_drive_audio_guarda_o_arquivo_no_item(lido, conn):
    voz = next(a for a in _itens(conn, "icloud_drive") if a["nome"] == "voz.m4a")
    assert voz["tipo"] == "audio" and voz["contentor_id"] is not None
    # como no UFDR, o arquivo está no item e também num anexo (relatório e leitor listam os anexos)
    assert conn.execute("SELECT count(*) FROM anexos WHERE audio_id = ?", (voz["id"],)).fetchone()[0] == 1
    with abrir_anexo(conn, voz["id"], "audios") as f:
        assert f.read().startswith(b"\x00\x00\x00\x20ftypM4A")


def test_whatsapp_conta_pelo_telefone_e_conversas_pelo_jid(lido, conn):
    conta = conn.execute("SELECT * FROM contas WHERE numero = ?", (FONE,)).fetchone()
    assert conta["app"] == "whatsapp"
    conv = {r["jid"]: r for r in conn.execute("SELECT * FROM conversas WHERE conta_id = ?", (conta["id"],))}
    assert conv[f"{FONE[:4]}1111@s.whatsapp.net"]["tipo"] == "individual"
    assert conv[f"{FONE[:4]}1111@s.whatsapp.net"]["numero"] == f"{FONE[:4]}1111"
    assert conv["120363000000@g.us"]["tipo"] == "grupo"
    assert conv["111222@lid"]["tipo"] == "lid"
    assert conv["120363111@broadcast"]["notas"].startswith("Lista de transmissão")
    assert conv["status@broadcast"]["tipo"] == "status"
    assert conv["backup:figurinhas-e-gifs"]["nome"] == "Figurinhas e GIFs salvos"
    assert all("sem o banco de mensagens" in c["notas"] for c in conv.values())


def test_whatsapp_audio_no_tar_dentro_do_zip(lido, conn):
    audios = [a for a in _itens(conn, "whatsapp") if a["tipo"] == "audio"]
    um = next(a for a in audios if a["nome"] == f"{UUID}.opus")
    assert um["remetente"] is None and um["de_titular"] is None and um["texto"] is None  # sem remetente nem direção
    assert um["ts_fonte"] == "mtime_backup" and um["ts_epoch"] == MTIME and um["hash_ok"] == 1
    assert um["sha256"] == hashlib.sha256(OPUS1).hexdigest().upper()
    assert json.loads(um["detalhes"])["reconstruida_do_backup"] is True
    ref = referencia(conn, um["id"], "audios")
    assert ref and ref.tamanho == len(OPUS1)
    with abrir_anexo(conn, um["id"], "audios") as f:
        assert f.read() == OPUS1


def test_whatsapp_tipos_por_extensao_e_anexos(lido, conn):
    por_nome = {a["nome"]: a for a in _itens(conn, "whatsapp")}
    assert por_nome[f"{UUID[:-1]}2.jpg"]["tipo"] == "imagem"
    assert por_nome[f"{UUID[:-1]}3.webp"]["tipo"] == "figurinha"
    assert por_nome["video.mp4"]["tipo"] == "video" and por_nome["doc.pdf"]["tipo"] == "documento"
    assert por_nome["abc123.webp"]["tipo"] == "figurinha"
    foto = por_nome[f"{UUID[:-1]}2.jpg"]
    x = conn.execute("SELECT * FROM anexos WHERE audio_id = ?", (foto["id"],)).fetchone()
    with abrir_anexo(conn, x["id"]) as f:
        assert f.read() == JPG + b"2"


def test_miniatura_com_e_sem_midia(lido, conn):
    nomes = {a["nome"]: a for a in _itens(conn, "whatsapp")}
    assert f"{UUID[:-1]}2.thumb" not in nomes  # a mídia veio: a miniatura só apoia
    sem = nomes["semmidia.thumb"]
    assert sem["tipo"] == "imagem" and sem["estado_origem"] == "so_miniatura"
    assert "só a miniatura" in json.loads(sem["detalhes"])["so_miniatura"]


def test_enc_so_listado_e_nenhum_item(lido, conn):
    assert conn.execute("SELECT count(*) FROM audios WHERE nome LIKE '%.enc'").fetchone()[0] == 0


def test_whatsapp_fora_do_no_mesmo_momento(lido, conn):
    from kinsight.momento import horario_confiavel

    assert not horario_confiavel("mtime_backup") and not horario_confiavel("data_no_zip")


def test_reexecucao_nao_duplica_nem_relê(cfg, inst, caso, conn, lido):
    antes = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    anexos = conn.execute("SELECT count(*) FROM anexos").fetchone()[0]

    def md5s():
        return [
            tuple(r)
            for r in conn.execute(
                "SELECT a.origem_id, a.md5, x.md5 FROM audios a JOIN anexos x ON x.audio_id = a.id "
                "WHERE a.app IN ('icloud_drive', 'whatsapp') ORDER BY a.origem_id, x.seq"
            )
        ]

    gravados = md5s()
    assert gravados and all(m for _, m, _ in gravados) and all(m for _, _, m in gravados)
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    assert t["estado"] == "concluida", t
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == antes
    assert conn.execute("SELECT count(*) FROM anexos").fetchone()[0] == anexos
    assert md5s() == gravados  # sem reler o zip, o MD5 não se perde


def test_interruptores(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    _drive(pasta)
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta), drive=False, whatsapp=False)
    assert t["estado"] == "concluida", t
    assert conn.execute("SELECT count(*) FROM audios WHERE app IN ('icloud_drive', 'whatsapp')").fetchone()[0] == 0
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple", drive=False, miniaturas=False)
    r = t["resultado"]["fontes"][0]["itens"]
    assert r["drive_arquivos"] == 0 and r["whatsapp_itens"] == 9 and r["miniaturas_sem_midia"] == 0


def test_zip_alterado_nao_grava_nada(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    _drive(pasta)
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta), drive=False, whatsapp=False)["estado"] == "concluida"
    z = pasta / f"{ALVO}-ICLOUDDRIVE-104.zip"
    b = bytearray(z.read_bytes())
    b[200] ^= 0xFF  # mesmo tamanho, outro conteúdo: o SHA-256 recalculado não bate
    z.write_bytes(bytes(b))
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    r = t["resultado"]["fontes"][0]["itens"]
    assert any("SHA-256 diferente" in x for x in r["recusados"])
    assert conn.execute("SELECT count(*) FROM audios WHERE app IN ('icloud_drive', 'whatsapp')").fetchone()[0] == 0


def test_mesmo_celular_junta_a_conta_do_ufdr(cfg, inst, caso, conn, tmp_path):
    conn.execute("INSERT INTO contas(numero, app) VALUES (?, 'whatsapp')", (FONE,))
    conn.commit()
    pasta = gerar_retorno(tmp_path / "r")
    _drive(pasta)
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta))["estado"] == "concluida"
    assert conn.execute("SELECT count(*) FROM contas WHERE numero = ?", (FONE,)).fetchone()[0] == 1
    assert conn.execute(
        "SELECT count(*) FROM audios a JOIN contas c ON c.id = a.conta_id WHERE c.numero = ?", (FONE,)
    ).fetchone()[0]


def test_caminho_com_barra_dupla_do_retorno_real():
    # Nos zips da Apple o caminho vem "…/backup//Media.tar"; sem tolerar a barra dupla nenhuma mídia entrava.
    from kinsight.ingest.apple.itens.whatsapp import arquivo_do_backup

    for sep in ("/", "//"):
        a = arquivo_do_backup(f"1/1234567/x@icloud.com-1234567/iclouddrive/Accounts/5527999990103/backup{sep}Media.tar")
        assert a is not None and a.telefone == "5527999990103" and a.nome == "Media.tar" and a.categoria == "media"
    assert arquivo_do_backup("iclouddrive/Documentos/Accounts/x/backup/Media.tar") is None


def test_filtro_de_miniaturas_do_backup(lido, conn):
    from kinsight.api.deps import get_filtros
    from kinsight.filtros_prontos import FILTROS, valor
    from kinsight.query import BASE_FROM, Filtros, filtros_de_parametros

    def contar(f: Filtros) -> int:
        where, p = f.sql("America/Sao_Paulo")
        return conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {where}", p).fetchone()[0]

    total = contar(Filtros(duplicatas=None))
    so = contar(Filtros(so_miniatura=True))
    sem = contar(Filtros(so_miniatura=False))
    assert so == 1 and sem == total - so  # no sintético há uma miniatura sem mídia
    assert filtros_de_parametros({"so_miniatura": "true"}).so_miniatura is True
    # os dois filtros prontos valem só quando o caso tem miniatura e dão as mesmas contagens
    prontos = {fid: (params, requer) for fid, _n, _d, params, requer in FILTROS}
    for fid, esperado in (("so-miniaturas", so), ("sem-miniaturas", sem)):
        params, requer = prontos[fid]
        assert conn.execute(f"SELECT {requer}").fetchone()[0]
        f = get_filtros(conn, **{k: valor(v) for k, v in params.items()})
        assert contar(f) == esperado


def test_releitura_nao_apaga_o_texto_extraido_dos_anexos(cfg, inst, caso, conn, lido):
    conferir_releitura(cfg, inst, caso, conn)
