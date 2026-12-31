"""Ferramentas visuais do MCP: fotos de perfil, anexos/miniaturas/capas, quadros de vídeo, segurança e protocolo."""

from __future__ import annotations

import base64
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from kinsight import config as config_mod
from kinsight.auth import criar_token, usuario_do_token
from kinsight.casos import abrir_caso, ler_config, salvar_config
from kinsight.mcp import imagens as fim
from kinsight.mcp.barreira import Recusa
from kinsight.mcp.formato import AVISO as AVISO_ESPERADO
from kinsight.mcp.nucleo import Contexto, ErroFerramenta
from tests.usuarios import usuario

AUT = "Autorização do MPES, procedimento sintético 1/2026."
ACC = {"Accept": "application/json, text/event-stream"}


def _config(cfg, **mcp) -> None:
    m = "\n".join(f"  {k}: {str(v).lower()}" for k, v in mcp.items())
    (cfg.base_dir / "config.yaml").write_text(f"caminhos:\n  dados: data\nmcp:\n{m}\n", encoding="utf-8")
    config_mod.get_config.cache_clear()


def _autorizar(caso, texto: str | None = AUT) -> None:
    c = abrir_caso(caso)
    cc = ler_config(c, caso.nome)
    cc.autorizacao_llm_externo = texto
    salvar_config(c, cc)
    c.close()


def _salvar_img(caminho: Path, tamanho: tuple[int, int] = (200, 150), fmt: str = "JPEG", cor=(120, 60, 180)) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    modo = "RGBA" if fmt == "PNG" and len(cor) == 4 else "RGB"
    im = Image.new(modo, tamanho, cor)
    im.save(caminho, format=fmt)
    return caminho


def _abrir_jpeg_valido(dados: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(dados))
    assert im.format == "JPEG"
    im.load()
    return im


def _pdf_minimo() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
        b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n"
        b"0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n"
        b"trailer<< /Size 4 /Root 1 0 R >>\nstartxref\n183\n%%EOF\n"
    )


@pytest.fixture
def mcp_ok(rico, cfg, inst, caso):
    _config(cfg, habilitado=True, allow_remote=True)
    _autorizar(caso)
    usuario(inst, "leitor", caso, "leitura")
    _, token = criar_token(inst, "leitor", "teste-img")
    return cfg, inst, caso, token


def _ctx(cfg, inst, token) -> Contexto:
    cfg = config_mod.get_config()
    u, t = usuario_do_token(inst, token)
    return Contexto(cfg, inst, u, t, "127.0.0.1")


def _auditoria(caso, acao: str) -> list[dict]:
    c = abrir_caso(caso)
    try:
        return [dict(r) for r in c.execute("SELECT * FROM auditoria WHERE acao = ? ORDER BY id", (acao,))]
    finally:
        c.close()


def _inserir_item(
    conn,
    fonte_id: int,
    conversa_id: int,
    tipo: str = "imagem",
    remetente: str = "5527999991111",
) -> int:
    cur = conn.execute(
        "INSERT INTO audios(fonte_id, conversa_id, nome, app, tipo, ts_utc, ts_epoch, remetente, sha256, path) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            fonte_id,
            conversa_id,
            f"item_{tipo}_{remetente}",
            "whatsapp",
            tipo,
            "2026-03-10T12:00:00Z",
            1773144000,
            remetente,
            f"sha_{tipo}_{remetente}",
            "midia/item",
        ),
    )
    return int(cur.lastrowid)


# ─── Fotos de perfil ─────────────────────────────────────────────────────────


