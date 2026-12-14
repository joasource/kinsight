"""Análise de vídeo pela IA: escolha dos quadros, chamada ao modelo de visão, quadros guardados no caso, API e
cópia no relatório (dados sintéticos, modelo falso)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from kinsight import midia
from kinsight.export.relatorio import copiar_arquivos
from kinsight.export.relatorio.coleta import _anexos
from kinsight.export.relatorio.documento import Relatorio
from kinsight.llm.provedores import Resposta
from kinsight.midia import motores
from tests.test_midia import (
    TranscritorFalso,
    VisaoFalsa,
    _anexo,
    _ext,
    _requer_portugues,
    arquivos,  # noqa: F401 — fixture
)


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def videos(tmp_path_factory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("videos")
    v: dict[str, Path] = {}
    # 6 s, três cenas bem diferentes (2 s cada) e som
    cenas = [d / f"c{i}.mp4" for i in range(3)]
    for p, fonte in zip(
        cenas, ("testsrc=s=320x240:d=2", "color=c=red:s=320x240:d=2", "smptebars=s=320x240:d=2"), strict=True
    ):
        _ffmpeg("-f", "lavfi", "-i", fonte, "-c:v", "mpeg4", "-q:v", "3", str(p))
    lista = d / "lista.txt"
    lista.write_text("".join(f"file '{p}'\n" for p in cenas))
    mudo = d / "mudo3.mp4"
    _ffmpeg("-f", "concat", "-safe", "0", "-i", str(lista), "-c", "copy", str(mudo))
    v["cenas"] = d / "cenas.mp4"
    _ffmpeg(
        "-i",
        str(mudo),
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=6",
        "-shortest",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        str(v["cenas"]),
    )
    return v


class VisaoVideoFalsa(VisaoFalsa):
    def gerar(self, mensagens, schema, nome_schema="saida", **_) -> Resposta:
        if nome_schema != "analise_video":
            return super().gerar(mensagens, schema, nome_schema)
        self.mensagens.append(mensagens)
        n = len(mensagens[1]["images"])
        quadros = [{"quadro": k + 1, "descricao": f"00:0{k} - cena {k + 1}"} for k in reversed(range(n))]
        d = {
            "quadros": quadros,
            "conclusao": "Vídeo com barras de cor e tela vermelha.",
            "coerencia_fala_imagem": "A fala não combina com a imagem.",
            "texto_visivel": "",
            "itens": [
                {"categoria": "outro", "detalhe": "barras de cor", "instantes": [4.5]},
                {"categoria": "arma", "detalhe": "não identificado", "instantes": []},
            ],
        }
        return Resposta(texto="", dados=d, tokens_entrada=100, tokens_saida=50)


# ─── Escolha dos quadros ─────────────────────────────────────────────────────


def _ruido(semente: int, borrado: bool = False):
    q = np.random.default_rng(semente).integers(0, 255, (160, 160)).astype(np.uint8)
    if borrado:
        q = np.kron(q[::8, ::8], np.ones((8, 8), dtype=np.uint8))  # blocos lisos: laplaciano baixo
    return q


def test_video_parado_da_poucos_quadros():
    a = _ruido(1)
    escolha = motores.escolher_quadros([a.copy() for _ in range(40)], fps=4.0)
    assert len(escolha) == 1 and escolha[0][0] < 2.5  # do primeiro trecho


def test_um_quadro_por_trecho_o_mais_nitido():
    amostras = []
    for cena in range(6):  # 6 cenas de 10 amostras; em cada cena só a 4ª amostra é nítida
        nitida, borrada = _ruido(100 + cena), _ruido(100 + cena, borrado=True)
        amostras += [nitida if k == 3 else borrada for k in range(10)]
    escolha = motores.escolher_quadros(amostras, fps=2.0)
    assert [t for t, _ in escolha] == [(10 * c + 3) / 2.0 for c in range(6)]


def test_maximo_de_quadros():
    amostras = [_ruido(k) for k in range(100)]
    assert len(motores.escolher_quadros(amostras, fps=4.0, maximo=4)) == 4


def test_quadros_gravados(videos, tmp_path):
    s = motores.sondar(str(videos["cenas"]))
    qs = motores.quadros_video(str(videos["cenas"]), s, tmp_path / "q")
    assert 3 <= len(qs) <= motores.QUADROS_MAX
    assert [q.tempo for q in qs] == sorted(q.tempo for q in qs) and qs[-1].tempo <= 6
    for q in qs:
        assert q.caminho.is_file() and q.sha256 == hashlib.sha256(q.caminho.read_bytes()).hexdigest()
        assert motores.sondar(str(q.caminho)).tipo == "imagem"


# ─── Análise ─────────────────────────────────────────────────────────────────


def test_analise_de_video(banco, videos, arquivos):  # noqa: F811
    _requer_portugues()
    c = banco
    v1 = _anexo(c, 1, 1, "video", videos["cenas"])
    v2 = _anexo(c, 2, 1, "video", videos["cenas"])  # repetido: herda
    mini = _anexo(c, 3, 1, "video", arquivos["miniatura"])  # só a prévia
    quadro = _anexo(c, 4, 1, "video", arquivos["jpeg"])  # quadro único legível: descrito como imagem
    c.commit()
    midia.extrair_falas(c, TranscritorFalso(), midia.selecionar(c, ["video"]))
    prov = VisaoVideoFalsa()
    st = midia.analisar_videos(c, prov, midia.selecionar(c, ["video"]), info_modelo={"modelo": "visao:teste"})
    assert st.com_texto == 2 and st.herdados == 1 and len(prov.mensagens) == 2

    pedido = next(m for m in prov.mensagens if "Transcrição" in m[1]["content"])
    assert "olá, fala do vídeo" in pedido[1]["content"] and "00:0" in pedido[1]["content"]
    assert "inventa frases" in pedido[0]["content"]

    e = _ext(c, v1, "descricao")
    d = __import__("json").loads(e["dados"])
    assert e["versao"] == "ollama:visao:teste" and d["video"] and d["fala"]["situacao"] == "ok"
    assert len(d["quadros"]) >= 3 and d["quadros"][0]["descricao"] == "cena 1"
    assert "Vídeo com barras de cor" in e["texto"] and "outro: barras de cor (00:04)" in e["texto"]
    assert "Quadros: 00:0" in e["texto"] and "arma" not in e["texto"]  # categoria ausente sai
    assert [q["descricao"] for q in d["quadros"]] == [f"cena {k + 1}" for k in range(len(d["quadros"]))]
    for q in d["quadros"]:
        p = midia.caminho_quadro(c, q["arquivo"])
        assert p is not None and p.is_relative_to(midia.pasta_do_caso(c) / "midia" / "quadros")
        assert hashlib.sha256(p.read_bytes()).hexdigest() == q["sha256"]
    assert __import__("json").loads(e["parametros"])["roteiro"] == midia.ROTEIRO_VIDEO
    assert _ext(c, v2, "descricao")["herdado_de"] == v1
    assert _ext(c, mini, "descricao") is None
    assert "Captura de tela" in _ext(c, quadro, "descricao")["texto"]
    assert "barras de cor" in c.execute("SELECT midia FROM audios WHERE id = 1").fetchone()[0]

    # o analista corrige: o texto dele vale, os quadros continuam vindo da análise do modelo
    midia.corrigir(c, v1, "descricao", "Vídeo revisado pelo analista.", "ana")
    em_uso = midia.extracoes_de(c, [v1])[v1]
    desc = next(x for x in em_uso if x["tipo"] == "descricao")
    assert desc["versao"] == "analista" and len(desc["dados"]["quadros"]) == len(d["quadros"])
    assert midia.quadros_do_anexo(c, v1) == d["quadros"]

    # refazer não toma o lugar do analista e não deixa quadros velhos para trás
    midia.analisar_videos(c, prov, midia.selecionar(c, ["video"], anexos=[v1]), refazer=True)
    assert _ext(c, v1, "descricao")["versao"] == "analista"
    pasta = midia.pasta_do_caso(c) / Path(d["quadros"][0]["arquivo"]).parent
    assert len(list(pasta.glob("q_*.jpg"))) == len(midia.quadros_do_anexo(c, v1))


def test_caminho_do_quadro_fica_no_caso(banco):
    assert midia.caminho_quadro(banco, "../../etc/passwd") is None
    assert midia.caminho_quadro(banco, "caso.db") is None


def test_previa_conta_videos_distintos(banco, videos, arquivos):  # noqa: F811
    c = banco
    for i in (1, 2):
        _anexo(c, i, 1, "video", videos["cenas"])
    _anexo(c, 3, 1, "video", arquivos["miniatura"])
    c.execute("UPDATE anexos SET tamanho = 50000 WHERE id IN (SELECT id FROM anexos WHERE audio_id IN (1, 2))")
    c.commit()
    r = midia.resumo(c, ["video"], visao=True)
    assert r["video"]["descricao_pendentes"] == 1


# ─── API e relatório ─────────────────────────────────────────────────────────


def test_api_e_copia_no_relatorio(api, rico, videos, tmp_path):
    _requer_portugues()
    c = rico
    v = _anexo(c, 1, 1, "video", videos["cenas"])
    c.commit()
    midia.analisar_videos(c, VisaoVideoFalsa(), midia.selecionar(c, ["video"]))
    qs = midia.quadros_do_anexo(c, v)
    r = api.get(f"/api/anexos/{v}/quadros/0")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert hashlib.sha256(r.content).hexdigest() == qs[0]["sha256"]
    assert api.get(f"/api/anexos/{v}/quadros/{len(qs)}").status_code == 404
    ext = api.get("/api/audios/1").json()["anexos"][0]["extracoes"]
    assert any(e["tipo"] == "descricao" and e["dados"]["video"] for e in ext)

    anexos = _anexos(c, [1])[1]
    assert len(anexos[0]["quadros"]) == len(qs) and all(q["caminho"] for q in anexos[0]["quadros"])
    d = SimpleNamespace(audios={1: {"id": 1, "anexos": anexos}})
    copias = copiar_arquivos(d, tmp_path / "arquivos")[1]
    quadros = [x for x in copias if "quadro" in x]
    assert len(quadros) == len(qs) and all(x["confere"] for x in quadros)
    assert all((tmp_path / x["arquivo"]).is_file() for x in quadros)
    assert next(x for x in copias if "quadro" not in x)["confere"]

    # o JPEG do ffmpeg ganha o cabeçalho JFIF: o Word (python-docx) aceita o quadro
    from docx import Document

    assert all(Path(q["caminho"]).read_bytes()[2:4] == b"\xff\xe0" for q in anexos[0]["quadros"])
    r = Relatorio.__new__(Relatorio)
    r.doc = Document()
    b = {
        "rotulo": "Análise do vídeo por IA",
        "texto": "Vídeo.\nItens: x",
        "motor": "ollama:x",
        "ia": True,
        "quadros": anexos[0]["quadros"],
        "seq": anexos[0]["seq"],
    }
    r._conteudo_item({"conteudo": [b], "tipo_rotulo": "Vídeo"}, {})
    xml = r.doc.element.xml
    assert xml.count("<w:drawing>") == len(qs) and "(quadro ilegível)" not in xml and " do vídeo" in xml


def test_video_com_nudez_recebe_marca_fora_do_texto(banco, videos):
    _requer_portugues()

    class ComNudez(VisaoVideoFalsa):
        def gerar(self, mensagens, schema, nome_schema="saida", **_) -> Resposta:
            r = super().gerar(mensagens, schema, nome_schema)
            r.dados["itens"] = [{"categoria": "nudez", "detalhe": "pessoa nua", "instantes": [4.5]}]
            r.dados["possivel_menor"] = True
            return r

    c = banco
    v = _anexo(c, 1, 1, "video", videos["cenas"])
    c.commit()
    prov = ComNudez()
    midia.analisar_videos(c, prov, midia.selecionar(c, ["video"]), info_modelo={"modelo": "visao:teste"})
    e = _ext(c, v, "descricao")
    assert __import__("json").loads(e["dados"]).get("possivel_menor") is (
        True if prov.perfil.tipo == "ollama" else None
    )
    assert "menor" not in e["texto"]
