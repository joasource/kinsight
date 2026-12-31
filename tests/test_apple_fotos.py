"""Fotos do iCloud (etapa 4): CLOUDPHOTOLIBRARY lida de dentro dos zips, apagadas, SHA-256 numa passada e HEIC."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from kinsight import tarefas
from kinsight.anexos_io import abrir_anexo, caminho_real
from kinsight.ingest.apple.itens.fotos import montar_indice, passada
from kinsight.midia import legivel
from tests.anexos_preservados import conferir_releitura
from tests.apple_sintetico import ALVO, MS_FOTO, ficha, gerar_fotos, gerar_retorno

pytest.importorskip("pillow_heif")
UTC = ZoneInfo("UTC")


def _rodar(cfg, inst, caso, conn, nome="importar_apple", **params):
    t = tarefas.criar(inst, caso, conn, nome, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


@pytest.fixture
def fotos(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    bytes_ = gerar_fotos(pasta)
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida", t
    return pasta, bytes_, t["resultado"]["fontes"][0]


def item(conn, nome, estado=None):
    rows = conn.execute("SELECT * FROM audios WHERE app = 'fotos_icloud' AND nome = ? ORDER BY id", (nome,)).fetchall()
    return rows


def test_passada_hash_do_zip_e_de_cada_membro(tmp_path):
    corpo = [b"a" * 10, b"", b"b" * (3 * (1 << 20) + 7), b"c"]
    arq = tmp_path / "x.bin"
    ini, dados = [], b"CAB"
    for c in corpo:
        ini.append(len(dados))
        dados += c + b"--"
    arq.write_bytes(dados)
    zip_sha, por = passada(str(arq), [(str(i), ini[i], len(c)) for i, c in enumerate(corpo)])
    assert zip_sha == hashlib.sha256(dados).hexdigest()
    assert por == {str(i): hashlib.sha256(c).hexdigest().upper() for i, c in enumerate(corpo)}


def test_indice_casa_por_nome_e_tamanho():
    ix = montar_indice(ficha("IMG_1.HEIC", 10, apagada=True) + ficha("IMG_1.HEIC", 20, favorita=True))
    a, b = ix.fichas[("img_1.heic", 10)], ix.fichas[("img_1.heic", 20)]
    assert a.apagada and not a.expurgada and b.favorita and not b.apagada
    assert a.criada == datetime.fromtimestamp(MS_FOTO / 1000, tz=UTC)


def test_itens_datas_e_apagadas(fotos, conn):
    _, b, f = fotos
    r = f["itens"]
    assert (r["fotos"], r["videos"], r["heic"]) == (8, 1, 3)
    assert (r["fotos_apagadas"], r["fotos_expurgadas"]) == (1, 1)
    assert r["registros_sem_arquivo"] == 1 and r["arquivos_sem_registro"] == 1 and r["albuns"] == 1
    (h,) = item(conn, "IMG_0001.HEIC")
    assert h["tipo"] == "imagem" and h["ts_utc"] == "2021-01-31T15:28:39Z" and h["ts_fonte"] == "data_original"
    assert h["sha256"] == hashlib.sha256(b["heic"]).hexdigest().upper() and h["deleted"] == 0 and h["de_titular"] == 1
    d = json.loads(h["detalhes"])
    assert d["favorita"] is True and d["par_live"] == ["IMG_0001.MOV"] and d["checksum_apple"].startswith("CK-")
    (v,) = item(conn, "IMG_0001.MOV")
    assert v["tipo"] == "video" and json.loads(v["detalhes"])["par_live"] == ["IMG_0001.HEIC"]
    # o mesmo nome em duas pastas, com tamanhos diferentes: um apagado, o outro não
    a, c = item(conn, "IMG_0002.JPG")
    assert sorted([(a["deleted"], a["estado_origem"]), (c["deleted"], c["estado_origem"])]) == [
        (0, None),
        (1, "Apagados recentemente"),
    ]
    (e,) = item(conn, "IMG_0003.PNG")
    assert (e["deleted"], e["estado_origem"]) == (1, "Expurgado")
    (s,) = item(conn, "solta.jpg")
    assert s["ts_fonte"] == "data_no_zip" and "data_aproximada" in s["detalhes"]


def test_mesmo_caminho_no_zip_gera_um_item_para_cada_arquivo(fotos, conn):
    _, b, _ = fotos
    # 27 versões editadas no mesmo caminho perdiam 26 pelo origem_id: cada uma precisa de item, SHA-256 e fatia
    ed = item(conn, "FullSizeRender.heic")
    assert len(ed) == 2
    assert {e["sha256"] for e in ed} == {hashlib.sha256(b[k]).hexdigest().upper() for k in ("editada1", "editada2")}
    for e in ed:
        x = conn.execute("SELECT * FROM anexos WHERE audio_id = ?", (e["id"],)).fetchone()
        with abrir_anexo(conn, x["id"]) as f:
            assert hashlib.sha256(f.read()).hexdigest().upper() == e["sha256"]
    # os caminhos únicos seguem com o origem_id de antes (sem sufixo)
    (h,) = item(conn, "IMG_0001.HEIC")
    assert "#" not in h["origem_id"] and all("#" in e["origem_id"] for e in ed)


def test_anexo_abre_a_fatia_do_zip_com_os_bytes_certos(fotos, conn):
    _, b, _ = fotos
    for nome, chave in (("IMG_0001.HEIC", "heic"), ("foto.jpg", "jpg"), ("IMG_0003.PNG", "expurgada")):
        (it,) = item(conn, nome)
        x = conn.execute("SELECT * FROM anexos WHERE audio_id = ?", (it["id"],)).fetchone()
        assert x["arquivo_local"] is None and x["contentor_id"] is not None
        with abrir_anexo(conn, x["id"]) as f:
            assert f.read() == b[chave]


def test_rodar_de_novo_nao_duplica_nem_rele(cfg, inst, caso, conn, fotos, monkeypatch):
    def md5s():
        return [
            tuple(r)
            for r in conn.execute(
                "SELECT a.origem_id, a.md5, x.md5 FROM audios a JOIN anexos x ON x.audio_id = a.id "
                "WHERE a.app IN ('fotos_icloud') ORDER BY a.origem_id, x.seq"
            )
        ]

    gravados = md5s()
    assert gravados and all(m for _, m, _ in gravados) and all(m for _, _, m in gravados)
    antes = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    from kinsight.ingest.apple.itens import fotos as mod

    def nao_deve_ler(*a, **k):
        raise AssertionError("releu o zip sem precisar")

    monkeypatch.setattr(mod, "passada", nao_deve_ler)
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    assert t["estado"] == "concluida", t
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == antes
    assert t["resultado"]["fontes"][0]["itens"]["fotos"] == 8
    assert md5s() == gravados  # sem reler o zip, o MD5 não se perde


def test_zip_adulterado_nao_grava_nada(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_fotos(pasta)
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta), itens=False)
    assert t["estado"] == "concluida", t
    z = pasta / f"{ALVO}-CLOUDPHOTOLIBRARY-301.zip"
    dados = bytearray(z.read_bytes())
    dados[dados.index(b"p" * 50)] ^= 1  # um byte da foto muda, o tamanho não
    z.write_bytes(bytes(dados))
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    r = t["resultado"]["fontes"][0]["itens"]
    assert any("SHA-256 diferente" in x and "301" in x for x in r["recusados"])
    assert not item(conn, "IMG_0003.PNG") and r["fotos"] == 5  # só o zip 300 entrou


def test_sem_fotos(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_fotos(pasta)
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta), fotos=False)
    assert t["estado"] == "concluida", t
    assert t["resultado"]["fontes"][0]["itens"]["fotos"] == 0
    assert conn.execute("SELECT count(*) FROM audios WHERE app = 'fotos_icloud'").fetchone()[0] == 0


def test_heic_vira_jpeg_so_para_leitura(fotos, conn):
    (it,) = item(conn, "IMG_0001.HEIC")
    x = conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (it["id"],)).fetchone()["id"]
    with caminho_real(conn, x, legivel=True) as p:
        dados = p.read_bytes()
        assert dados[:2] == b"\xff\xd8" and p.suffix == ".jpg" and "cache_anexos" in str(p)
    assert p.exists()  # a cópia fica no cache (recriável); o original segue intocado
    with caminho_real(conn, x) as p:
        assert p.read_bytes()[4:8] == b"ftyp"  # sem legivel: os bytes originais
    (j,) = item(conn, "foto.jpg")
    xj = conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (j["id"],)).fetchone()["id"]
    with caminho_real(conn, xj, legivel=True) as p:
        assert p.read_bytes()[:2] == b"\xff\xd8" and "/heic/" not in str(p)


def test_heic_com_extensao_jpg_e_detectado_pela_assinatura(tmp_path):
    from tests.apple_sintetico import heic_sintetico

    r = legivel.converter(__import__("io").BytesIO(heic_sintetico()), tmp_path)
    assert r and r[0][:2] == b"\xff\xd8" and r[1].parent.name == "heic"
    assert legivel.converter(__import__("io").BytesIO(b"\xff\xd8\xff" + b"x" * 40), tmp_path) is None


def test_heic_corrompido_levanta(tmp_path):
    ruim = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heic" + b"\x00" * 40
    with pytest.raises(legivel.HeicIlegivel):
        legivel.converter(__import__("io").BytesIO(ruim), tmp_path)


def test_cache_aparado_por_tamanho(tmp_path, monkeypatch):
    pasta = tmp_path / "heic"
    pasta.mkdir()
    import os

    for i in range(4):
        p = pasta / f"{i}.jpg"
        p.write_bytes(b"x" * 1000)
        os.utime(p, (1000 + i, 1000 + i))
    legivel._aparar(pasta, 2500)
    assert sorted(p.name for p in pasta.glob("*.jpg")) == ["2.jpg", "3.jpg"]


def test_rota_imagem_e_api_sob_contrato_estrito(api, cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_fotos(pasta)
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida", t
    (it,) = item(conn, "IMG_0001.HEIC")
    x = conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (it["id"],)).fetchone()["id"]
    r = api.get(f"/api/anexos/{x}/imagem")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    (j,) = item(conn, "foto.jpg")
    xj = conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (j["id"],)).fetchone()["id"]
    assert api.get(f"/api/anexos/{xj}/imagem").status_code == 404  # só HEIC
    assert api.get(f"/api/anexos/{x}/arquivo").content[4:8] == b"ftyp"  # o original continua em /arquivo
    r = api.get(f"/api/audios/{it['id']}")
    assert r.status_code == 200, r.text
    assert api.get("/api/audios?limit=50").status_code == 200


def test_releitura_nao_apaga_o_texto_extraido_dos_anexos(cfg, inst, caso, conn, fotos):
    conferir_releitura(cfg, inst, caso, conn)
