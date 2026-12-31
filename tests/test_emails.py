"""Leitor de e-mails, etapa 1: tabela ``emails``, pastas, fios, original, preenchimento da v44 e API."""

from __future__ import annotations

import hashlib
import time
from email.message import EmailMessage

import pytest

from kinsight import emails, tarefas
from kinsight.anexos_io import referencia
from kinsight.emails import consulta, originais
from kinsight.ingest.apple.itens.formatos import ler_email
from kinsight.ingest.google import inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from tests.apple_sintetico import ALVO, APPLE_ID, gerar_retorno, zip_stored
from tests.google_sintetico import EMAIL, MSG_REPETIDA, gerar_dados, internos_dados, internos_gmail
from tests.test_google_dados import importar


def _eml(assunto, *, mid=None, de="joao@exemplo.com", para=APPLE_ID, dia=1, **cab) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = de, para, assunto
    m["Date"] = f"Mon, {dia:02d} Sep 2025 10:00:00 -0300"
    if mid:
        m["Message-ID"] = mid
    for k, v in cab.items():
        m[k.replace("_", "-")] = v
    m.set_content(f"corpo de {assunto}")
    return m.as_bytes()


def _eml_apple() -> dict[str, bytes]:
    return {
        "INBOX/1.eml": _eml("Contrato", mid="<a@x>", dia=1),
        "Sent Messages/2.eml": _eml(
            "Re: Contrato", mid="<b@x>", de=APPLE_ID, para="joao@exemplo.com", dia=2,
            In_Reply_To="<a@x>", References="<a@x>", Bcc="oculto@exemplo.com",
        ),
        "INBOX/3.eml": _eml("Outro assunto", mid="<c@x>", dia=3, References="<a@x> <b@x>"),
        "INBOX/4.eml": _eml("Reunião", dia=4),
        "INBOX/5.eml": _eml("Enc: reunião", dia=5),
        "Drafts/6.eml": _eml("Sozinho", dia=6),
    }  # fmt: skip


def _importar_apple(cfg, inst, caso, conn, pasta, *, comprimido=False):
    gerar_retorno(pasta)
    pref = f"{ALVO}/{APPLE_ID}-{ALVO}/mail/MAIL"
    membros = {f"{pref}/{n}": d for n, d in _eml_apple().items()}
    if comprimido:
        import zipfile

        with zipfile.ZipFile(pasta / f"{ALVO}-MAIL-200.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for n, d in membros.items():
                z.writestr(n, d)
    else:
        zip_stored(pasta / f"{ALVO}-MAIL-200.zip", membros)
    t = tarefas.criar(inst, caso, conn, "importar_apple", {"pasta": str(pasta)}, usuario="teste", origem="cli")
    t = tarefas.executar(cfg, t["id"])
    assert t["estado"] == "concluida", t


def _linha(conn, nome):
    return conn.execute(
        "SELECT e.*, a.sha256 FROM emails e JOIN audios a ON a.id = e.item_id WHERE a.nome = ?", (nome,)
    ).fetchone()


@pytest.fixture
def google(cfg, inst, caso, conn, tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))
    gerar_dados(tmp_path / "g", internos_dados() | internos_gmail(alterado=True))
    return importar(cfg, inst, caso, conn, tmp_path / "g")


def test_ler_email_le_cco_e_encadeamento():
    em = ler_email(_eml_apple()["Sent Messages/2.eml"])
    assert (em.cco, em.in_reply_to, em.references) == (["oculto@exemplo.com"], "<a@x>", ["<a@x>"])


@pytest.mark.parametrize(
    ("origem", "estado", "detalhes", "pasta"),
    [
        ("google", None, {"gmail": {"rotulos": ["Enviados"]}}, "enviados"),
        ("google", None, {"gmail": {"rotulos": ["Caixa de entrada"]}}, "entrada"),
        ("google", "Apagado definitivamente", {}, "apagados"),
        ("google", "Spam", {}, "spam"),
        ("google", None, {}, "arquivados"),
        ("apple", None, {"pasta": "Enviadas", "pasta_original": "Sent Messages"}, "enviados"),
        ("apple", "Lixeira", {"pasta_original": "Deleted Messages"}, "lixeira"),
        ("apple", None, {"pasta": "Obras", "pasta_original": "Obras"}, "Obras"),
    ],
)
def test_mapa_unico_de_pastas(origem, estado, detalhes, pasta):
    assert emails.pasta_do_item(origem, estado, detalhes) == pasta


