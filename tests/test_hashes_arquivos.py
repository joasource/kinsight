"""Testes dos hashes individuais (SHA-256 e MD5): ingestão UFDR, propagação SQL e operação calcular_hashes."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

from kinsight import hashes_arquivos
from kinsight.hashes import MD5_VAZIO, SHA256_VAZIO
from kinsight.ingest.ufdr import Arquivo
from kinsight.ingest.ufdr_ingestao.tars import copiar_do_zip


def test_copiar_do_zip_guarda_sha256_e_md5_sem_marcar_hash_ok(tmp_path: Path) -> None:
    dados = b"conteudo sintetico de midia"
    zip_path = tmp_path / "caso.ufdr"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("files/foto.jpg", dados)

    arq = Arquivo(
        id="f1",
        caminho="files/foto.jpg",
        local="files/foto.jpg",
        tamanho=len(dados),
        sha256=None,
        md5=None,
        apagado=False,
        sistema=None,
    )
    pasta = tmp_path / "midia"
    with zipfile.ZipFile(zip_path) as zf:
        local, ok = copiar_do_zip(zf, arq, pasta, calcular_md5=True)

    assert local is not None and Path(local).read_bytes() == dados
    assert ok is None  # sem hash no relatório: não é conferência
    assert arq.sha256 == hashlib.sha256(dados).hexdigest().upper()
    assert arq.md5 == hashlib.md5(dados, usedforsecurity=False).hexdigest().upper()


def test_hashes_arquivos_propaga_sql_e_le_solto(conn, tmp_path: Path) -> None:
    dados = b"\xff\xd8\xff\xe0" + b"imagem-sintetica"
    sha_esperado = hashlib.sha256(dados).hexdigest().upper()
    md5_esperado = hashlib.md5(dados, usedforsecurity=False).hexdigest().upper()
    arquivo = tmp_path / "a.jpg"
    arquivo.write_bytes(dados)

    fonte_id = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em, atualizado_em) "
        "VALUES ('ufdr', 'F1', '/tmp/f1.ufdr', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
    ).lastrowid
    conta_id = conn.execute("INSERT INTO contas(numero, app) VALUES ('5511999999999', 'whatsapp')").lastrowid
    conversa_id = conn.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app) "
        "VALUES (?, '5511888888888@s.whatsapp.net', 'individual', 'whatsapp')",
        (conta_id,),
    ).lastrowid

    # Item 1: arquivo solto sem sha256 e sem md5 (hash_ok NULL deve permanecer NULL)
    a1 = conn.execute(
        "INSERT INTO audios(fonte_id, nome, conta_id, conversa_id, tipo, arquivo_local, tamanho, hash_ok) "
        "VALUES (?, 'a.jpg', ?, ?, 'imagem', ?, ?, NULL)",
        (fonte_id, conta_id, conversa_id, str(arquivo), len(dados)),
    ).lastrowid
    n1 = conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, arquivo_local, tamanho, hash_ok, fmt) "
        "VALUES (?, 1, 'imagem', 'a.jpg', ?, ?, NULL, 'jpeg')",
        (a1, str(arquivo), len(dados)),
    ).lastrowid

    # Item 2: arquivo vazio conhecido (resolvido em SQL sem disco)
    a2 = conn.execute(
        "INSERT INTO audios(fonte_id, nome, conta_id, conversa_id, tipo, sha256, tamanho) "
        "VALUES (?, 'vazio.txt', ?, ?, 'documento', ?, 0)",
        (fonte_id, conta_id, conversa_id, SHA256_VAZIO),
    ).lastrowid

    # Item 3: backup do Google com md5 já salvo em detalhes.backup_google.md5
    md5_google = "0123456789abcdef0123456789abcdef"
    a3 = conn.execute(
        "INSERT INTO audios(fonte_id, nome, conta_id, conversa_id, tipo, detalhes) "
        "VALUES (?, 'wa.jpg', ?, ?, 'imagem', ?)",
        (fonte_id, conta_id, conversa_id, f'{{"backup_google": {{"md5": "{md5_google}"}}}}'),
    ).lastrowid
    conn.commit()

    previa = hashes_arquivos.prever(conn)
    assert previa["sem_sha256"] == 2
    assert previa["sem_md5"] == 2
    assert previa["propagaveis"] >= 1

    res = hashes_arquivos.preencher(conn)
    assert res["ilegiveis"] == 0
    assert res["sha256_calculados"] >= 2
    assert res["md5_calculados"] >= 2
    assert res["propagados"] >= 2

    row_a1 = conn.execute("SELECT sha256, md5, hash_ok FROM audios WHERE id = ?", (a1,)).fetchone()
    assert row_a1["sha256"] == sha_esperado
    assert row_a1["md5"] == md5_esperado
    assert row_a1["hash_ok"] is None

    row_n1 = conn.execute("SELECT sha256, md5, hash_ok, fmt FROM anexos WHERE id = ?", (n1,)).fetchone()
    assert row_n1["sha256"] == sha_esperado
    assert row_n1["md5"] == md5_esperado
    assert row_n1["hash_ok"] is None
    assert row_n1["fmt"] == "jpeg"  # trigger *_fmt_au não apagou fmt

    assert conn.execute("SELECT md5 FROM audios WHERE id = ?", (a2,)).fetchone()["md5"] == MD5_VAZIO
    assert conn.execute("SELECT md5 FROM audios WHERE id = ?", (a3,)).fetchone()["md5"] == md5_google.upper()

    # Segunda passada: nada pendente
    total, _ = hashes_arquivos.situacao(conn)
    assert total["pendentes"] == 0


def test_hashes_arquivos_le_varios_membros_no_mesmo_zip_stored(conn, tmp_path: Path) -> None:
    d1 = b"primeiro arquivo no zip stored"
    d2 = b"segundo arquivo no zip stored"
    zp = tmp_path / "apple.zip"
    with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("a.bin", d1)
        zf.writestr("b.bin", d2)

    from kinsight.ingest.apple.zips import ler_zip

    membros = {m.nome: m for m in ler_zip(str(zp), com_deslocamento=True)}
    fonte_id = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em, atualizado_em) "
        "VALUES ('apple_telematico', 'Apple', ?, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
        (str(zp),),
    ).lastrowid
    fa_id = conn.execute(
        "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho, tamanho, categoria) "
        "VALUES (?, 'apple.zip', ?, ?, 'ICLOUDDRIVE')",
        (fonte_id, str(zp), zp.stat().st_size),
    ).lastrowid
    conta_id = conn.execute("INSERT INTO contas(numero, app) VALUES ('icloud:x@test', 'icloud_drive')").lastrowid
    conversa_id = conn.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app) VALUES (?, 'drive:a', 'arquivos', 'icloud_drive')",
        (conta_id,),
    ).lastrowid

    ids = []
    for nome, dados in (("a.bin", d1), ("b.bin", d2)):
        m = membros[nome]
        aid = conn.execute(
            "INSERT INTO audios(fonte_id, nome, conta_id, conversa_id, tipo, sha256, tamanho) "
            "VALUES (?, ?, ?, ?, 'documento', ?, ?)",
            (fonte_id, nome, conta_id, conversa_id, hashlib.sha256(dados).hexdigest().upper(), len(dados)),
        ).lastrowid
        nid = conn.execute(
            "INSERT INTO anexos(audio_id, seq, tipo, nome, sha256, tamanho, contentor_id, contentor_offset, "
            "contentor_tamanho) VALUES (?, 1, 'documento', ?, ?, ?, ?, ?, ?)",
            (aid, nome, hashlib.sha256(dados).hexdigest().upper(), len(dados), fa_id, m.deslocamento, len(dados)),
        ).lastrowid
        ids.append((aid, nid, hashlib.md5(dados, usedforsecurity=False).hexdigest().upper()))
    conn.commit()

    res = hashes_arquivos.preencher(conn, algoritmos=("md5",))
    assert res["ilegiveis"] == 0
    for aid, nid, md5_esp in ids:
        assert conn.execute("SELECT md5 FROM anexos WHERE id = ?", (nid,)).fetchone()["md5"] == md5_esp
        assert conn.execute("SELECT md5 FROM audios WHERE id = ?", (aid,)).fetchone()["md5"] == md5_esp
