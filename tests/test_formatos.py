"""Formato dos arquivos gravado em ``fmt``: o Leitor ao vivo e os pacotes não abrem o arquivo para saber o formato."""

from __future__ import annotations

import pytest

from kinsight import formatos
from kinsight.anexos_io import ArquivoIndisponivel, Origem
from kinsight.export import leitor as lt
from kinsight.export.leitor import itens as li
from kinsight.export.leitor import pacote as lp
from kinsight.export.leitor.recorte import Recorte
from kinsight.export.portatil import conversas as pc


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


def test_pacote_usa_o_formato_gravado_sem_sondar(rico, tmp_path, monkeypatch):
    conn = rico
    _, conversa_id = _anexo(conn, tmp_path, b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    antes = lt.conversa(conn, conversa_id)
    formatos.preencher(conn)
    sondados = []
    original = li.sondar
    monkeypatch.setattr(li, "sondar", lambda o: sondados.append(o) or original(o))
    assert lt.conversa(conn, conversa_id)["itens"] == antes["itens"]
    ainda = sum(
        1
        for (fmt,) in conn.execute(
            "SELECT x.fmt FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE a.conversa_id = ?", (conversa_id,)
        )
        if fmt is not None
    )
    assert ainda >= 1
    assert not any(o.arquivo == str(tmp_path / "disco" / "foto") for o in sondados)


@pytest.mark.parametrize("de_colecao", [False, True])
def test_anexo_que_nao_abre_na_copia_sai_sem_arquivo(rico, tmp_path, de_colecao):
    conn = rico
    anexo_id, conversa_id = _anexo(conn, tmp_path, b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    formatos.preencher(conn)
    c = lt.conversa(conn, conversa_id)
    (tmp_path / "disco" / "foto").unlink()  # sumiu entre a carga e a cópia
    copias = {f"anexo:{anexo_id}": {"arquivo": None, "situacao": "arquivo não localizado"}} if de_colecao else {}
    lp._copiar_midias(conn, tmp_path / "pacote", {"c": c}, Recorte(), lambda *_: None, None, copias=copias)
    x = next(a for it in c["itens"] for a in it.get("anexos", []) if a["id"] == anexo_id)
    assert not x["tem_arquivo"] and x["fmt"] is None and "arquivo" not in x and "miniatura" not in x
    assert copias[f"anexo:{anexo_id}"]["situacao"] == "arquivo não localizado"


def test_audio_que_nao_abre_na_copia_sai_sem_arquivo(rico, tmp_path, monkeypatch):
    conn = rico
    audio_id, conversa_id = conn.execute(
        "SELECT id, conversa_id FROM audios WHERE conversa_id IS NOT NULL AND coalesce(tipo, 'audio') = 'audio' LIMIT 1"
    ).fetchone()
    c = lt.conversa(conn, conversa_id)
    it = next(i for i in c["itens"] if i["id"] == audio_id)
    it.update(tem_arquivo=True, fmt="ogg")

    def falta(*_):
        raise ArquivoIndisponivel("membro sumido")

    monkeypatch.setattr(Origem, "abrir", falta)
    monkeypatch.setattr(Origem, "disponivel", lambda self: False)
    c["itens"] = [it]
    it.pop("anexos", None)
    lp._copiar_midias(conn, tmp_path / "pacote", {"c": c}, Recorte(), lambda *_: None, None)
    assert not {"tem_arquivo", "fmt", "arquivo"} & it.keys()


def test_progresso_anda_dentro_da_conversa(rico, tmp_path):
    conn = rico
    _, conversa_id = _anexo(conn, tmp_path, b"%PDF-1.4")
    vistos: list[tuple[int, int]] = []
    lt.conversa(conn, conversa_id, progresso=lambda f, t: vistos.append((f, t)))
    feitos = [f for f, _ in vistos]
    assert len(feitos) > 1 and feitos == sorted(feitos) == list(range(vistos[0][1]))

    encaixados: list[tuple[int, int]] = []
    parte = pc._faixa(lambda f, t: encaixados.append((f, t)), 1000, 200, 600)
    for f in (0, 5, 10):
        parte(f, 10)
    assert encaixados == [(200, 1000), (400, 1000), (600, 1000)]


def test_cancelar_dentro_da_conversa(rico, tmp_path):
    conn = rico
    _, conversa_id = _anexo(conn, tmp_path, b"%PDF-1.4")

    class Parou(Exception):
        pass

    def cancelado(*_):
        raise Parou

    with pytest.raises(Parou):
        lt.conversa(conn, conversa_id, progresso=cancelado)
    c = lt.conversa(conn, conversa_id)
    with pytest.raises(Parou):
        lp._copiar_midias(conn, tmp_path / "pacote", {"c": c}, Recorte(), lambda *_: None, cancelado)
