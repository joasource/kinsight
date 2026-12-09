"""Importação do retorno da Apple (etapa 2): nomes, diretório central, conta, prévia e operação ``importar_apple``."""

from __future__ import annotations

import hashlib
import zipfile

import pytest

from kinsight import tarefas
from kinsight.anexos_io import abrir_anexo
from kinsight.db import connect
from kinsight.ingest.apple import analisar_nome, ler_conta, ler_zip, sha256_manifesto, varrer
from kinsight.ingest.apple.zips import ZipIlegivel
from kinsight.tarefas.base import Contexto, operacao
from tests.apple_sintetico import ALVO, APPLE_ID, OUTRO_ALVO, gerar_retorno, zip_stored


def sha(caminho) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


# ─── nomes, zips, conta ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "nome, esperado",
    [
        ("1234567-ACCOUNT-900246.zip", ("1234567", "ACCOUNT", 900246)),
        ("1234567-FACETIME-LOG-900121.zip", ("1234567", "FACETIME-LOG", 900121)),
        ("1234567-mail-log-7.ZIP", ("1234567", "MAIL-LOG", 7)),
    ],
)
def test_nome_do_zip(nome, esperado):
    assert tuple(analisar_nome(nome)) == esperado


@pytest.mark.parametrize("nome", ["leiame.txt", "ACCOUNT-1.zip", "1234567-ACCOUNT.zip", "1234567-1-2.zip", "x.zip"])
def test_nome_fora_do_padrao(nome):
    assert analisar_nome(nome) is None


def test_deslocamento_bate_com_os_bytes(tmp_path):
    z = zip_stored(tmp_path / "a.zip", {"x/um.bin": b"1" * 100, "x/dois.bin": bytes(range(200))})
    membros = {m.nome: m for m in ler_zip(z, com_deslocamento=True)}
    dados = z.read_bytes()
    m = membros["x/dois.bin"]
    assert dados[m.deslocamento : m.deslocamento + m.tamanho] == bytes(range(200)) and m.stored
    assert ler_zip(z)[0].deslocamento is None  # sem pedir, não lê um cabeçalho por membro


def test_nome_cp850_sem_flag_e_utf8_com_flag(tmp_path):
    cp = zip_stored(tmp_path / "cp.zip", {"Contatos/mãe.vcf": b"x"})
    u8 = zip_stored(tmp_path / "u8.zip", {"Contatos/mãe.vcf": b"x"}, utf8=True)
    a, b = ler_zip(cp)[0], ler_zip(u8)[0]
    assert a.nome == b.nome == "Contatos/mãe.vcf"
    assert not a.utf8 and b.utf8 and a.nome_bruto != a.nome


def test_zip_corrompido_vira_excecao_propria(tmp_path):
    ruim = tmp_path / "ruim.zip"
    ruim.write_bytes(b"isto nao e um zip")
    with pytest.raises(ZipIlegivel):
        ler_zip(ruim)


def test_ler_conta(tmp_path):
    gerar_retorno(tmp_path / "r")
    c = ler_conta(str(tmp_path / "r" / f"{ALVO}-ACCOUNT-100.zip"))
    assert (c.apple_id, c.ds_id, c.nome, c.situacao) == (APPLE_ID, "1", "Fulano de Tal", "Active")
    assert c.telefones == ["+5527999990000", "5527988880000", "1-27999990000"] and not c.avisos


def test_conta_com_planilha_ilegivel_cai_no_caminho(tmp_path):
    z = zip_stored(tmp_path / "a.zip", {f"1/2/{APPLE_ID}-{ALVO}//Account/x.xlsx": b"nao e xlsx"})
    c = ler_conta(str(z))
    assert c.apple_id == APPLE_ID and c.nome is None and c.avisos


# ─── inventário ──────────────────────────────────────────────────────────────


