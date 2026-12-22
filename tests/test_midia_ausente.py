"""Categoria virtual ``midia_ausente`` em Tipo de item: filtro OU/NÃO, facetas, /api/meta e Caso portátil."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from kinsight.auth import criar_usuario
from kinsight.export.portatil.explorador import midia_ausente
from kinsight.query import BASE_FROM, MIDIA_AUSENTE, Filtros

H = {"X-Kinsight": "1"}


@pytest.fixture
def client(banco, cfg, inst, caso):
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        r = c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers=H)
        assert r.status_code == 200, r.text
        yield c


def _ids(conn, f: Filtros) -> set[int]:
    where, p = f.sql("America/Sao_Paulo")
    return {r[0] for r in conn.execute(f"SELECT a.id {BASE_FROM} WHERE {where}", p)}


def _item(
    conn,
    *,
    tipo: str,
    nome: str = "item",
    arquivo_local: str | None = None,
    contentor_id: int | None = None,
    estado_origem: str | None = None,
    texto: str = "",
) -> int:
    return conn.execute(
        "INSERT INTO audios(fonte_id, conversa_id, conta_id, tipo, nome, origem, texto, arquivo_local, contentor_id, "
        "estado_origem, status_transcricao, ts_epoch, ts_local) "
        "VALUES (1, 1, 1, ?, ?, 'midia', ?, ?, ?, ?, 'pendente', 1700000000, '2023-11-14 19:13:20')",
        (tipo, nome, texto, arquivo_local, contentor_id, estado_origem),
    ).lastrowid


def _anexo(
    conn,
    audio_id: int,
    *,
    seq: int = 1,
    tipo: str = "imagem",
    arquivo_local: str | None = None,
    contentor_id: int | None = None,
) -> int:
    return conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, arquivo_local, contentor_id) VALUES (?, ?, ?, ?, ?, ?)",
        (audio_id, seq, tipo, f"a_{seq}", arquivo_local, contentor_id),
    ).lastrowid


def test_sql_midia_ausente_cobre_todos_os_casos(banco):
    c = banco
    c.execute("DELETE FROM anexos")
    c.execute("DELETE FROM audios")

    # 1. Áudio sem arquivo (UFDR/IPED) → AUSENTE
    audio_ausente = _item(c, tipo="audio", nome="a1.opus")
    # 2. Áudio com arquivo em audios → OK
    audio_ok = _item(c, tipo="audio", nome="a2.opus", arquivo_local="audios/ok.opus")
    # 3. Imagem sem arquivo em audios nem em anexos → AUSENTE
    img_ausente = _item(c, tipo="imagem", nome="i1.jpg")
    # 4. Imagem estilo Apple/Google: NULL em audios, contentor_id só em anexos → OK
    cid = c.execute(
        "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho) VALUES (1, 'x.zip', '/tmp/x.zip')"
    ).lastrowid
    img_apple_ok = _item(c, tipo="imagem", nome="i2.jpg")
    _anexo(c, img_apple_ok, tipo="imagem", contentor_id=cid)
    # 5. Vídeo com arquivo só em anexos (arquivo_local) → OK
    vid_ok = _item(c, tipo="video", nome="v1.mp4")
    _anexo(c, vid_ok, tipo="video", arquivo_local="midia/v.mp4")
    # 6. Documento com anexo sem arquivo → AUSENTE
    doc_ausente = _item(c, tipo="documento", nome="d1.pdf")
    _anexo(c, doc_ausente, tipo="documento")
    # 7. Figurinha sem arquivo nem anexo → AUSENTE
    fig_ausente = _item(c, tipo="figurinha", nome="f1.webp")
    # 8. Texto puro → OK
    texto_ok = _item(c, tipo="texto", nome="t1", texto="oi")
    # 9. Texto com anexo link sem arquivo → OK
    texto_link = _item(c, tipo="texto", nome="t2", texto="veja")
    _anexo(c, texto_link, tipo="link")
    # 10. Texto com anexo outro sem arquivo → OK
    texto_outro = _item(c, tipo="texto", nome="t3", texto="cartao")
    _anexo(c, texto_outro, tipo="outro")
    # 11. Texto (ex.: e-mail) com 1 anexo OK e 1 anexo de mídia ausente → AUSENTE (anexo parcial)
    email_parcial = _item(c, tipo="texto", nome="t4", texto="dois anexos")
    _anexo(c, email_parcial, seq=1, tipo="documento", arquivo_local="midia/ok.pdf")
    _anexo(c, email_parcial, seq=2, tipo="imagem")
    # 12. Miniatura do backup iCloud (so_miniatura com arquivo de miniatura em anexos) → OK (fica fora)
    so_mini = _item(c, tipo="imagem", nome="i3.jpg", estado_origem="so_miniatura")
    _anexo(c, so_mini, tipo="imagem", contentor_id=cid)
    c.commit()

    esperados_ausentes = {audio_ausente, img_ausente, doc_ausente, fig_ausente, email_parcial}
    assert _ids(c, Filtros(tipos_item=[MIDIA_AUSENTE])) == esperados_ausentes
    assert _ids(c, Filtros(nao_itens=[MIDIA_AUSENTE])) == {
        audio_ok,
        img_apple_ok,
        vid_ok,
        texto_ok,
        texto_link,
        texto_outro,
        so_mini,
    }
    # Interseção: imagens localizadas (inclui Apple/Google e so_miniatura)
    assert _ids(c, Filtros(tipos_item=["imagem"], nao_itens=[MIDIA_AUSENTE])) == {img_apple_ok, so_mini}
    # Interseção: áudios localizados
    assert _ids(c, Filtros(tipos_item=["audio"], nao_itens=[MIDIA_AUSENTE])) == {audio_ok}
    # União: texto OU mídia ausente
    assert _ids(c, Filtros(tipos_item=["texto", MIDIA_AUSENTE])) == {
        texto_ok,
        texto_link,
        texto_outro,
        *esperados_ausentes,
    }
    # Combinado com midia_ausente e nao_itens
    combinado = {"o": "e", "i": [{"f": {"itens": "imagem"}}, {"f": {"nao_itens": MIDIA_AUSENTE}}]}
    assert _ids(c, Filtros(combinado=combinado)) == {img_apple_ok, so_mini}


def test_api_meta_e_facetas_midia_ausente(client, banco):
    banco.execute("UPDATE audios SET tipo = 'audio', arquivo_local = NULL, contentor_id = NULL WHERE id = 1")
    banco.commit()

    meta = client.get("/api/meta").json()
    res_aus = client.get(f"/api/audios?itens={MIDIA_AUSENTE}").json()
    total_aus = res_aus["total"]
    assert total_aus >= 1
    assert meta["tipos_item"][MIDIA_AUSENTE] == total_aus

    # Faceta isolada vs em passada única (juntas)
    f_so = client.get("/api/audios/facetas?campos=itens").json()["campos"]["itens"]
    f_juntas = client.get("/api/audios/facetas?campos=conteudo,itens").json()["campos"]["itens"]
    assert f_so == f_juntas
    assert {x["valor"]: x["n"] for x in f_so}[MIDIA_AUSENTE] == total_aus

    # Invariante: total com nao_itens=midia_ausente + total com itens=midia_ausente == total geral
    total_geral = client.get("/api/audios").json()["total"]
    total_sem = client.get(f"/api/audios?nao_itens={MIDIA_AUSENTE}").json()["total"]
    assert total_aus + total_sem == total_geral


def test_api_meta_omite_midia_ausente_quando_zero(client, banco):
    itens_aus = [i["id"] for i in client.get(f"/api/audios?itens={MIDIA_AUSENTE}&limit=100").json()["itens"]]
    if itens_aus:
        banco.execute(
            f"UPDATE audios SET arquivo_local = 'tmp/ok.bin' WHERE id IN ({','.join('?' * len(itens_aus))})",
            itens_aus,
        )
        banco.execute(
            f"UPDATE anexos SET arquivo_local = 'tmp/ok.bin' WHERE audio_id IN ({','.join('?' * len(itens_aus))}) "
            "AND tipo NOT IN ('link', 'outro')",
            itens_aus,
        )
        banco.commit()
    meta = client.get("/api/meta").json()
    assert MIDIA_AUSENTE not in meta["tipos_item"]
    fac = {x["valor"]: x["n"] for x in client.get("/api/audios/facetas?campos=itens").json()["campos"]["itens"]}
    assert MIDIA_AUSENTE not in fac


def test_explorador_midia_ausente_espelha_sql():
    assert midia_ausente({"tipo": "audio", "tem_arquivo": False, "anexos": []}) is True
    assert midia_ausente({"tipo": "audio", "tem_arquivo": True, "anexos": []}) is False
    assert midia_ausente({"tipo": "imagem", "tem_arquivo": False, "anexos": []}) is True
    assert (
        midia_ausente({"tipo": "imagem", "tem_arquivo": False, "anexos": [{"tipo": "imagem", "tem_arquivo": True}]})
        is False
    )
    assert (
        midia_ausente(
            {
                "tipo": "texto",
                "tem_arquivo": False,
                "anexos": [
                    {"tipo": "documento", "tem_arquivo": True},
                    {"tipo": "imagem", "tem_arquivo": False},
                ],
            }
        )
        is True
    )
    assert (
        midia_ausente({"tipo": "texto", "tem_arquivo": False, "anexos": [{"tipo": "link", "tem_arquivo": False}]})
        is False
    )
    assert (
        midia_ausente({"tipo": "texto", "tem_arquivo": False, "anexos": [{"tipo": "outro", "tem_arquivo": False}]})
        is False
    )
    json.dumps({"ma": [1, 0]})
