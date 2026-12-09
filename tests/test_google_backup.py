"""Retorno do Google (etapa 4): mídias do backup do WhatsApp, apps cifrados, Google One e duplicata do aparelho."""

from __future__ import annotations

import hashlib
import json

import pytest

from kinsight.anexos_io import referencia
from kinsight.db import transaction
from kinsight.ingest.duplicatas import marcar_duplicatas
from kinsight.ingest.google import backup, inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from tests import google_sintetico as s
from tests.test_google_dados import contar, importar, rodar


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


@pytest.fixture
def importado(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_backup())
    return importar(cfg, inst, caso, conn, tmp_path / "g")


def itens(conn, onde="1=1"):
    return conn.execute(
        f"SELECT a.*, k.numero AS fone, c.nome AS conversa FROM audios a JOIN contas k ON k.id = a.conta_id "
        f"JOIN conversas c ON c.id = a.conversa_id WHERE json_extract(a.detalhes, '$.backup_google') IS NOT NULL "
        f"AND {onde} ORDER BY a.id"
    ).fetchall()


def test_midias_por_tipo_na_conta_do_telefone(conn, importado):
    d = importado[s.EMAIL]["dados"]["backup"]
    assert (d["midias"], d["avulsos"], d["md5_diferente"], d["recusados"]) == (5, 1, 2, []), d
    # o repetido dentro do backup, mais os 7 arquivos bons da parte idêntica
    assert d["repetidos"] == 8
    por_nome = {r["nome"]: r for r in itens(conn)}
    foto = [r for r in itens(conn, "a.nome = 'IMG-20240312-WA0001.jpg'")]
    assert {r["fone"] for r in foto} == {s.FONE_WA, s.FONE_BUSINESS}
    r = next(r for r in foto if r["fone"] == s.FONE_WA)
    assert (r["tipo"], r["ts_fonte"], r["ts_utc"]) == ("imagem", "data_no_nome", "2024-03-12T15:00:00Z")
    assert r["conversa"] == "Backup do WhatsApp no Google Drive — Imagens"
    det = json.loads(r["detalhes"])
    assert det["backup_google"]["md5_conferido"] and len(det["origem"]) == 4  # dois nomes, duas partes
    voz = por_nome["PTT-20240315-WA0002.opus"]
    assert voz["tipo"] == "audio" and voz["sha256"] == hashlib.sha256(s.VOZ_WA).hexdigest().upper()
    with referencia(conn, voz["id"], "audios").abrir() as f:
        assert f.read() == s.VOZ_WA
    doc = por_nome["contrato.pdf"]
    assert (doc["tipo"], doc["ts_fonte"], doc["ts_utc"]) == ("documento", "mtime_backup", "2025-05-04T15:30:00Z")
    anexo = conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (doc["id"],)).fetchone()[0]
    with referencia(conn, anexo).abrir() as f:
        assert f.read() == s.DOC_WA
    assert por_nome["STK-20240101-WA0001.webp"]["deleted"] == 1
    assert "IMG-20240101-WA0009.jpg" not in por_nome
    assert por_nome["mms_foto.jpg"]["conversa"] == "Backup do Google One"


def test_resumo_apps_e_cifrados(cfg, inst, caso, conn, importado):
    fonte = importado[s.EMAIL]["fonte_id"]
    r = backup.resumo(conn, fonte)
    assert r["cifrados"] == {"commerce.db": 1, "figurinhas": 1}
    assert [a["pacote"] for a in r["apps"]] == ["com.exemplo.app", "com.exemplo.outro"]
    assert r["aparelhos"] == [
        {"android_id": s.ANDROID, "apps": 2, "ultimo": "2025-07-01T10:00:00.5Z", "modelo": "SM-X000"}
    ]
    assert [(n["telefone"], n["midias"]) for n in r["numeros"]] == [(s.FONE_BUSINESS, 1), (s.FONE_WA, 4)]
    antes = contar(conn, "SELECT count(*) FROM audios")
    d = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["backup"]
    assert (d["internos"], d["pulados"], d["apps"]) == (0, 2, 2)
    assert contar(conn, "SELECT count(*) FROM audios") == antes