def test_listar_e_ler_fotos_perfil(mcp_ok, tmp_path):
    cfg, inst, caso, tok = mcp_ok
    ctx = _ctx(cfg, inst, tok)
    f1 = _salvar_img(caso.pasta / "midia" / "fotos" / "a1.jpg", (160, 160), "JPEG", (10, 120, 200))
    f2 = _salvar_img(caso.pasta / "midia" / "fotos" / "a2.jpg", (240, 240), "JPEG", (200, 40, 40))

    c = abrir_caso(caso)
    fonte_id = c.execute("SELECT id FROM fontes ORDER BY id LIMIT 1").fetchone()[0]
    fonte_fora = c.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em, fora_em) VALUES (?,?,?,?,?)",
        ("ufdr", "fora", "/tmp/fora.ufdr", "2026-03-01T00:00:00Z", "2026-04-01T00:00:00Z"),
    ).lastrowid
    conv_id = c.execute("SELECT id FROM conversas ORDER BY id LIMIT 1").fetchone()[0]
    c.execute(
        "UPDATE conversas SET jid = '5527999991111@s.whatsapp.net', numero = '5527999991111' WHERE id = ?", (conv_id,)
    )
    sql_foto = (
        "INSERT INTO fotos_perfil("
        "fonte_id, app, chave, titular, sha256, modificado_em, estado_origem, arquivo_local, hash_ok"
        ") VALUES (?,?,?,?,?,?,?,?,?)"
    )
    id1 = c.execute(
        sql_foto,
        (fonte_id, "whatsapp", "5527999991111@s.whatsapp.net", 0, "abc1", "2026-03-01T10:00:00Z", "Intact", str(f1), 1),
    ).lastrowid
    c.execute(
        sql_foto,
        (
            fonte_fora,
            "whatsapp",
            "5527888882222@s.whatsapp.net",
            0,
            "abc2",
            "2026-03-02T10:00:00Z",
            "Intact",
            str(f2),
            1,
        ),
    )
    id3 = c.execute(
        sql_foto,
        (fonte_id, "whatsapp", "5527777773333@s.whatsapp.net", 1, "abc3", "2026-03-03T10:00:00Z", "Intact", str(f2), 1),
    ).lastrowid
    c.commit()
    c.close()

    # listagem geral ignora fonte fora_em
    res = fim.listar_fotos_perfil(ctx, caso.slug)
    assert res["total"] == 2
    assert res["por_chave"]["5527999991111@s.whatsapp.net"] == id1
    assert res["por_chave"]["5527999991111"] == id1
    assert "5527888882222@s.whatsapp.net" not in res["por_chave"]

    # filtro por conversa_id e por chaves (sem DDI)
    res_conv = fim.listar_fotos_perfil(ctx, caso.slug, conversa_id=conv_id)
    assert [f["foto_id"] for f in res_conv["fotos"]] == [id1]
    res_ch = fim.listar_fotos_perfil(ctx, caso.slug, chaves=["27777773333"])
    assert [f["foto_id"] for f in res_ch["fotos"]] == [id3]

    # leitura por foto_id e por chave
    saida1 = fim.ler_foto_perfil(ctx, caso.slug, foto_id=id1)
    assert saida1.mime == "image/jpeg"
    im1 = _abrir_jpeg_valido(saida1.dados)
    assert im1.size == (160, 160)
    assert saida1.meta["foto_id"] == id1
    assert saida1.meta["bytes_enviados"] == len(saida1.dados)

    saida_ch = fim.ler_foto_perfil(ctx, caso.slug, chave="5527777773333")
    assert saida_ch.meta["foto_id"] == id3
    assert saida_ch.meta["titular"] is True

    # fonte fora_em recusada
    with pytest.raises(ErroFerramenta, match="não encontrada"):
        fim.ler_foto_perfil(ctx, caso.slug, chave="5527888882222@s.whatsapp.net")

    # erros de argumento
    with pytest.raises(ErroFerramenta, match="exatamente um"):
        fim.ler_foto_perfil(ctx, caso.slug)
    with pytest.raises(ErroFerramenta, match="exatamente um"):
        fim.ler_foto_perfil(ctx, caso.slug, foto_id=id1, chave="5527999991111")

    # arquivo apagado em disco
    f1.unlink()
    with pytest.raises(ErroFerramenta, match="não encontrado"):
        fim.ler_foto_perfil(ctx, caso.slug, foto_id=id1)

    aud = _auditoria(caso, "mcp_ler_foto_perfil")
    assert len(aud) >= 2
    assert json.loads(aud[0]["detalhes"])["bytes_imagem"] == len(saida1.dados)


# ─── Imagens de anexos, zip, miniaturas e capas ──────────────────────────────


