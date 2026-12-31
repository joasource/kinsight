"""Etapa 5: backup do aparelho no iCloud (BACKUP) lido com o manifesto FileInfoList."""
# ruff: noqa: E501

from __future__ import annotations

import io
import json
import zipfile

import pytest

from kinsight.ingest.apple.backup import (
    chave_do_id,
    chave_do_membro,
    data_apple,
    inventario_de_apps,
    ler_fichas,
    ler_keybag,
)
from tests.anexos_preservados import conferir_releitura
from tests.apple_sintetico import ALVO, ficha_backup, gerar_backup, gerar_retorno
from tests.test_apple_drive_whatsapp import FONE, MP4, OPUS1, PDF, UUID, _drive, _rodar

OPUS3 = b"OggS" + b"3" * 250
OPUS4 = b"OggS" + b"4" * 150
D = f"{FONE[:4]}1111@s.whatsapp.net"  # a conversa individual do Drive sintético
J = "Message/Media"


def _arquivos() -> list[tuple[str, bytes]]:
    return [
        (f"{J}/{D}/a/b/{UUID}.opus", OPUS1),  # o Drive já tem (mesmo conteúdo, mesma conversa)
        (f"{J}/{D}/c/d/novo.opus", OPUS3),  # só no backup
        (f"{J}/120363777@g.us/e/f/enganosa.jpg", OPUS4),  # extensão de imagem, conteúdo Ogg
        (f"{J}/777@lid/1/1/a.opus", OPUS3 + b"x"),  # repetido dentro do backup: este fica
        (f"{J}/888@lid/2/2/b.opus", OPUS3 + b"x"),  # …e este só acrescenta a origem
        (f"{J}/{D}/a/b/{UUID[:-1]}2.thumb", b"\xff\xd8\xff\xe0" + b"t" * 20),  # a mídia do Drive existe: apoio
        (f"{J}/120363000000@g.us/z/z/semmidia.thumb", b"\xff\xd8\xff\xe0" + b"u" * 21),  # o Drive já a tem
        (f"{J}/9999@lid/q/q/solo.thumb", b"\xff\xd8\xff\xe0" + b"s" * 22),  # sem mídia em lugar nenhum
        (f"{J}/{D}/a/b/link.favicon", b"\xff\xd8\xff\xe0" + b"f" * 9),  # nunca item
        ("Media/Profile/1-2.thumb", b"\xff\xd8\xff\xe0" + b"p" * 9),
        ("Library/Assets/StatusThumb/5527@status/x.mmsthumb", b"\xff\xd8\xff\xe0" + b"q" * 9),
        ("Library/Preferences/com.exemplo.app.plist", b"bplist00" + b"p" * 20),
        ("Library/Preferences/com.apple.springboard.plist", b"bplist00" + b"q" * 20),
        ("Documents/pdf/sicredi_1.pdf", PDF + b"s"),
        ("Documents/Fatura 2025.pdf", PDF + b"f"),
        ("Documents/videos/v.mp4", MP4 + b"v"),
        ("Documents/dial/fw.mp4", MP4 + b"w"),  # firmware de aplicativo: fora
        ("Documents/rules/x.json", b"{}"),
        ("stickers/no-sticker-pack/s.webp", b"RIFF\x10\x00\x00\x00WEBP" + b"S" * 20),
        ("Library/Caches/x.bin", b"cache"),
    ]


MODIFIED = {f"{J}/{D}/c/d/novo.opus": 788_091_098, "Documents/videos/v.mp4": None}


@pytest.fixture
def pasta_backup(tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    _drive(pasta)
    for velho in pasta.glob(f"{ALVO}-BACKUP-10?.zip"):  # os BACKUP de enfeite do retorno sintético (sem manifesto)
        velho.unlink()
    gerar_backup(
        pasta, _arquivos(), modified=MODIFIED, sem_ficha=[("x", b"sem ficha")], ficha_orfa="Documents/orfa.pdf"
    )
    return pasta


@pytest.fixture
def lido(cfg, inst, caso, conn, pasta_backup):
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta_backup))
    assert t["estado"] == "concluida", t
    return pasta_backup, t["resultado"]["fontes"][0]["itens"]