def test_backup_adiado_nao_le(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_backup())
    importar(cfg, inst, caso, conn, tmp_path / "g", backup="depois")
    assert not itens(conn)


def test_mesma_midia_do_aparelho_marca_o_backup_como_duplicata(conn, importado):
    with transaction(conn):
        conta = conn.execute("SELECT id FROM contas WHERE numero = ?", (s.FONE_WA,)).fetchone()[0]
        # fonte importada DEPOIS do Google: ainda assim a do backup é a duplicata
        fonte = conn.execute(
            "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', 'x.ufdr', '2026-01-01T00:00:00Z')"
        ).lastrowid
        original = conn.execute(
            "INSERT INTO audios(fonte_id, nome, tipo, app, conta_id, sha256) VALUES (?, 'a.jpg', 'imagem', "
            "'whatsapp', ?, ?)",
            (fonte, conta, hashlib.sha256(s.FOTO_WA).hexdigest().upper()),
        ).lastrowid
        marcar_duplicatas(conn)
    dup = itens(conn, "a.duplicata_de IS NOT NULL")
    assert [(r["duplicata_de"], r["duplicata_criterio"], r["fone"]) for r in dup] == [
        (original, "sha256_backup", s.FONE_WA)
    ]
    with transaction(conn):
        conn.execute("UPDATE fontes SET fora_em = '2026-01-02T00:00:00Z' WHERE id = ?", (fonte,))
        marcar_duplicatas(conn)
    assert not itens(conn, "a.duplicata_de IS NOT NULL")


# ─── direção pela pasta do WhatsApp ──────────────────────────────────────────


@pytest.fixture
def com_pastas(cfg, inst, caso, conn, tmp_path):
    wa = f"wa_{s.FONE_WA}"
    membros = (
        s._wa(wa, "Media_WhatsApp Images_Sent_IMG-20231213-WA0002.jpg", b"enviada")
        | s._wa(wa, "Media_WhatsApp Images_IMG-20231214-WA0003.jpg", b"recebida")
        | s._wa(wa, "Media_WhatsApp Images_Private_IMG-20231215-WA0004.jpg", b"privada")
        | s._wa(wa, "Media_WhatsApp Images_IMG-20231216-WA0005.jpg", b"nas duas")
        | s._wa(wa, "Media_WhatsApp Images_Sent_IMG-20231217-WA0006.jpg", b"nas duas")
        | s._wa(wa, "Media_WhatsApp Audio_Sent_AUD-20231218-WA0007.opus", b"audio enviado")
        | s._wa(wa, "Media_WhatsApp Voice Notes_202351_PTT-20231219-WA0008.opus", b"nota")
    )
    dados = s.zip_bytes(membros | s.resumo_exportacao("DriveMobileBackups", "Backup"))
    nome = f"{s.EMAIL}.{s.GAIA}.DriveMobileBackups.Backup_001.zip"
    s.gerar_dados(tmp_path / "g", s.internos_dados() | {nome: dados})
    return importar(cfg, inst, caso, conn, tmp_path / "g")[s.EMAIL]["fonte_id"]


ESPERADO = {
    "IMG-20231213-WA0002.jpg": (1, ["Enviados"], "2023-12-13"),
    "IMG-20231214-WA0003.jpg": (0, ["Recebidos"], "2023-12-14"),
    "IMG-20231215-WA0004.jpg": (0, ["Privado"], "2023-12-15"),
    "IMG-20231216-WA0005.jpg": (1, ["Enviados", "Recebidos"], "2023-12-16"),
    "AUD-20231218-WA0007.opus": (1, ["Enviados"], "2023-12-18"),
    "PTT-20231219-WA0008.opus": (None, None, "2023-12-19"),
}


def direcoes(conn):
    return {
        r["nome"]: (r["de_titular"], json.loads(r["detalhes"])["backup_google"].get("pastas"), r["ts_utc"][:10])
        for r in itens(conn)
    }