def test_apple_grava_fios_cco_e_original(cfg, inst, caso, conn, tmp_path):
    _importar_apple(cfg, inst, caso, conn, tmp_path / "r")
    contrato, resposta, outro = (_linha(conn, n) for n in ("Contrato", "Re: Contrato", "Outro assunto"))
    assert contrato["fio"] == resposta["fio"] == outro["fio"] and contrato["fio"].startswith("h")
    assert resposta["cco"] == '["oculto@exemplo.com"]' and resposta["pasta"] == "enviados"
    reuniao = _linha(conn, "Reunião")
    assert reuniao["fio"] == _linha(conn, "Enc: reunião")["fio"] and reuniao["fio"].startswith("s")
    assert _linha(conn, "Sozinho")["fio"].startswith("i") and _linha(conn, "Sozinho")["pasta"] == "rascunhos"
    with referencia(conn, contrato["item_id"], "emails").abrir() as f:
        assert hashlib.sha256(f.read()).hexdigest().upper() == contrato["sha256"]


@pytest.mark.parametrize("comprimido", [False, True])
def test_montar_fios_completa_o_que_veio_antes(cfg, inst, caso, conn, tmp_path, comprimido):
    _importar_apple(cfg, inst, caso, conn, tmp_path / "r", comprimido=comprimido)
    conn.execute("DELETE FROM emails")  # como num caso da v43
    emails.preencher(conn)
    conn.commit()
    antes = _linha(conn, "Re: Contrato")
    assert antes["cco"] is None and not antes["cabecalhos_lidos"] and antes["contentor_id"] is None
    assert antes["para"] == '["joao@exemplo.com"]'
    total = originais.contar(conn)["a_ler"]
    r = originais.completar(conn)
    assert (r["lidos"], r["divergentes"], r["indisponiveis"]) == (total, 0, 0), r
    depois = _linha(conn, "Re: Contrato")
    assert depois["cco"] == '["oculto@exemplo.com"]' and depois["fio"] == _linha(conn, "Contrato")["fio"]
    assert (depois["contentor_id"] is None) == comprimido
    assert originais.contar(conn)["a_ler"] == 0


def test_so_cabecalho_tem_o_mesmo_fio_importado_antes_ou_depois(cfg, inst, caso, conn, tmp_path):
    pasta = tmp_path / "r"
    gerar_retorno(pasta)
    pref = f"{ALVO}/{APPLE_ID}-{ALVO}/mailheader/MAILHEADERONLY/INBOX"
    membros = {
        f"{pref}/1.eml": _eml("Contrato", mid="<a@x>", dia=1),
        f"{pref}/2.eml": _eml("Outro nome", mid="<b@x>", dia=2, References="<a@x>"),
    }
    zip_stored(pasta / f"{ALVO}-MAILHEADER-200.zip", membros)
    t = tarefas.criar(inst, caso, conn, "importar_apple", {"pasta": str(pasta)}, usuario="teste", origem="cli")
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    fio = _linha(conn, "Outro nome")["fio"]
    assert fio == _linha(conn, "Contrato")["fio"] and fio.startswith("h")
    conn.execute("DELETE FROM emails")
    emails.preencher(conn)
    conn.commit()
    assert originais.contar(conn)["a_ler"] == 2 and consulta.caixas(conn)["sem_cabecalhos"] == 2
    assert originais.completar(conn)["lidos"] == 2
    r = _linha(conn, "Outro nome")
    assert r["fio"] == fio and r["so_cabecalho"] and r["contentor_id"] is None


def test_original_diferente_nao_e_usado(cfg, inst, caso, conn, tmp_path):
    _importar_apple(cfg, inst, caso, conn, tmp_path / "r")
    conn.execute("UPDATE emails SET cabecalhos_lidos = 0")
    conn.execute("UPDATE audios SET sha256 = 'AA' WHERE nome = 'Contrato'")
    conn.execute("UPDATE emails SET contentor_id = NULL")
    conn.commit()
    t = tarefas.criar(inst, caso, conn, "montar_fios_email", {}, usuario="teste", origem="cli")
    t = tarefas.executar(cfg, t["id"])
    assert t["estado"] == "parcial" and t["resultado"]["divergentes"] == 1, t
    # nem o ponteiro para o original fica no que não confere
    assert _linha(conn, "Contrato")["contentor_id"] is None
    assert _linha(conn, "Re: Contrato")["contentor_id"] is not None


