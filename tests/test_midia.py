"""Texto das mídias (Etapa 3 do UFDR): OCR, PDF, fala de vídeo e descrição por IA — arquivos SINTÉTICOS
gerados no próprio teste (PDF escrito à mão, imagens pelo poppler, vídeos pelo ffmpeg)."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from kinsight import midia, tarefas
from kinsight.casos import abrir_caso
from kinsight.config import PerfilLLM
from kinsight.llm.provedores import Provedor, Resposta, _com_imagens
from kinsight.midia import dicionario, motores
from kinsight.query import BASE_FROM, Filtros
from kinsight.tarefas.base import Contexto
from kinsight.tarefas.operacoes.senhas import AcharSenha, ParamsAcharSenha, ParamsSenhaFatura, SenhaFatura
from kinsight.transcricao import Resultado

pytestmark = pytest.mark.skipif(
    not all(shutil.which(p) for p in ("tesseract", "ffmpeg", "ffprobe", "pdftotext", "pdftoppm")),
    reason="precisa de tesseract, ffmpeg e poppler",
)


def _requer_portugues():
    if "por" not in motores.idiomas_tesseract():
        pytest.skip("tesseract sem o idioma português")


# ─── Arquivos sintéticos ─────────────────────────────────────────────────────


def _pdf(objetos: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for i, o in enumerate(objetos, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _stream(dados: bytes, extra: str = "") -> bytes:
    return f"<< {extra} /Length {len(dados)} >>\nstream\n".encode() + dados + b"\nendstream"


def pdf_texto(linhas: list[str]) -> bytes:
    corpo = "BT /F1 40 Tf 60 700 Td " + " 0 -60 Td ".join(f"({t}) Tj" for t in linhas) + " ET"
    return _pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> "
            b"/Contents 4 0 R >>",
            _stream(corpo.encode()),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ]
    )


def pdf_escaneado(jpeg: bytes, largura: int, altura: int) -> bytes:
    """PDF só com a imagem da página (como um documento escaneado)."""
    w, h = largura * 72 // 200, altura * 72 // 200
    return _pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Resources << /XObject << /Im1 5 0 R >> >> "
            f"/Contents 4 0 R >>".encode(),
            _stream(f"q {w} 0 0 {h} 0 0 cm /Im1 Do Q".encode()),
            _stream(
                jpeg,
                f"/Type /XObject /Subtype /Image /Width {largura} /Height {altura} "
                "/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
            ),
        ]
    )


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def arquivos(tmp_path_factory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("midia")
    a: dict[str, Path] = {}
    a["pdf"] = d / "doc.pdf"
    a["pdf"].write_bytes(pdf_texto(["COMPROVANTE PIX", "VALOR 1234 REAIS"]))
    subprocess.run(
        ["pdftoppm", "-r", "200", "-gray", "-jpeg", "-singlefile", str(a["pdf"]), str(d / "pag")], check=True
    )
    a["jpeg"] = d / "pag.jpg"
    s = motores.sondar(str(a["jpeg"]))
    a["escaneado"] = d / "escaneado.pdf"
    a["escaneado"].write_bytes(pdf_escaneado(a["jpeg"].read_bytes(), s.largura, s.altura))
    a["copia"] = d / "copia.jpg"
    shutil.copy(a["jpeg"], a["copia"])
    a["miniatura"] = d / "mini.jpg"
    _ffmpeg("-f", "lavfi", "-i", "color=c=gray:s=40x72", "-frames:v", "1", str(a["miniatura"]))
    a["video"] = d / "video.mp4"
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=c=blue:s=320x240:d=2",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=2",
        "-shortest",
        "-c:v",
        "mpeg4",
        "-c:a",
        "aac",
        str(a["video"]),
    )
    a["mudo"] = d / "mudo.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=c=red:s=320x240:d=2", "-c:v", "mpeg4", str(a["mudo"]))
    return a


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _anexo(conn, audio_id: int, seq: int, tipo: str, arquivo: Path | None, nome: str = "x") -> int:
    return conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, sha256, arquivo_local) VALUES (?,?,?,?,?,?)",
        (
            audio_id,
            seq,
            tipo,
            nome,
            _sha(arquivo) if arquivo and arquivo.exists() else None,
            str(arquivo) if arquivo else None,
        ),
    ).lastrowid


def _ext(conn, anexo_id: int, tipo: str) -> dict | None:
    r = conn.execute(
        "SELECT * FROM extracoes WHERE anexo_id = ? AND tipo = ? AND em_uso = 1", (anexo_id, tipo)
    ).fetchone()
    return dict(r) if r else None


def _com_midia(conn) -> set[int]:
    where, p = Filtros(com_midia=True).sql("America/Sao_Paulo")
    return {r[0] for r in conn.execute(f"SELECT a.id {BASE_FROM} WHERE {where}", p)}


class TranscritorFalso:
    versao = "whisper:teste"

    def __init__(self):
        self.chamadas = 0
        self.parametros = {"modelo": "teste"}

    def transcrever(self, caminho: str) -> Resultado:
        self.chamadas += 1
        return Resultado(
            "olá, fala do vídeo", [{"inicio": 0, "fim": 2, "texto": "olá, fala do vídeo"}], "pt", 0.99, 0.8, None, 0.1
        )


class _Perfil:
    tipo, modelo, temperature, base_url = "ollama", "visao:teste", 0.2, "http://127.0.0.1:11434"


class VisaoFalsa:
    nome, perfil, remoto = "falso", _Perfil(), False

    def __init__(self):
        self.mensagens: list = []

    def gerar(self, mensagens, schema, nome_schema="saida", **_) -> Resposta:
        self.mensagens.append(mensagens)
        d = {
            "descricao": "Captura de tela de um comprovante.",
            "tipo_imagem": "comprovante",
            "texto_visivel": "COMPROVANTE",
            "itens": [{"categoria": "comprovante_financeiro", "detalhe": "valor"}],
        }
        return Resposta(texto="", dados=d, tokens_entrada=10, tokens_saida=5)


# ─── Motores ─────────────────────────────────────────────────────────────────


def test_sondagem_pelo_conteudo(arquivos):
    assert motores.sondar(str(arquivos["pdf"])).tipo == "pdf"
    img = motores.sondar(str(arquivos["jpeg"]))
    assert img.tipo == "imagem" and not img.miniatura and img.largura > 1000
    assert motores.sondar(str(arquivos["miniatura"])).miniatura
    v = motores.sondar(str(arquivos["video"]))
    assert v.tipo == "video" and v.tem_audio and v.duracao > 1
    assert motores.sondar(str(arquivos["mudo"])).tem_audio is False
    # PNG truncado: o ffprobe 8 (Ubuntu 26) dá 0×0; sem dimensões não é miniatura (fica ilegível no OCR).
    assert not motores.Sonda("imagem", 0, 0).miniatura and not motores.Sonda("imagem").miniatura
    assert motores.Sonda("imagem", 150, 100).miniatura


def test_ocr_e_pdf(arquivos):
    _requer_portugues()
    idi = motores.idiomas_ocr()
    lido = motores.ocr(str(arquivos["jpeg"]), motores.sondar(str(arquivos["jpeg"])), idi)
    assert "COMPROVANTE" in lido.texto and "1234" in lido.texto and lido.confianca > 0.6
    pdf = motores.texto_pdf(str(arquivos["pdf"]), idi)
    assert "COMPROVANTE PIX" in pdf.texto and "paginas_ocr" not in pdf.dados
    esc = motores.texto_pdf(str(arquivos["escaneado"]), idi)
    assert "COMPROVANTE" in esc.texto and esc.dados["paginas_ocr"] == [1]


# ─── Extração no caso ────────────────────────────────────────────────────────


def test_textos_gravados_herdados_e_buscaveis(banco, arquivos, tmp_path):
    _requer_portugues()
    c = banco
    img = _anexo(c, 1, 1, "imagem", arquivos["jpeg"])
    copia = _anexo(c, 2, 1, "imagem", arquivos["copia"])  # mesmo conteúdo: herda
    mini = _anexo(c, 3, 1, "imagem", arquivos["miniatura"])
    doc = _anexo(c, 4, 1, "documento", arquivos["pdf"])
    esc = _anexo(c, 5, 1, "documento", arquivos["escaneado"])
    prev = _anexo(c, 6, 1, "documento", arquivos["miniatura"])  # "PDF" que é só a miniatura
    sem = _anexo(c, 7, 1, "imagem", None)
    fig = _anexo(c, 8, 1, "figurinha", arquivos["jpeg"])
    c.commit()

    r = midia.resumo(c)
    assert r["imagem"]["anexos"] == 4 and r["imagem"]["com_arquivo"] == 3 and r["documento"]["pendentes"] == 3

    st = midia.extrair_textos(c, midia.selecionar(c), workers=2)
    assert (st.herdados, st.miniaturas, st.sem_arquivo, st.falhas) == (1, 2, 1, 0)
    e = _ext(c, img, "ocr")
    assert e["status"] == "ok" and "COMPROVANTE" in e["texto"] and e["versao"].startswith("tesseract:")
    assert e["arquivo_sha256"] == _sha(arquivos["jpeg"])
    h = _ext(c, copia, "ocr")
    assert h["herdado_de"] == img and h["texto"] == e["texto"]
    assert _ext(c, mini, "ocr")["status"] == "miniatura"
    assert _ext(c, doc, "documento")["versao"].startswith("pdftotext:")
    assert "paginas_ocr" in _ext(c, esc, "documento")["dados"]
    assert _ext(c, prev, "documento")["status"] == "miniatura"
    assert _ext(c, sem, "ocr") is None and _ext(c, fig, "ocr") is None

    assert _com_midia(c) == {1, 2, 4, 5}
    from kinsight.export import texto_conversa

    c.execute("UPDATE audios SET tipo = 'imagem' WHERE id = 1")  # item de imagem, como no UFDR
    conv = c.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]
    txt, _ = texto_conversa(c, conv)
    assert "Texto na imagem (tesseract" in txt and "COMPROVANTE" in txt
    fts = c.execute("SELECT rowid FROM audios_fts WHERE audios_fts MATCH 'comprovante'").fetchall()
    assert {r[0] for r in fts} == {1, 2, 4, 5}

    # Rodar de novo não refaz nada; "refazer" refaz.
    assert midia.extrair_textos(c, midia.selecionar(c)).processados == 0
    assert midia.extrair_textos(c, midia.selecionar(c, ["documento"]), refazer=True).processados == 2


def test_fala_dos_videos(banco, arquivos):
    _requer_portugues()
    c = banco
    v1 = _anexo(c, 1, 1, "video", arquivos["video"])
    v2 = _anexo(c, 2, 1, "video", arquivos["video"])  # repetido
    mudo = _anexo(c, 3, 1, "video", arquivos["mudo"])
    mini = _anexo(c, 4, 1, "video", arquivos["miniatura"])  # só a miniatura JPEG do vídeo
    quadro = _anexo(c, 5, 1, "video", arquivos["jpeg"])  # quadro único legível → OCR
    c.commit()
    tr = TranscritorFalso()
    st = midia.extrair_falas(c, tr, midia.videos_pendentes(c, midia.selecionar(c, ["video"])))
    assert tr.chamadas == 1 and st.herdados == 1
    f = _ext(c, v1, "fala")
    assert f["status"] == "ok" and f["texto"] == "olá, fala do vídeo" and f["versao"] == "whisper:teste"
    assert _ext(c, v2, "fala")["herdado_de"] == v1
    assert _ext(c, mudo, "fala")["status"] == "vazia"
    assert _ext(c, mini, "fala")["status"] == "miniatura"
    assert "COMPROVANTE" in _ext(c, quadro, "ocr")["texto"]
    assert c.execute("SELECT midia FROM audios WHERE id = 1").fetchone()[0] == "olá, fala do vídeo"


def test_descricao_por_visao(banco, arquivos):
    c = banco
    img = _anexo(c, 1, 1, "imagem", arquivos["jpeg"])
    mini = _anexo(c, 2, 1, "imagem", arquivos["miniatura"])
    c.commit()
    prov = VisaoFalsa()
    st = midia.descrever(c, prov, midia.selecionar(c, ["imagem"]), info_modelo={"modelo": "visao:teste"})
    assert st.com_texto == 1 and len(prov.mensagens) == 1
    assert prov.mensagens[0][1]["images"]  # a imagem vai junto, em base64
    d = _ext(c, img, "descricao")
    assert d["versao"] == "ollama:visao:teste" and "comprovante financeiro: valor" in d["texto"]
    assert _ext(c, mini, "descricao") is None  # miniatura não vai para o modelo
    assert "Captura de tela" in c.execute("SELECT midia FROM audios WHERE id = 1").fetchone()[0]


class VisaoQuebrada(VisaoFalsa):
    def gerar(self, mensagens, schema, nome_schema="saida", **_) -> Resposta:
        raise RuntimeError("O modelo não devolveu JSON válido")


def test_arquivo_corrompido_fica_ilegivel_e_a_central_nao_conta(banco, arquivos, tmp_path):
    """PNG truncado (recorte parcial de outro arquivo): nenhum motor lê, fica ``ilegivel`` e não é tentado de novo.
    Miniatura acima de 12 KB e o corrompido saem da descrição na Central; falha da IA aparece à parte."""
    from kinsight import processamento

    _requer_portugues()
    c = banco
    inteiro = tmp_path / "inteiro.png"
    _ffmpeg("-f", "lavfi", "-i", "testsrc=s=512x512", "-frames:v", "1", str(inteiro))
    truncado = tmp_path / "truncado.png"
    truncado.write_bytes(inteiro.read_bytes()[: inteiro.stat().st_size // 2])
    ruim = _anexo(c, 1, 1, "imagem", truncado)
    mini = _anexo(c, 2, 1, "imagem", arquivos["miniatura"])
    img = _anexo(c, 3, 1, "imagem", arquivos["jpeg"])
    c.execute("UPDATE anexos SET tamanho = 50000")  # a Central só manda à visão o que passa de 12 KB
    c.commit()

    st = midia.extrair_textos(c, midia.selecionar(c), workers=1)
    assert (st.ilegiveis, st.miniaturas, st.falhas) == (1, 1, 0)
    assert _ext(c, ruim, "ocr")["status"] == "ilegivel"
    assert midia.extrair_textos(c, midia.selecionar(c)).ilegiveis == 0  # não tenta de novo

    def central() -> dict:
        return processamento._midia(c, None, processamento._fontes_dos_itens(c))(None)

    st = midia.descrever(c, VisaoQuebrada(), midia.selecionar(c, ["imagem"]))
    assert st.falhas == 1 and _ext(c, img, "descricao")["status"] == "erro"
    s = central()
    assert all(s[e]["pendentes"] == 0 for e in ("texto_imagens", "texto_documentos", "fala_videos"))
    assert s["descricao"]["ids"] == [3] and s["descricao"]["falhas"] == 1  # a falha segue pendente (refeita)
    assert ruim not in s["descricao"]["anexos"] and mini not in s["descricao"]["anexos"]

    # Descrita à mão pelo analista: sai dos pendentes e das falhas e não vai de novo ao modelo.
    midia.corrigir(c, img, "descricao", "Foto de um comprovante, descrita pelo analista.", "ana")
    s = central()
    assert (s["descricao"]["pendentes"], s["descricao"]["falhas"], s["descricao"]["feitos"]) == (0, 0, 1)
    prov = VisaoFalsa()
    assert midia.descrever(c, prov, midia.selecionar(c, ["imagem"])).com_texto == 0 and not prov.mensagens

    # "Refazer" chama o modelo de novo, mas a versão do analista segue em uso.
    st = midia.descrever(c, prov, midia.selecionar(c, ["imagem"]), refazer=True)
    assert st.com_texto == 1 and _ext(c, img, "descricao")["versao"] == midia.VERSAO_ANALISTA


def test_visao_ollama_so_local_e_api_com_autorizacao():
    remoto = VisaoFalsa()
    remoto.remoto = True
    with pytest.raises(ValueError, match="fora"):
        midia.verificar_visao(remoto)
    # Azure / compatível com a OpenAI: as imagens saem com allow_remote e a autorização do caso, como o texto.
    azure = Provedor("azure", PerfilLLM(tipo="azure", base_url="https://r.cognitiveservices.azure.com", modelo="dep"))
    with pytest.raises(ValueError, match="allow_remote"):
        midia.verificar_visao(azure, "Ofício 1/2026")
    azure.perfil.allow_remote = True
    with pytest.raises(ValueError, match="autorização"):
        midia.verificar_visao(azure, None)
    assert midia.verificar_visao(azure, "Ofício 1/2026")["provedor"] == "azure"
    assert midia.versao_visao(azure) == "azure:dep"


def test_imagens_no_formato_da_api_da_openai():
    m = _com_imagens({"role": "user", "content": "Descreva.", "images": ["QUJD", "REVG"]})
    assert m == {
        "role": "user",
        "content": [
            {"type": "text", "text": "Descreva."},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,REVG"}},
        ],
    }
    texto = {"role": "system", "content": "só texto"}
    assert _com_imagens(texto) is texto


def test_correcao_do_analista_prevalece(banco, arquivos):
    _requer_portugues()
    c = banco
    img = _anexo(c, 1, 1, "imagem", arquivos["jpeg"])
    c.commit()
    midia.extrair_textos(c, midia.selecionar(c))
    motor = _ext(c, img, "ocr")["versao"]
    midia.corrigir(c, img, "ocr", "texto revisado pelo analista", "ana")
    assert _ext(c, img, "ocr")["versao"] == midia.VERSAO_ANALISTA
    assert c.execute("SELECT midia FROM audios WHERE id = 1").fetchone()[0] == "texto revisado pelo analista"
    midia.extrair_textos(c, midia.selecionar(c), refazer=True)  # o motor refaz, mas não toma o lugar
    assert _ext(c, img, "ocr")["versao"] == midia.VERSAO_ANALISTA
    assert len(midia.extracoes_de(c, [img], todas=True)[img]) == 2
    midia.usar_versao(c, img, "ocr", motor)
    assert "COMPROVANTE" in c.execute("SELECT midia FROM audios WHERE id = 1").fetchone()[0]


# ─── API e operação ──────────────────────────────────────────────────────────


def test_api_extracoes(api, rico, arquivos):
    _requer_portugues()
    c = rico
    img = _anexo(c, 1, 1, "imagem", arquivos["jpeg"])
    c.commit()
    midia.extrair_textos(c, midia.selecionar(c))
    item = api.get("/api/audios/1").json()
    ext = item["anexos"][0]["extracoes"]
    assert item["tem_midia"] and ext[0]["tipo"] == "ocr" and "texto_bruto" not in (ext[0]["dados"] or {})
    assert [i["id"] for i in api.get("/api/audios", params={"com_midia": "true"}).json()["itens"]] == [1]
    assert api.get("/api/audios", params={"q": "comprovante"}).json()["total"] == 1
    r = api.put(f"/api/anexos/{img}/extracoes/ocr", json={"texto": "corrigido"})
    assert r.status_code == 200
    todas = api.get(f"/api/anexos/{img}/extracoes").json()["extracoes"]
    assert [e["versao"] for e in todas if e["em_uso"]] == ["analista"] and len(todas) == 2
    assert c.execute("SELECT count(*) FROM auditoria WHERE acao = 'corrigir_extracao'").fetchone()[0] == 1
    motor = next(e["versao"] for e in todas if e["versao"] != "analista")
    assert api.post(f"/api/anexos/{img}/extracoes/ocr/usar", json={"versao": motor}).status_code == 200
    assert api.post(f"/api/anexos/{img}/extracoes/ocr/usar", json={"versao": "nada"}).status_code == 404
    s = api.get("/api/anexos/situacao").json()
    assert s["extracoes"]["ocr"]["ok"] == 1 and s["anexos"]["imagem"] == 1


def test_operacao_extrair_midia(cfg, inst, caso, banco, arquivos):
    _requer_portugues()
    _anexo(banco, 1, 1, "imagem", arquivos["jpeg"])
    _anexo(banco, 2, 1, "documento", arquivos["pdf"])
    banco.commit()
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "extrair_midia", {"videos": False}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["imagens e documentos"]["com_texto"] == 2
    conn = abrir_caso(caso)
    try:
        assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'extrair_midia'").fetchone()[0] == 1
        with pytest.raises(ValueError, match="ao menos um"):
            tarefas.criar(
                inst,
                caso,
                conn,
                "extrair_midia",
                {"imagens": False, "documentos": False, "videos": False},
                usuario="teste",
                origem="cli",
            )
    finally:
        conn.close()


def test_operacao_aplicar_senha(cfg, inst, caso, banco, arquivos, tmp_path_factory):
    """Senha manual (em massa, sem ``anexo_id``): catálogo, texto lido na mesma rodada e o caso da senha errada."""
    pikepdf = pytest.importorskip("pikepdf")
    _requer_portugues()
    d = tmp_path_factory.mktemp("senha_manual")
    protegido = d / "protegido.pdf"
    with pikepdf.open(arquivos["pdf"]) as p:
        p.save(protegido, encryption=pikepdf.Encryption(owner="dono", user="1234"))
    _anexo(banco, 1, 1, "documento", protegido, "fatura.pdf")
    banco.commit()

    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "extrair_midia", {"videos": False}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["imagens e documentos"]["protegidas"] == 1

    conn = abrir_caso(caso)
    try:
        op = tarefas.operacao("aplicar_senha")
        previa = op.prever(op.Params(senhas=["errada"]), conn, None)
        assert previa == {"protegidos": 1}
        t = tarefas.criar(
            inst, caso, conn, "aplicar_senha", {"senhas": ["outra-errada"]}, usuario="teste", origem="cli"
        )
    finally:
        conn.close()
    # A senha é segredo (tarefas/base.py): nunca em texto puro em instancia.tarefas, só na memória do processo.
    gravado = inst.execute("SELECT parametros FROM tarefas WHERE id = ?", (t["id"],)).fetchone()[0]
    assert "outra-errada" not in gravado
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"] == {"testados": 1, "abertos": 0, "sem_sucesso": 1}

    conn = abrir_caso(caso)
    try:
        from kinsight.midia import protecao
        from kinsight.midia.arquivos import chave_do_arquivo

        chave = chave_do_arquivo(_sha(protegido), 1)
        assert protecao.consultar(conn, chave)["estado"] == "sem_sucesso"
        t = tarefas.criar(inst, caso, conn, "aplicar_senha", {"senhas": ["1234"]}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"] == {"testados": 1, "abertos": 1, "sem_sucesso": 0}

    conn = abrir_caso(caso)
    try:
        assert protecao.consultar(conn, chave)["estado"] == "aberto"
        ext = conn.execute("SELECT status, texto FROM extracoes WHERE anexo_id = 1 AND em_uso = 1").fetchone()
        assert ext["status"] == "ok" and "COMPROVANTE PIX" in ext["texto"]
    finally:
        conn.close()


def test_operacao_aplicar_senha_um_item(cfg, inst, caso, banco, arquivos, tmp_path_factory):
    """Senha manual só num item (``anexo_id``): não mexe nos outros protegidos do caso."""
    pikepdf = pytest.importorskip("pikepdf")
    _requer_portugues()
    d = tmp_path_factory.mktemp("senha_manual_item")
    a, b = d / "a.pdf", d / "b.pdf"
    with pikepdf.open(arquivos["pdf"]) as p:
        p.save(a, encryption=pikepdf.Encryption(owner="dono", user="1234"))
        p.save(b, encryption=pikepdf.Encryption(owner="dono", user="5678"))
    anexo_a = _anexo(banco, 1, 1, "documento", a, "a.pdf")
    anexo_b = _anexo(banco, 2, 1, "documento", b, "b.pdf")
    banco.commit()

    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "extrair_midia", {"videos": False}, usuario="teste", origem="cli")
    finally:
        conn.close()
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"

    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst, caso, conn, "aplicar_senha", {"anexo_id": anexo_a, "senhas": ["1234"]}, usuario="teste", origem="cli"
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"] == {"testados": 1, "abertos": 1, "sem_sucesso": 0}

    conn = abrir_caso(caso)
    try:
        status = {
            r["anexo_id"]: r["status"] for r in conn.execute("SELECT anexo_id, status FROM extracoes WHERE em_uso = 1")
        }
        assert status[anexo_a] == "ok" and status[anexo_b] == "protegido"  # b não foi tocado
    finally:
        conn.close()


def test_operacao_achar_senha(cfg, inst, caso, banco, arquivos, tmp_path_factory):
    """Tentar por dicionário: sem a pasta configurada falha cedo; com a senha certa numa das listas, acha,
    registra no catálogo e lê o texto; esgotando o prazo sem achar, conta como "expirado", não "sem_sucesso"."""
    pikepdf = pytest.importorskip("pikepdf")
    _requer_portugues()
    d = tmp_path_factory.mktemp("dicionario")
    protegido = d / "protegido.pdf"
    with pikepdf.open(arquivos["pdf"]) as p:
        p.save(protegido, encryption=pikepdf.Encryption(owner="dono", user="1234"))
    _anexo(banco, 1, 1, "documento", protegido, "fatura.pdf")
    banco.commit()

    conn = abrir_caso(caso)
    try:
        t0 = tarefas.criar(inst, caso, conn, "extrair_midia", {"videos": False}, usuario="teste", origem="cli")
        tarefas.executar(cfg, t0["id"])
        with pytest.raises(ValueError, match="não configurada"):
            AcharSenha().executar(Contexto(cfg, caso, conn, None, inst, 0, "teste"), ParamsAcharSenha())
    finally:
        conn.close()

    lista = d / "lista.txt"
    lista.write_text("errada1\nerrada2\n1234\nerrada3\n", encoding="utf-8")
    cfg.dicionarios.pasta = d
    cfg.dicionarios.padrao = ["lista.txt"]

    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "achar_senha", {"minutos": 1}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    r = fim["resultado"]
    assert r["testados"] == 1 and r["abertos"] == 1 and r["sem_sucesso"] == 0 and r["expirados"] == 0
    assert r["tentativas"] >= 3

    conn = abrir_caso(caso)
    try:
        from kinsight.midia import protecao
        from kinsight.midia.arquivos import chave_do_arquivo

        chave = chave_do_arquivo(_sha(protegido), 1)
        assert protecao.consultar(conn, chave)["estado"] == "aberto"
        ext = conn.execute("SELECT status, texto FROM extracoes WHERE anexo_id = 1 AND em_uso = 1").fetchone()
        assert ext["status"] == "ok" and "COMPROVANTE PIX" in ext["texto"]
    finally:
        conn.close()


def test_operacao_achar_senha_esgota_prazo(tmp_path_factory):
    """Prazo curto com uma lista que não tem a senha: volta (None, tentativas > 0, esgotou=True), nunca trava."""
    pikepdf = pytest.importorskip("pikepdf")
    d = tmp_path_factory.mktemp("dicionario_prazo")
    protegido = d / "protegido.pdf"
    with pikepdf.open(io.BytesIO(pdf_texto(["x"]))) as p:
        p.save(protegido, encryption=pikepdf.Encryption(owner="dono", user="uma-senha-bem-dificil-de-achar"))
    lista = d / "lista.txt"
    lista.write_text("\n".join(f"errada{i}" for i in range(2000)), encoding="utf-8")

    senha, tentativas, esgotou = dicionario.atacar(str(protegido), "pdf", dicionario.palavras([lista]), 0.2, 2)
    assert senha is None and tentativas > 0 and esgotou is True


def test_dicionario_datas():
    candidatos = set(dicionario.datas(2026, 2026))
    assert "01012026" in candidatos  # ddmmaaaa
    assert "010126" in candidatos  # ddmmaa
    assert "20260101" in candidatos  # aaaammdd
    assert "31022026" not in candidatos  # 31/02 não existe: pulado, não quebra o gerador
    assert "29022026" not in candidatos  # 2026 não é bissexto


def test_dicionario_numeros():
    candidatos = list(dicionario.numeros(2, 3))
    assert candidatos[0] == "00" and candidatos[-1] == "999"
    assert len(candidatos) == 100 + 1000


def test_operacao_forcar_senha(cfg, inst, caso, banco, arquivos, tmp_path_factory):
    """Força bruta por número (PIN): acha a senha dentro do intervalo de dígitos pedido, registra no catálogo e
    lê o texto, do mesmo jeito que o dicionário (reaproveita o mesmo motor e bookkeeping)."""
    pikepdf = pytest.importorskip("pikepdf")
    _requer_portugues()
    d = tmp_path_factory.mktemp("forca_bruta")
    protegido = d / "protegido.pdf"
    with pikepdf.open(arquivos["pdf"]) as p:
        p.save(protegido, encryption=pikepdf.Encryption(owner="dono", user="42"))
    _anexo(banco, 1, 1, "documento", protegido, "fatura.pdf")
    banco.commit()

    conn = abrir_caso(caso)
    try:
        t0 = tarefas.criar(inst, caso, conn, "extrair_midia", {"videos": False}, usuario="teste", origem="cli")
        tarefas.executar(cfg, t0["id"])
        t = tarefas.criar(
            inst,
            caso,
            conn,
            "forcar_senha",
            {"datas": False, "numeros": True, "digitos_min": 1, "digitos_max": 2, "minutos": 1},
            usuario="teste",
            origem="cli",
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    r = fim["resultado"]
    assert r["testados"] == 1 and r["abertos"] == 1 and r["sem_sucesso"] == 0 and r["expirados"] == 0

    conn = abrir_caso(caso)
    try:
        from kinsight.midia import protecao
        from kinsight.midia.arquivos import chave_do_arquivo

        chave = chave_do_arquivo(_sha(protegido), 1)
        assert protecao.consultar(conn, chave)["estado"] == "aberto"
        assert protecao.senhas_conhecidas(conn) == ["42"]
    finally:
        conn.close()


def test_api_capa_do_pdf(api, rico, arquivos):
    c = rico
    pdf = _anexo(c, 1, 1, "documento", arquivos["pdf"], "doc.pdf")
    img = _anexo(c, 1, 2, "imagem", arquivos["jpeg"])
    c.commit()
    r = api.get(f"/api/anexos/{pdf}/capa")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    s = motores.sondar(str(midia.capa_pdf(c, pdf)))
    assert max(s.largura, s.altura) == midia.LADO_CAPA
    assert api.get(f"/api/anexos/{pdf}/capa").content == r.content  # segunda vez: a guardada
    assert api.get(f"/api/anexos/{img}/capa").status_code == 404  # não é PDF


def test_api_miniatura(api, rico, arquivos):
    c = rico
    img = _anexo(c, 1, 1, "imagem", arquivos["jpeg"])
    video = _anexo(c, 1, 2, "video", arquivos["video"])
    mini = _anexo(c, 1, 3, "imagem", arquivos["miniatura"])
    pdf = _anexo(c, 2, 1, "documento", arquivos["pdf"], "doc.pdf")
    sumido = _anexo(c, 2, 2, "imagem", Path("/nao/existe.jpg"))
    c.commit()
    for anexo in (img, video, mini):
        r = api.get(f"/api/anexos/{anexo}/miniatura")
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
        assert api.get(f"/api/anexos/{anexo}/miniatura").content == r.content  # segunda vez: a guardada
    s = motores.sondar(str(midia.miniatura(c, img)))
    assert max(s.largura, s.altura) == midia.LADO_MINIATURA  # a página de 200 dpi é reduzida
    s = motores.sondar(str(midia.miniatura(c, mini)))
    assert (s.largura, s.altura) == (40, 72)  # pequena não é ampliada
    assert midia.miniatura(c, video).is_relative_to(midia.pasta_do_caso(c) / midia.PASTA_MINIATURAS)
    assert midia.miniatura(c, pdf) == midia.capa_pdf(c, pdf)  # PDF: a capa
    assert api.get(f"/api/anexos/{sumido}/miniatura").status_code == 404
    assert api.get("/api/anexos/999999/miniatura").status_code == 404


def test_miniatura_de_webp_animado(api, rico, tmp_path, monkeypatch):
    from PIL import Image

    figurinha = tmp_path / "figurinha.webp"
    quadros = [Image.new("RGBA", (512, 512), cor) for cor in ((0, 0, 0, 0), (200, 0, 0, 255))]
    quadros[0].save(figurinha, save_all=True, append_images=quadros[1:], duration=100, lossless=True)

    def falhar(*a, **k):
        raise RuntimeError("o ffmpeg 6 não decodifica WebP animado")

    monkeypatch.setattr(motores, "_rodar", falhar)
    anexo = _anexo(rico, 1, 1, "figurinha", figurinha, "figurinha.webp")
    jpeg_ruim = tmp_path / "ruim.jpg"
    jpeg_ruim.write_bytes(b"isto nao e imagem")
    ruim = _anexo(rico, 1, 2, "imagem", jpeg_ruim)
    rico.commit()
    r = api.get(f"/api/anexos/{anexo}/miniatura")
    assert r.status_code == 200
    with Image.open(midia.miniatura(rico, anexo)) as im:  # o 1º quadro, transparente, sobre branco
        assert im.size == (midia.LADO_MINIATURA,) * 2 and min(im.getpixel((10, 10))) > 250
    assert api.get(f"/api/anexos/{ruim}/miniatura").status_code == 404
    assert not list((midia.pasta_do_caso(rico) / midia.PASTA_MINIATURAS).rglob(".*"))


def test_api_item_do_anexo(api, rico, arquivos):
    c = rico
    img = _anexo(c, 2, 1, "imagem", arquivos["jpeg"])
    c.commit()
    assert api.get(f"/api/anexos/{img}/item").json() == {"item": 2}
    r = api.get("/api/anexos/999999/item")
    assert r.status_code == 404 and "999999" in r.json()["detail"]


def test_timeout_ao_testar_decodificacao_registra_erro_sem_derrubar_tarefa(banco, arquivos, monkeypatch):
    """Se o ffmpeg estourar o tempo ao testar o primeiro quadro durante ``_falha``, a tarefa não cai e o anexo
    fica ``erro`` (não ``ilegivel``, porque um travamento de disco não prova que o arquivo esteja corrompido)."""
    import subprocess

    from kinsight.midia import registro

    c = banco
    vid = _anexo(c, 1, 1, "video", arquivos["video"])
    c.commit()
    linha = midia.selecionar(c, ["video"], anexos=[vid])[0]

    def timeout(caminho: str) -> bool:
        raise subprocess.TimeoutExpired(["ffmpeg", "-i", caminho], 60)

    monkeypatch.setattr(motores, "decodifica", timeout)
    reg = registro._falha(
        "Anexo %s: falha na análise do vídeo",
        "descricao",
        "v1",
        linha,
        motores.Sonda("video", 320, 240, 1.0),
        "abc",
        RuntimeError("falha simulada"),
    )
    assert reg.status == "erro"
    assert "falha simulada" in reg.dados["erro"]


def test_operacao_senha_fatura(cfg, inst, caso, banco, arquivos, tmp_path_factory):
    """Cada arquivo segue a regra do e-mail que o trouxe; o que veio sem e-mail recebe os recortes comuns do CPF."""
    pikepdf = pytest.importorskip("pikepdf")
    _requer_portugues()
    cpf = "52998224725"  # sintético
    d = tmp_path_factory.mktemp("fatura")
    senhas = {1: cpf[:4], 2: cpf[-4:], 3: cpf[:5]}  # 1 e 2 vêm em e-mail; 3 é mensagem comum
    for n, senha in senhas.items():
        with pikepdf.open(arquivos["pdf"]) as p:
            p.save(d / f"{n}.pdf", encryption=pikepdf.Encryption(owner="dono", user=senha))
        _anexo(banco, n, 1, "documento", d / f"{n}.pdf", f"fatura{n}.pdf")
    for item, texto in ((1, "a senha são os 4 primeiros dígitos do seu CPF"), (2, "Senha: 4 últimos dígitos do CPF")):
        banco.execute("UPDATE audios SET texto = ? WHERE id = ?", (texto, item))
        banco.execute("INSERT INTO emails(item_id, fio, pasta) VALUES (?,?,?)", (item, f"f{item}", "Entrada"))
    banco.commit()

    conn = abrir_caso(caso)
    try:
        t0 = tarefas.criar(inst, caso, conn, "extrair_midia", {"videos": False}, usuario="teste", origem="cli")
        tarefas.executar(cfg, t0["id"])
        params = {"documentos": ["529.982.247-25"], "minutos": 1}
        t = tarefas.criar(inst, caso, conn, "senha_fatura", params, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["abertos"] == 3, fim["resultado"]
    assert cpf not in json.dumps(fim, ensure_ascii=False, default=str)  # o número informado não fica na tarefa
    assert "529.982" not in json.dumps(fim, ensure_ascii=False, default=str)

    conn = abrir_caso(caso)
    try:
        from kinsight.midia import protecao

        assert set(protecao.senhas_conhecidas(conn)) == set(senhas.values())
        assert {r[0] for r in conn.execute("SELECT origem FROM senhas")} == {"fatura"}
    finally:
        conn.close()


def _identificador(banco, item: int, valor: str, decisao: str | None = None):
    banco.execute(
        "INSERT INTO identificadores(audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
        "VALUES (?,'cpf',?,?,'texto',0,0)",
        (item, valor, valor),
    )
    if decisao:
        banco.execute(
            "INSERT INTO identificadores_decisoes(tipo, valor_norm, decisao, decidido_em) VALUES ('cpf',?,?,'2026')",
            (valor, decisao),
        )


def test_documentos_da_senha_de_fatura_ordem_e_descartados(banco):
    """Confirmado, briefing, PIX, citados; o descartado só volta se o analista o digitar."""
    from kinsight.midia import senha_fatura

    citado, confirmado, descartado, do_pix = "11144477735", "52998224725", "12345678909", "98765432100"
    do_briefing = "39053344705"  # todos sintéticos
    for item, valor, decisao in ((1, citado, None), (2, confirmado, "confirmado"), (3, descartado, "descartado")):
        _identificador(banco, item, valor, decisao)
    importacao = banco.execute(
        "INSERT INTO pix_importacoes(arquivo, sha256, registros, importado_em) VALUES ('p.csv', 'x', 1, '2026')"
    ).lastrowid
    banco.execute(
        "INSERT INTO pix_chaves(importacao_id, chave, cpf_cnpj, eventos, bruto) VALUES (?, 'x', ?, '[]', '{}')",
        (importacao, do_pix),
    )
    briefing = f"Investigado CPF {do_briefing}."

    docs = senha_fatura.documentos(banco, briefing)
    assert docs["cpf"] == [confirmado, do_briefing, do_pix, citado]
    assert senha_fatura.documentos(banco, briefing, [descartado])["cpf"][0] == descartado


def test_operacao_senha_fatura_com_cpf_ja_conhecido(cfg, inst, caso, banco, arquivos, tmp_path_factory):
    """O caminho normal: nada digitado, o CPF vem do caso, e o PDF repassado em mensagem herda a regra do e-mail."""
    pikepdf = pytest.importorskip("pikepdf")
    _requer_portugues()
    cpf = "52998224725"  # sintético
    pdf = tmp_path_factory.mktemp("fatura_caso") / "f.pdf"
    with pikepdf.open(arquivos["pdf"]) as p:
        p.save(pdf, encryption=pikepdf.Encryption(owner="dono", user=cpf[:7]))  # recorte fora dos genéricos
    _anexo(banco, 1, 1, "documento", pdf)
    repassado = _anexo(banco, 2, 1, "documento", pdf)
    banco.execute("UPDATE audios SET texto = 'Senha: 7 primeiros dígitos do CPF' WHERE id = 1")
    banco.execute("INSERT INTO emails(item_id, fio, pasta) VALUES (1,'f','Entrada')")
    banco.commit()

    conn = abrir_caso(caso)
    try:
        t0 = tarefas.criar(inst, caso, conn, "extrair_midia", {"videos": False}, usuario="teste", origem="cli")
        tarefas.executar(cfg, t0["id"])
        with pytest.raises(ValueError, match="Nenhum CPF"):
            SenhaFatura().executar(Contexto(cfg, caso, conn, None, inst, 0, "teste"), ParamsSenhaFatura())
        for campo, valor in (("documentos", "123"), ("datas", "31/02/1980")):
            with pytest.raises(ValueError, match="linha 1") as erro:
                tarefas.criar(inst, caso, conn, "senha_fatura", {campo: [valor]}, usuario="teste", origem="cli")
            assert valor not in str(erro.value)
        _identificador(banco, 1, cpf)
        banco.commit()
        t = tarefas.criar(
            inst, caso, conn, "senha_fatura", {"anexo_id": repassado, "minutos": 1}, usuario="teste", origem="cli"
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["abertos"] == 1, fim["resultado"]


def test_senha_achada_e_reaproveitada_sem_novo_ataque(cfg, inst, caso, banco, arquivos, tmp_path_factory):
    pikepdf = pytest.importorskip("pikepdf")
    _requer_portugues()
    d = tmp_path_factory.mktemp("reuso")
    for n in (1, 2):
        with pikepdf.open(arquivos["pdf"]) as p:
            p.docinfo["/Title"] = f"mes {n}"  # conteúdos diferentes, mesma senha
            p.save(d / f"{n}.pdf", encryption=pikepdf.Encryption(owner="dono", user="42"))
        _anexo(banco, n, 1, "documento", d / f"{n}.pdf")
    banco.commit()

    conn = abrir_caso(caso)
    try:
        t0 = tarefas.criar(inst, caso, conn, "extrair_midia", {"videos": False}, usuario="teste", origem="cli")
        tarefas.executar(cfg, t0["id"])
        params = {"datas": False, "numeros": True, "digitos_min": 2, "digitos_max": 2, "minutos": 1}
        t = tarefas.criar(inst, caso, conn, "forcar_senha", params, usuario="teste", origem="cli")
    finally:
        conn.close()
    r = tarefas.executar(cfg, t["id"])["resultado"]
    assert r["abertos"] == 2 and r["sem_sucesso"] == 0
    assert r["tentativas"] <= 100  # um ataque só; o segundo abriu pelo catálogo


def test_texto_de_pdf_aberto_pela_senha_de_dono(arquivos, tmp_path_factory):
    pikepdf = pytest.importorskip("pikepdf")
    _requer_portugues()
    pdf = tmp_path_factory.mktemp("dono") / "dono.pdf"
    with pikepdf.open(arquivos["pdf"]) as p:
        p.save(pdf, encryption=pikepdf.Encryption(owner="1234", user="outra", R=4))
    assert "COMPROVANTE" in motores.texto_pdf(str(pdf), "por", senha="1234").texto
    assert "COMPROVANTE" in motores.texto_pdf(str(pdf), "por", senha="outra").texto


def test_lista_de_arquivos_protegidos(banco, tmp_path_factory):
    from kinsight.midia import protecao
    from kinsight.midia.arquivos import chave_do_arquivo

    pdf = tmp_path_factory.mktemp("lista") / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4 sintetico")
    _anexo(banco, 1, 1, "documento", pdf, "a.pdf")
    _anexo(banco, 2, 1, "documento", pdf, "copia.pdf")
    senha = protecao.registrar_senha(banco, "1234", "manual", "teste")
    protecao.marcar_aberto(banco, chave_do_arquivo(_sha(pdf), 1), "pdf", senha)
    linhas = protecao.listar(banco)
    assert [(x["item"], x["estado"], x["senha"]) for x in linhas] == [(1, "aberto", "1234"), (2, "aberto", "1234")]
