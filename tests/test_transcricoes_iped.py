"""Transcrições do IPED (transcriptions.db), casadas pelo MD5 do áudio de qualquer fonte."""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.casos import abrir_caso
from kinsight.db import now_iso
from kinsight.ingest import reprocessar, transcricoes_iped
from kinsight.ingest.google.acesso import FluxoCorrompido
from kinsight.ingest.transcricoes_iped import importar_transcricoes, ler_base, validar_base
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr
from tests.apple_sintetico import gerar_retorno
from tests.test_apple_drive_whatsapp import OPUS1 as OPUS_APPLE
from tests.test_apple_drive_whatsapp import _drive
from tests.ufdr_sintetico import AUDIO_1, AUDIO_2, gerar_ufdr


def _md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest().upper()


def _base(caminho: Path, linhas: dict[str, tuple[str, float | None]]) -> Path:
    c = sqlite3.connect(caminho)
    c.execute("CREATE TABLE transcriptions(id TEXT PRIMARY KEY, text TEXT, score REAL)")
    c.executemany("INSERT INTO transcriptions VALUES (?,?,?)", [(k, t, s) for k, (t, s) in linhas.items()])
    c.commit()
    c.close()
    return caminho


@pytest.fixture
def ufdr_importado(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "ufdr")
    fid = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (str(ufdr), now_iso())
    ).lastrowid
    ingerir_ufdr(
        conn, ufdr, fonte_id=fid, pasta_midia=tmp_path / "midia", timezone="America/Sao_Paulo", gap_sessao_min=60
    )
    return conn, fid, ufdr


def _audios(conn):
    return conn.execute("SELECT * FROM audios WHERE tipo = 'audio' ORDER BY id").fetchall()


def test_base_invalida(tmp_path):
    ruim = tmp_path / "x.db"
    sqlite3.connect(ruim).execute("CREATE TABLE outra(a)").connection.close()
    with pytest.raises(ValueError, match="transcriptions"):
        validar_base(ruim)
    (tmp_path / "t.txt").write_text("nada")
    with pytest.raises(ValueError, match="SQLite"):
        ler_base(tmp_path / "t.txt")


def test_importa_pelo_md5(ufdr_importado, tmp_path):
    conn, fid, _u = ufdr_importado
    antes = {a["id"]: a["status_transcricao"] for a in _audios(conn)}
    assert "sem_arquivo" in antes.values() and "pendente" in antes.values()
    base = _base(
        tmp_path / "transcriptions.db",
        {
            _md5(AUDIO_1): (" o pix caiu hoje ", 0.83),
            _md5(AUDIO_2): ("fala baixa", 0.2),
            "0" * 32: ("não casa", 0.9),
        },
    )
    sim = importar_transcricoes(conn, base, fonte_id=fid, limiar_confianca=0.5, simular=True)
    assert sim.gravadas >= 2 and all(a["transcricao"] is None for a in _audios(conn))  # simulação não grava

    r = importar_transcricoes(conn, base, fonte_id=fid, limiar_confianca=0.5)
    assert r.na_base == 3 and r.nao_usadas == 1 and r.casam == r.gravadas >= 2
    a1 = [a for a in _audios(conn) if (a["md5"] or "").upper() == _md5(AUDIO_1)]
    assert a1 and all(
        a["transcricao"] == "o pix caiu hoje"
        and a["confianca"] == 0.83
        and a["status_transcricao"] == "ok"
        and a["transcricao_versao"] is None
        for a in a1
    )
    a2 = next(a for a in _audios(conn) if (a["md5"] or "").upper() == _md5(AUDIO_2))
    assert a2["status_transcricao"] == "baixa_confianca"
    assert conn.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'pix'").fetchone()[0] == len(a1)
    assert r.sem_arquivo == sum(1 for s in antes.values() if s == "sem_arquivo")

    # De novo: nada muda.
    r2 = importar_transcricoes(conn, base, fonte_id=fid, limiar_confianca=0.5)
    assert r2.gravadas == 0 and r2.iguais == r.casam

    # Reprocessar não apaga a situação de textos, ligações e áudios sem arquivo.
    reprocessar(conn, timezone="America/Sao_Paulo", limiar_confianca=0.5, gap_sessao_min=60)
    assert {a["id"]: a["status_transcricao"] for a in _audios(conn)}[a2["id"]] == "baixa_confianca"
    assert "sem_arquivo" in {a["status_transcricao"] for a in _audios(conn)}
    assert (
        conn.execute("SELECT count(*) FROM audios WHERE tipo <> 'audio' AND status_transcricao IS NOT NULL").fetchone()[
            0
        ]
        == 0
    )