def test_google_ponteiro_do_mbox_e_preenchimento(conn, google):
    colunas = "item_id, fio, pasta, rotulos, lido, para, tem_anexo, contentor_id, contentor_offset, contentor_tamanho"
    sql = f"SELECT {colunas} FROM emails ORDER BY item_id"
    importado = [tuple(r) for r in conn.execute(sql)]
    assert importado and all(r[-3] is not None for r in importado)
    conn.execute("DELETE FROM emails")
    emails.preencher(conn)  # o ponteiro sai do anexo ou do "bytes a–b" da origem
    assert [tuple(r) for r in conn.execute(sql)] == importado
    conn.execute("UPDATE emails SET cabecalhos_lidos = 0")
    conn.commit()
    r = originais.completar(conn)
    assert (r["lidos"], r["divergentes"], r["indisponiveis"]) == (len(importado), 0, 0), r


def test_categorias_do_gmail(conn, google):
    categorias = {c["nome"]: c["n"] for c in consulta.caixas(conn)["categorias"]}
    assert categorias.get("Pessoal")
    assert consulta.listar(conn, categoria="Pessoal")["total"]
    # Principal = Pessoal + o que não tem categoria; nenhuma outra categoria entra
    principal = consulta.listar(conn, categoria="Principal")["total"]
    assert principal >= consulta.listar(conn, categoria="Pessoal")["total"]
    assert principal + sum(n for c, n in categorias.items() if c != "Pessoal") >= consulta.listar(conn)["total"]


def test_lista_junta_contas_pelo_message_id_e_nao_os_alterados(conn, google):
    com_uid = conn.execute("SELECT id, conta_id FROM audios WHERE msg_uid = ?", (MSG_REPETIDA,)).fetchall()
    assert len({r["conta_id"] for r in com_uid}) == 2
    fios = consulta.listar(conn, limite=500)["itens"]
    juntos = [f for f in fios if com_uid[0]["id"] in f["ids"]]
    assert len(juntos) == 1 and {r["id"] for r in com_uid} <= set(juntos[0]["ids"]) and len(juntos[0]["contas"]) == 2
    aberto = consulta.abrir(conn, juntos[0]["fio"])
    assert any(len(m["copias"]) == 2 for m in aberto["mensagens"])
    conta = conn.execute("SELECT id FROM contas WHERE email = ?", (EMAIL,)).fetchone()[0]
    so = consulta.listar(conn, conta=conta, limite=500)["itens"]
    assert all(f["contas"] == [conta] for f in so)
    # o "alterado": dois itens da mesma conta, duas mensagens no mesmo fio
    repetido = conn.execute(
        "SELECT json_extract(detalhes, '$.gmail.server_id') AS s FROM audios WHERE app = 'email' AND conta_id = ? "
        "GROUP BY s HAVING count(*) = 2",
        (conta,),
    ).fetchone()
    assert repetido is not None
    ids = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM audios WHERE conta_id = ? AND json_extract(detalhes, '$.gmail.server_id') = ?",
            (conta, repetido["s"]),
        )
    ]
    fio = next(f for f in so if ids[0] in f["ids"])
    assert set(ids) <= set(fio["ids"])
    assert all(len(m["copias"]) == 1 for m in consulta.abrir(conn, fio["fio"], conta=conta)["mensagens"])