def test_varrer_agrupa_por_alvo_e_categoria(tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_retorno(pasta, alvo=OUTRO_ALVO, apple_id="outro@icloud.com", com_account=False)
    (pasta / "leiame.txt").write_text("fora do padrão")
    (pasta / f"{ALVO}-MAIL-999.zip").write_bytes(b"truncado")
    zip_stored(pasta / f"{ALVO}-NOTES-998.zip", {"n.txt": b"x" * 40}, comprimido=True)
    inv = varrer(pasta)
    assert list(inv.alvos) == [ALVO, OUTRO_ALVO] and inv.ignorados == ["leiame.txt"]
    a = inv.alvos[ALVO]
    assert a.conta.apple_id == APPLE_ID
    cats = {c["categoria"]: c for c in a.por_categoria()}
    assert cats["BACKUP"]["zips"] == 2 and cats["BACKUP"]["membros"] == 8
    assert cats["CONTACTS"]["rotulo"] == "Contatos"
    assert any("ilegível" in x and "MAIL" in x for x in a.avisos)
    assert any("NOTES" in x and "compressão" in x for x in a.avisos)
    assert any("ACCOUNT" in x for x in inv.alvos[OUTRO_ALVO].avisos)
    assert [c["categoria"] for c in a.por_categoria()] == sorted(cats)  # ordem estável
    assert list(varrer(pasta, [OUTRO_ALVO]).alvos) == [OUTRO_ALVO]
    assert "9999999" in varrer(pasta, ["9999999"]).avisos[0]


# ─── operação ────────────────────────────────────────────────────────────────


def _rodar(cfg, inst, caso, conn, **params):
    t = tarefas.criar(inst, caso, conn, "importar_apple", params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


def test_previa_nao_grava(conn, tmp_path):
    from kinsight.casos import ler_config

    pasta = gerar_retorno(tmp_path / "r")
    op = operacao("importar_apple")
    r = op.prever(op.Params(pasta=str(pasta)), conn, ler_config(conn, "x"))
    assert r["valido"] and r["zips"] == 6 and r["estimativa"]["espaco_extra_bytes"] == 0
    assert r["estimativa"]["bytes_a_ler"] == r["tamanho"]
    assert r["alvos"][0]["conta"]["apple_id"] == APPLE_ID and r["alvos"][0]["fonte_existente"] is None
    assert conn.execute("SELECT count(*) FROM fontes").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM fonte_arquivos").fetchone()[0] == 0


def test_executar_cria_uma_fonte_por_alvo(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_retorno(pasta, alvo=OUTRO_ALVO, apple_id="outro@icloud.com")
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta), rotulo="Apreensão 1")
    assert t["estado"] == "concluida", t
    fontes = conn.execute("SELECT * FROM fontes ORDER BY id").fetchall()
    assert [f["tipo"] for f in fontes] == ["apple_telematico"] * 2
    assert fontes[0]["rotulo"] == f"Apreensão 1 — Apple {ALVO} — {APPLE_ID}" and fontes[0]["itens"] == 0
    zips = conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ?", (fontes[0]["id"],)).fetchall()
    assert len(zips) == 6 and {z["alvo"] for z in zips} == {ALVO}
    for z in zips:
        assert z["sha256"] == sha(pasta / z["zip_nome"]) and z["tamanho"] == (pasta / z["zip_nome"]).stat().st_size
    assert fontes[0]["sha256"] == sha256_manifesto((z["zip_nome"], z["sha256"]) for z in zips)
    assert fontes[0]["tamanho"] == sum(z["tamanho"] for z in zips)
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'importar_apple'").fetchone()[0] == 2


def test_membro_do_zip_cadastrado_abre_pelo_anexos_io(cfg, inst, caso, conn, tmp_path):
    """O cadastro da etapa 2 é o que a etapa 1 lê: um anexo apontando para o membro devolve os bytes dele."""
    pasta = gerar_retorno(tmp_path / "r")
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    z = conn.execute("SELECT * FROM fonte_arquivos WHERE categoria = 'CONTACTS'").fetchone()
    m = ler_zip(z["zip_caminho"], com_deslocamento=True)[0]
    conn.execute("INSERT INTO audios(id, fonte_id, nome, tipo) VALUES (1, ?, 'c', 'documento')", (z["fonte_id"],))
    conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, contentor_id, contentor_offset, contentor_tamanho, membro) "
        "VALUES (1, 1, 'documento', ?, ?, ?, ?)",
        (z["id"], m.deslocamento, m.tamanho, m.nome),
    )
    with abrir_anexo(conn, 1) as f:
        assert f.read().startswith(b"BEGIN:VCARD")