def test_ler_imagem_redimensiona_png_zip_e_valida_erros(mcp_ok, tmp_path):
    cfg, inst, caso, tok = mcp_ok
    ctx = _ctx(cfg, inst, tok)
    grande = _salvar_img(caso.pasta / "midia" / "grande.png", (2400, 1200), "PNG", (255, 0, 0, 128))
    lixo = caso.pasta / "midia" / "lixo.jpg"
    lixo.write_text("<html>não é imagem</html>", encoding="utf-8")

    # zip sintético ("stored") para testar anexos_io
    zip_path = caso.pasta / "midia" / "pacote.zip"
    buf = io.BytesIO()
    Image.new("RGB", (500, 300), (0, 180, 90)).save(buf, format="JPEG")
    jpg_bytes = buf.getvalue()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("fotos/dentro.jpg", jpg_bytes)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zi = zf.getinfo("fotos/dentro.jpg")
        with open(zip_path, "rb") as raw:
            raw.seek(zi.header_offset + 26)
            nome_len = int.from_bytes(raw.read(2), "little")
            extra_len = int.from_bytes(raw.read(2), "little")
            offset_dados = zi.header_offset + 30 + nome_len + extra_len

    c = abrir_caso(caso)
    fonte_id = c.execute("SELECT id FROM fontes ORDER BY id LIMIT 1").fetchone()[0]
    conv_id = c.execute("SELECT id FROM conversas ORDER BY id LIMIT 1").fetchone()[0]
    item_png = _inserir_item(conn=c, fonte_id=fonte_id, conversa_id=conv_id, tipo="imagem", remetente="111")
    anexo_png = c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, sha256, arquivo_local, hash_ok) VALUES (?,?,?,?,?,?,?,?)",
        (item_png, 0, "imagem", "grande.png", "image/png", "shpng", str(grande), 1),
    ).lastrowid

    # mesmo item ganha um anexo de texto (não visual): deve escolher o visual e listar outros_anexos
    c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, sha256) VALUES (?,?,?,?,?,?)",
        (item_png, 1, "texto", "nota.txt", "text/plain", "shtxt"),
    )

    # item com 2 anexos visuais -> exige anexo_id
    item_dup = _inserir_item(c, fonte_id, conv_id, tipo="imagem", remetente="222")
    c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, arquivo_local) VALUES (?,?,?,?,?,?)",
        (item_dup, 0, "imagem", "a.png", "image/png", str(grande)),
    )
    c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, arquivo_local) VALUES (?,?,?,?,?,?)",
        (item_dup, 1, "imagem", "b.png", "image/png", str(grande)),
    )

    # anexo dentro do zip
    cont_id = c.execute(
        "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho) VALUES (?,?,?)",
        (fonte_id, "pacote.zip", str(zip_path)),
    ).lastrowid
    item_zip = _inserir_item(c, fonte_id, conv_id, tipo="imagem", remetente="333")
    anexo_zip = c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, contentor_id, contentor_offset, contentor_tamanho) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (item_zip, 0, "imagem", "dentro.jpg", "image/jpeg", cont_id, offset_dados, len(jpg_bytes)),
    ).lastrowid

    # arquivo corrompido/não-imagem
    item_lixo = _inserir_item(c, fonte_id, conv_id, tipo="imagem", remetente="444")
    anexo_lixo = c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, arquivo_local) VALUES (?,?,?,?,?,?)",
        (item_lixo, 0, "imagem", "lixo.jpg", "image/jpeg", str(lixo)),
    ).lastrowid

    # PDF sem capa (sem pdftoppm ou teste condicional) e vídeo sem quadro
    item_vid = _inserir_item(c, fonte_id, conv_id, tipo="video", remetente="555")
    anexo_vid = c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, sha256) VALUES (?,?,?,?,?,?)",
        (item_vid, 0, "video", "clip.mp4", "video/mp4", "shvid"),
    ).lastrowid

    c.commit()
    c.close()

    # variante padrao reduz para <= 1280 px e achata RGBA sobre branco
    s_padrao = fim.ler_imagem(ctx, caso.slug, item_id=item_png)
    im = _abrir_jpeg_valido(s_padrao.dados)
    assert max(im.size) == 1280
    assert s_padrao.meta["dimensoes_originais"] == [2400, 1200]
    assert s_padrao.meta["dimensoes_enviadas"] == [1280, 640]
    assert s_padrao.meta["item"]["id"] == item_png
    assert len(s_padrao.meta["outros_anexos"]) == 1

    # variante alta mantém até 2048 px
    s_alta = fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_png, variante="alta")
    assert max(_abrir_jpeg_valido(s_alta.dados).size) == 2048

    # lado_max explícito
    s_lado = fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_png, lado_max=400)
    assert max(_abrir_jpeg_valido(s_lado.dados).size) == 400

    # leitura transparente de anexo em zip
    s_zip = fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_zip)
    assert _abrir_jpeg_valido(s_zip.dados).size == (500, 300)

    # múltiplos anexos visuais no item -> erro orientando passar anexo_id
    with pytest.raises(ErroFerramenta, match="anexo_id"):
        fim.ler_imagem(ctx, caso.slug, item_id=item_dup)

    # não-imagem disfarçada
    with pytest.raises(ErroFerramenta, match="não é uma imagem legível"):
        fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_lixo)

    # vídeo sem quadro exige miniatura ou listar_quadros_video
    with pytest.raises(ErroFerramenta, match="listar_quadros_video"):
        fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_vid)