# ─── 5.1: o manifesto ───────────────────────────────────────────────────────


def test_ficha_nao_e_json_e_a_juncao_parte_da_ficha():
    reg = ficha_backup("S1", "ab/cd=", 7, "zz_", "Message/Media/1@lid/a/b/x.opus", modified=788_091_098, size=5)
    with pytest.raises(ValueError):  # as aspas do <?xml?> dentro da string
        json.loads(reg)
    f = ler_fichas(io.BytesIO(b"cabecalho\n\n" + reg.encode() + reg.replace("ab/cd=", "ef=").encode()))
    assert sorted(f.por_membro) == ["F_S1_ab__cd=_7_zz_", "F_S1_ef=_7_zz_"]
    ficha = f.por_membro["F_S1_ab__cd=_7_zz_"]
    assert ficha.caminho == "Message/Media/1@lid/a/b/x.opus"
    assert ficha.tamanho == 5  # o do plist, não o `contents.size` (cifrado)
    assert ficha.modified.strftime("%Y-%m-%d") == "2025-12-22"  # 788091098 s desde 2001, não o `modified` do registro
    assert chave_do_id(ficha.id) == "F_S1_ab__cd=_7_zz_"
    assert chave_do_membro("1/2/backup/D_x/S_y/F_S1_ab__cd=_7_zz_") == "F_S1_ab__cd=_7_zz_"
    assert chave_do_membro("1/2/backup/D_x/FileInfoList.zip") is None


def test_ler_fichas_em_blocos_pequenos_e_cdata(monkeypatch):
    from kinsight.ingest.apple import backup as b

    monkeypatch.setattr(b, "_BLOCO", 37)  # o registro cortado no meio de um caractere UTF-8 passa ao bloco seguinte
    regs = [ficha_backup("S", f"h{i}", i, "x", f"Documents/ç ã {i}.pdf", cdata=i % 2 == 0) for i in range(30)]
    f = ler_fichas(io.BytesIO(("cab\n" + "".join(regs)).encode()))
    assert len(f.por_membro) == 30 and f.cdata == 15 and f.sem_caminho == 0
    assert f.por_membro["F_S_h3_3_x"].caminho == "Documents/ç ã 3.pdf"


def test_datas_da_apple():
    assert data_apple("788091098").year == 2025
    assert data_apple("0") is None  # 2001
    assert data_apple("-1") is None and data_apple("x") is None and data_apple(None) is None


def test_keybag_so_guarda_o_que_descreve():
    kb = ler_keybag(
        'cab\n{"results":[{"recordType":"Manifest","fields":{"domainName":"AppDomain-a","wrapping_key":"X"}},'
        '{"recordType":"Device","fields":{"deviceName":"d","serialNumber":"S","pcs":"X"}},'
        '{"id":"S:1","recordType":"Snapshot","fields":{"___createTime":1776164784196,"productVersion":"17"}}]}'
    )
    assert kb.dominios == ["AppDomain-a"] and kb.dispositivos[0]["serie"] == "S"
    assert kb.snapshots[0]["criado_em"] == "2026-04-14T11:06:24Z"
    assert "X" not in json.dumps(kb.como_dict())


def test_inventario_de_apps_so_pelo_nome():
    assert inventario_de_apps(
        ["Library/Preferences/com.a.b.plist", "Library/Preferences/x/y.plist", "Documents/z.plist"]
    ) == ["com.a.b"]


# ─── 5.2/5.3: itens ─────────────────────────────────────────────────────────


def test_contagens(lido):
    _, r = lido
    assert r["backup_fichas"] == 21 and r["backup_membros"] == 21 and r["backup_sem_ficha"] == 1
    assert r["backup_ficha_sem_membro"] == 1 and r["backup_fichas_cdata"] == 1
    print({k: v for k, v in r.items() if k.startswith(("backup", "mini", "whatsapp", "recus", "avisos", "itens"))})


