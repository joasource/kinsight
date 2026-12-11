"""Acervos (Drive, Fotos, Atividade, Notas, Calendário…) não são diálogo: saem de Conversas e do leitor, o item fica."""

import pytest

from kinsight import query
from kinsight.export.leitor import consulta as lt
from kinsight.export.leitor import pacote as pc
from kinsight.export.leitor import recorte as rc
from kinsight.export.portatil import selecao
from kinsight.query import APPS_ACERVO, CONTEUDOS, conteudo_do_acervo, sql_dialogo

# (jid, app, tipo da conversa): o que cada ingestor grava, em dados sintéticos
ACERVOS = {
    "drive:Pasta": ("icloud_drive", "arquivos"),
    "drive:Docs": ("google_drive", "arquivos"),
    "google_one:aparelho": ("google_one", "arquivos"),
    "backup:Documents": ("icloud_backup", "arquivos"),
    "arquivos:sdcard/DCIM": ("aparelho", "arquivos"),
    "fotos_icloud": ("fotos_icloud", "arquivos"),
    "google_fotos": ("google_fotos", "arquivos"),
    "atividade:arquivos:x": ("google_atividade", "avulso"),
    "notas": ("notas", "avulso"),
    "calendario:Casa": ("calendario", "avulso"),
}
DIALOGOS = {
    "backup_google:Voice Notes": ("whatsapp", "arquivos"),  # backup do WhatsApp no Drive: é conversa
    "5527999990001@s.whatsapp.net": ("whatsapp", "individual"),
    "tel:5527999990002": ("facetime", "individual"),
    "mail:x@exemplo.com": ("email", "individual"),
}


@pytest.fixture
def mistura(banco):
    c = banco
    f = c.execute("SELECT id FROM fontes").fetchone()[0]
    ids = {}
    for jid, (app, tipo) in {**ACERVOS, **DIALOGOS}.items():
        cv = c.execute("INSERT INTO conversas(jid, tipo, app) VALUES (?, ?, ?)", (jid, tipo, app)).lastrowid
        c.execute(
            "INSERT INTO audios(fonte_id, nome, conversa_id, tipo, app, texto, ts_epoch, ts_local, ts_fonte, sessao, "
            "origem) VALUES (?, 'n', ?, 'texto', ?, 'orcamento sintetico', 1700000000, "
            "'2023-11-14 19:13:20', 'x', 1, 'ufdr')",
            (f, cv, app),
        )
        ids[jid] = cv
    c.commit()
    return c, ids


def test_mapa_coerente_com_o_filtro_conteudo(banco):
    assert set(APPS_ACERVO.values()) <= set(CONTEUDOS)
    f = banco.execute("SELECT id FROM fontes").fetchone()[0]
    for app, esperado in APPS_ACERVO.items():
        cv = banco.execute("INSERT INTO conversas(jid, tipo, app) VALUES (?, 'avulso', ?)", (f"z{app}", app)).lastrowid
        i = banco.execute(
            "INSERT INTO audios(fonte_id, nome, conversa_id, tipo, app) VALUES (?, 'n', ?, 'texto', ?)", (f, cv, app)
        ).lastrowid
        r = banco.execute(
            f"SELECT {query.SQL_CONTEUDO} FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id WHERE a.id = ?",
            (i,),
        ).fetchone()
        assert r[0] == esperado == conteudo_do_acervo(app)
    assert conteudo_do_acervo("whatsapp") is None and conteudo_do_acervo(None) is None


def test_predicado_dialogo(mistura):
    c, ids = mistura
    dialogos = {r[0] for r in c.execute(f"SELECT c.id FROM conversas c WHERE {sql_dialogo('c')}")}
    assert dialogos & set(ids.values()) == {ids[j] for j in DIALOGOS if DIALOGOS[j][0] != "email"}
    assert ids["backup_google:Voice Notes"] in dialogos