def test_api(cfg, inst, caso, conn, tmp_path, api):
    _importar_apple(cfg, inst, caso, conn, tmp_path / "r")
    caixas = api.get("/api/emails/caixas").json()
    assert caixas["total"] == conn.execute("SELECT count(*) FROM emails").fetchone()[0]
    assert {"entrada", "enviados", "rascunhos"} <= {p["chave"] for p in caixas["pastas"]}
    fios = api.get("/api/emails", params={"pasta": "enviados"}).json()
    fio = next(f for f in fios["itens"] if f["assunto"] == "Contrato")
    assert fio["mensagens"] == 3 and fio["apagado"] is False and len(fio["ids_recente"]) == 1
    r = api.post("/api/marcadores/aplicar", json={"ids": fio["ids_recente"], "marcadores": ["prova"]})
    assert r.status_code == 200, r.text
    assert api.get("/api/emails", params={"marcador": "prova"}).json()["total"] == 1
    assert api.get("/api/emails/caixas").json()["marcadores"][0]["n"] == 1
    aberto = api.get(f"/api/emails/fio/{fio['fio']}").json()
    assert [m["assunto"] for m in aberto["mensagens"]] == ["Contrato", "Re: Contrato", "Outro assunto"]
    assert aberto["mensagens"][1]["cco"] == ["oculto@exemplo.com"]
    assert aberto["mensagens"][0]["texto"] == "corpo de Contrato"
    assert api.get("/api/emails/fio/nao-existe").status_code == 404
    # cópia de outra fonte não aparece
    conn.execute("UPDATE audios SET duplicata_de = ? WHERE nome = 'Sozinho'", (fio["ids"][0],))
    conn.commit()
    assert "Sozinho" not in [f["assunto"] for f in api.get("/api/emails").json()["itens"]]


def test_busca_estilo_gmail(cfg, inst, caso, conn, tmp_path, api):
    from kinsight.emails import busca

    b = busca.analisar(
        'de:joao assunto:"Contrato novo" tem:anexo depois:01/02/2024 antes:2024-03-01 rotulo:x palavra "duas partes"'
    )
    assert (b.de, b.assunto, b.tem_anexo, b.depois, b.antes, b.rotulo) == (
        ["joao"],
        ["Contrato novo"],
        True,
        "2024-02-01",
        "2024-03-01",
        ["x"],
    )
    assert b.termos == ["palavra", "duas partes"]
    assert busca.analisar("antes:32/13/2024 tem:foto").termos == ["tem:foto"]
    assert busca.analisar("").vazia

    _importar_apple(cfg, inst, caso, conn, tmp_path / "r")
    achou = lambda q: {f["assunto"] for f in api.get("/api/emails", params={"busca": q}).json()["itens"]}  # noqa: E731
    assert "Contrato" in achou("assunto:contrato")
    assert achou("assunto:contrato") == achou("contrato")
    assert achou("de:joao@exemplo.com assunto:contrato") <= achou("assunto:contrato")
    assert achou("oculto@exemplo.com") == set()  # o Cco não é pesquisado como destinatário comum
    assert achou("assunto:nada-disso") == set()
    assert achou("tem:anexo") <= achou("")


def test_email_sai_de_conversas(cfg, inst, caso, conn, tmp_path, api):
    """Etapa 3: a lista e a busca de Conversas (e do Leitor ao vivo) não trazem e-mail; o link antigo acha o fio."""
    from kinsight.export.leitor import consulta as lt

    _importar_apple(cfg, inst, caso, conn, tmp_path / "r")
    convs = [r["id"] for r in conn.execute("SELECT id FROM conversas WHERE app = 'email'")]
    assert convs
    ids = {c["id"] for c in api.get("/api/conversas").json()}
    assert not ids & set(convs)
    ids_leitor = {c["id"] for c in api.get("/api/leitor/conversas").json()["itens"]}
    assert not ids_leitor & set(convs)
    # o pacote do leitor segue levando (muda só na etapa 7)
    assert set(convs) <= {c["id"] for c in lt.lista(conn)}
    assert not set(convs) & {c["id"] for c in lt.lista(conn, so_dialogos=True)}
    assert api.get("/api/conversas/busca", params={"q": "Contrato"}).json()["achados"] == {}
    assert lt.buscar(conn, "Contrato") and not lt.buscar(conn, "Contrato", so_dialogos=True)
    # a conversa de e-mail continua abrindo (a página usa o `app` para redirecionar)
    assert api.get(f"/api/conversas/{convs[0]}").json()["app"] == "email"
    item = conn.execute("SELECT item_id, fio FROM emails ORDER BY item_id LIMIT 1").fetchone()
    r = api.get("/api/emails/localizar", params={"item": item["item_id"]}).json()
    assert r["fio"] == item["fio"] and r["item_id"] == item["item_id"]
    conv = conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (item["item_id"],)).fetchone()[0]
    assert api.get("/api/emails/localizar", params={"conversa": conv}).status_code == 200
    assert api.get("/api/emails/localizar", params={"item": 999999}).status_code == 404
    assert api.get("/api/emails/localizar").status_code == 404