def _det(r) -> dict:
    return json.loads(r["detalhes"] or "{}")


def _por_caminho(conn, caminho: str):
    return conn.execute("SELECT * FROM audios WHERE path = ?", (caminho,)).fetchall()


def test_item_novo_na_conversa_do_drive_sem_remetente(lido, conn):
    (um,) = _por_caminho(conn, f"{J}/{D}/c/d/novo.opus")
    drive = conn.execute(
        "SELECT * FROM audios WHERE origem_id LIKE '%104.zip:%' AND nome = ?", (f"{UUID}.opus",)
    ).fetchone()
    assert (
        um["conversa_id"] == drive["conversa_id"] and um["conta_id"] == drive["conta_id"]
    )  # mesma conversa, mesma conta
    assert conn.execute("SELECT numero FROM contas WHERE id = ?", (um["conta_id"],)).fetchone()[0] == FONE
    assert um["tipo"] == "audio" and um["app"] == "whatsapp" and um["de_titular"] is None and um["remetente"] is None
    assert um["ts_utc"] == "2025-12-22T10:11:38Z" and um["ts_fonte"] == "mtime_backup" and um["hash_ok"] == 1
    d = _det(um)
    assert d["reconstruida_do_backup"] and d["data_aproximada"]
    (e,) = d["backup_icloud"]
    assert e["caminho_original"] == f"{J}/{D}/c/d/novo.opus" and e["snapshot"] == "C81F8767-A27B-46F7-BD0B-A651EF304202"
    assert e["modificado_em"] == "2025-12-22T10:11:38Z" and set(d["origem"][0]) == {"arquivo", "tabela", "offset"}


def test_tipo_pelo_conteudo_e_arquivo_abre_com_sha(lido, conn):
    import hashlib

    from kinsight.anexos_io import abrir_anexo

    (r,) = _por_caminho(conn, f"{J}/120363777@g.us/e/f/enganosa.jpg")
    assert r["tipo"] == "audio" and r["contentor_id"] is not None  # a extensão diz imagem, o conteúdo diz Ogg
    with abrir_anexo(conn, r["id"], "audios") as f:
        assert f.read() == OPUS4
    with abrir_anexo(conn, conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (r["id"],)).fetchone()[0]) as f:
        assert hashlib.sha256(f.read()).hexdigest().upper() == r["sha256"]
    (fig,) = _por_caminho(conn, "stickers/no-sticker-pack/s.webp")
    assert fig["tipo"] == "figurinha"
    assert conn.execute("SELECT nome, tipo FROM conversas WHERE id = ?", (fig["conversa_id"],)).fetchone()[0] == (
        "Figurinhas e GIFs salvos"
    )


def test_conteudo_do_drive_nao_vira_segundo_item(lido, conn):
    assert _por_caminho(conn, f"{J}/{D}/a/b/{UUID}.opus") == []  # nenhum item novo para o mesmo conteúdo
    drive = conn.execute("SELECT * FROM audios WHERE nome = ? AND app = 'whatsapp'", (f"{UUID}.opus",)).fetchall()
    assert len(drive) == 1
    d = _det(drive[0])
    assert len(d["origem"]) == 2 and d["origem"][1]["arquivo"].startswith(f"{ALVO}-BACKUP-")
    assert d["backup_icloud"][0]["caminho_original"] == f"{J}/{D}/a/b/{UUID}.opus"
    assert conn.execute("SELECT count(*) FROM audios WHERE sha256 = ?", (drive[0]["sha256"],)).fetchone()[0] == 1


def test_repetido_no_backup_fica_no_primeiro_caminho(lido, conn):
    assert len(_por_caminho(conn, f"{J}/777@lid/1/1/a.opus")) == 1  # o primeiro em ordem de caminho
    assert _por_caminho(conn, f"{J}/888@lid/2/2/b.opus") == []
    d = _det(_por_caminho(conn, f"{J}/777@lid/1/1/a.opus")[0])
    assert [e["caminho_original"] for e in d["backup_icloud"]] == [f"{J}/777@lid/1/1/a.opus", f"{J}/888@lid/2/2/b.opus"]
    assert len(d["origem"]) == 2
    _, r = lido
    assert r["backup_repetidos"] == 1 and r["backup_dup_outra_conversa"] == 1  # a 888@lid não ganhou conversa própria
    assert conn.execute("SELECT count(*) FROM conversas WHERE jid = '888@lid'").fetchone()[0] == 0