def test_ler_imagem_capa_pdf(mcp_ok):
    cfg, inst, caso, tok = mcp_ok
    ctx = _ctx(cfg, inst, tok)
    pdf_path = caso.pasta / "midia" / "doc.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.write_bytes(_pdf_minimo())

    c = abrir_caso(caso)
    fonte_id = c.execute("SELECT id FROM fontes ORDER BY id LIMIT 1").fetchone()[0]
    conv_id = c.execute("SELECT id FROM conversas ORDER BY id LIMIT 1").fetchone()[0]
    item_pdf = _inserir_item(c, fonte_id, conv_id, tipo="documento", remetente="666")
    anexo_pdf = c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, sha256, arquivo_local) VALUES (?,?,?,?,?,?,?)",
        (item_pdf, 0, "documento", "doc.pdf", "application/pdf", "shpdf123", str(pdf_path)),
    ).lastrowid
    c.commit()
    c.close()

    import shutil

    if shutil.which("pdftoppm") is None:
        pytest.skip("pdftoppm não disponível")

    s_capa = fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_pdf, variante="capa")
    assert s_capa.meta["variante_efetiva"] == "capa"
    assert _abrir_jpeg_valido(s_capa.dados).width <= 320


# ─── Quadros de vídeo e path traversal ───────────────────────────────────────


