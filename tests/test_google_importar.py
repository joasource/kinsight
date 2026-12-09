"""Retorno do Google (etapa 1): nomes, PDF de hashes, índice de acesso, inventário e ``importar_google``."""

from __future__ import annotations

import hashlib
import io
import random
import zipfile
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.casos import ler_config
from kinsight.export import pacote_caso
from kinsight.ingest.google import acesso, analisar_externo, analisar_interno, grupos, interpretar, inventario, varrer
from kinsight.tarefas.base import operacao
from tests.google_sintetico import (
    ANDROID,
    APARELHO,
    EMAIL,
    GAIA,
    GAIA_OUTRO,
    OUTRO,
    PROTOCOLO,
    gerar_retorno,
    texto_grande,
    zip_bytes,
)


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    """O PDF sintético é o próprio texto: o pdftotext fica de fora."""
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


def rodar(cfg, inst, caso, conn, **params):
    t = tarefas.criar(inst, caso, conn, "importar_google", params, usuario="teste", origem="cli")
    t = tarefas.executar(cfg, t["id"])
    assert t["estado"] in ("concluida", "parcial"), t
    return t["resultado"]


def _config(conn, caso):
    return ler_config(conn, caso.nome)


def test_nomes():
    assert tuple(analisar_externo(f"{PROTOCOLO}-12.zip")) == ("108000000", "20260101", 12)
    n = analisar_interno(f"{EMAIL}.{GAIA}.Mail.Messages_001.001.zip")
    assert (n.email, n.codigo, n.produto, n.recurso, n.parte, n.aparelho) == (EMAIL, GAIA, "Mail", "Messages", 1, False)
    a = analisar_interno(f"{EMAIL}.{ANDROID}.AndroidDeviceConfigurationService.DeviceAndUserProfile_001.zip")
    assert a.aparelho and a.codigo == ANDROID
    assert analisar_interno(f"{EMAIL}.Waze.pdf").produto == "Waze"
    assert analisar_interno("leiame.txt") is None and analisar_externo("1-ACCOUNT-2.zip") is None


def test_pdf_com_quebras_cabecalhos_e_hifen_sumido(tmp_path):
    arquivos = gerar_retorno(tmp_path)
    h = interpretar((tmp_path / "Valores de Hash 108000000.pdf").read_text())
    assert h.total == len(arquivos) and not h.ilegiveis
    assert all(h.de(n) == hashlib.sha512(d).hexdigest() for n, d in arquivos.items())
    assert not h.sem_arquivo(set(arquivos) - {sorted(arquivos)[0]})[1:]


def test_leitura_no_meio_igual_a_extracao(tmp_path):
    # interno sem compressão: o deflate de fora faz blocos de verdade, com fronteiras no meio do byte
    dados = zip_bytes({"a.bin": texto_grande(3, 900_000), "b.bin": texto_grande(4, 300_000)}, zipfile.ZIP_STORED)
    externo = tmp_path / "e.zip"
    externo.write_bytes(zip_bytes({"x.zip": dados}))
    with zipfile.ZipFile(externo) as z:
        info = z.getinfo("x.zip")
    ix = acesso.indexar(externo, info, passo=16 * 1024)
    assert len(ix.pontos) > 5 and any(p[2] for p in ix.pontos)  # exercita o inflatePrime
    assert (ix.sha512, ix.tamanho) == (hashlib.sha512(dados).hexdigest(), len(dados))
    with open(externo, "rb") as f:
        inicio = acesso.deslocamento_dado(f, info.header_offset)
    leitor = acesso.Leitor(externo, inicio, ix)
    r = random.Random(7)
    for _ in range(200):
        pos, n = r.randrange(len(dados)), r.randrange(1, 40_000)
        leitor.seek(pos)
        assert leitor.read(n) == dados[pos : pos + n]
    leitor.seek(0)
    with zipfile.ZipFile(leitor) as dentro, zipfile.ZipFile(io.BytesIO(dados)) as certo:
        assert dentro.read("b.bin") == certo.read("b.bin")