def test_miniaturas_so_com_o_interruptor(cfg, inst, caso, conn, lido):
    _, r = lido
    assert (r["backup_miniaturas_apoio"], r["backup_miniaturas_ja_item"], r["backup_miniaturas_sem_midia"]) == (1, 1, 1)
    assert r["backup_miniaturas_itens"] == 0 and _por_caminho(conn, f"{J}/9999@lid/q/q/solo.thumb") == []
    assert conn.execute("SELECT count(*) FROM audios WHERE nome LIKE '%.favicon'").fetchone()[0] == 0
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple", backup_miniaturas=True)
    r = t["resultado"]["fontes"][0]["itens"]
    assert r["backup_miniaturas_itens"] == 1
    (m,) = _por_caminho(conn, f"{J}/9999@lid/q/q/solo.thumb")
    assert m["estado_origem"] == "so_miniatura" and m["tipo"] == "imagem"
    # o item da etapa 6 não mudou: a regra é só sobre o que o backup traz
    assert conn.execute("SELECT count(*) FROM audios WHERE estado_origem = 'so_miniatura'").fetchone()[0] == 2


def test_documentos_por_pasta_e_o_resto_so_inventario(lido, conn):
    pastas = {
        r["nome"]: r for r in conn.execute("SELECT * FROM conversas WHERE app = 'icloud_backup' AND tipo = 'arquivos'")
    }
    assert set(pastas) == {"Backup do iCloud › Documents", "Backup do iCloud › Documents/pdf",
                           "Backup do iCloud › Documents/videos"}  # fmt: skip
    (v,) = _por_caminho(conn, "Documents/videos/v.mp4")
    assert v["ts_epoch"] is None and v["ts_fonte"] == "desconhecida" and v["tipo"] == "video"
    (p,) = _por_caminho(conn, "Documents/pdf/sicredi_1.pdf")
    assert (
        p["tipo"] == "documento"
        and p["ts_fonte"] == "arquivo_modificado"
        and p["remetente"] == "fulano.sintetico@icloud.com"
    )
    assert len(_por_caminho(conn, "Documents/Fatura 2025.pdf")) == 1  # caminho em CDATA
    for fora in ("Documents/dial/fw.mp4", "Documents/rules/x.json", "Library/Caches/x.bin", "Media/Profile/1-2.thumb",
                 "Library/Preferences/com.exemplo.app.plist", "Library/Assets/StatusThumb/5527@status/x.mmsthumb"):  # fmt: skip
        assert _por_caminho(conn, fora) == [], fora
    _, r = lido
    assert (
        r["backup_perfil"] == 1
        and r["backup_status_miniaturas"] == 1
        and r["backup_apps"] == 2
        and r["backup_documentos"] == 3
    )


def test_inventario_e_custodia_na_fonte(lido, conn, pasta_backup):
    import hashlib

    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE tipo = 'apple_telematico'").fetchone()[0])
    bk = par["backup_icloud"]
    assert bk["apps"] == ["com.apple.springboard", "com.exemplo.app"]
    assert bk["snapshots_arquivos"] == {"C81F8767-A27B-46F7-BD0B-A651EF304202": 20}
    assert bk["keybag"]["dominios"] == ["AppDomain-com.exemplo.app", "AppDomain-net.whatsapp.WhatsApp"]
    assert bk["keybag"]["dispositivos"][0]["modelo"] == "iPhone 11" and bk["keybag"]["snapshots"][0]["ios"] == "17.5.1"
    ultimo = sorted(pasta_backup.glob(f"{ALVO}-BACKUP-2??.zip"))[-1]
    with zipfile.ZipFile(ultimo) as z:
        esperado = {
            "fichas": next(n for n in z.namelist() if n.endswith("FileInfoList.zip")),
            "keybag": next(n for n in z.namelist() if n.endswith("keyBag.txt")),
        }
        for chave, nome in esperado.items():
            assert bk[chave]["sha256"] == hashlib.sha256(z.read(nome)).hexdigest()
    assert (
        "SEGREDO"
        not in conn.execute("SELECT group_concat(parametros || coalesce(detalhes, '')) FROM fontes, audios").fetchone()[
            0
        ]
    )