def test_listar_quadros_video_ler_quadro_e_bloquear_traversal(mcp_ok, tmp_path):
    cfg, inst, caso, tok = mcp_ok
    ctx = _ctx(cfg, inst, tok)

    rel_ok = "midia/quadros/ab/abcdef0123456789/q_001.jpg"
    _salvar_img(caso.pasta / rel_ok, (640, 360), "JPEG", (40, 90, 200))
    fora = _salvar_img(tmp_path / "segredo_fora.jpg", (100, 100), "JPEG", (255, 0, 0))

    dados_video = {
        "video": True,
        "quadros": [
            {
                "tempo": 1.5,
                "arquivo": rel_ok,
                "sha256": "shaq0",
                "nitidez": 91.2,
                "ocr": "R$ 500,00",
                "descricao": "Pessoa segurando nota",
            },
            {
                "tempo": 5.0,
                "arquivo": "../../../etc/passwd",
                "sha256": "shaq1",
                "nitidez": 10.0,
            },
            {
                "tempo": 9.0,
                "arquivo": str(fora),
                "sha256": "shaq2",
                "nitidez": 12.0,
            },
        ],
    }

    c = abrir_caso(caso)
    fonte_id = c.execute("SELECT id FROM fontes ORDER BY id LIMIT 1").fetchone()[0]
    conv_id = c.execute("SELECT id FROM conversas ORDER BY id LIMIT 1").fetchone()[0]
    item_vid = _inserir_item(c, fonte_id, conv_id, tipo="video", remetente="777")
    anexo_vid = c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, sha256) VALUES (?,?,?,?,?,?)",
        (item_vid, 0, "video", "prova.mp4", "video/mp4", "shvideo"),
    ).lastrowid
    c.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, dados, em_uso, criado_em) VALUES (?,?,?,?,?,?,?)",
        (anexo_vid, "descricao", "modelo-v1", "ok", json.dumps(dados_video), 1, "2026-03-11T10:00:00Z"),
    )
    c.commit()
    c.close()

    # sem incluir_sugestoes: OCR vem, descricao da IA não vem
    lq = fim.listar_quadros_video(ctx, caso.slug, item_id=item_vid)
    assert lq["total_quadros"] == 3
    assert lq["quadros"][0]["disponivel"] is True
    assert lq["quadros"][0]["ocr"] == "R$ 500,00"
    assert "descricao" not in lq["quadros"][0]
    # tentativas de path traversal aparecem indisponíveis
    assert lq["quadros"][1]["disponivel"] is False
    assert lq["quadros"][2]["disponivel"] is False

    # com incluir_sugestoes=True: descricao da IA vem rotulada
    lq_ia = fim.listar_quadros_video(ctx, caso.slug, anexo_id=anexo_vid, incluir_sugestoes=True)
    assert lq_ia["quadros"][0]["descricao"] == "Pessoa segurando nota"
    assert "aviso_ia" in lq_ia

    # leitura do quadro válido
    sq = fim.ler_imagem(ctx, caso.slug, item_id=item_vid, quadro=0)
    assert _abrir_jpeg_valido(sq.dados).size == (640, 360)
    assert sq.meta["quadro"]["indice"] == 0
    assert sq.meta["quadro"]["ocr"] == "R$ 500,00"

    # bloqueio de path traversal (relativo com .. e absoluto fora de midia/quadros)
    with pytest.raises(ErroFerramenta, match="não encontrado"):
        fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_vid, quadro=1)
    with pytest.raises(ErroFerramenta, match="não encontrado"):
        fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_vid, quadro=2)

    # índice fora da faixa
    with pytest.raises(ErroFerramenta, match="Quadro inválido"):
        fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_vid, quadro=-1)
    with pytest.raises(ErroFerramenta, match="Quadro inválido"):
        fim.ler_imagem(ctx, caso.slug, anexo_id=anexo_vid, quadro=99)


# ─── Segurança, barreira e protocolo HTTP /mcp ───────────────────────────────


def test_barreira_caso_sem_autorizacao_recusa_imagens(rico, cfg, inst, caso):
    _config(cfg, habilitado=True, allow_remote=True)
    _autorizar(caso, None)
    usuario(inst, "leitor", caso, "leitura")
    _, tok = criar_token(inst, "leitor", "t")
    ctx = _ctx(cfg, inst, tok)

    with pytest.raises(Recusa, match="autorização"):
        fim.listar_fotos_perfil(ctx, caso.slug)
    with pytest.raises(Recusa, match="autorização"):
        fim.ler_foto_perfil(ctx, caso.slug, foto_id=1)
    with pytest.raises(Recusa, match="autorização"):
        fim.listar_quadros_video(ctx, caso.slug, item_id=1)
    with pytest.raises(Recusa, match="autorização"):
        fim.ler_imagem(ctx, caso.slug, item_id=1)

    assert len(_auditoria(caso, "mcp_recusado")) == 4