def test_rodar_de_novo_atualiza_e_nao_duplica(cfg, inst, caso, conn, tmp_path, monkeypatch):
    pasta = gerar_retorno(tmp_path / "r")
    _rodar(cfg, inst, caso, conn, pasta=str(pasta), rotulo="Apreensão 1")
    antes = conn.execute("SELECT id, sha256, rotulo FROM fontes").fetchall()
    lidos = []
    monkeypatch.setattr(
        "kinsight.tarefas.operacoes.apple.ImportarApple.sha256", staticmethod(lambda *a: lidos.append(a) or "x")
    )
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida" and t["resultado"]["fontes"][0]["mantidos"] == 6 and not lidos
    depois = conn.execute("SELECT id, sha256, rotulo FROM fontes").fetchall()
    assert [tuple(r) for r in antes] == [tuple(r) for r in depois]  # mesmo rótulo: sem rótulo novo, o antigo fica
    assert conn.execute("SELECT count(*) FROM fonte_arquivos").fetchone()[0] == 6


def test_reconferir_com_zip_alterado_avisa_e_nao_sobrescreve(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    alvo = pasta / f"{ALVO}-CONTACTS-101.zip"
    original = conn.execute("SELECT sha256 FROM fonte_arquivos WHERE zip_nome = ?", (alvo.name,)).fetchone()[0]
    manifesto = conn.execute("SELECT sha256 FROM fontes").fetchone()[0]
    b = bytearray(alvo.read_bytes())
    b[40] ^= 0xFF  # mesmo tamanho, conteúdo diferente
    alvo.write_bytes(bytes(b))
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta), reconferir=True)
    assert t["estado"] == "concluida" and len(t["resultado"]["divergentes"]) == 1
    assert alvo.name in t["resultado"]["divergentes"][0]
    assert conn.execute("SELECT sha256 FROM fonte_arquivos WHERE zip_nome = ?", (alvo.name,)).fetchone()[0] == original
    assert conn.execute("SELECT sha256 FROM fontes").fetchone()[0] == manifesto  # o cadastro original fica