def test_indice_corrompido_e_refeito_e_conteudo_trocado_nao_abre(tmp_path):
    dados = zip_bytes({"a.bin": texto_grande(5)})
    externo = tmp_path / "e.zip"
    externo.write_bytes(zip_bytes({"x.zip": dados}))
    sha = hashlib.sha512(dados).hexdigest()
    with acesso.abrir_interno(externo, "x.zip", tmp_path, sha) as f:
        assert f.read() == dados
    idx = acesso.caminho_indice(tmp_path, sha)
    idx.write_bytes(idx.read_bytes()[:-5])
    with pytest.raises(acesso.IndiceInvalido):
        acesso.ler_indice(idx)
    with acesso.abrir_interno(externo, "x.zip", tmp_path, sha) as f:
        assert f.read(10) == dados[:10]
    idx.unlink()
    with pytest.raises(acesso.FluxoCorrompido):
        acesso.abrir_interno(externo, "x.zip", tmp_path, "0" * 128)


def test_inventario(tmp_path):
    gerar_retorno(tmp_path / "g")
    inv = varrer(tmp_path / "g")
    assert [e.so_fotos for e in inv.externos] == [False, True]
    assert sorted(inv.contas) == sorted([GAIA, GAIA_OUTRO])
    assert inv.contas[GAIA_OUTRO].email == OUTRO
    c = inv.contas[GAIA]
    assert (c.gaia, c.android_ids, len(c.duplicados)) == (GAIA, [ANDROID], 1)
    produtos = {p["produto"]: p for p in c.por_produto()}
    assert produtos["Keep"]["vazios"] == 1 and produtos["Mail"]["duplicados"] == 1
    assert not inv.sem_hash and not inv.nao_entregues and not inv.avisos


def test_importar_depois_agora_e_retomada(cfg, inst, caso, conn, tmp_path):
    arquivos = gerar_retorno(tmp_path / "g")
    pasta = str(tmp_path / "g")
    op = operacao("importar_google")
    previa = op.prever(op.Params(pasta=pasta, fotos="depois"), conn, _config(conn, caso))
    op.Previa.model_validate(previa)
    assert previa["estimativa_zips"] == 1 and previa["estimativa"]["bytes_a_ler"] < previa["tamanho"]

    r = rodar(cfg, inst, caso, conn, pasta=pasta, fotos="depois")
    assert not r["divergentes"] and not r["ilegiveis"] and r["externos_lidos"] == 1
    por = {f["email"]: f for f in r["fontes"]}
    assert por[EMAIL]["adiados"] == 1 and por[EMAIL]["conferidos"] == por[EMAIL]["arquivos"] - 1
    assert por[EMAIL]["sha256"] and por[OUTRO]["com_hash_google"] == 1

    r = rodar(cfg, inst, caso, conn, pasta=pasta)
    assert r["externos_lidos"] == 1  # só o de Fotos faltava
    f = {x["email"]: x for x in r["fontes"]}[EMAIL]
    assert f["conferidos"] == f["arquivos"] == f["com_hash_google"] and not f["criada"]
    assert conn.execute("SELECT count(*) FROM fontes").fetchone()[0] == 2

    linhas = conn.execute(
        "SELECT * FROM fonte_arquivos WHERE contentor_pai_id IS NOT NULL AND categoria <> 'mbox'"
    ).fetchall()
    for x in linhas:
        assert x["sha512"] == hashlib.sha512(arquivos[x["zip_nome"]]).hexdigest()
        assert x["sha256"] == hashlib.sha256(arquivos[x["zip_nome"]]).hexdigest()
        if x["zip_nome"].endswith(".zip"):
            with acesso.abrir_interno(x["zip_caminho"], x["zip_nome"], caso.pasta, x["sha512"]) as leitor:
                assert leitor.read() == arquivos[x["zip_nome"]]
    for x in conn.execute("SELECT * FROM fonte_arquivos WHERE contentor_pai_id IS NULL"):
        assert x["sha256"] == hashlib.sha256(Path(x["zip_caminho"]).read_bytes()).hexdigest()
    assert rodar(cfg, inst, caso, conn, pasta=pasta)["externos_lidos"] == 0

    # o primeiro externo tem as duas contas: o tamanho da fonte inclui o que é da outra
    por_email = {f["email"]: f["fonte_id"] for f in r["fontes"]}
    for email, externos, cadastro in ((EMAIL, 2, 2), (OUTRO, 1, 1)):
        c = grupos.da_conta(conn, por_email[email])
        assert (c["externos"], c["compartilhados"], c["cadastro"]) == (externos, 1, cadastro)
        meus = [d for n, d in arquivos.items() if n.startswith(email + ".")]
        assert c["tamanho_conta"] == sum(map(len, meus))
    # prévia do pacote: o externo compartilhado conta uma vez
    previa = pacote_caso.previa(conn, caso.pasta)
    assert previa["zips"] == 2
    assert previa["zips_bytes"] == sum(p.stat().st_size for p in Path(pasta).glob("*.zip"))


