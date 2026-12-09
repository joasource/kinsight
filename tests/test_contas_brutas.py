from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.api.respostas import conferir
from kinsight.casos import ler_config
from kinsight.export import contas_brutas
from kinsight.export.contas_brutas import da_pasta, escolher, exportar
from kinsight.tarefas.base import operacao
from tests import apple_sintetico
from tests.google_sintetico import ANDROID, EMAIL, GAIA, OUTRO, PROTOCOLO, gerar_retorno, texto_pdf, zip_bytes

MANIFESTOS = {"MANIFESTO.tsv", "manifesto.json"}


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    """O "PDF" sintético é o próprio texto que o pdftotext devolveria."""
    from kinsight.ingest.google import hashes_pdf, inventario

    monkeypatch.setattr(inventario, "ler_pdf", lambda c: hashes_pdf.interpretar(Path(c).read_text(encoding="utf-8")))


def rodar(cfg, inst, caso, conn, nome, **params):
    t = tarefas.criar(inst, caso, conn, nome, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


def _fulano(pasta):
    contas, _ = da_pasta(pasta)
    return escolher(contas, [EMAIL])


def test_so_a_conta_escolhida_byte_a_byte(tmp_path):
    todos = gerar_retorno(tmp_path / "entrega")
    [r] = exportar(_fulano(tmp_path / "entrega"), tmp_path / "saida", agora="2026-01-02T03:04:05Z")

    dele = {n for n in todos if n.startswith(EMAIL)}
    with zipfile.ZipFile(r["arquivo"]) as z:
        assert set(z.namelist()) == dele | MANIFESTOS  # inclui o aparelho e o Waze; nada da outra conta
        for nome in dele:
            assert z.read(nome) == todos[nome]
            assert z.getinfo(nome).date_time == (2026, 1, 1, 0, 0, 0)
            assert z.getinfo(nome).compress_type == zipfile.ZIP_STORED
        m = json.loads(z.read("manifesto.json"))
    assert any(ANDROID in n for n in dele)
    assert OUTRO not in json.dumps(m)
    assert m["email"] == EMAIL and m["google_account_id"] == GAIA and m["pdf_hashes_sha256"]
    externo = (tmp_path / "entrega" / f"{PROTOCOLO}-1.zip").read_bytes()
    for ln in m["arquivos"]:
        assert ln["conferencia"] == "confere"
        assert ln["sha512"] == hashlib.sha512(todos[ln["arquivo"]]).hexdigest()
        if ln["zip_externo"] == f"{PROTOCOLO}-1.zip":
            assert ln["zip_externo_sha256"] == hashlib.sha256(externo).hexdigest()
    saida = tmp_path / "saida" / f"{EMAIL}-{GAIA}.zip"
    assert str(saida) == r["arquivo"]
    assert r["sha256"] == hashlib.sha256(saida.read_bytes()).hexdigest()
    assert (saida.parent / f"{saida.name}.sha256").read_text() == f"{r['sha256']}  {saida.name}\n"
    assert not r["nao_conferem"] and not r["sem_hash"]


def test_mesma_entrega_mesmo_zip(tmp_path):
    gerar_retorno(tmp_path / "entrega")
    um = exportar(_fulano(tmp_path / "entrega"), tmp_path / "a", agora="2026-01-02T03:04:05Z")
    dois = exportar(_fulano(tmp_path / "entrega"), tmp_path / "b", agora="2026-01-02T03:04:05Z")
    assert um[0]["sha256"] == dois[0]["sha256"]


def test_hash_que_nao_confere_e_apontado(tmp_path):
    errado = f"{EMAIL}.{GAIA}.Mail.Messages_001.zip"
    gerar_retorno(tmp_path / "entrega", errados={errado})
    [r] = exportar(_fulano(tmp_path / "entrega"), tmp_path / "saida")
    assert r["nao_conferem"] == [errado]


def test_nome_repetido_em_dois_externos(tmp_path):
    pasta = tmp_path / "entrega"
    pasta.mkdir()
    nome, outro = f"{EMAIL}.{GAIA}.Keep.Content_001.zip", f"{EMAIL}.{GAIA}.Drive.Content_001.zip"
    a, b = zip_bytes({"a.txt": b"a"}), zip_bytes({"b.txt": b"b"})
    (pasta / f"{PROTOCOLO}-1.zip").write_bytes(zip_bytes({nome: a, outro: a}))
    (pasta / f"{PROTOCOLO}-2.zip").write_bytes(zip_bytes({nome: a, outro: b}))
    (pasta / "Valores de Hash.pdf").write_text(texto_pdf({nome: a}), encoding="utf-8")

    [r] = exportar(_fulano(pasta), tmp_path / "saida")
    segundo = f"{PROTOCOLO}-2.zip/{outro}"
    with zipfile.ZipFile(r["arquivo"]) as z:
        assert sorted(z.namelist()) == sorted([nome, outro, segundo, *MANIFESTOS])  # o igual entra uma vez
        assert z.read(outro) == a and z.read(segundo) == b
        linhas = json.loads(z.read("manifesto.json"))["arquivos"]
    assert len(linhas) == 4  # as duas origens do repetido continuam no manifesto


def test_cancelar_no_meio_nao_deixa_zip(tmp_path):
    gerar_retorno(tmp_path / "entrega")

    def cancelar(_lido):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        exportar(_fulano(tmp_path / "entrega"), tmp_path / "saida", progresso=cancelar)
    assert not list((tmp_path / "saida").iterdir())


def test_nao_sobrescreve_e_conta_inexistente(tmp_path):
    gerar_retorno(tmp_path / "entrega")
    contas = _fulano(tmp_path / "entrega")
    exportar(contas, tmp_path / "saida")
    with pytest.raises(ValueError, match="Já existe"):
        exportar(contas, tmp_path / "saida")
    with pytest.raises(ValueError, match="ninguem@"):
        escolher(contas, ["ninguem@gmail.com"])
    assert shutil.disk_usage(tmp_path).free > contas_brutas.total_a_ler(contas)


def test_pelo_caso(cfg, inst, caso, conn, tmp_path):
    todos = gerar_retorno(tmp_path / "entrega")
    rodar(cfg, inst, caso, conn, "importar_google", pasta=str(tmp_path / "entrega"), fotos="depois")
    ids = {json.loads(r["parametros"])["email"]: r["id"] for r in conn.execute("SELECT * FROM fontes")}
    op = operacao("exportar_contas_brutas")
    params = op.Params(fontes=[ids[EMAIL]])
    previa = op.prever(params, conn, ler_config(conn, caso.nome))
    conferir(op.Previa, previa)
    dele = {n for n in todos if n.startswith(EMAIL)}
    assert [(c["email"], c["arquivos"]) for c in previa["contas"]] == [(EMAIL, len(dele))]

    t = rodar(cfg, inst, caso, conn, "exportar_contas_brutas", fontes=[ids[EMAIL]])
    assert t["estado"] == "concluida"
    r = t["resultado"]
    conferir(op.Resultado, r)
    [c] = r["contas"]
    with zipfile.ZipFile(c["arquivo"]) as z:
        assert set(z.namelist()) == dele | MANIFESTOS  # as fotos deixadas para depois também saem
        assert all(z.read(n) == todos[n] for n in dele)
    assert str(caso.dir_exports) in r["destino"]
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'exportar_contas_brutas'").fetchone()[0] == 1


def test_pelo_caso_zip_que_mudou(cfg, inst, caso, conn, tmp_path):
    gerar_retorno(tmp_path / "entrega")
    rodar(cfg, inst, caso, conn, "importar_google", pasta=str(tmp_path / "entrega"))
    externo = tmp_path / "entrega" / f"{PROTOCOLO}-1.zip"
    externo.write_bytes(externo.read_bytes() + b"x")
    with pytest.raises(ValueError, match="tamanho mudou"):
        contas_brutas.das_fontes(conn, [1])


def test_pelo_caso_nome_repetido_com_conteudo_diferente(cfg, inst, caso, conn, tmp_path):
    pasta = tmp_path / "entrega"
    pasta.mkdir()
    nome = f"{EMAIL}.{GAIA}.Keep.Content_001.zip"
    (pasta / f"{PROTOCOLO}-1.zip").write_bytes(zip_bytes({nome: zip_bytes({"a.txt": b"a"})}))
    (pasta / f"{PROTOCOLO}-2.zip").write_bytes(zip_bytes({nome: zip_bytes({"b.txt": b"b"})}))
    rodar(cfg, inst, caso, conn, "importar_google", pasta=str(pasta))
    [r] = exportar(contas_brutas.das_fontes(conn, [1]), tmp_path / "saida")
    assert r["arquivos"] == 2 and not r["nao_conferem"]  # a 2ª cópia não é a que o caso leu: não é divergência


# ─── Apple ───────────────────────────────────────────────────────────────────


def _entrega_apple(pasta):
    """Dois alvos na mesma pasta, como numa entrega da Apple; devolve os zips do primeiro."""
    apple_sintetico.gerar_retorno(pasta)
    apple_sintetico.gerar_retorno(pasta, alvo=apple_sintetico.OUTRO_ALVO, apple_id="beltrana@icloud.com")
    return {p.name: p.read_bytes() for p in pasta.glob(f"{apple_sintetico.ALVO}-*.zip")}


def test_apple_so_os_zips_do_alvo_byte_a_byte(tmp_path):
    dele = _entrega_apple(tmp_path / "entrega")
    contas, avisos = da_pasta(tmp_path / "entrega")
    assert [(c.provedor, c.alvo) for c in contas] == [("Apple", "1234567"), ("Apple", "1234568")]
    assert not avisos
    assert escolher(contas, [apple_sintetico.APPLE_ID.upper()]) == escolher(contas, [apple_sintetico.ALVO])

    [r] = exportar(escolher(contas, [apple_sintetico.ALVO]), tmp_path / "a", agora="2026-01-02T03:04:05Z")
    assert Path(r["arquivo"]).name == f"{apple_sintetico.APPLE_ID}-{apple_sintetico.ALVO}.zip"
    with zipfile.ZipFile(r["arquivo"]) as z:
        assert set(z.namelist()) == set(dele) | MANIFESTOS
        assert all(z.read(n) == d and z.getinfo(n).compress_type == zipfile.ZIP_STORED for n, d in dele.items())
        m = json.loads(z.read("manifesto.json"))
    assert (m["provedor"], m["apple_id"], m["alvo"]) == ("Apple", apple_sintetico.APPLE_ID, apple_sintetico.ALVO)
    assert "beltrana" not in json.dumps(m)
    assert {ln["arquivo"]: ln["sha256"] for ln in m["arquivos"]} == {
        n: hashlib.sha256(d).hexdigest() for n, d in dele.items()
    }
    assert r["sem_hash"] == len(dele) and not r["nao_conferem"]  # a Apple não manda lista de hashes

    [outra] = exportar(escolher(contas, [apple_sintetico.ALVO]), tmp_path / "b", agora="2026-01-02T03:04:05Z")
    assert outra["sha256"] == r["sha256"]


def test_apple_pelo_caso(cfg, inst, caso, conn, tmp_path):
    dele = _entrega_apple(tmp_path / "entrega")
    rodar(cfg, inst, caso, conn, "importar_apple", pasta=str(tmp_path / "entrega"), backup="depois")
    ids = {json.loads(r["parametros"])["alvo"]: r["id"] for r in conn.execute("SELECT * FROM fontes")}
    fonte = ids[apple_sintetico.ALVO]
    op = operacao("exportar_contas_brutas")
    previa = op.prever(op.Params(fontes=[fonte]), conn, ler_config(conn, caso.nome))
    conferir(op.Previa, previa)
    assert [(c["email"], c["arquivos"]) for c in previa["contas"]] == [(apple_sintetico.APPLE_ID, len(dele))]

    t = rodar(cfg, inst, caso, conn, "exportar_contas_brutas", fontes=[fonte])
    assert t["estado"] == "concluida"
    conferir(op.Resultado, t["resultado"])
    [c] = t["resultado"]["contas"]
    adiados = sum("BACKUP" in n for n in dele)
    assert adiados and c["sem_hash"] == adiados and not c["nao_conferem"]  # o adiado não tem SHA-256 da importação

    # zip do alvo que o caso não cadastrou: fica de fora e é apontado
    (tmp_path / "entrega" / f"{apple_sintetico.ALVO}-NOTES-999.zip").write_bytes(zip_bytes({"n.txt": b"n"}))
    [conta] = contas_brutas.das_fontes(conn, [fonte])
    assert {p.membro for p in conta.pecas} == set(dele)
    assert contas_brutas.fora_do_cadastro(conn, conta) == [f"{apple_sintetico.ALVO}-NOTES-999.zip"]

    # mesmo tamanho, outro conteúdo: só o hash pega
    contato = tmp_path / "entrega" / f"{apple_sintetico.ALVO}-CONTACTS-101.zip"
    contato.write_bytes(contato.read_bytes()[:-1] + b"x")
    [r] = exportar(contas_brutas.das_fontes(conn, [fonte]), tmp_path / "saida")
    assert r["nao_conferem"] == [contato.name]

    contato.write_bytes(contato.read_bytes() + b"x")
    with pytest.raises(ValueError, match="tamanho mudou"):
        contas_brutas.das_fontes(conn, [fonte])