def test_reexecucao_idempotente_e_preserva_as_origens(cfg, inst, caso, conn, lido):
    def estado():
        return (
            conn.execute("SELECT count(*) FROM audios").fetchone()[0],
            conn.execute("SELECT count(*) FROM anexos").fetchone()[0],
            sorted((r["origem_id"], r["detalhes"]) for r in conn.execute("SELECT origem_id, detalhes FROM audios")),
        )

    antes = estado()
    for params in ({}, {"backup": False}, {"drive": False, "whatsapp": False}):  # rerun, backup desligado, só backup
        t = _rodar(cfg, inst, caso, conn, "ler_itens_apple", **params)
        assert t["estado"] == "concluida", t
        assert estado() == antes, params  # o Drive é reescrito e as origens do backup continuam nele
    r = _rodar(cfg, inst, caso, conn, "ler_itens_apple")["resultado"]["fontes"][0]["itens"]
    assert r["backup_itens"] == 0 and r["backup_ja_no_drive"] == 0  # nada novo a ler: não relê o que já tem SHA-256


def test_zip_do_manifesto_alterado_nao_grava_nada_do_backup(cfg, inst, caso, conn, pasta_backup):
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta_backup), itens=False)["estado"] == "concluida"
    z = sorted(pasta_backup.glob(f"{ALVO}-BACKUP-2??.zip"))[-1]  # o do manifesto
    b = bytearray(z.read_bytes())
    b[100] ^= 0xFF  # mesmo tamanho, outro conteúdo
    z.write_bytes(bytes(b))
    r = _rodar(cfg, inst, caso, conn, "ler_itens_apple")["resultado"]["fontes"][0]["itens"]
    assert any("SHA-256 diferente" in x for x in r["recusados"]) and any("manifesto" in a for a in r["avisos"])
    assert (
        conn.execute(
            "SELECT count(*) FROM audios WHERE json_type(detalhes, '$.criado_pelo_backup') IS NOT NULL"
        ).fetchone()[0]
        == 0
    )


