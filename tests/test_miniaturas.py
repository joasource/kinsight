"""Miniaturas da galeria feitas antes (tarefa ``preparar_miniaturas``)."""

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from kinsight import processamento, tarefas
from kinsight.casos import abrir_caso
from kinsight.midia import arquivos

pytestmark = pytest.mark.skipif(not all(shutil.which(p) for p in ("ffmpeg", "pdftoppm")), reason="sem ffmpeg/poppler")

PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj "
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"
)


# Cifrado com senha de abertura (/O e /U que a senha vazia não confere): o poppler responde "Incorrect password".
PDF_COM_SENHA = PDF.split(b"\ntrailer")[0] + (
    b" 4 0 obj<</Filter/Standard/V 1/R 2/P -4/O<" + b"11" * 32 + b">/U<" + b"22" * 32 + b">>>endobj\n"
    b"trailer<</Root 1 0 R/Encrypt 4 0 R/ID[<" + b"33" * 16 + b"><" + b"33" * 16 + b">]>>\n%%EOF"
)


@pytest.fixture
def midias(tmp_path) -> dict[str, Path]:
    v = {"foto": tmp_path / "foto.png", "outra": tmp_path / "outra.png", "doc": tmp_path / "doc.pdf"}
    for nome, cor in (("foto", "red"), ("outra", "blue")):
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={cor}:s=600x400", "-frames:v", "1", v[nome]],
            check=True,
        )
    v["doc"].write_bytes(PDF)
    v["estragada"] = tmp_path / "estragada.jpg"
    v["estragada"].write_bytes(b"nada")
    return v


def _anexo(conn, audio_id: int, seq: int, arquivo: Path, tipo="imagem", vinculo=None) -> int:
    return conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, sha256, arquivo_local, vinculo) VALUES (?,?,?,?,?,?,?)",
        (audio_id, seq, tipo, arquivo.name, hashlib.sha256(arquivo.read_bytes()).hexdigest(), str(arquivo), vinculo),
    ).lastrowid


def _rodar(cfg, inst, caso, **parametros) -> dict:
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "preparar_miniaturas", parametros, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    return fim["resultado"]


def test_tarefa_faz_so_o_que_falta_uma_vez_por_conteudo(cfg, inst, caso, banco, midias):
    primeira = _anexo(banco, 1, 1, midias["foto"])
    _anexo(banco, 2, 1, midias["foto"])  # mesmo conteúdo
    _anexo(banco, 1, 2, midias["doc"], "documento")
    _anexo(banco, 1, 3, midias["estragada"])
    _anexo(banco, 1, 4, midias["outra"], "video", "live")  # vídeo da Live Photo: a galeria não usa
    _anexo(banco, 2, 2, midias["outra"], "figurinha")  # a galeria mostra o próprio arquivo
    banco.commit()
    assert processamento.situacao(banco, cfg)["miniaturas"] == {
        "midias": 3,
        "prontas": 0,
        "com_senha": 0,
        "pendentes": 3,
    }
    assert "miniaturas" not in processamento.situacao(banco, cfg, conversas=[1])

    r = _rodar(cfg, inst, caso, paralelo=4)
    assert (r["feitas"], r["ja_existiam"], r["falhas"]) == (2, 0, 1), r
    assert processamento.situacao(banco, cfg)["miniaturas"] == {
        "midias": 3,
        "prontas": 2,
        "com_senha": 0,
        "pendentes": 1,
    }
    # a galeria recebe o mesmo arquivo que a tarefa fez
    pronta = arquivos.miniatura(banco, primeira)
    assert pronta is not None and pronta.parent.parent.name == "miniaturas"
    assert banco.execute("SELECT count(*) FROM auditoria WHERE acao = 'preparar_miniaturas'").fetchone()[0] == 1

    r = _rodar(cfg, inst, caso, paralelo=1)  # a que falhou é tentada de novo; as feitas não
    assert (r["feitas"], r["ja_existiam"], r["falhas"]) == (0, 2, 1), r


def test_filtra_por_fonte_e_a_previa_conta(cfg, banco, midias):
    from kinsight.casos import ConfigCaso
    from kinsight.tarefas.base import operacao

    _anexo(banco, 1, 1, midias["foto"])
    banco.commit()
    fonte = banco.execute("SELECT fonte_id FROM audios WHERE id = 1").fetchone()[0]
    op = operacao("preparar_miniaturas")
    r = op.prever(op.Params(fonte_id=fonte), banco, ConfigCaso(nome="x"))
    assert (r["miniaturas"], r["ja_existem"], r["bytes"] > 0) == (1, 0, True)
    assert op.prever(op.Params(fonte_id=fonte + 99), banco, ConfigCaso(nome="x"))["miniaturas"] == 0


def test_heic_da_tarefa_nao_ocupa_o_cache_do_visualizador(tmp_path, monkeypatch):
    from kinsight.anexos_io import Origem
    from kinsight.midia import legivel

    jpg = tmp_path / "x.jpg"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64", "-frames:v", "1", jpg], check=True
    )
    heic = tmp_path / "x.heic"
    heic.write_bytes(b"\0\0\0\x18ftypheic" + b"\0" * 20)
    monkeypatch.setattr(legivel, "_jpeg", lambda dados: jpg.read_bytes())
    cache = tmp_path / "cache"
    origem = Origem(arquivo=str(heic), cache=str(cache))
    assert arquivos.gerar_miniatura(origem, "imagem", "ab" * 16, tmp_path, guardar_heic=False) is not None
    assert not cache.exists()


def test_falha_passageira_e_tentada_de_novo(cfg, inst, caso, banco, midias, monkeypatch):
    """Leitura que falha de passagem não vira falha: a tarefa tenta de novo antes de contar."""
    _anexo(banco, 1, 1, midias["foto"])
    banco.commit()
    real, vezes = arquivos.gerar_miniatura, []

    def uma_vez_falha(*args, **kwargs):
        vezes.append(1)
        if len(vezes) == 1:
            raise OSError("zip não encontrado")
        return real(*args, **kwargs)

    monkeypatch.setattr(arquivos, "gerar_miniatura", uma_vez_falha)
    r = _rodar(cfg, inst, caso)
    assert (r["feitas"], r["falhas"], len(vezes)) == (1, 0, 2)


def test_pdf_com_senha_fica_a_parte_e_nao_e_tentado_de_novo(cfg, inst, caso, banco, midias, tmp_path, monkeypatch):
    protegido = tmp_path / "protegido.pdf"
    protegido.write_bytes(PDF_COM_SENHA)
    anexo = _anexo(banco, 1, 1, protegido, "documento")
    banco.commit()
    real, vezes = arquivos.motores._rodar, []

    def contar(args, **kwargs):
        vezes.append(args)
        return real(args, **kwargs)

    monkeypatch.setattr(arquivos.motores, "_rodar", contar)
    r = _rodar(cfg, inst, caso)
    assert (r["feitas"], r["com_senha"], r["falhas"], len(vezes)) == (0, 1, 0, 1), r  # sem segunda passada
    assert processamento.situacao(banco, cfg)["miniaturas"] == {
        "midias": 1,
        "prontas": 0,
        "com_senha": 1,
        "pendentes": 0,
    }
    r = _rodar(cfg, inst, caso)
    assert (r["feitas"], r["com_senha"], r["falhas"]) == (0, 1, 0), r
    assert arquivos.miniatura(banco, anexo) is None and arquivos.capa_pdf(banco, anexo) is None  # galeria
    assert len(vezes) == 1