# ------------------------------------------------------------------ etapa 4: original seguro
def _eml_html(assunto, html, *, imagem: bytes | None = None) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "joao@exemplo.com", APPLE_ID, assunto
    m["Date"] = "Mon, 07 Sep 2025 10:00:00 -0300"
    m["Message-ID"] = "<h@x>"
    m["X-Rastro"] = "abc"
    m.set_content("versão em texto")
    m.add_alternative(html, subtype="html")
    if imagem:
        m.get_payload()[1].add_related(imagem, "image", "png", cid="<logo@x>")
    return m.as_bytes()


_HTML_HOSTIL = (
    "<html><head><title>t</title><style>p{background:url(http://rastro.example/a.png)}</style>"
    '<script>alert(1)</script></head><body onload="x()"><p style="background:url(https://r.example/b)">Olá</p>'
    '<img src="https://rastro.example/pixel.gif"><img src="cid:logo@x"><img src="//r.example/c.png">'
    '<a href="javascript:alert(1)">link</a><iframe src="https://e.example"></iframe>'
    '<form action="https://e.example"><input name=x></form><!-- comentário --></body></html>'
)


def test_higienizar_nao_esconde_texto_nem_o_endereco_do_link():
    from kinsight.emails import original

    # marca sem fechamento: sai só ela, o e-mail continua
    for marca in ("embed", "frame"):
        assert original.higienizar(f"<p>antes</p><{marca} src=x><p>depois</p>")[0] == "<p>antes</p><p>depois</p>"
    # o title do remetente não toma o lugar do endereço
    miolo = original.higienizar('<a title="banco.example" href="http://outro.example/x">entrar</a>')[0]
    assert miolo == '<a title="http://outro.example/x">entrar</a>'
    assert original.higienizar('<a title="nota">x</a>')[0] == '<a title="nota">x</a>'
    # o tipo da imagem cid vem do cabeçalho da parte: entra escapado
    miolo = original.higienizar('<img src="cid:a">', {"a": 'data:image/x"><b>;base64,AA'})[0]
    assert miolo == '<img src="data:image/x&quot;&gt;&lt;b&gt;;base64,AA">'


def test_higienizar_nao_deixa_nada_executar_nem_sair_pela_rede():
    from kinsight.emails import original

    miolo, bloqueadas, embutidas = original.higienizar(_HTML_HOSTIL, {"logo@x": "data:image/png;base64,AAAA"})
    baixo = miolo.lower()
    proibidos = ("<script", "alert(1)", "onload", "<iframe", "<form", "<input", "rastro.example", "r.example")
    for proibido in (*proibidos, "comentário"):
        assert proibido not in baixo, proibido
    assert 'src="data:image/png;base64,AAAA"' in miolo and embutidas == 1
    assert bloqueadas == 4  # 2 <img> remotos e 2 url() de CSS; o cid não conta
    assert "Olá" in miolo and "link" in miolo
    doc = original.documento(miolo)
    assert doc.index("Content-Security-Policy") < doc.index("Olá")


@pytest.mark.parametrize("comprimido", [False, True])
def test_api_original_e_eml(cfg, inst, caso, conn, tmp_path, api, comprimido):
    pasta = tmp_path / "r"
    _importar_apple(cfg, inst, caso, conn, pasta, comprimido=comprimido)
    r = _linha(conn, "Re: Contrato")
    o = api.get(f"/api/emails/{r['item_id']}/original")
    assert o.status_code == 200, o.text
    j = o.json()
    assert j["sha256"] == r["sha256"] and not j["tem_html"] and j["html"] is None
    nomes = [n for n, _ in j["cabecalhos"]]
    assert nomes[:3] == ["From", "To", "Subject"] and ["Bcc", "oculto@exemplo.com"] in j["cabecalhos"]
    e = api.get(f"/api/emails/{r['item_id']}/eml")
    assert e.status_code == 200 and e.headers["x-sha256"] == r["sha256"]
    assert hashlib.sha256(e.content).hexdigest().upper() == r["sha256"]
    assert e.headers["content-disposition"].startswith("attachment")
    acoes = [x["acao"] for x in conn.execute("SELECT acao FROM auditoria ORDER BY id")]
    assert acoes.count("abrir_email_original") == 1 and acoes.count("baixar_eml") == 1
    assert api.get("/api/emails/999999/original").status_code == 404