def test_sem_manifesto_nada_e_lido(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    _drive(pasta)
    for velho in pasta.glob(f"{ALVO}-BACKUP-10?.zip"):
        velho.unlink()
    gerar_backup(pasta, _arquivos(), com_manifesto=False)
    r = _rodar(cfg, inst, caso, conn, pasta=str(pasta))["resultado"]["fontes"][0]["itens"]
    assert r["backup_itens"] == 0 and r["backup_documentos"] == 0 and any("FileInfoList" in a for a in r["avisos"])


def test_telefone_do_whatsapp(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")  # sem Drive: nenhum telefone de WhatsApp conhecido
    for velho in pasta.glob(f"{ALVO}-BACKUP-10?.zip"):
        velho.unlink()
    gerar_backup(pasta, _arquivos())
    r = _rodar(cfg, inst, caso, conn, pasta=str(pasta))["resultado"]["fontes"][0]["itens"]
    assert r["backup_itens"] == 0 and r["backup_documentos"] == 3  # os documentos não dependem do WhatsApp
    assert any("telefone" in a for a in r["avisos"])
    assert conn.execute("SELECT count(*) FROM audios WHERE app = 'whatsapp'").fetchone()[0] == 0
    r = _rodar(cfg, inst, caso, conn, "ler_itens_apple", telefone_whatsapp="+55 27 99999-0000")["resultado"]["fontes"][
        0
    ]["itens"]
    assert (
        r["backup_itens"] == 5 and r["backup_documentos"] == 0
    )  # sem o Drive, só o repetido vira origem extra  # os documentos já estavam
    assert conn.execute("SELECT numero FROM contas WHERE app = 'whatsapp'").fetchone()[0] == "5527999990000"


def test_dois_telefones_no_drive_pedem_o_telefone(cfg, inst, caso, conn, lido):
    conn.execute("INSERT INTO contas(numero, app) VALUES ('5511988887777', 'whatsapp')")
    conn.execute(
        "UPDATE audios SET conta_id = (SELECT id FROM contas WHERE numero = '5511988887777') WHERE id = "
        "(SELECT min(id) FROM audios WHERE app = 'whatsapp' AND origem_id LIKE '%104.zip:%')"
    )
    conn.commit()
    from kinsight.ingest.apple.itens.backup_icloud import telefones_do_drive

    assert telefones_do_drive(conn, 1) == ["5511988887777", "5527999990000"]


def test_telefone_com_varios_alvos_e_recusado(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    gerar_retorno(pasta, alvo="1234568", apple_id="outro@icloud.com")
    with pytest.raises(ValueError, match="um alvo só"):
        _rodar(cfg, inst, caso, conn, pasta=str(pasta), telefone_whatsapp="5527999990000")


def test_api_serve_o_backup_sob_contrato_estrito(api, cfg, inst, caso, conn, pasta_backup):
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta_backup))["estado"] == "concluida"
    (novo,) = _por_caminho(conn, f"{J}/{D}/c/d/novo.opus")
    r = api.get(f"/api/audios/{novo['id']}/arquivo")
    assert r.status_code == 200 and r.content == OPUS3
    faixa = api.get(f"/api/audios/{novo['id']}/arquivo", headers={"Range": "bytes=4-9"})
    assert faixa.status_code == 206 and faixa.content == OPUS3[4:10]
    assert api.get(f"/api/audios/{novo['id']}").json()["tem_arquivo"] is True
    lista = api.get("/api/audios", params={"limite": 200}).json()
    assert lista["total"] >= 1
    assert api.get("/api/conversas").status_code == 200
    drive = conn.execute("SELECT id FROM audios WHERE nome = ? AND app = 'whatsapp'", (f"{UUID}.opus",)).fetchone()[0]
    assert len(api.get(f"/api/audios/{drive}").json()["detalhes"]["origem"]) == 2


def test_previa_pelo_manifesto_nao_grava_nada(cfg, inst, caso, conn, pasta_backup):
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    op = operacao("importar_apple")
    prev = op.prever(op.Params.model_validate({"pasta": str(pasta_backup)}), conn, ler_config(conn, caso.nome))
    b = prev["alvos"][0]["backup"]
    assert (
        b["fichas"] == 21 and b["conversas"] == 4 and b["documentos_usuario"] == 4 and b["apps"] == 2
    )  # o 4º é a ficha sem arquivo
    assert b["audios"] == 4 and b["perfil"] == 1  # a prévia vai pela extensão; os itens, pelo conteúdo
    assert b["perfil"] == 1 and b["status_miniaturas"] == 1
    assert (
        b["miniaturas_sem_midia"] == 3
    )  # sem o Drive lido, nenhuma tem a mídia: a do .jpg do Drive, "semmidia" e "solo"
    assert b["ja_no_drive_por_caminho"] is None
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == 0
    # o mesmo contrato da resposta que a API devolve
    from kinsight.api.respostas.operacoes.apple import PreviaApple

    PreviaApple.model_validate(prev)


def test_previa_conta_o_que_ja_esta_no_drive(cfg, inst, caso, conn, lido, pasta_backup):
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    op = operacao("importar_apple")
    prev = op.prever(op.Params.model_validate({"pasta": str(pasta_backup)}), conn, ler_config(conn, caso.nome))
    b = prev["alvos"][0]["backup"]
    assert b["ja_no_drive_por_caminho"] == 1 and b["miniaturas_sem_midia"] == 1  # a "semmidia" o Drive já tem


def test_integridade_mostra_o_bloco_do_backup(lido, conn):
    from kinsight.api.respostas.painel import PainelCustodia
    from kinsight.stats import painel as pn

    d = pn.custodia(conn, [], admin=False)
    PainelCustodia.model_validate(d)  # contrato estrito
    (z,) = d["zips"]
    b = z["backup"]
    assert (b["fichas"], b["membros"], b["sem_ficha"], b["ficha_sem_membro"]) == (21, 21, 1, 1)
    assert b["itens"] == 7 and b["acrescentados"] == 1  # 4 de WhatsApp + 3 documentos; só o do Drive recebeu origem
    assert b["manifesto_sha256"] and b["keybag_sha256"] and b["apps"] == 2 and b["dominios"] == 2
    assert b["dispositivos"][0]["modelo"] == "iPhone 11" and b["snapshots"][0]["arquivos"] == 20
    assert z["whatsapp_reconstruidas"] >= 1


def test_retorno_sem_backup_lido_nao_tem_o_bloco(cfg, inst, caso, conn, tmp_path):
    from kinsight.stats import painel as pn

    pasta = gerar_retorno(tmp_path / "r")
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta))["estado"] == "concluida"
    assert pn.custodia(conn, [], admin=False)["zips"][0]["backup"] is None