def test_nao_troca_versao_do_analista_nem_texto_diferente(ufdr_importado, tmp_path):
    conn, fid, _u = ufdr_importado
    a1 = next(a for a in _audios(conn) if (a["md5"] or "").upper() == _md5(AUDIO_1))
    a2 = next(a for a in _audios(conn) if (a["md5"] or "").upper() == _md5(AUDIO_2))
    conn.execute(
        "UPDATE audios SET transcricao = 'texto manual', transcricao_versao = 'manual:ana' WHERE id = ?", (a1["id"],)
    )
    conn.execute(
        "UPDATE audios SET transcricao = 'outro iped', confianca = 0.7, status_transcricao = 'ok' WHERE id = ?",
        (a2["id"],),
    )
    conn.commit()
    base = _base(tmp_path / "transcriptions.db", {_md5(AUDIO_1): ("do iped", 0.9), _md5(AUDIO_2): ("novo", 0.9)})
    r = importar_transcricoes(conn, base, fonte_id=fid, limiar_confianca=0.5)
    assert r.mantidas == 1 and r.guardadas >= 1
    v1 = conn.execute("SELECT transcricao, transcricao_versao FROM audios WHERE id = ?", (a1["id"],)).fetchone()
    assert tuple(v1) == ("texto manual", "manual:ana")
    assert (
        conn.execute("SELECT texto FROM transcricoes WHERE audio_id = ? AND versao = 'iped'", (a1["id"],)).fetchone()[0]
        == "do iped"
    )
    assert conn.execute("SELECT transcricao FROM audios WHERE id = ?", (a2["id"],)).fetchone()[0] == "outro iped"
    importar_transcricoes(conn, base, fonte_id=fid, limiar_confianca=0.5, sobrescrever=True)
    assert conn.execute("SELECT transcricao FROM audios WHERE id = ?", (a2["id"],)).fetchone()[0] == "novo"


def _rodar(cfg, inst, caso, operacao: str, parametros: dict) -> dict:
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, operacao, parametros, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    return fim


def test_operacao_vale_para_todas_as_fontes(cfg, inst, caso, tmp_path, monkeypatch):
    """UFDR (o relatório traz o MD5) e retorno da Apple (áudio dentro de tar dentro de zip, sem MD5)."""
    _rodar(cfg, inst, caso, "importar_ufdr", {"ufdr": str(gerar_ufdr(tmp_path / "u"))})
    apple = gerar_retorno(tmp_path / "apple")
    _drive(apple)  # com o backup do WhatsApp no iCloud Drive
    _rodar(cfg, inst, caso, "importar_apple", {"pasta": str(apple)})
    base = _base(
        tmp_path / "transcriptions.db", {_md5(AUDIO_1): ("do aparelho", 0.9), _md5(OPUS_APPLE): ("da nuvem", 0.9)}
    )
    conn = abrir_caso(caso)
    try:
        # Como num caso importado antes de a importação calcular o MD5: é o IPED que o preenche.
        conn.execute("UPDATE audios SET md5 = NULL WHERE tipo = 'audio' AND contentor_id IS NOT NULL")
        conn.commit()
        na_apple = conn.execute(
            "SELECT id, fonte_id, md5 FROM audios WHERE tipo = 'audio' AND contentor_id IS NOT NULL"
        ).fetchall()
        assert na_apple and all(a["md5"] is None for a in na_apple)

        # A prévia lê só uma amostra (no máximo AMOSTRA_MD5 por fonte) e não grava nada.
        lidos: list[int] = []
        original = transcricoes_iped._md5

        def _espia(c, audio_id):
            lidos.append(audio_id)
            return original(c, audio_id)

        with monkeypatch.context() as m:
            m.setattr(transcricoes_iped, "_md5", _espia)
            previa = importar_transcricoes(conn, base, limiar_confianca=0.5, simular=True)
        assert 0 < len(lidos) <= transcricoes_iped.AMOSTRA_MD5 * len(previa.por_fonte)
        assert previa.amostra > 0 and previa.amostra_casam >= 1 and previa.amostra_casam <= previa.amostra
        assert previa.md5_a_calcular == len(na_apple) and previa.casam >= 1 and len(previa.por_fonte) == 2
        assert all(
            conn.execute("SELECT md5, transcricao FROM audios WHERE id = ?", (a["id"],)).fetchone()[:] == (None, None)
            for a in na_apple
        )
    finally:
        conn.close()

    r = _rodar(cfg, inst, caso, "importar_transcricoes", {"base": str(base)})["resultado"]
    assert r["amostra"] == 0 and r["amostra_casam"] == 0
    assert r["md5_calculados"] == len(na_apple) and r["md5_a_calcular"] == 0 and r["ilegiveis"] == 0
    assert r["nao_usadas"] == 0

    conn = abrir_caso(caso)
    try:
        assert conn.execute("SELECT transcricao FROM audios WHERE msg_uid = 'KEYAUDIO1'").fetchone()[0] == "do aparelho"
        nuvem = conn.execute("SELECT id, md5 FROM audios WHERE transcricao = 'da nuvem'").fetchall()
        assert nuvem and {a["id"] for a in nuvem} <= {a["id"] for a in na_apple}
        assert {a["md5"] for a in nuvem} == {_md5(OPUS_APPLE)}
        # a origem do texto fica em cada fonte que teve áudio na base
        for f in conn.execute("SELECT parametros FROM fontes"):
            reg = json.loads(f["parametros"])["transcricoes"]
            assert reg[0]["arquivo"] == str(base) and len(reg[0]["sha256"]) == 64 and reg[0]["casam"] >= 1
        assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'transcricoes_importar'").fetchone()[0] == 1
    finally:
        conn.close()