def test_direcao_data_e_nome_pela_pasta(conn, com_pastas):
    assert direcoes(conn) == ESPERADO
    assert {r["ts_fonte"] for r in itens(conn)} == {"data_no_nome"}


def test_ler_dados_acerta_o_que_foi_lido_sem_a_pasta(cfg, inst, caso, conn, com_pastas):
    nomes_anexos = "SELECT group_concat(nome) FROM (SELECT nome FROM anexos ORDER BY id)"
    anexos = conn.execute(nomes_anexos).fetchone()[0]
    with transaction(conn):  # como a versão 1 gravava: sem direção, com o prefixo no nome e a data do backup
        for r in itens(conn):
            d = json.loads(r["detalhes"])
            d["backup_google"].pop("pastas", None)
            base = d["backup_google"]["nome_no_backup"]
            antigo = base.split("_", 2)[-1] if "Sent_" in base or "Private_" in base else r["nome"]
            conn.execute("UPDATE anexos SET nome = ? WHERE audio_id = ?", (antigo, r["id"]))
            conn.execute(
                "UPDATE audios SET de_titular = NULL, nome = ?, ts_fonte = ?, ts_utc = ?, detalhes = ? WHERE id = ?",
                (
                    antigo,
                    "mtime_backup" if antigo != r["nome"] else r["ts_fonte"],
                    "2025-05-04T15:30:00Z" if antigo != r["nome"] else r["ts_utc"],
                    json.dumps(d),
                    r["id"],
                ),
            )
        conn.execute("UPDATE fontes SET parametros = json_remove(parametros, '$.backup_google.versao')")
    antes = contar(conn, "SELECT count(*) FROM audios")

    def ler():
        return rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=com_pastas)["fontes"][0]["dados"]["backup"]

    assert ler()["acertados"] == 5  # a nota de voz não tem pasta
    assert direcoes(conn) == ESPERADO
    assert conn.execute(nomes_anexos).fetchone()[0] == anexos
    assert contar(conn, "SELECT count(*) FROM audios") == antes
    assert ler()["acertados"] == 0


def test_titular_pela_voz_no_backup_sem_conversas(conn, com_pastas, monkeypatch):
    from kinsight.vozes import agrupamento

    monkeypatch.setattr(agrupamento, "BACKUP_MIN_NOTAS", 3)
    conta = conn.execute("SELECT id FROM contas WHERE numero = ?", (s.FONE_WA,)).fetchone()[0]
    nota = itens(conn, "a.nome LIKE 'PTT-%'")[0]
    enviado = itens(conn, "a.nome LIKE 'AUD-%'")[0]
    with transaction(conn):
        for v in (1, 2):
            conn.execute(
                "INSERT INTO vozes(id, rotulo, estado, criado_em, atualizado_em) "
                "VALUES (?, ?, 'sem_identidade', 'x', 'x')",
                (v, f"Voz {v}"),
            )
        # o áudio enviado é de outra voz: a pasta diz quem mandou o arquivo, não quem fala
        conn.execute("INSERT INTO voz_audios(audio_id, voz_id) VALUES (?, 2)", (enviado["id"],))
        for i in range(4):
            copia = conn.execute(
                "INSERT INTO audios(fonte_id, nome, tipo, app, conta_id, conversa_id, sha256, detalhes) "
                "VALUES (?, ?, 'audio', 'whatsapp', ?, ?, ?, ?)",
                (com_pastas, f"n{i}", conta, nota["conversa_id"], f"S{i}", nota["detalhes"]),
            ).lastrowid
            conn.execute("INSERT INTO voz_audios(audio_id, voz_id) VALUES (?, 1)", (copia,))
        agrupamento.sugerir(conn)

    def sugestoes():
        return [tuple(r) for r in conn.execute("SELECT voz_id, tipo, conta_id, apoio, total FROM voz_sugestoes")]

    assert sugestoes() == [(1, "titular", conta, 4, 4)]
    monkeypatch.setattr(agrupamento, "BACKUP_MIN_NOTAS", 5)
    with transaction(conn):
        agrupamento.sugerir(conn)
    assert sugestoes() == []