def test_zip_que_mudou_de_tamanho_diverge_mesmo_sem_reconferir(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    alvo = pasta / f"{ALVO}-CONTACTS-101.zip"
    alvo.write_bytes(alvo.read_bytes() + b"\0")
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert "tamanho" in t["resultado"]["divergentes"][0]


def test_zip_ausente_e_ilegivel_viram_aviso(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    (pasta / f"{ALVO}-CONTACTS-101.zip").unlink()
    (pasta / f"{ALVO}-MAIL-999.zip").write_bytes(b"truncado")
    r = _rodar(cfg, inst, caso, conn, pasta=str(pasta))["resultado"]
    assert any("CONTACTS" in x for x in r["ausentes"]) and any("MAIL" in x for x in r["ilegiveis"])
    assert conn.execute("SELECT count(*) FROM fonte_arquivos WHERE zip_nome LIKE '%MAIL%'").fetchone()[0] == 0


def test_cancelar_no_meio_mantem_o_que_ja_foi_calculado_e_continua(cfg, inst, caso, conn, tmp_path, monkeypatch):
    pasta = gerar_retorno(tmp_path / "r")
    monkeypatch.setattr(Contexto, "INTERVALO", 0)
    original = operacao("importar_apple").sha256
    feitos = []

    def cancela_no_terceiro(ctx, caminho, base, total):
        if len(feitos) == 2:
            c = connect(cfg.instancia_db)
            c.execute("UPDATE tarefas SET cancelar = 1 WHERE estado = 'executando'")
            c.commit()
            c.close()
        feitos.append(caminho)
        return original(ctx, caminho, base, total)

    monkeypatch.setattr("kinsight.tarefas.operacoes.apple.ImportarApple.sha256", staticmethod(cancela_no_terceiro))
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "cancelada"
    prontos = conn.execute("SELECT count(*) FROM fonte_arquivos WHERE sha256 IS NOT NULL").fetchone()[0]
    assert prontos == 2 and conn.execute("SELECT sha256 FROM fontes").fetchone()[0] is None
    monkeypatch.undo()
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida" and t["resultado"]["fontes"][0]["mantidos"] == 2
    assert conn.execute("SELECT count(*) FROM fontes").fetchone()[0] == 1
    assert conn.execute("SELECT sha256 FROM fontes").fetchone()[0]


def test_alvo_filtrado(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_retorno(pasta, alvo=OUTRO_ALVO, apple_id="outro@icloud.com")
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta), alvos=[OUTRO_ALVO])
    assert [f["alvo"] for f in t["resultado"]["fontes"]] == [OUTRO_ALVO]


def test_pasta_invalida(conn, tmp_path):
    op = operacao("importar_apple")
    with pytest.raises(ValueError, match="contêiner"):
        op.Params(pasta=str(tmp_path / "nao-existe"))
    with pytest.raises(ValueError, match="número"):
        op.Params(pasta=str(tmp_path), alvos=["abc"])
    vazia = tmp_path / "vazia"
    vazia.mkdir()
    with pytest.raises(ValueError, match="Nenhum zip"):
        op.validar(op.Params(pasta=str(vazia)), conn)


def test_zips_nao_sao_tocados(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    antes = {p.name: (p.stat().st_mtime_ns, sha(p)) for p in pasta.iterdir()}
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert {p.name: (p.stat().st_mtime_ns, sha(p)) for p in pasta.iterdir()} == antes
    assert not [p for p in pasta.rglob("*") if p.is_dir()] and zipfile.is_zipfile(pasta / f"{ALVO}-BACKUP-102.zip")


def test_previa_pela_api(api, tmp_path):
    c = api
    pasta = gerar_retorno(tmp_path / "r")
    r = c.post("/api/operacoes/previa", json={"operacao": "importar_apple", "parametros": {"pasta": str(pasta)}})
    assert r.status_code == 200, r.text
    assert r.json()["alvos"][0]["categorias"][0]["categoria"] == "ACCOUNT"
    r = c.post(
        "/api/operacoes/previa", json={"operacao": "importar_apple", "parametros": {"pasta": str(tmp_path / "x")}}
    )
    assert r.status_code == 422


def test_remover_a_fonte_leva_o_cadastro_dos_zips_e_nao_toca_nos_zips(cfg, inst, caso, conn, tmp_path):
    from kinsight.ingest import remover_fonte

    pasta = gerar_retorno(tmp_path / "r")
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    remover_fonte(conn, conn.execute("SELECT id FROM fontes").fetchone()[0])
    assert conn.execute("SELECT count(*) FROM fonte_arquivos").fetchone()[0] == 0
    assert len(list(pasta.iterdir())) == 6


def test_zip_novo_cancelado_nao_deixa_manifesto_antigo_valendo(cfg, inst, caso, conn, tmp_path, monkeypatch):
    pasta = gerar_retorno(tmp_path / "r")
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert conn.execute("SELECT sha256 FROM fontes").fetchone()[0]
    for n in (200, 201):
        zip_stored(pasta / f"{ALVO}-NOTES-{n}.zip", {"n.txt": b"nota %d" % n})
    monkeypatch.setattr(Contexto, "INTERVALO", 0)
    original = operacao("importar_apple").sha256
    feitos = []

    def cancela_no_segundo(ctx, caminho, base, total):
        if feitos:
            c = connect(cfg.instancia_db)
            c.execute("UPDATE tarefas SET cancelar = 1 WHERE estado = 'executando'")
            c.commit()
            c.close()
        feitos.append(caminho)
        return original(ctx, caminho, base, total)

    monkeypatch.setattr("kinsight.tarefas.operacoes.apple.ImportarApple.sha256", staticmethod(cancela_no_segundo))
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta))["estado"] == "cancelada"
    assert conn.execute("SELECT count(*) FROM fonte_arquivos").fetchone()[0] == 7  # o primeiro novo ficou
    assert conn.execute("SELECT sha256 FROM fontes").fetchone()[0] is None  # e o manifesto antigo não vale mais
    monkeypatch.undo()
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["resultado"]["fontes"][0]["novos"] == 1 and conn.execute("SELECT sha256 FROM fontes").fetchone()[0]
