"""Retorno do Google (etapa 4): arquivos do Drive em itens, versões, imagens embutidas, compartilhamento e ações."""

from __future__ import annotations

import hashlib
import json

import pytest

from kinsight.anexos_io import referencia
from kinsight.db import transaction
from kinsight.ingest.google import acessos, drive, inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from tests import google_sintetico as s
from tests.test_google_dados import contar, importar, rodar


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


@pytest.fixture
def importado(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_drive())
    return importar(cfg, inst, caso, conn, tmp_path / "g")


def item(conn, caminho):
    r = conn.execute(
        "SELECT * FROM audios WHERE app = 'google_drive' AND json_extract(detalhes, '$.drive.caminho') = ?", (caminho,)
    ).fetchone()
    return r, json.loads(r["detalhes"])["drive"]


def anexos(conn, item_id):
    return conn.execute("SELECT * FROM anexos WHERE audio_id = ? ORDER BY seq", (item_id,)).fetchall()


def abrir(conn, anexo_id):
    with referencia(conn, anexo_id).abrir() as f:
        return f.read()


def test_arquivos_viram_itens_por_pasta(conn, importado):
    f = importado[s.EMAIL]
    d = f["dados"]["drive"]
    assert (d["arquivos"], d["versoes"], d["recusados"]) == (6, 1, []), d
    assert contar(conn, "SELECT count(*) FROM audios WHERE app = 'google_drive'") == 6
    conversas = [r[0] for r in conn.execute("SELECT nome FROM conversas WHERE app = 'google_drive' ORDER BY nome")]
    assert conversas == ["Drive (raiz)", "Google Drive › Obra/Fotos"]

    r, det = item(conn, "Drive/contrato.pdf")
    assert (r["nome"], r["tipo"], r["ts_utc"]) == ("contrato.pdf", "documento", "2025-03-02T10:00:00Z")
    assert r["ts_fonte"] == "arquivo_modificado" and r["de_titular"] == 1 and r["remetente"] == s.EMAIL
    assert r["sha256"] == hashlib.sha256(s.PDF_DRIVE).hexdigest().upper() and det["ip_envio"] == s.IP_USUARIO
    assert det["compartilhado"] and det["compartilhamento"]["link_publico"] == "leitor"
    pessoas = {p["email"]: p for p in det["compartilhamento"]["pessoas"]}
    assert pessoas[s.EMAIL_TERCEIRO]["papel"] == "editor"
    assert pessoas[f"conta Google {s.GAIA_APAGADA}"]["apagada"]
    assert [v["igual"] for v in det["versoes"]] == [False, True]

    r1, det1 = item(conn, "Drive/contrato.pdf(1)")
    assert (r1["nome"], r1["deleted"], r1["estado_origem"]) == ("contrato.pdf", 1, "Lixeira do Drive")
    assert not det1.get("compartilhado")

    r, det = item(conn, "Drive/Obra/Fotos/foto.jpg")
    assert (r["tipo"], r["de_titular"], r["remetente"]) == ("imagem", 0, s.EMAIL_TERCEIRO)
    r, _ = item(conn, "Drive/Obra/Fotos/gravacao.mp3")
    assert r["tipo"] == "audio" and r["contentor_membro"] == "Drive/Obra/Fotos/gravacao.mp3"
    with referencia(conn, r["id"], "audios").abrir() as f2:
        assert f2.read() == s.AUDIO_DRIVE


def test_versoes_embutidas_e_earth_viram_anexos(conn, importado):
    r, _ = item(conn, "Drive/contrato.pdf")
    a = anexos(conn, r["id"])
    assert [x["nome"] for x in a] == ["contrato.pdf", "contrato (versão de 01/03/2025 06h00).pdf"]
    assert abrir(conn, a[0]["id"]) == s.PDF_DRIVE and abrir(conn, a[1]["id"]) == s.PDF_ANTIGO

    r, det = item(conn, "Drive/Minuta")
    assert (r["nome"], r["ext"], det["nativo"]) == ("Minuta.docx", "docx", "Documento Google (exportado como .docx)")
    a = anexos(conn, r["id"])
    assert [x["vinculo"] for x in a] == ["pasta", "embutida"] and abrir(conn, a[1]["id"]) == s.EMBUTIDA

    r, det = item(conn, "Drive/Terreno")
    assert r["nome"] == "Terreno.html" and "Earth" in det["nativo"]
    assert [x["vinculo"] for x in anexos(conn, r["id"])] == ["pasta", "miniatura", "miniatura"]

    resumo = drive.resumo(conn, importado[s.EMAIL]["fonte_id"])
    assert (resumo["arquivos"], resumo["pastas"], resumo["versoes_iguais"], resumo["versoes_anexo"]) == (6, 1, 1, 1)
    assert (resumo["miniaturas_ignoradas"], resumo["embutidas"], resumo["lixeira"]) == (1, 1, 1)
    assert (resumo["compartilhados"], resumo["link_publico"]) == (1, 1)


