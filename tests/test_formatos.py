"""Formato dos arquivos gravado em ``fmt``: o Leitor ao vivo não abre arquivo, o pacote continua abrindo."""

from __future__ import annotations

from kinsight import formatos
from kinsight.anexos_io import Origem
from kinsight.export import leitor as lt


def _anexo(conn, tmp_path, conteudo: bytes) -> tuple[int, int]:
    (tmp_path / "disco").mkdir(exist_ok=True)
    arq = tmp_path / "disco" / "foto"
    arq.write_bytes(conteudo)
    audio_id, conversa_id = conn.execute(
        "SELECT id, conversa_id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id LIMIT 1"
    ).fetchone()
    cur = conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, arquivo_local) VALUES (?, 90, 'imagem', 'foto', ?)",
        (audio_id, str(arq)),
    )
    conn.commit()
    return cur.lastrowid, conversa_id


def _do_leitor(conn, conversa_id: int, anexo_id: int, abrir: bool) -> dict:
    d = lt.conversa(conn, conversa_id, abrir=abrir)
    return next(a for it in d["itens"] for a in it.get("anexos", []) if a["id"] == anexo_id)


def test_ao_vivo_usa_o_formato_gravado_sem_abrir(rico, tmp_path, monkeypatch):
    conn = rico
    anexo_id, conversa_id = _anexo(conn, tmp_path, b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    antes = _do_leitor(conn, conversa_id, anexo_id, abrir=False)  # ainda não lido: abre o arquivo
    assert antes["tem_arquivo"] and antes["fmt"] == "png"

    assert formatos.preencher(conn)["lidos"] >= 1
    pacote = lt.conversa(conn, conversa_id)

    def proibido(self):
        raise AssertionError("o leitor ao vivo abriu um arquivo já lido")

    with monkeypatch.context() as m:
        m.setattr(Origem, "abrir", proibido)
        assert lt.conversa(conn, conversa_id, abrir=False)["itens"] == pacote["itens"]

    (tmp_path / "disco" / "foto").unlink()  # arquivo solto apagado: o pacote percebe, o ao vivo segue o banco
    assert not _do_leitor(conn, conversa_id, anexo_id, abrir=True)["tem_arquivo"]
    assert _do_leitor(conn, conversa_id, anexo_id, abrir=False)["tem_arquivo"]
    (tmp_path / "disco").rmdir()  # disco desligado: a pasta sumiu, o ao vivo avisa
    assert not _do_leitor(conn, conversa_id, anexo_id, abrir=False)["tem_arquivo"]


def test_formato_desconhecido_ilegivel_e_conteudo_trocado(rico, tmp_path):
    conn = rico
    anexo_id, _ = _anexo(conn, tmp_path, b"qualquer coisa")
    fmt = lambda: conn.execute("SELECT fmt FROM anexos WHERE id = ?", (anexo_id,)).fetchone()[0]  # noqa: E731
    formatos.preencher(conn)
    assert fmt() == ""
    conn.execute("UPDATE anexos SET arquivo_local = ? WHERE id = ?", (str(tmp_path / "movido"), anexo_id))
    assert fmt() == ""  # só o caminho mudou (caso movido)
    conn.execute("UPDATE anexos SET sha256 = 'AB' WHERE id = ?", (anexo_id,))
    assert fmt() is None
    assert formatos.preencher(conn)["ilegiveis"] >= 1
    assert fmt() is None


def test_localizar_em_outra_pasta_le_de_novo(rico, tmp_path):
    from tests.iped_sintetico import localizar_audios

    conn = rico
    audio_id, nome = conn.execute("SELECT id, nome FROM audios WHERE nome IS NOT NULL ORDER BY id LIMIT 1").fetchone()
    fmt = lambda: conn.execute("SELECT fmt FROM audios WHERE id = ?", (audio_id,)).fetchone()[0]  # noqa: E731
    for pasta, conteudo in (("a", b"OggS" + b"0" * 20), ("b", b"ID3" + b"0" * 20)):
        (tmp_path / pasta).mkdir()
        (tmp_path / pasta / nome).write_bytes(conteudo)
    localizar_audios(conn, tmp_path / "a", verificar_hash=False)
    conn.execute("UPDATE audios SET fmt = 'ogg' WHERE id = ?", (audio_id,))
    localizar_audios(conn, tmp_path / "a", verificar_hash=False)
    assert fmt() == "ogg"  # mesmo arquivo: continua lido
    localizar_audios(conn, tmp_path / "b", verificar_hash=False)
    assert fmt() is None  # outro arquivo com o mesmo nome: ler de novo


def test_pendentes_so_os_novos(rico, tmp_path):
    conn = rico
    antes = formatos.pendentes(conn)
    anexo_id, _ = _anexo(conn, tmp_path, b"%PDF-1.4")
    novos = formatos.pendentes(conn, antes)
    assert novos["anexos"] == [anexo_id] and formatos.total(novos) == 1
    assert formatos.preencher(conn, alvo=novos) == {"lidos": 1, "ilegiveis": 0}


def test_anexo_que_explode_conta_como_ilegivel(rico, tmp_path, monkeypatch):
    conn = rico
    _anexo(conn, tmp_path, b"%PDF-1.4")

    def explode(self):
        raise ValueError("parte MIME malformada")

    monkeypatch.setattr(Origem, "abrir", explode)
    r = formatos.preencher(conn)
    assert r["lidos"] == 0 and r["ilegiveis"] >= 1


def test_previa_conta_sem_abrir_e_ilegivel_continua_pendente(rico, tmp_path, monkeypatch):
    from kinsight.tarefas.base import operacao

    conn = rico
    antes = formatos.contar(conn)
    anexo_id, _ = _anexo(conn, tmp_path, b"%PDF-1.4")

    def proibido(self):
        raise AssertionError("a prévia abriu um arquivo")

    with monkeypatch.context() as m:
        m.setattr(Origem, "abrir", proibido)
        p = operacao("ler_formatos").prever(None, conn, None)
    assert p["anexos"] == antes["anexos"] + 1 and p["total"] == p["anexos"] + p["audios"]
    assert p["total"] == formatos.total(formatos.pendentes(conn))

    (tmp_path / "disco" / "foto").unlink()
    r = formatos.preencher(conn)
    assert r["ilegiveis"] >= 1 and "não abriram" in operacao("ler_formatos").parcial(r)
    assert anexo_id in formatos.pendentes(conn)["anexos"]
    assert formatos.contar(conn)["total"] == r["ilegiveis"]
    assert operacao("ler_formatos").parcial({"lidos": 1, "ilegiveis": 0}) is None