def test_protocolo_http_mcp_retorna_image_content_sem_structured_content(mcp_ok):
    from kinsight.api.app import create_app

    _cfg, _inst, caso, tok = mcp_ok
    foto = _salvar_img(caso.pasta / "midia" / "fotos" / "http_avatar.jpg", (128, 128), "JPEG", (10, 200, 100))
    c = abrir_caso(caso)
    fonte_id = c.execute("SELECT id FROM fontes ORDER BY id LIMIT 1").fetchone()[0]
    conv_id = c.execute("SELECT id FROM conversas ORDER BY id LIMIT 1").fetchone()[0]
    fid = c.execute(
        "INSERT INTO fotos_perfil("
        "fonte_id, app, chave, titular, sha256, modificado_em, estado_origem, arquivo_local, hash_ok"
        ") VALUES (?,?,?,?,?,?,?,?,?)",
        (
            fonte_id,
            "whatsapp",
            "5527999001122@s.whatsapp.net",
            0,
            "shhttp",
            "2026-03-01T10:00:00Z",
            "Intact",
            str(foto),
            1,
        ),
    ).lastrowid
    item_id = _inserir_item(c, fonte_id, conv_id, tipo="imagem", remetente="5527999001122")
    c.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, sha256, arquivo_local, hash_ok) VALUES (?,?,?,?,?,?,?,?)",
        (item_id, 0, "imagem", "http_foto.jpg", "image/jpeg", "shhttpimg", str(foto), 1),
    )
    c.commit()
    c.close()

    hdr = {**ACC, "Authorization": f"Bearer {tok}"}
    with TestClient(create_app()) as client:
        # tools/list
        r = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=hdr)
        assert r.status_code == 200
        tools = {t["name"]: t for t in r.json()["result"]["tools"]}
        for nome in ("listar_fotos_perfil", "ler_foto_perfil", "listar_quadros_video", "ler_imagem"):
            assert nome in tools
        assert tools["ler_foto_perfil"].get("outputSchema") is None
        assert tools["ler_imagem"].get("outputSchema") is None

        # tools/call ler_foto_perfil
        r2 = client.post(
            "/mcp/",
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "ler_foto_perfil", "arguments": {"caso": caso.slug, "foto_id": fid}},
            },
            headers=hdr,
        )
        assert r2.status_code == 200
        res2 = r2.json()["result"]
        assert not res2.get("isError")
        assert "structuredContent" not in res2
        assert len(res2["content"]) == 2
        assert res2["content"][0]["type"] == "text"
        meta2 = json.loads(res2["content"][0]["text"])
        assert meta2["aviso"] == AVISO_ESPERADO
        assert res2["content"][1]["type"] == "image"
        assert res2["content"][1]["mimeType"] == "image/jpeg"
        assert _abrir_jpeg_valido(base64.b64decode(res2["content"][1]["data"])).size == (128, 128)

        # tools/call ler_imagem
        r3 = client.post(
            "/mcp/",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "ler_imagem", "arguments": {"caso": caso.slug, "item_id": item_id}},
            },
            headers=hdr,
        )
        assert r3.status_code == 200
        res3 = r3.json()["result"]
        assert not res3.get("isError")
        assert "structuredContent" not in res3
        assert len(res3["content"]) == 2
        assert res3["content"][1]["type"] == "image"
        assert _abrir_jpeg_valido(base64.b64decode(res3["content"][1]["data"])).size == (128, 128)

        # sem Bearer -> 401
        r4 = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 4, "method": "tools/list"}, headers=ACC)
        assert r4.status_code == 401


def test_listar_fotos_perfil_respeita_o_teto_de_texto(mcp_ok):
    cfg, inst, caso, tok = mcp_ok
    _config(cfg, habilitado=True, allow_remote=True, max_caracteres=2000)
    ctx = _ctx(cfg, inst, tok)
    foto = _salvar_img(caso.pasta / "midia" / "fotos" / "a.jpg", (80, 80))
    c = abrir_caso(caso)
    fonte_id = c.execute("SELECT id FROM fontes ORDER BY id LIMIT 1").fetchone()[0]
    ids = [
        c.execute(
            "INSERT INTO fotos_perfil(fonte_id, app, chave, titular, sha256, estado_origem, arquivo_local, hash_ok) "
            "VALUES (?, 'whatsapp', ?, 0, ?, 'Intact', ?, 1)",
            (fonte_id, f"55279999900{n:02d}@s.whatsapp.net", f"sha{n}", str(foto)),
        ).lastrowid
        for n in range(30)
    ]
    c.commit()
    c.close()

    vistas: list[int] = []
    off = 0
    while off is not None:
        res = fim.listar_fotos_perfil(ctx, caso.slug, offset=off)
        assert res["total"] == 30 and 0 < len(res["fotos"]) < 30
        pagina = [f["foto_id"] for f in res["fotos"]]
        assert set(res["por_chave"].values()) == set(pagina)
        vistas += pagina
        off = res["proximo_offset"]
    assert sorted(vistas) == ids