def test_lista_e_busca_do_leitor(mistura):
    c, ids = mistura
    acervo = {ids[j] for j in ACERVOS} | {ids["mail:x@exemplo.com"]}
    todas = {x["id"] for x in lt.lista(c)}
    assert acervo <= todas  # o pacote antigo e o relatório seguem enxergando tudo
    so = {x["id"] for x in lt.lista(c, so_dialogos=True)}
    assert not so & acervo
    assert {ids["backup_google:Voice Notes"], ids["5527999990001@s.whatsapp.net"], ids["tel:5527999990002"]} <= so
    achados = lt.buscar(c, "orcamento", so_dialogos=True)
    assert not set(achados) & acervo and ids["backup_google:Voice Notes"] in achados
    assert acervo <= set(lt.buscar(c, "orcamento"))


def test_api_conversas_e_leitor_ao_vivo(mistura, api):
    _, ids = mistura
    acervo = {ids[j] for j in ACERVOS}
    na_lista = {x["id"] for x in api.get("/api/conversas").json()}
    assert not na_lista & acervo and ids["backup_google:Voice Notes"] in na_lista
    ao_vivo = {x["id"] for x in api.get("/api/leitor/conversas").json()["itens"] if isinstance(x["id"], int)}
    assert not ao_vivo & acervo and ids["backup_google:Voice Notes"] in ao_vivo
    busca = api.get("/api/conversas/busca", params={"q": "orcamento"}).json()["achados"]
    assert not {int(k) for k in busca} & acervo and str(ids["backup_google:Voice Notes"]) in busca
    ao_vivo_busca = api.get("/api/leitor/conversas", params={"q": "orcamento"}).json()["achados"]
    assert not {int(k) for k in ao_vivo_busca} & acervo


def test_campo_acervo_no_detalhe(mistura, api):
    _, ids = mistura
    for jid, (app, _) in ACERVOS.items():
        d = api.get(f"/api/conversas/{ids[jid]}").json()
        assert d["acervo"] == APPS_ACERVO[app]  # a conversa ainda abre: a tela redireciona pelo campo
    for jid in ("backup_google:Voice Notes", "5527999990001@s.whatsapp.net"):
        assert api.get(f"/api/conversas/{ids[jid]}").json()["acervo"] is None


def test_leitor_exportado_deixa_o_acervo_de_fora(mistura):
    c, ids = mistura
    todos = sorted(ids.values())
    assert rc.conversas_de_acervo(c, todos) == sorted(ids[j] for j in ACERVOS)
    p = pc.previa(c, todos)
    assert p["acervos_fora"] == len(ACERVOS) and p["emails_fora"] == 1
    assert p["conversas"] == 3  # só os diálogos: WhatsApp (2) e FaceTime


def test_portatil_acervo_so_com_o_explorador(mistura):
    from kinsight.export.portatil.modulos import escolhidos

    c, ids = mistura
    todos = sorted(ids.values())
    acervo = sorted(ids[j] for j in ACERVOS)
    com = escolhidos(["conversas", "explorador"])
    resto, ficam = selecao.separar_acervos(c, todos, com)
    assert ficam == acervo and not set(resto) & set(acervo)
    sem = escolhidos(["conversas"])
    resto, ficam = selecao.separar_acervos(c, todos, sem)
    assert ficam == [] and not set(resto) & set(acervo)


def test_meta_conta_acervo_pela_conversa(mistura, api):
    """O backup do WhatsApp tem conversa tipo 'arquivos' mas não é acervo: não infla "Arquivos"."""
    _, _ids = mistura
    m = api.get("/api/meta").json()
    assert m["acervos"] == {"arquivos": 5, "fotos": 2, "atividade": 1, "notas": 1, "calendario": 1}
    assert m["conteudos"]["arquivos"] == 6  # o filtro `conteudo` segue contando o backup do WhatsApp (tipo da conversa)