def test_divergente_do_pdf_e_externo_alterado(cfg, inst, caso, conn, tmp_path):
    ruim = f"{EMAIL}.{GAIA}.Mail.Messages_001.zip"
    gerar_retorno(tmp_path / "g", errados={ruim})
    pasta = str(tmp_path / "g")
    r = rodar(cfg, inst, caso, conn, pasta=pasta, contas=[EMAIL])
    assert [d.split(":")[0] for d in r["divergentes"]] == [ruim]
    assert operacao("importar_google").parcial(r)
    sha = conn.execute("SELECT sha256 FROM fonte_arquivos WHERE contentor_pai_id IS NULL ORDER BY zip_nome").fetchone()[
        0
    ]

    # mesmo tamanho, conteúdo diferente (hora no 1º cabeçalho local): o hash guardado não é sobrescrito
    alvo = tmp_path / "g" / f"{PROTOCOLO}-1.zip"
    b = bytearray(alvo.read_bytes())
    b[10] ^= 1
    alvo.write_bytes(bytes(b))
    r = rodar(cfg, inst, caso, conn, pasta=pasta, contas=[EMAIL], reconferir=True)
    assert any(d.startswith(f"{PROTOCOLO}-1.zip: SHA-256") for d in r["divergentes"])
    agora = conn.execute(
        "SELECT sha256 FROM fonte_arquivos WHERE contentor_pai_id IS NULL ORDER BY zip_nome"
    ).fetchone()[0]
    assert agora == sha


def test_validar_pasta_sem_zips(conn, tmp_path):
    op = operacao("importar_google")
    with pytest.raises(ValueError, match="Nenhum zip"):
        op.validar(op.Params(pasta=str(tmp_path)), conn)
    gerar_retorno(tmp_path / "g")
    with pytest.raises(ValueError, match="Conta sem nada"):
        op.validar(op.Params(pasta=str(tmp_path / "g"), contas=[EMAIL, "x@y.com"]), conn)


def test_mesmo_email_com_duas_contas(cfg, inst, caso, conn, tmp_path):
    pasta = tmp_path / "g"
    pasta.mkdir()
    pre = f"{EMAIL}.{GAIA}"
    membros = {
        f"{pre}.Mail.Messages_001.zip": zip_bytes({"a.mbox": b"x"}),
        f"{EMAIL}.{GAIA_OUTRO}.Keep.Content_001.zip": zip_bytes({"Keep.Content.NoRecords.txt": b""}),
        f"{EMAIL}.{ANDROID}.{APARELHO}_001.zip": zip_bytes({"a.html": b"<p>"}),
    }
    (pasta / f"{PROTOCOLO}-1.zip").write_bytes(zip_bytes(membros))
    inv = varrer(pasta)
    assert [(c.chave, len(c.internos)) for c in inv.contas.values()] == [(GAIA, 2), (GAIA_OUTRO, 1)]
    r = rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert len(r["fontes"]) == 2 and all(f"(ID {f['gaia']})" in f["rotulo"] for f in r["fontes"])
    assert sum(f["conferidos"] for f in r["fontes"]) == 3