def test_atividade_e_acessos_so_da_conta(caso, conn, importado):
    fonte = importado[s.EMAIL]["fonte_id"]
    r, det = item(conn, "Drive/contrato.pdf")
    acoes = [(e["data"][:10], e["principal"], bool(e.get("propria"))) for e in det["atividade"]]
    assert acoes == [
        ("2025-03-01", "enviou", True),
        ("2025-03-02", "editou", True),
        ("2025-03-03", "abriu", True),
        ("2025-03-04", "abriu", False),
        ("2025-03-05", "renomeou", True),
    ]
    assert det["atividade"][3]["quem"] == s.EMAIL_TERCEIRO
    assert det["atividade"][4]["acao"] == f"renomeou (antes: rascunho.pdf); deu acesso a {s.EMAIL_TERCEIRO} (editor)"
    assert {m["data"] for m in det["mudancas"]} >= {"2025-03-04T09:00:00Z"}
    linhas = conn.execute(
        "SELECT tipo_original, ip, item_id FROM acessos_conta WHERE fonte_id = ? AND tipo = 'drive' ORDER BY ts_epoch",
        (fonte,),
    ).fetchall()
    # o IP de envio repete o registro "enviou": não soma
    assert [tuple(x) for x in linhas] == [
        ("Drive: enviou", s.IP_USUARIO, r["id"]),
        ("Drive: abriu", s.IP_USUARIO, r["id"]),
    ]
    from zoneinfo import ZoneInfo

    resumo = acessos.resumo(conn, ZoneInfo("America/Sao_Paulo"), fonte)
    assert resumo["acoes_drive"] == 2 and "drive" not in resumo["por_tipo"]


def test_reler_pula_e_flag_desliga(cfg, inst, caso, conn, importado):
    fonte = importado[s.EMAIL]["fonte_id"]
    antes = contar(conn, "SELECT count(*) FROM audios"), contar(conn, "SELECT count(*) FROM acessos_conta")
    r = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["drive"]
    assert (r["internos"], r["pulados"], r["arquivos"]) == (0, 2, 0)
    assert (contar(conn, "SELECT count(*) FROM audios"), contar(conn, "SELECT count(*) FROM acessos_conta")) == antes
    r = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte, drive=False)["fontes"][0]["dados"]
    assert r.get("drive") is None


def test_parte_repetida_nao_cria_item(cfg, inst, caso, conn, tmp_path):
    membros = s.internos_dados() | s.internos_drive()
    pre = f"{s.EMAIL}.{s.GAIA}"
    membros[f"{pre}.Drive.Drive_001.001.zip"] = membros[f"{pre}.Drive.Drive_001.zip"]
    s.gerar_dados(tmp_path / "g", membros)
    d = importar(cfg, inst, caso, conn, tmp_path / "g")[s.EMAIL]["dados"]["drive"]
    assert (d["arquivos"], d["repetidos"], d["alterados"]) == (6, 6, 0)
    linha = conn.execute(
        "SELECT detalhes FROM audios WHERE json_extract(detalhes, '$.drive.caminho') = 'Drive/contrato.pdf'"
    ).fetchone()
    assert len(json.loads(linha[0])["origem"]) == 2


def test_demais_adiado_nao_le_drive(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_drive())
    importar(cfg, inst, caso, conn, tmp_path / "g", demais="depois")
    assert contar(conn, "SELECT count(*) FROM audios WHERE app = 'google_drive'") == 0


def test_ip_de_envio_so_nao_repete_no_mesmo_momento(cfg, inst, caso, conn, importado):
    """O mesmo IP um dia depois, na mesma hora, é outra ação: o envio continua nos acessos."""
    fonte = importado[s.EMAIL]["fonte_id"]
    r, det = item(conn, "Drive/contrato.pdf")
    det["atividade"] = [
        {"data": "2025-03-02T09:00:00Z", "ip": det["ip_envio"], "propria": True, "principal": "abriu", "acao": "abriu"}
    ]
    det["criado"] = "2025-03-01T09:00:00Z"
    with transaction(conn):
        conn.execute(
            "UPDATE audios SET detalhes = json_set(detalhes, '$.drive', json(?)) WHERE id = ?",
            (json.dumps(det), r["id"]),
        )
    rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)
    nomes = conn.execute(
        "SELECT tipo_original FROM acessos_conta WHERE tipo = 'drive' AND item_id = ? ORDER BY ts_epoch", (r["id"],)
    ).fetchall()
    assert [n[0] for n in nomes] == ["Drive: enviou", "Drive: abriu"]


def test_zip_com_dado_invalido_e_recusado_sem_derrubar_a_importacao(cfg, inst, caso, conn, tmp_path, monkeypatch):
    def ruim(self, progresso):
        raise ValueError("posição negativa")

    monkeypatch.setattr(drive._Interno, "ler", ruim)
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_drive())
    d = importar(cfg, inst, caso, conn, tmp_path / "g")[s.EMAIL]["dados"]["drive"]
    assert d["recusados"] and all("posição negativa" in x for x in d["recusados"]), d
    assert d["internos"] == 0 and contar(conn, "SELECT count(*) FROM audios WHERE app = 'google_drive'") == 0
