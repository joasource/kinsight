"""Itens do retorno da Apple (etapa 3): e-mail, notas, calendário, contatos e convites do FaceTime."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from kinsight import tarefas
from kinsight.anexos_io import abrir_anexo
from kinsight.ingest.apple.itens.formatos import ler_email, ler_eventos, ler_vcards
from tests.anexos_preservados import conferir_releitura
from tests.apple_sintetico import ALVO, APPLE_ID, JPG, OUTRO_ALVO, gerar_itens, gerar_retorno
from tests.test_portatil import visualizador  # noqa: F401 — fixture

SP = ZoneInfo("America/Sao_Paulo")


def _rodar(cfg, inst, caso, conn, nome="importar_apple", **params):
    t = tarefas.criar(inst, caso, conn, nome, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


@pytest.fixture
def importado(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_itens(gerar_retorno(tmp_path / "r"))
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida", t
    return pasta, t["resultado"]["fontes"][0]


def itens(conn, app):
    return conn.execute("SELECT * FROM audios WHERE app = ? ORDER BY ts_epoch, id", (app,)).fetchall()


# ─── leitores de formato ─────────────────────────────────────────────────────


def test_vcard_dobrado_com_varios_telefones():
    a, b = ler_vcards(
        "BEGIN:VCARD\r\nFN:Ana\r\nNOTE:um\\ndois\r\n tres\r\nTEL;type=CELL;type=pref:(27) 9\r\nitem1.EMAIL:A@x.com\r\n"
        "END:VCARD\r\nBEGIN:VCARD\r\nN:Souza;Ana;Maria;Dra.;\r\nEND:VCARD\r\n"
    )
    assert a.nome == "Ana" and a.nota == "um\ndoistres"
    assert a.ids == [("telefone", "(27) 9", "cell"), ("email", "A@x.com", None)]
    assert b.nome == "Dra. Ana Maria Souza"


def test_eventos_fuso_utc_e_dia_inteiro():
    from tests.apple_sintetico import ICS_UTC_E_TZID

    e1, e2, e3 = ler_eventos(ICS_UTC_E_TZID, SP)
    assert e1.inicio == datetime(2021, 4, 19, 23, 0, tzinfo=ZoneInfo("UTC"))  # 20:00 em São Paulo (UTC-3)
    assert e1.fim.hour == 23 and e1.fim.minute == 30
    assert e1.descricao == "Pauta, contrato\nlinha 2 que se dobra aqui"
    assert e1.local == "Sala 3" and e1.organizador == "Chefe" and e1.participantes == ["Ana"]
    assert e2.inicio == datetime(2021, 4, 20, 11, 0, tzinfo=ZoneInfo("UTC")) and not e2.dia_inteiro
    assert e3.dia_inteiro and e3.inicio == datetime(2021, 4, 21, 3, 0, tzinfo=ZoneInfo("UTC"))  # meia-noite do caso


def test_email_html_sem_tags_e_anexo_listado():
    from tests.apple_sintetico import EML_ENTRADA, EML_ENVIADA

    e = ler_email(EML_ENVIADA.format(apple_id=APPLE_ID).encode())
    assert e.corpo == "Combinado.\nAt." and e.para == ["maria@exemplo.com", "outro@exemplo.com"]
    e = ler_email(EML_ENTRADA.format(apple_id=APPLE_ID, pdf="JVBERg==").encode())
    assert e.remetente == "joao@exemplo.com" and e.remetente_nome == "João Silva"
    assert e.data == datetime(2025, 9, 19, 13, 0, tzinfo=ZoneInfo("UTC"))
    assert e.anexos[0]["nome"] == "contrato.pdf" and e.anexos[0]["tamanho"] == 4 and len(e.anexos[0]["sha256"]) == 64
    assert ler_email(b"Subject: x\r\n\r\ncorpo", so_cabecalho=True).corpo == ""


# ─── a operação ──────────────────────────────────────────────────────────────


def test_conta_icloud_pelo_apple_id(importado, conn):
    contas = conn.execute("SELECT * FROM contas").fetchall()
    assert len(contas) == 1
    c = contas[0]
    assert (c["numero"], c["app"], c["email"], c["nome"]) == (f"icloud:{APPLE_ID}", "icloud", APPLE_ID, "Fulano de Tal")
    assert c["codigo"] == "1"  # DS ID; os telefones da conta não viraram conta
    assert conn.execute("SELECT count(*) FROM audios WHERE conta_id != ?", (c["id"],)).fetchone()[0] == 0


def test_emails(importado, conn):
    es = itens(conn, "email")
    assert [e["nome"] for e in es] == ["Oferta", "Reunião de sexta", "Re: Reunião"]  # ordem do Date:, não do nome
    oferta, entrada, enviada = es
    assert oferta["deleted"] == 1 and oferta["estado_origem"] == "Lixeira" and oferta["de_titular"] == 0
    assert entrada["deleted"] == 0 and entrada["de_titular"] == 0 and entrada["remetente"] == "joao@exemplo.com"
    assert entrada["ts_utc"] == "2025-09-19T13:00:00Z" and entrada["ts_local"] == "2025-09-19 10:00:00"
    assert entrada["texto"].startswith("Assunto: Reunião de sexta\n\nOlá, confirmo") and entrada["tipo"] == "texto"
    assert enviada["de_titular"] == 1 and enviada["msg_uid"] == "<abc-2@exemplo.com>"
    assert len(entrada["sha256"]) == 64 and entrada["container"].endswith("-MAIL-200.zip")
    d = json.loads(entrada["detalhes"])
    assert d["pasta"] == "Caixa de entrada" and d["anexos_do_email"][0]["nome"] == "contrato.pdf"
    assert json.loads(oferta["detalhes"])["pasta"] == "Lixeira (Deleted Messages)"
    # conversa por correspondente: o remetente na entrada, o 1º destinatário na enviada
    jids = {r["jid"]: r["nome"] for r in conn.execute("SELECT jid, nome FROM conversas WHERE app = 'email'")}
    assert jids["mail:joao@exemplo.com"] == "João Silva" and "mail:maria@exemplo.com" in jids
    assert "mail:promo@loja.com" in jids
    # texto novo entra na busca
    assert conn.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'confirmo'").fetchone()[0] == 1


def test_notas_e_imagem_lida_do_zip(importado, conn):
    n1, n2 = sorted(itens(conn, "notas"), key=lambda r: r["path"])
    assert n1["nome"] == "Lista de compras" and n1["texto"].startswith("Lista de compras") and n1["de_titular"] == 1
    assert n1["ts_fonte"] == "data_no_zip" and "data_aproximada" in n1["detalhes"]
    assert n2["nome"] == "(nota sem título)"
    a = conn.execute("SELECT * FROM anexos WHERE audio_id = ?", (n1["id"],)).fetchone()
    assert (a["tipo"], a["nome"], a["vinculo"]) == ("imagem", "foto.jpg", "pasta") and a["contentor_id"]
    with abrir_anexo(conn, a["id"]) as f:
        assert f.read() == JPG  # lido de dentro do zip, pelo deslocamento
    assert conn.execute("SELECT count(*) FROM anexos WHERE audio_id = ?", (n2["id"],)).fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM conversas WHERE jid = 'notas'").fetchone()[0] == 1


def test_calendario(importado, conn):
    e1, e2, e3 = itens(conn, "calendario")
    assert e1["nome"] == "Reunião com o cliente" and e1["ts_utc"] == "2021-04-19T23:00:00Z"
    assert e1["ts_local"] == "2021-04-19 20:00:00" and e1["remetente"] == "Chefe" and e1["msg_uid"] == "ev-1"
    assert "Local: Sala 3" in e1["texto"] and json.loads(e1["detalhes"])["participantes"] == ["Ana"]
    assert e2["ts_utc"] == "2021-04-20T11:00:00Z"
    assert json.loads(e3["detalhes"])["dia_inteiro"] is True and e3["ts_local"] == "2021-04-21 00:00:00"
    assert conn.execute("SELECT jid FROM conversas WHERE app = 'calendario'").fetchone()[0] == "calendario:Trabalho"


def test_contatos_alimentam_os_nomes(importado, conn):
    cs = conn.execute("SELECT * FROM contatos WHERE decodificador = 'apple' ORDER BY nome").fetchall()
    assert [c["nome"] for c in cs] == ["Ana Souza", "Mae", "Só Empresa"] and {c["app"] for c in cs} == {"telefone"}
    ids = {
        (r["tipo"], r["valor_norm"])
        for r in conn.execute("SELECT * FROM contato_ids WHERE contato_id = ?", (cs[0]["id"],))
    }
    assert ("telefone", "27999991234") in ids and ("email", "ana@exemplo.com") in ids
    assert ("telefone", "552733334444") in ids
    assert conn.execute("SELECT nome_fonte FROM nomes_fonte WHERE chave = '27999991234'").fetchone()[0] == "Ana Souza"


def test_facetime_em_pst_pdt_e_consultas_fora(importado, conn):
    _, fonte = importado
    ls = itens(conn, "facetime")
    assert [x["tipo"] for x in ls] == ["ligacao"] * 3
    inverno, verao, aceito = ls
    assert inverno["ts_utc"] == "2026-01-15T18:00:00Z"  # PST = UTC-8
    assert verao["ts_utc"] == "2026-07-15T17:00:00Z"  # PDT = UTC-7
    assert (inverno["de_titular"], verao["de_titular"], aceito["de_titular"]) == (1, 1, 0)  # telefone ou Apple ID
    assert (
        inverno["status_msg"] == "iniciado" and verao["status_msg"] == "cancelado" and aceito["status_msg"] == "aceito"
    )
    assert "não que a comunicação tenha acontecido" in inverno["texto"]
    assert inverno["ts_local"] == "2026-01-15 15:00:00"  # fuso do caso, não o da Apple
    jids = {r["jid"] for r in conn.execute("SELECT jid FROM conversas WHERE app = 'facetime'")}
    assert jids == {"tel:5511988887777", "tel:5511977776666"}
    assert fonte["itens"]["consultas_ids"] == 3 and fonte["itens"]["ligacoes"] == 3  # IDS não virou item
    assert any("ilegível" in a for a in fonte["itens"]["avisos"])  # o xlsx falso do gerar_retorno


def test_contagens_e_fonte(importado, conn):
    _, fonte = importado
    i = fonte["itens"]
    assert (i["emails"], i["emails_lixeira"], i["notas"], i["notas_anexos"], i["eventos"], i["contatos"]) == (
        3,
        1,
        2,
        1,
        3,
        3,
    )
    n = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    assert n == i["itens"] == 11 and conn.execute("SELECT itens FROM fontes").fetchone()[0] == n
    assert conn.execute("SELECT count(*) FROM audios WHERE ts_epoch IS NULL").fetchone()[0] == 0


def test_rodar_de_novo_nao_duplica(cfg, inst, caso, conn, importado):
    pasta, _ = importado
    antes = (
        conn.execute("SELECT count(*) FROM audios").fetchone()[0],
        conn.execute("SELECT count(*) FROM contatos").fetchone()[0],
    )
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida"
    depois = (
        conn.execute("SELECT count(*) FROM audios").fetchone()[0],
        conn.execute("SELECT count(*) FROM contatos").fetchone()[0],
    )
    assert antes == depois
    assert conn.execute("SELECT count(*) FROM anexos").fetchone()[0] == 2  # imagem da nota + PDF do e-mail
    assert conn.execute("SELECT count(*) FROM contas").fetchone()[0] == 1


def test_ler_itens_apple_nao_refaz_o_sha_dos_zips(cfg, inst, caso, conn, tmp_path, monkeypatch):
    pasta = gerar_itens(gerar_retorno(tmp_path / "r"))
    _rodar(cfg, inst, caso, conn, pasta=str(pasta), itens=False)
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == 0
    monkeypatch.setattr(
        "kinsight.tarefas.operacoes.apple.ImportarApple.sha256", staticmethod(lambda *a: pytest.fail("refez o SHA"))
    )
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    assert t["estado"] == "concluida", t
    assert (
        t["resultado"]["fontes"][0]["itens"]["emails"] == 3
        and conn.execute("SELECT count(*) FROM audios").fetchone()[0] == 11
    )
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'ler_itens_apple'").fetchone()[0] == 1


def test_ler_itens_fecha_o_caso_uma_vez_so(cfg, inst, caso, conn, tmp_path, monkeypatch):
    """O fechamento varre o caso inteiro: uma vez por fonte, não uma por categoria (multiplicava o tempo)."""
    pasta = gerar_itens(gerar_retorno(tmp_path / "r"))
    _rodar(cfg, inst, caso, conn, pasta=str(pasta), itens=False)
    from kinsight.ingest.apple import itens as m

    chamadas = []
    original = m.fechar_itens
    monkeypatch.setattr(m, "fechar_itens", lambda *a: (chamadas.append(1), original(*a))[1])
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    assert t["estado"] == "concluida", t
    assert len(chamadas) == 1
    assert conn.execute("SELECT itens FROM fontes").fetchone()[0] == 11


def test_zip_alterado_e_recusado(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_itens(gerar_retorno(tmp_path / "r"))
    _rodar(cfg, inst, caso, conn, pasta=str(pasta), itens=False)
    mail = pasta / f"{ALVO}-MAIL-200.zip"
    dados = bytearray(mail.read_bytes())
    i = dados.index(b"Combinado")
    dados[i : i + 9] = b"Adulterad"  # mesmo tamanho, conteúdo diferente
    mail.write_bytes(bytes(dados))
    t = _rodar(cfg, inst, caso, conn, "ler_itens_apple")
    r = t["resultado"]["fontes"][0]["itens"]
    assert t["estado"] == "concluida" and r["emails"] == 0 and r["notas"] == 2
    assert len(r["recusados"]) == 1 and "SHA-256 diferente" in r["recusados"][0] and "MAIL-200" in r["recusados"][0]
    assert not itens(conn, "email")


def test_so_cabecalho_quando_nao_ha_mail(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_itens(gerar_retorno(tmp_path / "r"), so_cabecalho=True)
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    es = itens(conn, "email")
    assert len(es) == 3 and all(json.loads(e["detalhes"]).get("somente_cabecalho") for e in es)
    assert "confirmo" not in " ".join(e["texto"] for e in es)
    # com MAIL e MAILHEADER no mesmo alvo, só o MAIL vira item
    gerar_itens(pasta)
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert (
        conn.execute("SELECT count(*) FROM audios WHERE app = 'email' AND texto LIKE '%confirmo%'").fetchone()[0] == 1
    )


def test_mesmo_apple_id_em_dois_alvos_junta_a_conta(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_itens(gerar_retorno(tmp_path / "r"))
    gerar_itens(gerar_retorno(pasta, alvo=OUTRO_ALVO), alvo=OUTRO_ALVO)  # mesmo Apple ID, outro alvo/fonte
    _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert conn.execute("SELECT count(*) FROM fontes").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM contas").fetchone()[0] == 1


def test_remover_a_fonte_leva_os_itens_e_nao_toca_nos_zips(cfg, inst, caso, conn, importado):
    from kinsight.ingest import remover_fonte

    pasta, _ = importado
    antes = sorted(p.name for p in pasta.iterdir())
    remover_fonte(conn, conn.execute("SELECT id FROM fontes").fetchone()[0])
    for tabela in ("audios", "anexos", "contatos", "fonte_arquivos"):
        assert conn.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] == 0, tabela
    assert sorted(p.name for p in pasta.iterdir()) == antes


def test_itens_da_apple_pela_api_com_contrato_estrito(api, cfg, inst, caso, conn, tmp_path):
    """Lista, detalhe, conversas e arquivo da imagem da nota, todos sob o contrato estrito da API."""
    pasta = gerar_itens(gerar_retorno(tmp_path / "r"))
    assert _rodar(cfg, inst, caso, conn, pasta=str(pasta))["estado"] == "concluida"
    fid = conn.execute("SELECT id FROM fontes WHERE tipo = 'apple_telematico'").fetchone()[0]

    r = api.get("/api/audios", params={"fontes": str(fid), "limite": 100})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 11
    assert sorted(i["item_tipo"] for i in r.json()["itens"]) == ["ligacao"] * 3 + ["texto"] * 8
    ids = conn.execute("SELECT app, min(id) FROM audios GROUP BY app").fetchall()
    for app, aid in ids:  # o detalhe de cada tipo de item passa pelo contrato
        d = api.get(f"/api/audios/{aid}")
        assert d.status_code == 200, (app, d.text)
    ft = api.get(f"/api/audios/{dict(ids)['facetime']}").json()
    assert ft["detalhes"]["situacao"] == "Convite iniciado" and "direcao" not in (ft["detalhes"] or {})
    nota = conn.execute("SELECT id FROM audios WHERE app = 'notas' AND nome = 'Lista de compras'").fetchone()[0]
    assert api.get(f"/api/audios/{nota}").json()["texto"].startswith("Lista de compras")

    cv = api.get("/api/conversas", params={"fontes": str(fid)})
    assert cv.status_code == 200, cv.text
    jids = {c["jid"] for c in cv.json()}
    assert "tel:5511988887777" in jids and not {"notas", "calendario:Trabalho"} & jids  # acervo não é conversa
    for jid, acervo in (("notas", "notas"), ("calendario:Trabalho", "calendario")):
        cid = conn.execute("SELECT id FROM conversas WHERE jid = ?", (jid,)).fetchone()[0]
        assert api.get(f"/api/conversas/{cid}").json()["acervo"] == acervo
    assert "mail:joao@exemplo.com" not in jids  # e-mail tem página própria (etapa 3 do leitor de e-mails)
    um = conn.execute("SELECT id FROM conversas WHERE jid = 'mail:joao@exemplo.com'").fetchone()[0]
    assert api.get(f"/api/conversas/{um}").status_code == 200  # o detalhe segue abrindo (a página redireciona)

    anexo = conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (nota,)).fetchone()[0]
    arq = api.get(f"/api/anexos/{anexo}/arquivo")
    assert arq.status_code == 200 and arq.content == JPG and arq.headers["content-type"].startswith("image/")
    faixa = api.get(f"/api/anexos/{anexo}/arquivo", headers={"Range": "bytes=4-9"})
    assert faixa.status_code == 206 and faixa.content == JPG[4:10]  # fatia do zip com Range


def test_relatorio_e_leitor_copiam_a_imagem_de_dentro_do_zip(cfg, inst, caso, conn, importado, visualizador, tmp_path):  # noqa: F811
    """Custódia: o Anexo I cita zip + SHA-256 do zip + membro (não "IPED"/"UFDR") e as cópias saem da fatia do zip."""
    import docx
    from docx.oxml.ns import qn

    from kinsight import marcadores as mk
    from kinsight.casos import ler_config
    from kinsight.export import portatil as pt
    from kinsight.export import relatorio as rel

    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE app IN ('notas', 'email')")]
    mk.aplicar(conn, ids, ["apple"], False, "teste")
    conn.commit()
    cc = ler_config(conn, caso.slug)

    r = rel.gerar(conn, cc, caso.slug, tmp_path / "rel", usuario="a", marcadores=["apple"], so_marcadores=True)
    base = Path(r["pasta"])
    d = docx.Document(str(base / "anexo-provas.docx"))
    t = "".join(el.text or "" for el in d.element.body.iter(qn("w:t")))
    assert "No zip da Apple" in t and "Zip de origem" in t and "SHA-256 do zip" in t
    assert "Caminho no IPED" not in t and "No UFDR" not in t
    assert "APAGADO (na lixeira do iCloud Mail" in t
    jpgs = list((base / "arquivos").glob("*.jpg"))
    assert len(jpgs) == 1 and jpgs[0].read_bytes() == JPG  # a fatia do zip, byte a byte
    assert "hash confere com o registrado na importação do zip" in t

    conv = [r[0] for r in conn.execute("SELECT id FROM conversas WHERE jid = 'notas'")]
    out = pt.gerar(
        conn,
        cc,
        tmp_path / "leitor",
        usuario="a",
        conversas=conv,
        modulos=["conversas", "explorador"],
        midia="originais",
    )
    assert out["nao_localizados"] == 0, out  # notas são acervo: vão no Caso portátil, não no leitor exportado
    assert any(p.read_bytes() == JPG for p in Path(out["pasta"]).rglob("*") if p.is_file() and p.suffix == ".jpg")


def test_releitura_nao_apaga_o_texto_extraido_dos_anexos(cfg, inst, caso, conn, importado):
    conferir_releitura(cfg, inst, caso, conn)