@pytest.mark.parametrize("so", ["fotos", "backup", "demais"])
def test_so_um_grupo_e_depois_o_resto(cfg, inst, caso, conn, tmp_path, so):
    """Cada grupo sozinho, num zip externo que mistura os três: o resto fica sem hash até ser pedido."""
    pasta = tmp_path / "g"
    pasta.mkdir()
    pre = f"{EMAIL}.{GAIA}"
    nomes = {
        "fotos": f"{pre}.GooglePhotos.PhotoResourceLegal_001.zip",
        "backup": f"{pre}.DriveMobileBackups.Backup_001.zip",
        "demais": f"{pre}.Mail.Messages_001.zip",
    }
    membros = {n: zip_bytes({f"{g}.bin": texto_grande(9, 50_000)}) for g, n in nomes.items()}
    (pasta / f"{PROTOCOLO}-1.zip").write_bytes(zip_bytes(membros))
    escolha = {g: "agora" if g == so else "depois" for g in nomes}

    f = rodar(cfg, inst, caso, conn, pasta=str(pasta), **escolha)["fontes"][0]
    assert (f["conferidos"], f["adiados"]) == (1, 2) and f["sha256"]
    sql = "SELECT zip_nome FROM fonte_arquivos WHERE contentor_pai_id IS NOT NULL AND sha512 IS NOT NULL"
    assert [r[0] for r in conn.execute(sql)] == [nomes[so]]
    assert len(list((caso.pasta / "indices_google").iterdir())) == 1
    assert rodar(cfg, inst, caso, conn, pasta=str(pasta), **escolha)["externos_lidos"] == 0

    f = rodar(cfg, inst, caso, conn, pasta=str(pasta))["fontes"][0]
    assert (f["conferidos"], f["adiados"]) == (3, 0)


def test_nada_marcado():
    with pytest.raises(ValueError, match="ao menos um"):
        operacao("importar_google").Params(pasta="/", fotos="depois", backup="depois", demais="depois")


def test_membros_sobrepostos_param_a_leitura_do_zip(tmp_path, monkeypatch):
    """Sem a guarda, o tamanho negativo virava ``read(-n)`` e carregava o resto do zip na memória."""
    from types import SimpleNamespace

    from kinsight.ingest.google.inventario import Externo
    from kinsight.tarefas.operacoes import google as op

    caminho = tmp_path / f"{PROTOCOLO}-1.zip"
    caminho.write_bytes(zip_bytes({"a.zip": texto_grande(1), "b.zip": texto_grande(2)}))
    monkeypatch.setattr(acesso, "deslocamento_dado", lambda f, o: 0)  # os dois "começam" no mesmo lugar
    ctx = SimpleNamespace(progresso=lambda *a: None)
    e = Externo(caminho.name, str(caminho), caminho.stat().st_size, 1, PROTOCOLO)
    with pytest.raises(OSError, match="sobrepostos"):
        op._passada(ctx, e, {"a.zip", "b.zip"}, 0, e.tamanho)


def test_interno_corrompido_nao_perde_o_externo(tmp_path):
    """O membro ruim é anotado e os demais continuam; o SHA-256 do externo segue sendo o do arquivo."""
    from types import SimpleNamespace

    from kinsight.ingest.google.inventario import Externo
    from kinsight.tarefas.operacoes import google as op

    caminho = tmp_path / f"{PROTOCOLO}-1.zip"
    dados = bytearray(zip_bytes({"a.zip": texto_grande(1), "b.zip": texto_grande(2)}))
    with zipfile.ZipFile(io.BytesIO(bytes(dados))) as z:
        a = z.getinfo("a.zip")
    inicio = acesso.deslocamento_dado(io.BytesIO(bytes(dados)), a.header_offset)
    dados[inicio : inicio + 64] = b"\xff" * 64  # tipo de bloco inválido logo no começo do deflate
    caminho.write_bytes(bytes(dados))
    ctx = SimpleNamespace(progresso=lambda *a: None)
    e = Externo(caminho.name, str(caminho), len(dados), 1, PROTOCOLO)
    sha, indices, ruins = op._passada(ctx, e, {"a.zip", "b.zip"}, 0, e.tamanho)
    assert list(ruins) == ["a.zip"] and list(indices) == ["b.zip"]
    assert sha == hashlib.sha256(bytes(dados)).hexdigest()