def test_original_audita_so_a_primeira_abertura_da_sessao(cfg, inst, caso, conn, tmp_path, api):
    """O /emails abre o HTML de toda mensagem expandida: reabrir na mesma sessão não enche a auditoria."""
    _importar_apple(cfg, inst, caso, conn, tmp_path / "r")
    item = _linha(conn, "Re: Contrato")["item_id"]

    def aberturas():
        return conn.execute(
            "SELECT COUNT(*) FROM auditoria WHERE acao='abrir_email_original' AND detalhes NOT LIKE '%falhou%'"
        ).fetchone()[0]

    assert api.get(f"/api/emails/{item}/original").status_code == 200
    assert api.get(f"/api/emails/{item}/original").status_code == 200
    assert aberturas() == 1
    outro = _linha(conn, "Contrato")["item_id"]
    assert api.get(f"/api/emails/{outro}/original").status_code == 200
    assert aberturas() == 2  # outro e-mail, outra linha
    # a falha é sempre auditada e não conta como "já aberto"
    assert api.get("/api/emails/999999/original").status_code == 404
    assert api.get("/api/emails/999999/original").status_code == 404
    assert conn.execute("SELECT COUNT(*) FROM auditoria WHERE detalhes LIKE '%falhou%'").fetchone()[0] == 2
    # sessão nova = nova primeira abertura (o instante da auditoria tem resolução de 1 s)
    time.sleep(1.1)
    api.post("/api/auth/logout")
    assert api.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
    assert api.get(f"/api/emails/{item}/original").status_code == 200
    assert aberturas() == 3


def test_api_original_html_cid_e_divergencia(cfg, inst, caso, conn, tmp_path, api):
    _importar_apple(cfg, inst, caso, conn, tmp_path / "r")
    png = bytes.fromhex("89504e470d0a1a0a") + b"x" * 20
    dados = _eml_html("Com HTML", _HTML_HOSTIL.replace("<html>", "<html><body>", 1), imagem=png)
    # troca o e-mail do zip por um com HTML: o SHA-256 do item passa a ser o dele
    r = _linha(conn, "Sozinho")
    item = r["item_id"]
    a = conn.execute("SELECT container, path, fonte_id FROM audios WHERE id = ?", (item,)).fetchone()
    z = conn.execute(
        "SELECT zip_caminho FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (a["fonte_id"], a["container"])
    ).fetchone()
    import zipfile

    with zipfile.ZipFile(z[0]) as zf:
        membros = {n: zf.read(n) for n in zf.namelist()}
    membros[a["path"]] = dados
    with zipfile.ZipFile(z[0], "w", zipfile.ZIP_DEFLATED) as zf:
        for n, d in membros.items():
            zf.writestr(n, d)
    conn.execute("UPDATE emails SET contentor_id = NULL, contentor_offset = NULL, contentor_tamanho = NULL")
    conn.commit()
    # com o SHA-256 antigo, o e-mail trocado é recusado e nada do conteúdo sai
    assert api.get(f"/api/emails/{item}/original").status_code == 409
    assert api.get(f"/api/emails/{item}/eml").status_code == 409
    conn.execute("UPDATE audios SET sha256 = ? WHERE id = ?", (hashlib.sha256(dados).hexdigest().upper(), item))
    conn.commit()
    j = api.get(f"/api/emails/{item}/original").json()
    assert j["tem_html"] and j["imagens_embutidas"] == 1
    assert "<script" not in j["html"] and "rastro.example" not in j["html"]
    assert ["X-Rastro", "abc"] in j["cabecalhos"]
    # só cabeçalho: sem original
    conn.execute("UPDATE emails SET so_cabecalho = 1 WHERE item_id = ?", (item,))
    conn.commit()
    assert api.get(f"/api/emails/{item}/original").status_code == 404