def test_md5_do_backup_do_google_sem_abrir_o_arquivo(ufdr_importado, tmp_path, monkeypatch):
    conn, fid, _u = ufdr_importado
    a1 = next(a for a in _audios(conn) if (a["md5"] or "").upper() == _md5(AUDIO_1))
    conn.execute(
        "UPDATE audios SET md5 = NULL, detalhes = ? WHERE id = ?",
        (json.dumps({"backup_google": {"md5": _md5(AUDIO_1).lower()}}), a1["id"]),
    )
    conn.commit()
    monkeypatch.setattr("kinsight.ingest.transcricoes_iped.abrir_anexo", lambda *a, **k: pytest.fail("leu bytes"))
    base = _base(tmp_path / "transcriptions.db", {_md5(AUDIO_1): ("do google", 0.9)})
    importar_transcricoes(conn, base, fonte_id=fid, limiar_confianca=0.5)
    linha = conn.execute("SELECT md5, transcricao FROM audios WHERE id = ?", (a1["id"],)).fetchone()
    assert tuple(linha) == (_md5(AUDIO_1), "do google")


def test_zip_corrompido_no_meio_da_leitura_nao_derruba(ufdr_importado, tmp_path, monkeypatch):
    conn, fid, _u = ufdr_importado
    conn.execute("UPDATE audios SET md5 = NULL WHERE tipo = 'audio'")
    conn.commit()

    class Corrompido(io.BytesIO):
        def read(self, *_a):
            raise FluxoCorrompido("fluxo deflate inválido")

    monkeypatch.setattr("kinsight.ingest.transcricoes_iped.abrir_anexo", lambda *a, **k: Corrompido())
    r = importar_transcricoes(conn, _base(tmp_path / "transcriptions.db", {}), fonte_id=fid, limiar_confianca=0.5)
    assert r.ilegiveis > 0 and r.md5_calculados == 0


def test_arquivo_que_nao_abre_nao_vira_sem_arquivo(ufdr_importado, tmp_path):
    """Disco desligado: o áudio continua pendente e a próxima importação tenta de novo."""
    conn, fid, _u = ufdr_importado
    a1 = next(a for a in _audios(conn) if (a["md5"] or "").upper() == _md5(AUDIO_1))
    conn.execute("UPDATE audios SET md5 = NULL, arquivo_local = '/nao/existe.opus' WHERE id = ?", (a1["id"],))
    conn.commit()
    base = _base(tmp_path / "transcriptions.db", {_md5(AUDIO_1): ("x", 0.9)})
    r = importar_transcricoes(conn, base, fonte_id=fid, limiar_confianca=0.5)
    assert r.ilegiveis == 1
    assert conn.execute("SELECT status_transcricao FROM audios WHERE id = ?", (a1["id"],)).fetchone()[0] == "pendente"


def test_previa_limita_a_amostra_por_fonte(cfg, inst, caso, tmp_path, monkeypatch):
    apple = gerar_retorno(tmp_path / "apple")
    _drive(apple)
    _rodar(cfg, inst, caso, "importar_apple", {"pasta": str(apple)})
    base = _base(tmp_path / "transcriptions.db", {_md5(OPUS_APPLE): ("da nuvem", 0.9)})
    monkeypatch.setattr(transcricoes_iped, "AMOSTRA_MD5", 1)
    conn = abrir_caso(caso)
    try:
        chamadas: list[int] = []
        original = transcricoes_iped._md5
        monkeypatch.setattr(transcricoes_iped, "_md5", lambda c, i: (chamadas.append(i), original(c, i))[1])
        previa = importar_transcricoes(conn, base, limiar_confianca=0.5, simular=True)
        primeira = list(chamadas)
        chamadas.clear()
        importar_transcricoes(conn, base, limiar_confianca=0.5, simular=True)
        assert chamadas == primeira  # determinística
        com_amostra = [f for f in previa.por_fonte if f["md5_a_calcular"]]
        assert len(primeira) == len(com_amostra) and all(f["amostra"] <= 1 for f in previa.por_fonte)
    finally:
        conn.close()
