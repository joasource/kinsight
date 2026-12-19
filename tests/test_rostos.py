"""Rostos: geometria do motor (alinhamento, NMS, pose), qualidade, trilhas de vídeo e recorte (sem rostos reais;
o teste com os modelos só roda se eles estiverem baixados)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from kinsight.config import Config, Rostos
from kinsight.rostos import motor as mt


def _rosto(lado=100.0, det=0.9, nitidez=100.0, yaw=0.0, vetor=None) -> mt.Rosto:
    r = mt.Rosto((10.0, 10.0, 10.0 + lado, 10.0 + lado), mt.ARCFACE_PONTOS.copy(), det, 400, 300)
    r.nitidez, r.yaw, r.vetor = nitidez, yaw, vetor
    return r


def _unit(*v) -> np.ndarray:
    x = np.asarray(v, dtype=np.float32)
    return x / np.linalg.norm(x)


def test_semelhanca_recupera_transformacao():
    ang, esc, t = 0.3, 1.7, np.array([12.0, -5.0])
    r = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    origem = mt.ARCFACE_PONTOS.astype(np.float64)
    destino = origem @ (esc * r).T + t
    m = mt._semelhanca(origem, destino)
    assert np.allclose(m[:, :2], esc * r, atol=1e-6)
    assert np.allclose(m[:, 2], t, atol=1e-6)


def test_amostrar_identidade_e_escala():
    img = (np.arange(6 * 8 * 3) % 251).astype(np.uint8).reshape(6, 8, 3)
    ident = np.array([[1.0, 0, 0], [0, 1.0, 0]])
    assert np.array_equal(mt._amostrar(img, ident, 8, 6), img)
    dobro = mt._amostrar(img, np.array([[2.0, 0, 0], [0, 2.0, 0]]), 16, 12)
    assert dobro.shape == (12, 16, 3)
    assert np.array_equal(dobro[::2, ::2][:5, :7], img[:5, :7])  # pixels de origem preservados
    assert (mt._amostrar(img, np.array([[1.0, 0, 50], [0, 1.0, 0]]), 8, 6) == 0).all()  # fora: preto


def test_nms_tira_caixas_sobrepostas():
    caixas = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], dtype=np.float32)
    assert sorted(mt._nms(caixas, np.array([0.9, 0.8, 0.7]), 0.4)) == [0, 2]


def test_pose_de_frente_e_de_lado():
    yaw, pitch = mt._pose(mt.ARCFACE_PONTOS)
    assert abs(yaw) < 0.05 and abs(pitch) < 0.2
    lado = mt.ARCFACE_PONTOS.copy()
    lado[2, 0] += 25  # nariz deslocado: rosto virado
    assert mt._pose(lado)[0] > 0.5


def test_qualidade_e_motivos():
    assert _rosto().qualidade == "boa" and _rosto().motivos() == []
    assert _rosto(lado=50).qualidade == "media"
    pequeno = _rosto(lado=20)
    assert pequeno.qualidade == "ruim" and "pequeno" in pequeno.motivos()
    assert _rosto(nitidez=5).qualidade == "ruim"
    assert "de lado" in _rosto(yaw=0.4).motivos()
    assert _rosto().caixa_rel == [0.025, 0.0333, 0.275, 0.3667]


def test_trilhas_video_junta_o_mesmo_rosto(monkeypatch):
    a, b = _unit(1, 0, 0), _unit(0, 1, 0)
    # quadro 0: A e B; 1: A (melhor) e B; 2: só B; 10: A de novo, longe demais da trilha anterior
    quadros = {
        0.0: [_rosto(60, vetor=a), _rosto(90, vetor=b)],
        1.0: [_rosto(120, vetor=_unit(1, 0.1, 0)), _rosto(90, vetor=b)],
        2.0: [_rosto(90, vetor=b)],
        10.0: [_rosto(90, vetor=a)],
    }

    class MotorFalso:
        cfg = Rostos(trilha_limiar=0.45)

        def rostos(self, img):
            return quadros[float(img[0, 0, 0])]

    monkeypatch.setattr(
        mt, "ler_quadros", lambda caminho, cfg: ((t, np.full((4, 4, 3), t, dtype=np.uint8)) for t in quadros)
    )
    trilhas, n = mt.trilhas_video(MotorFalso(), "x.mp4")
    assert n == 4
    assert [(tr.inicio, tr.fim, tr.n_quadros) for tr in trilhas] == [(0.0, 1.0, 2), (0.0, 2.0, 3), (10.0, 10.0, 1)]
    assert trilhas[0].tempo == 1.0 and trilhas[0].rosto.lado_px == 120  # melhor quadro da trilha
    assert float(trilhas[0].centro() @ a) > 0.99
    assert float(np.linalg.norm(trilhas[1].centro())) == pytest.approx(1.0)


def test_jpeg_tem_jfif_e_hash(tmp_path):
    img = np.zeros((40, 30, 3), dtype=np.uint8)
    img[:, :, 0] = 200
    sha = mt.jpeg(img, tmp_path / "r.jpg")
    dados = (tmp_path / "r.jpg").read_bytes()
    assert dados[2:4] == b"\xff\xe0" and sha == hashlib.sha256(dados).hexdigest()
    lida = mt.ler_imagem(tmp_path / "r.jpg")
    assert lida.shape == (40, 30, 3) and abs(int(lida[20, 15, 0]) - 200) < 10


def test_config_padrao_rostos():
    c = Config()
    assert c.rostos.detector == "det_10g.onnx" and c.rostos.device.startswith("cuda")


_MODELOS = Path(__file__).resolve().parents[1] / "data" / "modelos" / "rostos"


@pytest.mark.skipif(not (_MODELOS / "det_10g.onnx").is_file(), reason="modelos de rosto não baixados")
def test_motor_real_sem_rosto(tmp_path):
    m = mt.Motor(Rostos(device="cpu", dir_modelos=_MODELOS, threads=2))
    assert m.versao.startswith("insightface:det_10g@5838f7fe+w600k_r50@")
    img = np.full((300, 400, 3), 128, dtype=np.uint8)
    assert m.rostos(img) == []


# ─── Etapa 2: rostos do caso (motor falso, arquivos sintéticos) ──────────────


def _ffmpeg(*args: str) -> None:
    import subprocess

    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def midias(tmp_path_factory) -> dict[str, Path]:
    import shutil

    d = tmp_path_factory.mktemp("rostos")
    m = {"vermelha": d / "vermelha.jpg", "azul": d / "azul.png", "video": d / "video.mp4", "lixo": d / "lixo.jpg"}
    _ffmpeg("-f", "lavfi", "-i", "color=c=red:s=400x300", "-frames:v", "1", str(m["vermelha"]))
    _ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=400x300", "-frames:v", "1", str(m["azul"]))
    _ffmpeg("-f", "lavfi", "-i", "color=c=green:s=320x240:d=3", "-c:v", "mpeg4", str(m["video"]))
    m["lixo"].write_bytes(b"isto nao e imagem")
    m["copia"] = d / "copia.jpg"
    shutil.copy(m["vermelha"], m["copia"])
    return m


class MotorFalso:
    """Um rosto bom em cada imagem vermelha ou quadro verde; nenhum na azul. O vetor depende da cor."""

    versao = "falso:1"
    dispositivo = "cpu"

    def __init__(self, cfg: Rostos | None = None, base: Path | None = None, *, falhar: bool = False):
        self.cfg = cfg or Rostos(video_fps=1.0)
        self.falhar = falhar
        self.chamadas = 0

    def rostos(self, img: np.ndarray) -> list[mt.Rosto]:
        self.chamadas += 1
        if self.falhar:
            raise RuntimeError("falha simulada")
        h, w = img.shape[:2]
        cor = img[h // 2, w // 2].astype(float)
        if cor[2] > 150:  # azul: sem rosto
            return []
        x, y = w * 0.2, h * 0.2
        r = mt.Rosto((x, y, x + 100, y + 100), np.add(mt.ARCFACE_PONTOS, (x, y)), 0.9, w, h)
        r.nitidez, r.yaw, r.pitch = 100.0, 0.0, 0.0
        r.vetor = _unit(*(cor + 1))
        return [r]


def _anexo(conn, audio_id: int, seq: int, tipo: str, arquivo: Path | None) -> int:
    sha = hashlib.sha256(arquivo.read_bytes()).hexdigest().upper() if arquivo and arquivo.exists() else None
    return conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, sha256, arquivo_local) VALUES (?,?,?,?,?)",
        (audio_id, seq, tipo, sha, str(arquivo) if arquivo else None),
    ).lastrowid


def _montar(conn, m) -> dict[str, int]:
    ids = {
        "vermelha": _anexo(conn, 1, 1, "imagem", m["vermelha"]),
        "copia": _anexo(conn, 2, 1, "imagem", m["copia"]),
        "azul": _anexo(conn, 3, 1, "imagem", m["azul"]),
        "video": _anexo(conn, 4, 1, "video", m["video"]),
        "lixo": _anexo(conn, 5, 1, "imagem", m["lixo"]),
        "sumiu": _anexo(conn, 6, 1, "imagem", Path("/nao/existe")),
        "figurinha": _anexo(conn, 7, 1, "figurinha", m["vermelha"]),
    }
    ids["perfil"] = conn.execute(
        "INSERT INTO fotos_perfil(fonte_id, app, chave, sha256, arquivo_local, hash_ok) VALUES (1, 'whatsapp', "
        "'5527999990000@s.whatsapp.net', ?, ?, 1)",
        (hashlib.sha256(m["vermelha"].read_bytes()).hexdigest(), str(m["vermelha"])),
    ).lastrowid
    conn.commit()
    return ids


def test_detectar_examina_cada_conteudo_uma_vez(banco, midias):
    from kinsight import rostos as rs
    from kinsight.rostos import deteccao as dt

    ids = _montar(banco, midias)
    fila = dt.fila(banco)
    assert {i.tipo for i in fila} == {"imagem", "video", "perfil"}
    assert ids["figurinha"] not in {i.anexo_id for i in fila}  # figurinhas ficam de fora
    motor = MotorFalso()
    st = dt.detectar(banco, motor, fila)
    # vermelha, cópia e foto de perfil têm o mesmo conteúdo: um exame só
    assert st.examinados == 4 and st.herdados == 2 and st.sem_arquivo == 1
    assert st.com_rosto == 2 and st.sem_rosto == 1 and st.ilegiveis == 1 and not st.erros
    exames = {r["status"]: r for r in banco.execute("SELECT * FROM rosto_arquivos")}
    assert set(exames) == {"ok", "sem_rosto", "ilegivel"}
    assert (
        banco.execute(
            "SELECT count(DISTINCT arquivo_id) FROM rosto_origens WHERE anexo_id IN (?, ?) OR foto_id = ?",
            (ids["vermelha"], ids["copia"], ids["perfil"]),
        ).fetchone()[0]
        == 1
    )
    # vídeo: o mesmo rosto nos 3 quadros vira uma trilha, com o quadro inteiro guardado
    v = banco.execute(
        """SELECT r.* FROM rostos r JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id
                         WHERE o.anexo_id = ?""",
        (ids["video"],),
    ).fetchall()
    assert len(v) == 1 and v[0]["n_quadros"] == 3 and v[0]["quadro"] and v[0]["tempo"] is not None
    # recortes na pasta do caso, com SHA-256 conferindo
    from kinsight.midia import pasta_do_caso

    for r in banco.execute("SELECT * FROM rostos"):
        p = pasta_do_caso(banco) / r["recorte"]
        assert (
            r["recorte"].startswith("midia/rostos/")
            and hashlib.sha256(p.read_bytes()).hexdigest() == r["recorte_sha256"]
        )
        assert json.loads(r["caixa"])[0] == pytest.approx(0.2, abs=0.01) and r["qualidade"] == "boa"
        assert np.frombuffer(r["vetor"], dtype=np.float32).shape == (3,)
    s = rs.situacao(banco)
    assert s["pendentes"] == 1 and s["por_origem"]["perfil"] == {"com_arquivo": 1, "examinados": 1, "pendentes": 0}
    assert s["rostos"]["boa"] == 2
    # segunda passada: só o que ficou pendente (o anexo sem arquivo); nada é examinado de novo
    chamadas = motor.chamadas
    st2 = dt.detectar(banco, motor, dt.fila(banco))
    assert st2.examinados == 0 and st2.sem_arquivo == 1 and motor.chamadas == chamadas
    # anexo novo com conteúdo já examinado só ganha a ligação
    novo = _anexo(banco, 8, 1, "imagem", midias["vermelha"])
    banco.commit()
    st3 = dt.detectar(banco, motor, dt.fila(banco, anexos=[novo]))
    assert st3.herdados == 1 and motor.chamadas == chamadas
    assert len(rs.do_anexo(banco, novo)) == 1


def test_refazer_so_os_erros(banco, midias):
    from kinsight.rostos import deteccao as dt

    ids = _montar(banco, midias)
    dt.detectar(banco, MotorFalso(falhar=True), dt.fila(banco, videos=False, perfis=False))
    erros = banco.execute("SELECT count(*) FROM rosto_arquivos WHERE status = 'erro'").fetchone()[0]
    assert erros == 2  # vermelha e azul
    assert [i.anexo_id for i in dt.fila(banco, videos=False, perfis=False)] == [ids["sumiu"]]  # o resto tem exame
    st = dt.detectar(banco, MotorFalso(), dt.fila(banco, videos=False, perfis=False, pendentes=False), refazer=True)
    assert st.examinados == 2 and st.com_rosto == 1
    assert banco.execute("SELECT count(*) FROM rosto_arquivos WHERE status = 'erro'").fetchone()[0] == 0
    # exame que deu certo não é refeito
    st = dt.detectar(banco, MotorFalso(), dt.fila(banco, videos=False, perfis=False, pendentes=False), refazer=True)
    assert st.examinados == 0


def test_api_rostos(api, rico, midias):
    from kinsight.rostos import deteccao as dt

    ids = _montar(rico, midias)
    dt.detectar(rico, MotorFalso(), dt.fila(rico))
    s = api.get("/api/rostos/situacao").json()
    assert s["rostos"]["boa"] == 2 and "não perícia" in s["aviso"]
    r = api.get(f"/api/rostos/anexo/{ids['vermelha']}").json()
    assert r["exame"]["status"] == "ok" and len(r["rostos"]) == 1 and "vetor" not in r["rostos"][0]
    rid = r["rostos"][0]["id"]
    img = api.get(f"/api/rostos/{rid}/recorte")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg" and img.content[:2] == b"\xff\xd8"
    assert api.get(f"/api/rostos/{rid}/quadro").status_code == 404  # imagem não tem quadro
    vid = api.get(f"/api/rostos/anexo/{ids['video']}").json()["rostos"][0]
    assert vid["tem_quadro"] and api.get(f"/api/rostos/{vid['id']}/quadro").status_code == 200
    rico.execute("UPDATE rostos SET recorte = '../../caso.db' WHERE id = ?", (rid,))
    rico.commit()
    assert api.get(f"/api/rostos/{rid}/recorte").status_code == 404  # só dentro de midia/rostos
    assert api.get("/api/processamento").json()["rostos"]["pendentes"] == 1


def _no_zip_google_live(conn) -> dict[str, int]:
    """Anexos que a contagem antiga deixava de fora ou contava errado: imagem dentro de um zip (sem arquivo solto),
    imagem e vídeo do Google Fotos (também em zip) e o vídeo de uma Live Photo do Google Fotos."""
    conn.execute(
        "INSERT INTO fonte_arquivos(id, fonte_id, zip_nome, zip_caminho, tamanho) VALUES (1, 1, 'z.zip', '/z.zip', 9)"
    )
    conn.execute("UPDATE audios SET app = 'google_fotos' WHERE id IN (9, 10)")

    def no_zip(audio_id: int, tipo: str, seq: int = 1, vinculo: str | None = None) -> int:
        return conn.execute(
            "INSERT INTO anexos(audio_id, seq, tipo, contentor_id, contentor_offset, contentor_tamanho, vinculo) "
            "VALUES (?, ?, ?, 1, 0, 9, ?)",
            (audio_id, seq, tipo, vinculo),
        ).lastrowid

    ids = {
        "zip": no_zip(8, "imagem"),
        "gf_imagem": no_zip(9, "imagem"),
        "gf_video": no_zip(10, "video"),
        "gf_live": no_zip(9, "video", seq=2, vinculo="live"),
    }
    conn.commit()
    return ids


def test_situacao_conta_zip_e_google_fotos(banco, midias):
    from kinsight import rostos as rs
    from kinsight.rostos import deteccao as dt

    _montar(banco, midias)
    ids = _no_zip_google_live(banco)
    s = rs.situacao(banco)
    # imagem no zip conta; Google Fotos e Live ficam fora
    assert s["por_origem"]["imagem"]["pendentes"] == 6 and s["por_origem"]["video"]["pendentes"] == 1
    g = rs.situacao(banco, google_fotos=True)
    assert g["por_origem"]["imagem"]["pendentes"] == 7  # + a imagem do Google Fotos
    assert g["por_origem"]["video"]["pendentes"] == 2  # + o vídeo do Google Fotos; o da Live continua fora
    # a fila bate com a contagem, com e sem o Google Fotos
    sem = {i.anexo_id for i in dt.fila(banco, perfis=False)}
    com = {i.anexo_id for i in dt.fila(banco, perfis=False, google_fotos=True)}
    assert ids["zip"] in sem and not sem & {ids["gf_imagem"], ids["gf_video"], ids["gf_live"]}
    assert com - sem == {ids["gf_imagem"], ids["gf_video"]}
    assert len(sem) == 7 and len(com) == 9


def test_central_rostos_por_tipo_e_google_fotos(api, rico, midias):
    _montar(rico, midias)
    _no_zip_google_live(rico)
    r = api.get("/api/processamento").json()["rostos"]
    assert r["por_tipo"] == {"imagem": 6, "video": 1, "perfil": 1} and r["pendentes"] == 8
    r = api.get("/api/processamento", params={"google_fotos": True}).json()["rostos"]
    assert r["por_tipo"] == {"imagem": 7, "video": 2, "perfil": 1} and r["pendentes"] == 10
    assert r["com_arquivo"] == 10 and r["feitos"] == 0


def test_operacao_detectar_rostos(cfg, inst, caso, banco, midias, monkeypatch):
    from kinsight import tarefas
    from kinsight.casos import abrir_caso, ler_config
    from kinsight.tarefas.base import operacao

    _montar(banco, midias)
    monkeypatch.setattr(mt, "Motor", MotorFalso)
    op = operacao("detectar_rostos")
    pr = op.Params.model_validate({})
    prev = op.prever(pr, banco, ler_config(banco, caso.nome))
    assert prev["por_tipo"] == {"imagem": 5, "video": 1, "perfil": 1} and prev["segundos"] > 0
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "detectar_rostos", {}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["examinados"] == 4 and fim["resultado"]["motor"] == "falso:1"
    conn = abrir_caso(caso)
    try:
        assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'detectar_rostos'").fetchone()[0] == 1
    finally:
        conn.close()


def test_redimensionar_confere_com_amostrar():
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, (90, 160, 3), dtype=np.uint8)
    f = 640 / 160
    a = mt._redimensionar(img, f, 640, 640)
    b = mt._amostrar(img, np.array([[f, 0, 0], [0, f, 0]]), 640, 640)
    # mesma interpolação; na borda de baixo/direita o _amostrar põe preto fora da imagem
    assert np.abs(a[:356, :636].astype(int) - b[:356, :636].astype(int)).max() <= 1
    assert (a[360:] == 0).all()


# ─── Preparo: modelos conferidos pelo SHA-256 e troca do onnxruntime ─────────


def _zip_falso(tmp_path, conteudos: dict[str, bytes]) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nome, dados in conteudos.items():
            z.writestr(nome, dados)
        z.writestr("genderage.onnx", b"idade e genero")
    return buf.getvalue()


def _servir_zip(monkeypatch, dados: bytes):
    import contextlib

    import httpx

    class Resp:
        def __init__(self):
            self.headers = {"content-length": str(len(dados))}

        def raise_for_status(self):
            pass

        def iter_bytes(self, n):
            yield from (dados[i : i + n] for i in range(0, len(dados), n))

    chamadas = []

    @contextlib.contextmanager
    def stream(metodo, url, **kw):
        chamadas.append(url)
        yield Resp()

    monkeypatch.setattr(httpx, "stream", stream)
    return chamadas


def test_baixar_modelos_confere_sha(tmp_path, monkeypatch):
    from kinsight.rostos import instalacao as ins

    det, vet = b"detector" * 100, b"vetor" * 100
    monkeypatch.setattr(
        ins,
        "MODELOS",
        {"det_10g.onnx": hashlib.sha256(det).hexdigest(), "w600k_r50.onnx": hashlib.sha256(vet).hexdigest()},
    )
    chamadas = _servir_zip(monkeypatch, _zip_falso(tmp_path, {"det_10g.onnx": det, "w600k_r50.onnx": vet}))
    pasta = tmp_path / "modelos"
    assert ins.situacao_modelos(pasta) == {"det_10g.onnx": "ausente", "w600k_r50.onnx": "ausente"}
    assert ins.baixar_modelos(pasta) == {"det_10g.onnx": "ok", "w600k_r50.onnx": "ok"}
    assert sorted(p.name for p in pasta.iterdir()) == ["det_10g.onnx", "w600k_r50.onnx"]  # sem idade/gênero
    ins.baixar_modelos(pasta)
    assert len(chamadas) == 1  # já confere: não baixa de novo
    (pasta / "w600k_r50.onnx").write_bytes(b"adulterado")
    assert ins.situacao_modelos(pasta)["w600k_r50.onnx"] == "divergente"
    ins.baixar_modelos(pasta)
    assert ins.situacao_modelos(pasta)["w600k_r50.onnx"] == "ok"


def test_baixar_modelos_recusa_sha_errado(tmp_path, monkeypatch):
    from kinsight.rostos import instalacao as ins

    monkeypatch.setattr(ins, "MODELOS", {"det_10g.onnx": "0" * 64})
    _servir_zip(monkeypatch, _zip_falso(tmp_path, {"det_10g.onnx": b"outro"}))
    with pytest.raises(RuntimeError, match="não confere"):
        ins.baixar_modelos(tmp_path / "m")
    assert not (tmp_path / "m" / "det_10g.onnx").exists()


@pytest.mark.parametrize(
    ("instalados", "esperado"),
    [
        ({"onnxruntime": "1.30.0"}, [["uninstall", "-y", "onnxruntime"], ["install", "onnxruntime-gpu==1.30.0"]]),
        (
            {"onnxruntime": "1.30.0", "onnxruntime-gpu": "1.30.0"},
            [
                ["uninstall", "-y", "onnxruntime"],
                ["install", "--force-reinstall", "--no-deps", "onnxruntime-gpu==1.30.0"],
            ],
        ),
        ({"onnxruntime-gpu": "1.30.0"}, []),
    ],
)
def test_trocar_para_gpu(monkeypatch, instalados, esperado):
    from kinsight.rostos import instalacao as ins

    monkeypatch.setattr(ins, "onnxruntime_instalado", lambda: {"pacotes": instalados, "provedores": [], "gpu": False})
    monkeypatch.setattr(ins, "curand_instalado", lambda: True)
    feitos = []
    ins.trocar_para_gpu(pip=feitos.append)
    assert feitos == esperado


def test_trocar_para_gpu_instala_a_curand_que_falta(monkeypatch):
    from kinsight.rostos import instalacao as ins

    gpu = {"pacotes": {"onnxruntime-gpu": "1.31.1"}, "provedores": [], "gpu": False}
    monkeypatch.setattr(ins, "onnxruntime_instalado", lambda: gpu)
    monkeypatch.setattr(ins, "curand_instalado", lambda: False)
    feitos = []
    ins.trocar_para_gpu(pip=feitos.append)
    assert feitos == [["install", "nvidia-curand"]]


def test_avisos_de_rostos(tmp_path, monkeypatch):
    from kinsight.rostos import instalacao as ins

    cfg = Config(rostos=Rostos(dir_modelos=tmp_path))
    monkeypatch.setattr(ins, "ha_gpu_nvidia", lambda: True)
    monkeypatch.setattr(ins, "pacotes_onnxruntime", lambda: {"onnxruntime": "1.30.0"})
    assert [a["tipo"] for a in ins.avisos(cfg)] == ["modelos", "gpu"]
    for n in ("det_10g.onnx", "w600k_r50.onnx"):
        (tmp_path / n).write_bytes(b"x")
    assert [a["tipo"] for a in ins.avisos(cfg)] == ["gpu"]
    monkeypatch.setattr(ins, "pacotes_onnxruntime", lambda: {"onnxruntime-gpu": "1.30.0"})
    assert ins.avisos(cfg) == []
    # o pip pôs o da CPU de volta por cima do da GPU
    monkeypatch.setattr(ins, "pacotes_onnxruntime", lambda: {"onnxruntime": "1.30.0", "onnxruntime-gpu": "1.30.0"})
    assert [a["tipo"] for a in ins.avisos(cfg)] == ["gpu"]
    monkeypatch.setattr(ins, "ha_gpu_nvidia", lambda: False)  # sem GPU: CPU é o esperado
    assert ins.avisos(cfg) == []
    assert ins.avisos(Config(rostos=Rostos(dir_modelos=tmp_path, device="cpu"))) == []


# ─── hwaccel CUDA, fallback e progresso/cancelamento por quadro ──────────────


class _ProcFalso:
    def __init__(self, args, quadros, rc=0):
        self.args = args
        self.stdout = _StreamFalso(quadros)
        self.returncode = rc
        self.morto = False
        self.esperou = False

    def kill(self):
        self.morto = True

    def wait(self, timeout=None):
        self.esperou = True
        return self.returncode


class _StreamFalso:
    def __init__(self, dados):
        self._buf = dados
        self._pos = 0
        self.fechado = False

    def read(self, n):
        out = self._buf[self._pos : self._pos + n]
        self._pos += len(out)
        return out

    def close(self):
        self.fechado = True


def _sonda_video_falsa(w=4, h=4, duracao=3.0):
    from kinsight.midia.motores import Sonda

    return Sonda(tipo="video", largura=w, altura=h, duracao=duracao)


def test_ler_quadros_fallback_cuda_para_cpu_e_cache(monkeypatch):
    from kinsight.rostos import motor as mt

    monkeypatch.setattr(mt, "_hwaccel_cuda", None)
    monkeypatch.setattr(mt, "_programa", lambda _n, fallback: fallback)
    monkeypatch.setattr(mt, "sondar", lambda _p: _sonda_video_falsa(4, 4, 3.0))

    raw_3 = b"".join(bytes([i]) * (4 * 4 * 3) for i in (1, 2, 3))
    chamadas = []

    def popen_falso(args, **_kw):
        chamadas.append(args)
        if "-hwaccel" in args:
            return _ProcFalso(args, b"", rc=187)
        return _ProcFalso(args, raw_3, rc=0)

    monkeypatch.setattr(mt.subprocess, "Popen", popen_falso)
    cfg = Rostos(device="cuda:0", video_fps=1.0, lado_max=1280)

    qs = list(mt.ler_quadros("v.mp4", cfg))
    assert [t for t, _ in qs] == [0.0, 1.0, 2.0]
    assert [int(img[0, 0, 0]) for _, img in qs] == [1, 2, 3]
    assert len(chamadas) == 2
    assert "-hwaccel" in chamadas[0]
    assert "-hwaccel" not in chamadas[1]
    assert mt._hwaccel_cuda is False

    # Segunda chamada vai direto na CPU sem tentar CUDA de novo
    chamadas.clear()
    qs2 = list(mt.ler_quadros("v.mp4", cfg))
    assert len(qs2) == 3
    assert len(chamadas) == 1
    assert "-hwaccel" not in chamadas[0]


def test_ler_quadros_fallback_no_meio_sem_duplicar(monkeypatch):
    from kinsight.rostos import motor as mt

    monkeypatch.setattr(mt, "_hwaccel_cuda", None)
    monkeypatch.setattr(mt, "_programa", lambda _n, fallback: fallback)
    monkeypatch.setattr(mt, "sondar", lambda _p: _sonda_video_falsa(4, 4, 3.0))

    q1 = bytes([10]) * (4 * 4 * 3)
    raw_3 = b"".join(bytes([v]) * (4 * 4 * 3) for v in (10, 20, 30))

    def popen_falso(args, **_kw):
        if "-hwaccel" in args:
            return _ProcFalso(args, q1, rc=1)
        return _ProcFalso(args, raw_3, rc=0)

    monkeypatch.setattr(mt.subprocess, "Popen", popen_falso)
    cfg = Rostos(device="cuda:0", video_fps=1.0, lado_max=1280)

    qs = list(mt.ler_quadros("v.mp4", cfg))
    assert [t for t, _ in qs] == [0.0, 1.0, 2.0]
    assert [int(img[0, 0, 0]) for _, img in qs] == [10, 20, 30]


def test_ler_quadros_arquivo_corrompido_nao_envenena_cache(monkeypatch):
    from kinsight.rostos import motor as mt

    monkeypatch.setattr(mt, "_hwaccel_cuda", None)
    monkeypatch.setattr(mt, "_programa", lambda _n, fallback: fallback)
    monkeypatch.setattr(mt, "sondar", lambda _p: _sonda_video_falsa(4, 4, 3.0))
    monkeypatch.setattr(mt.subprocess, "Popen", lambda args, **_kw: _ProcFalso(args, b"", rc=1))

    cfg = Rostos(device="cuda:0", video_fps=1.0, lado_max=1280)
    with pytest.raises(ValueError, match="ilegível"):
        list(mt.ler_quadros("corrompido.mp4", cfg))
    assert mt._hwaccel_cuda is None


def test_ler_quadros_cpu_nao_usa_hwaccel(monkeypatch):
    from kinsight.rostos import motor as mt

    monkeypatch.setattr(mt, "_hwaccel_cuda", None)
    monkeypatch.setattr(mt, "_programa", lambda _n, fallback: fallback)
    monkeypatch.setattr(mt, "sondar", lambda _p: _sonda_video_falsa(4, 4, 1.0))

    chamadas = []

    def popen_falso(args, **_kw):
        chamadas.append(args)
        return _ProcFalso(args, bytes([5]) * (4 * 4 * 3), rc=0)

    monkeypatch.setattr(mt.subprocess, "Popen", popen_falso)
    cfg = Rostos(device="cpu", video_fps=1.0, lado_max=1280)
    qs = list(mt.ler_quadros("v.mp4", cfg))
    assert len(qs) == 1
    assert len(chamadas) == 1
    assert "-hwaccel" not in chamadas[0]


def test_trilhas_video_cancelamento_mata_ffmpeg_sem_fallback(monkeypatch):
    from kinsight.rostos import motor as mt
    from kinsight.tarefas.base import Cancelada

    monkeypatch.setattr(mt, "_hwaccel_cuda", None)
    monkeypatch.setattr(mt, "_programa", lambda _n, fallback: fallback)
    monkeypatch.setattr(mt, "sondar", lambda _p: _sonda_video_falsa(4, 4, 3.0))

    procs = []
    raw_3 = b"".join(bytes([i]) * (4 * 4 * 3) for i in (1, 2, 3))

    def popen_falso(args, **_kw):
        p = _ProcFalso(args, raw_3, rc=0)
        procs.append(p)
        return p

    monkeypatch.setattr(mt.subprocess, "Popen", popen_falso)

    class _MotorFalso:
        cfg = Rostos(device="cuda:0", video_fps=1.0, lado_max=1280)

        def rostos(self, _img):
            return []

    def cancelar_no_primeiro(q):
        if q == 1:
            raise Cancelada()

    with pytest.raises(Cancelada):
        mt.trilhas_video(_MotorFalso(), "v.mp4", ao_quadro=cancelar_no_primeiro)

    assert len(procs) == 1  # não caiu em fallback CPU
    assert procs[0].morto is True
    assert procs[0].esperou is True


def test_detectar_propaga_cancelada_e_reporta_progresso_no_video(banco, tmp_path, monkeypatch):
    import kinsight.rostos.deteccao as dt
    from kinsight.anexos_io import Origem
    from kinsight.rostos.deteccao import Item, detectar
    from kinsight.tarefas.base import Cancelada

    video = tmp_path / "v.mp4"
    video.write_bytes(b"fake")
    anexo_id = _anexo(banco, 4, 1, "video", video)
    banco.commit()
    monkeypatch.setattr(dt, "sondar", lambda _p: _sonda_video_falsa(4, 4, 3.0))

    def trilhas_falsas(_motor, _caminho, *, ao_quadro=None, **_kw):
        for q in (1, 2, 3):
            if ao_quadro:
                ao_quadro(q)
        return [], 3

    monkeypatch.setattr(dt, "trilhas_video", trilhas_falsas)

    class _MotorFalso:
        versao = "fake@1"
        cfg = Rostos(device="cpu", video_fps=1.0, video_max_quadros=10, lado_max=1280)

    eventos = []

    def progresso(feito, total, det=None):
        eventos.append((feito, total, det))

    chamadas_canc = 0

    def cancelado():
        nonlocal chamadas_canc
        chamadas_canc += 1
        if chamadas_canc == 2:  # 1ª entre itens, 2ª no 1º quadro do vídeo
            raise Cancelada()

    item = Item("video", Origem(arquivo=str(video)), "a" * 64, anexo_id=anexo_id)
    with pytest.raises(Cancelada):
        detectar(banco, _MotorFalso(), [item], progresso=progresso, cancelado=cancelado)

    assert banco.execute("SELECT COUNT(*) FROM rosto_arquivos").fetchone()[0] == 0
    assert eventos == [(0, 1, None)]

    # Sem cancelamento: progresso é reportado a cada quadro do vídeo
    eventos.clear()
    detectar(banco, _MotorFalso(), [item], progresso=progresso)
    assert (0, 1, "vídeo: quadro 1/3") in eventos
    assert (0, 1, "vídeo: quadro 2/3") in eventos
    assert (0, 1, "vídeo: quadro 3/3") in eventos
    assert eventos[-1] == (1, 1, None)
