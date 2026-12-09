"""Pacote do caso com retorno do Google: índices, ``hashes_google.tsv`` e religação dos zips no destino."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest

from kinsight.anexos_io import referencia
from kinsight.casos import abrir_caso, criar_caso_para_pacote, obter_caso
from kinsight.export import pacote_caso as pc
from kinsight.ingest.google import acesso, interpretar, inventario
from tests.google_sintetico import PROTOCOLO, gerar_dados, internos_dados, internos_drive, internos_gmail
from tests.test_google_importar import rodar
from tests.test_pacote_caso import _empacotar, _rodar


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


@pytest.fixture
def google(cfg, inst, caso, conn, tmp_path):
    """Retorno com Gmail (anexo aninhado no mbox) e Drive (arquivo como membro do zip interno), já importado."""
    pasta = tmp_path / "retorno"
    gerar_dados(pasta, internos_dados() | internos_gmail() | internos_drive())
    rodar(cfg, inst, caso, conn, pasta=str(pasta))
    return pasta


def _indices(pasta: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((pasta / pc.INDICES).glob("*.idx"))}


def _importar_com_zips(cfg, inst, arquivo: str, mae: Path, pasta_zips: Path):
    novo = criar_caso_para_pacote(cfg, inst, arquivo, pasta_mae=mae, usuario="admin")
    c = abrir_caso(novo)
    try:
        params = {"arquivo": arquivo, "motivo": "recebido da DP", "pasta_zips": str(pasta_zips)}
        t = _rodar(cfg, inst, novo, c, "importar_pacote_caso", params)
    finally:
        c.close()
    assert t["estado"] == "concluida", t["erro"]
    return obter_caso(inst, novo.slug), t["resultado"]


def _abrir_um_de_cada(conn) -> None:
    """Um arquivo de cada forma: anexo de e-mail (aninhado: índice do interno e do mbox) e membro do zip interno."""
    aninhado = conn.execute(
        "SELECT a.id FROM anexos a JOIN fonte_arquivos f ON f.id = a.contentor_id WHERE f.categoria = 'mbox' LIMIT 1"
    ).fetchone()[0]
    membro = conn.execute("SELECT id FROM anexos WHERE contentor_membro IS NOT NULL LIMIT 1").fetchone()
    pares = [("anexos", aninhado)]
    if membro:
        pares.append(("anexos", membro[0]))
    item = conn.execute("SELECT id FROM audios WHERE contentor_membro IS NOT NULL LIMIT 1").fetchone()[0]
    pares.append(("audios", item))
    for tabela, i in pares:
        origem = referencia(conn, i, tabela)
        with origem.abrir() as f:
            dados = f.read()
        assert hashlib.sha256(dados).hexdigest().upper() == origem.sha256()


def test_previa_mostra_o_tamanho_dos_indices(google, caso, conn):
    tamanho = sum(p.stat().st_size for p in (caso.pasta / pc.INDICES).glob("*.idx"))
    com, sem = pc.previa(conn, caso.pasta), pc.previa(conn, caso.pasta, indices=False)
    assert com["indices"] == sem["indices"] == len(_indices(caso.pasta)) > 0
    assert com["indices_bytes"] == sem["indices_bytes"] == tamanho > 0
    assert com["bytes"] - sem["bytes"] == tamanho and com["arquivos"] - sem["arquivos"] == com["indices"]


def test_pacote_leva_indices_e_lista_de_hashes(google, cfg, inst, caso, conn):
    (caso.pasta / pc.INDICES / "interrompido.tmp").write_bytes(b"x")
    r = _empacotar(cfg, inst, caso, conn)
    originais = _indices(caso.pasta)
    assert r["indices"] == len(originais) > 0
    with zipfile.ZipFile(r["arquivo"]) as zf:
        nomes = zf.namelist()
        assert {n: hashlib.sha256(zf.read(n)).hexdigest() for n in nomes if n.startswith("caso/indices_google/")} == {
            f"caso/indices_google/{n}": h for n, h in originais.items()
        }
        assert not [n for n in nomes if n.endswith((".zip", ".tmp"))]
        tsv = zf.read("caso/hashes_google.tsv").decode("utf-8")
        assert "caso/hashes_google.tsv" in zf.read("SHA256SUMS").decode()
    registro = next(x for x in pc.ler_pacote(r["arquivo"])["arquivos"] if x["arquivo"] == "caso/hashes_google.tsv")
    assert registro["origem"] is None
    cab, *linhas = [linha.split("\t") for linha in tsv.splitlines()]
    linhas = [dict(zip(cab, linha, strict=True)) for linha in linhas]
    assert {x["nivel"] for x in linhas} == {"externo", "interno", "mbox", "pdf_hashes"}
    internos = [x for x in linhas if x["nivel"] == "interno"]
    assert all(x["comparacao"] == "confere" and x["sha512"] == x["sha512_google"] and x["dentro_de"] for x in internos)
    assert all(x["sha256"] for x in linhas if x["nivel"] in ("externo", "pdf_hashes"))
    assert tsv == pc.hashes_google(conn)  # determinístico

    sem = _empacotar(cfg, inst, caso, conn, indices=False)
    with zipfile.ZipFile(sem["arquivo"]) as zf:
        assert sem["indices"] == 0 and not [n for n in zf.namelist() if n.endswith(".idx")]
        assert "caso/hashes_google.tsv" in zf.namelist()


def test_importar_usa_os_indices_sem_refazer(google, cfg, inst, caso, conn, tmp_path, monkeypatch):
    r = _empacotar(cfg, inst, caso, conn)
    novo_lugar = tmp_path / "hd-novo" / "retorno"
    novo_lugar.parent.mkdir()
    google.rename(novo_lugar)
    (tmp_path / "hd-novo" / "a-lixo").mkdir()
    (tmp_path / "hd-novo" / "a-lixo" / f"{PROTOCOLO}-1.zip").write_bytes(b"outro arquivo")

    def refez(*_a, **_k):
        raise AssertionError("índice refeito no destino")

    monkeypatch.setattr(acesso, "indexar", refez)  # todos os caminhos (interno, mbox, membro) passam por aqui
    novo, res = _importar_com_zips(cfg, inst, r["arquivo"], tmp_path, tmp_path / "hd-novo")
    assert res["zips"] == res["zips_localizados"] > 0
    assert res["zips_internos"] == res["zips_internos_localizados"] > 0
    assert res["indices"] == r["indices"]
    antes = _indices(novo.pasta)
    assert antes == _indices(caso.pasta)
    c = abrir_caso(novo)
    try:
        for (cam,) in c.execute("SELECT zip_caminho FROM fonte_arquivos"):
            assert cam == str(novo_lugar / f"{PROTOCOLO}-1.zip")
        _abrir_um_de_cada(c)
        assert _indices(novo.pasta) == antes
        assert rodar(cfg, inst, novo, c, pasta=str(novo_lugar))["externos_lidos"] == 0
    finally:
        c.close()


def test_sem_indices_sao_refeitos_ao_abrir(google, cfg, inst, caso, conn, tmp_path):
    r = _empacotar(cfg, inst, caso, conn, indices=False)
    novo, res = _importar_com_zips(cfg, inst, r["arquivo"], tmp_path, google)
    assert res["indices"] == 0  # nenhum veio no pacote (a leitura de formatos depois da importação já pode ter refeito)
    for p in (novo.pasta / pc.INDICES).glob("*.idx"):
        p.unlink()
    c = abrir_caso(novo)
    try:
        _abrir_um_de_cada(c)
        assert _indices(novo.pasta)
    finally:
        c.close()