def test_relatorio_e_leitor_citam_o_manifesto_e_copiam_do_zip(cfg, inst, caso, conn, lido, tmp_path):
    """Anexo I: caminho e data do manifesto (não "arquivo no zip" = nome de uma ficha), o Drive mostra "também no
    backup", e as cópias do leitor saem da fatia do zip."""
    from pathlib import Path

    import docx
    from docx.oxml.ns import qn

    from kinsight import marcadores as mk
    from kinsight.casos import ler_config
    from kinsight.export import leitor as lt
    from kinsight.export import relatorio as rel

    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE app = 'whatsapp' AND tipo = 'audio'")]
    mk.aplicar(conn, ids, ["backup"], False, "teste")
    conn.commit()
    cc = ler_config(conn, caso.slug)
    r = rel.gerar(conn, cc, caso.slug, tmp_path / "rel", usuario="a", marcadores=["backup"], so_marcadores=True)
    d = docx.Document(str(Path(r["pasta"]) / "anexo-provas.docx"))
    t = "".join(el.text or "" for el in d.element.body.iter(qn("w:t")))
    assert "Caminho no aparelho (manifesto do backup)" in t and f"{J}/{D}/c/d/novo.opus" in t
    assert "Modificado no aparelho (UTC, manifesto)" in t and "Snapshot do backup" in t
    assert "Também no backup do iCloud" in t  # o áudio do Drive e o do 777@lid, que tem o 888@lid repetido
    conv = [r[0] for r in conn.execute("SELECT DISTINCT conversa_id FROM audios WHERE app = 'whatsapp'")]
    out = lt.gerar(conn, cc, tmp_path / "leitor", usuario="a", conversas=conv)
    assert out["nao_localizados"] == 0, out
    copiados = {p.read_bytes() for p in Path(out["pasta"]).rglob("*") if p.is_file()}
    assert OPUS3 in copiados and OPUS4 in copiados  # os áudios do backup saem do zip, byte a byte


def test_caminho_do_tar_do_drive_com_barra_inicial_casa_com_o_do_manifesto():
    # nos zips da Apple o Drive traz "/Media/<jid>/…" e o manifesto "Message/Media/<jid>/…": o par miniatura × mídia
    from kinsight.ingest.apple.itens.backup_icloud import Classe, classificar

    drive = Classe("midia", "1@lid", "/Media/1@lid/a/b/x.thumb").stem
    assert drive == classificar("Message/Media/1@lid/a/b/x.opus").stem


def test_releitura_nao_apaga_o_texto_extraido_dos_anexos(cfg, inst, caso, conn, lido):
    conferir_releitura(cfg, inst, caso, conn)
