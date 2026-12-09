"""Vídeos para o navegador: exame (toca como está ou precisa da cópia), cópia H.264 sob demanda e pela Central,
rotas, contagens, leitor exportado e pacote do caso — vídeos SINTÉTICOS feitos pelo ffmpeg no próprio teste."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import pytest

from kinsight import processamento, tarefas
from kinsight.casos import abrir_caso
from kinsight.midia import exibicao, motores
from kinsight.midia.arquivos import pasta_do_caso
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture

pytestmark = pytest.mark.skipif(not all(shutil.which(p) for p in ("ffmpeg", "ffprobe")), reason="precisa do ffmpeg")


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def _tem_codificador(nome: str) -> bool:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    return f" {nome} " in out


@pytest.fixture(scope="module")
def videos(tmp_path_factory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("videos")
    v: dict[str, Path] = {}
    fonte = ["-f", "lavfi", "-i", "testsrc=s=320x240:d=1", "-f", "lavfi", "-i", "sine=frequency=440:duration=1"]
    v["mpeg4"] = d / "antigo.mp4"  # MPEG-4 parte 2 (celular antigo): o navegador não toca
    _ffmpeg(*fonte, "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(v["mpeg4"]))
    if _tem_codificador("libx264"):
        v["h264"] = d / "bom.mp4"
        _ffmpeg(*fonte, "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(v["h264"]))
    if _tem_codificador("libx265"):
        v["hevc"] = d / "IMG_0001.MOV"  # como o do iPhone
        _ffmpeg(*fonte, "-shortest", "-c:v", "libx265", "-tag:v", "hvc1", "-c:a", "aac", str(v["hevc"]))
    v["miniatura"] = d / "so-a-previa.jpg"  # a extração trouxe só a miniatura do vídeo
    _ffmpeg("-f", "lavfi", "-i", "color=c=gray:s=40x72", "-frames:v", "1", str(v["miniatura"]))
    return v


def _anexo(conn, audio_id: int, seq: int, arquivo: Path) -> int:
    return conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, sha256, arquivo_local) VALUES (?,?,'video',?,?,?)",
        (audio_id, seq, arquivo.name, hashlib.sha256(arquivo.read_bytes()).hexdigest(), str(arquivo)),
    ).lastrowid


def _codec(p: Path) -> tuple[str, str]:
    s = motores.sondar(str(p))
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=pix_fmt", "-of", "csv=p=0", p],
        capture_output=True,
        text=True,
    ).stdout.strip()
    return s.codec, out


def test_exame(videos):
    e = exibicao.examinar(str(videos["mpeg4"]))
    assert e.situacao == exibicao.CONVERTER and e.codec == "mpeg4" and "vídeo mpeg4" in e.detalhe
    assert e.audio is not None and e.video is not None
    assert exibicao.examinar(str(videos["miniatura"])).situacao == exibicao.NAO_VIDEO
    if "h264" in videos:
        assert exibicao.examinar(str(videos["h264"])).situacao == exibicao.COMPATIVEL
    if "hevc" in videos:
        e = exibicao.examinar(str(videos["hevc"]))
        assert e.situacao == exibicao.CONVERTER and "vídeo hevc" in e.detalhe


def test_copia_sob_demanda_pela_api(api, rico, videos):
    c = rico
    antigo = _anexo(c, 1, 1, videos["mpeg4"])
    mini = _anexo(c, 1, 2, videos["miniatura"])
    c.commit()
    original = videos["mpeg4"].read_bytes()

    assert api.get(f"/api/anexos/{mini}/video").json() == {"situacao": "original"}
    st = api.get(f"/api/anexos/{antigo}/video").json()
    assert st["situacao"] == "pendente" and st["codec"] == "mpeg4"

    # A tela pede a cópia (ao fundo) e acompanha até ficar pronta.
    assert api.post(f"/api/anexos/{antigo}/video/preparar").json()["situacao"] == "preparando"
    for _ in range(300):
        st = api.get(f"/api/anexos/{antigo}/video").json()
        if st["situacao"] != "preparando":
            break
        time.sleep(0.1)
    assert st["situacao"] == "pronto", st

    r = api.get(f"/api/anexos/{antigo}/video/arquivo")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    copia = exibicao.copia(c, antigo)
    assert copia.is_relative_to(pasta_do_caso(c) / exibicao.PASTA_EXIBICAO) and r.content == copia.read_bytes()
    assert _codec(copia) == ("h264", "yuv420p")
    assert motores.sondar(str(copia)).tem_audio
    assert videos["mpeg4"].read_bytes() == original  # o original não muda
    assert api.get(f"/api/anexos/{antigo}/arquivo").content == original  # e segue para baixar
    assert c.execute(
        "SELECT count(*) FROM auditoria WHERE acao = 'abrir_anexo' AND detalhes LIKE '%cópia para o navegador%'"
    ).fetchone()[0]
    # O que o navegador toca vai como está.
    r = api.get(f"/api/anexos/{mini}/video/arquivo")
    assert r.status_code == 200 and r.content == videos["miniatura"].read_bytes()
    assert api.get("/api/anexos/999999/video").json() == {"situacao": "sem_arquivo"}


def test_leitor_ao_vivo_faz_a_copia_ao_tocar(api, rico, videos):
    """O leitor ao vivo chama a rota do arquivo direto: sem a cópia, ela é feita na hora."""
    antigo = _anexo(rico, 2, 1, videos["mpeg4"])
    rico.commit()
    r = api.get(f"/api/anexos/{antigo}/video/arquivo")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4" and r.content[4:8] == b"ftyp"
    assert api.get(f"/api/anexos/{antigo}/video").json()["situacao"] == "pronto"


def test_mesmo_conteudo_uma_copia(rico, videos):
    a, b = _anexo(rico, 1, 1, videos["mpeg4"]), _anexo(rico, 2, 1, videos["mpeg4"])
    rico.commit()
    assert exibicao.preparar(rico, a)["situacao"] == "pronto"
    assert exibicao.estado(rico, b)["situacao"] == "pronto" and exibicao.copia(rico, b) == exibicao.copia(rico, a)


def test_falha_fica_registrada_e_refazer_tenta_de_novo(rico, videos, monkeypatch):
    a = _anexo(rico, 1, 1, videos["mpeg4"])
    rico.commit()

    def quebra(*_a, **_k):
        raise RuntimeError("ffmpeg falhou (1): sem memória")

    monkeypatch.setattr(exibicao, "_codificar", quebra)
    r = exibicao.preparar(rico, a)
    assert r["situacao"] == "falhou" and "sem memória" in r["detalhe"]
    assert exibicao.estado(rico, a)["situacao"] == "falhou"
    assert exibicao.a_preparar(rico) == [] and exibicao.a_preparar(rico, refazer=True) == [a]
    monkeypatch.undo()
    assert exibicao.preparar(rico, a)["situacao"] == "falhou"  # sem refazer, fica como estava
    assert exibicao.preparar(rico, a, refazer=True)["situacao"] == "pronto"


def test_central_conta_e_a_tarefa_prepara_so_o_que_falta(cfg, inst, caso, banco, videos):
    antigo = _anexo(banco, 1, 1, videos["mpeg4"])
    _anexo(banco, 2, 1, videos["mpeg4"])  # mesmo conteúdo: conta uma vez
    _anexo(banco, 1, 2, videos["miniatura"])
    banco.commit()
    s = processamento.situacao(banco, cfg)["exibicao"]
    assert s == {"videos": 2, "nao_examinados": 2, "compativeis": 0, "prontos": 0, "pendentes": 0, "falhas": 0}
    assert "exibicao" not in processamento.situacao(banco, cfg, conversas=[1])

    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "preparar_videos", {}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"] | {"segundos": 0} == {
        "examinados": 2,
        "ja_tocavam": 1,
        "preparados": 1,
        "falhas": 0,
        "segundos": 0,
    }
    s = processamento.situacao(banco, cfg)["exibicao"]
    assert s == {"videos": 2, "nao_examinados": 0, "compativeis": 1, "prontos": 1, "pendentes": 0, "falhas": 0}
    assert exibicao.copia(banco, antigo) is not None and exibicao.a_preparar(banco) == []
    assert banco.execute("SELECT count(*) FROM auditoria WHERE acao = 'preparar_videos'").fetchone()[0] == 1

    # Cópia apagada: volta a faltar (e é refeita).
    exibicao.copia(banco, antigo).unlink()
    assert processamento.situacao(banco, cfg)["exibicao"]["pendentes"] == 1
    assert exibicao.a_preparar(banco) == [antigo]


def test_pacote_do_caso_deixa_as_copias_de_fora(cfg, inst, caso, banco, videos):
    from tests.test_pacote_caso import _empacotar

    a = _anexo(banco, 1, 1, videos["mpeg4"])
    banco.commit()
    assert exibicao.preparar(banco, a)["situacao"] == "pronto"
    r = _empacotar(cfg, inst, caso, banco, externos=False)
    with zipfile.ZipFile(r["arquivo"]) as zf:
        assert not any("/exibicao/" in n for n in zf.namelist())


def test_leitor_exportado_leva_a_copia(ufdr_sintetizado, tmp_path, videos):  # noqa: F811
    from kinsight.export import leitor as lt

    conn, cc = ufdr_sintetizado
    cid = next(c["id"] for c in lt.lista(conn) if c["analisados"])
    item = conn.execute("SELECT id FROM audios WHERE conversa_id = ? ORDER BY id LIMIT 1", (cid,)).fetchone()[0]
    a = _anexo(conn, item, 99, videos["mpeg4"])
    conn.commit()
    r = lt.gerar(conn, cc, tmp_path, usuario="a", conversas=[cid])
    pasta = Path(r["pasta"])
    html = (pasta / "index.html").read_text(encoding="utf-8")
    dados = json.loads(re.search(r"window\.LEITOR = (.*?);</script>", html, re.S).group(1).replace("<\\/", "</"))
    x = next(x for it in dados["conversas"][str(cid)]["itens"] for x in it.get("anexos", []) if x["id"] == a)
    assert x["arquivo"] == f"midia/{item}_99.mp4" and x["exibicao"] == f"midia/{item}_99.navegador.mp4"
    assert (pasta / x["arquivo"]).read_bytes() == videos["mpeg4"].read_bytes()  # o original vai junto
    assert _codec(pasta / x["exibicao"])[0] == "h264"
    assert r["videos_com_copia_navegador"] == 1
    man = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    assert "cópia H.264" in man["copias"][f"exibicao:{a}"]["situacao"]
    assert x["exibicao"] in (pasta / "SHA256SUMS").read_text()
