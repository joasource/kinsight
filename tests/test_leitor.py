"""Fotos de perfil (v16) e leitor de conversas: ao vivo (API) e pacote (dados sintéticos)."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import zipfile
from pathlib import Path

from kinsight import tarefas
from kinsight.anexos_io import Origem
from kinsight.casos import abrir_caso, ler_config
from kinsight.export import leitor as lt
from kinsight.export.leitor.pacote import _copiar
from kinsight.ingest import fotos_perfil, sha256_arquivo
from kinsight.versao import VERSAO_COMPLETA
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import api_ufdr, importado  # noqa: F401 — fixture
from tests.ufdr_sintetico import CONTATO, FOTO_CONTATO, FOTO_GRUPO, FOTO_TITULAR, GRUPO, TITULAR, gerar_ufdr

# ─── Fotos de perfil ─────────────────────────────────────────────────────────


def test_fotos_na_importacao(importado):  # noqa: F811
    conn, fid, res = importado[0], importado[1], importado[2]
    fotos = {r["chave"]: r for r in conn.execute("SELECT * FROM fotos_perfil")}
    contato, titular = f"{CONTATO}@s.whatsapp.net", f"{TITULAR}@s.whatsapp.net"
    assert set(fotos) == {contato, GRUPO, titular}  # a do WhatsApp Business perde para a do comum
    assert "w4b" not in fotos[contato]["caminho_origem"]
    assert res.fotos_perfil == 3 and res.fotos_hash_divergente == 0
    assert fotos[titular]["titular"] == 1 and fotos[titular]["caminho_origem"].endswith("/me.jpg")
    for chave, conteudo in ((contato, FOTO_CONTATO), (GRUPO, FOTO_GRUPO), (titular, FOTO_TITULAR)):
        f = fotos[chave]
        assert f["hash_ok"] == 1 and Path(f["arquivo_local"]).read_bytes() == conteudo
        assert f["modificado_em"] == "2024-03-01T10:00:00Z" and f["fonte_id"] == fid
    m = fotos_perfil.mapa(conn)
    assert m[contato] == m[CONTATO] == fotos[contato]["id"] and m[GRUPO] == fotos[GRUPO]["id"]
    assert fotos_perfil.resumo(conn, fid) == {"fotos": 3, "com_arquivo": 3, "hash_divergente": 0, "titular": 1}


def test_fotos_so_do_business():
    """Aparelho só com o WhatsApp Business (Android e iPhone): as fotos dele valem; com os dois, vale o comum."""
    from datetime import UTC, datetime

    from kinsight.ingest.ufdr import Arquivo

    class Rel:
        def __init__(self, caminhos):
            dt = datetime(2024, 3, 1, tzinfo=UTC)
            self.arquivos = {c: Arquivo(c, c, None, 1, None, None, False, None, dt) for c in caminhos}

        def caminho_logico(self, c):
            return c

    w4b = "/data/data/com.whatsapp.w4b/files/"
    fotos, eu = fotos_perfil.candidatas(Rel([w4b + "Avatars/5527999990000@s.whatsapp.net.j", w4b + "me.jpg"]))
    assert [j for j, _a in fotos] == ["5527999990000@s.whatsapp.net"] and eu.caminho == w4b + "me.jpg"
    smb = "/mobile/Containers/Shared/AppGroup/group.net.whatsapp.WhatsAppSMB.shared/Media/Profile/"
    fotos, _eu = fotos_perfil.candidatas(Rel([smb + "5527999990000-1700000000.thumb"]))
    assert [j for j, _a in fotos] == ["5527999990000@s.whatsapp.net"]
    comum = "/data/data/com.whatsapp/files/"
    fotos, eu = fotos_perfil.candidatas(
        Rel(
            [
                w4b + "Avatars/5527999990000@s.whatsapp.net.j",
                comum + "Avatars/5527999990000@s.whatsapp.net.j",
                comum + "me.jpg",
                w4b + "me.jpg",
            ]
        )
    )
    assert fotos[0][1].caminho.startswith(comum) and eu.caminho == comum + "me.jpg"


def test_titular_pelo_push_name():
    """Duas contas do WhatsApp na fonte: a do titular é a de nome igual ao push_name do aplicativo do me.jpg."""
    import io
    import sqlite3
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from kinsight.ingest.ufdr import Arquivo

    w4b = "/data/data/com.whatsapp.w4b/"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("files/Text/startup_prefs.xml", '<map><string name="push_name">Loja X &amp; Cia</string></map>')
    dt = datetime(2024, 3, 1, tzinfo=UTC)

    rel = SimpleNamespace(
        arquivos={
            "p": Arquivo(
                "p",
                w4b + "shared_prefs/startup_prefs.xml",
                "files/Text/startup_prefs.xml",
                1,
                None,
                None,
                False,
                None,
                dt,
            ),
        },
        caminho_logico=lambda c: c,
    )

    eu = Arquivo("eu", w4b + "files/me.jpg", "files/Image/me.jpg", 1, None, None, False, None, dt)
    nome = fotos_perfil.push_name(zipfile.ZipFile(buf), rel, eu)
    assert nome == "Loja X & Cia"
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE contas(id, numero, nome, app); CREATE TABLE audios(conta_id, fonte_id);"
        "INSERT INTO contas VALUES (1, '5527999990101', 'Loja X & Cia', 'whatsapp'),"
        " (2, '5527999990102', 'Particular', 'whatsapp'); INSERT INTO audios VALUES (1, 3), (2, 3);"
    )
    assert fotos_perfil._jid_titular(conn, 3, nome) == ("5527999990101@s.whatsapp.net", True)
    assert fotos_perfil._jid_titular(conn, 3, "Outro") == (None, False)
    assert fotos_perfil._jid_titular(conn, 3, None) == (None, False)
    conn.execute("DELETE FROM audios WHERE conta_id = 2")
    assert fotos_perfil._jid_titular(conn, 3, "Outro") == ("5527999990101@s.whatsapp.net", False)


def test_operacao_importar_fotos(cfg, inst, caso, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u")
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr)}, usuario="teste", origem="cli")
    finally:
        conn.close()
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    conn = abrir_caso(caso)
    try:
        fid = conn.execute("SELECT id FROM fontes").fetchone()[0]
        conn.execute("DELETE FROM fotos_perfil")  # caso importado antes da v16
        conn.commit()
        t = tarefas.criar(inst, caso, conn, "importar_fotos", {"fonte_id": fid}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["gravadas"] == 3 and fim["resultado"]["titular"]
    conn = abrir_caso(caso)
    try:
        assert conn.execute("SELECT count(*) FROM fotos_perfil WHERE hash_ok = 1").fetchone()[0] == 3
        assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'fotos_importar'").fetchone()[0] == 1
        # Outro arquivo no caminho da fonte (SHA-256 diferente): recusa.
        conn.execute("UPDATE fontes SET sha256 = 'abc'")
        conn.commit()
        t = tarefas.criar(inst, caso, conn, "importar_fotos", {"fonte_id": fid}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "falhou" and "SHA-256" in fim["erro"]


def test_api_fotos(api_ufdr):  # noqa: F811
    c, conn = api_ufdr
    d = c.get("/api/fotos").json()
    fid = d["por_chave"][CONTATO]
    assert d["fotos"][str(fid)]["modificado_em"] == "2024-03-01T10:00:00Z"
    r = c.get(f"/api/fotos/{fid}")
    assert r.status_code == 200 and r.content == FOTO_CONTATO and r.headers["content-type"] == "image/jpeg"
    assert c.get("/api/fotos/99999").status_code == 404
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao LIKE '%foto%'").fetchone()[0] == 0
    fonte = c.get("/api/fontes").json()[0]
    assert fonte["fotos"]["fotos"] == 3


# ─── Leitor ao vivo ──────────────────────────────────────────────────────────


def test_pagina_ao_vivo(api_ufdr):  # noqa: F811
    c, _ = api_ufdr
    for url in ("/leitor", "/leitor/12"):
        r = c.get(url)
        assert r.status_code == 200 and '<script src="/leitor/leitor.js?v=' in r.text and "window.LEITOR" not in r.text
    assert c.get("/leitor/leitor.js").headers["content-type"].startswith("text/javascript")
    assert c.get("/leitor/leitor.css").headers["content-type"].startswith("text/css")


def test_api_do_leitor(api_ufdr):  # noqa: F811
    c, conn = api_ufdr
    info = c.get("/api/leitor/info").json()
    assert info["mensagens"] and info["aparelhos"][0]["imei"] == "350000000000001"
    lista = {x["jid"]: x for x in c.get("/api/leitor/conversas").json()["itens"]}
    ind = lista[f"{CONTATO}@s.whatsapp.net"]
    assert ind["foto"] == fotos_perfil.mapa(conn)[CONTATO] and ind["n"] == 8
    assert lista[GRUPO]["nome"] == "Grupo da obra" and lista[GRUPO]["foto"]
    assert ind["ultimo"]["previa"]

    d = c.get(f"/api/leitor/conversas/{ind['id']}").json()
    por_uid = {i.get("msg_uid"): i for i in d["itens"]}
    img = por_uid["KEYIMG"]
    assert img["tipo"] == "imagem" and img["anexos"][0]["fmt"] == "jpeg" and img["anexos"][0]["tem_arquivo"]
    assert por_uid["KEYDEL"]["apagado"] == 1
    assert por_uid["KEYAUDIO1"]["resposta"] == por_uid["KEYTXT1"]["id"]
    assert por_uid["KEYTXT1"]["de_titular"] == 1 and por_uid["KEYTXT1"]["origem"][0]["offset"] == "4096"
    assert d["fotos"][f"{CONTATO}@s.whatsapp.net"] == ind["foto"] and d["fotos_data"][str(ind["foto"])]
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'leitor_abrir'").fetchone()[0] == 1
    assert c.get("/api/leitor/conversas/99999").status_code == 404

    # Grupo: quem falou e tem conversa privada com o titular leva a ela; o titular, não.
    g = c.get(f"/api/leitor/conversas/{lista[GRUPO]['id']}").json()
    assert g["privadas"] == {f"{CONTATO}@s.whatsapp.net": ind["id"]} and d["privadas"] == {}

    busca = c.get("/api/leitor/conversas", params={"q": "galpão"}).json()
    assert busca["itens"] == []  # com busca a lista não é remontada
    achados = busca["achados"]
    assert str(lista[GRUPO]["id"]) in achados and str(ind["id"]) not in achados
    ag = achados[str(lista[GRUPO]["id"])]
    assert ag["n"] >= 1 and "galp" in ag["previa"].lower()  # trecho do acerto, não o começo da conversa
    # Acerto só no texto extraído da mídia: a prévia leva o trecho e o selo da mídia.
    conn.execute("UPDATE audios SET midia = 'placa ABC1D23 no portão azul' WHERE id = ?", (ag["id"],))
    conn.commit()
    pm = c.get("/api/leitor/conversas", params={"q": "portão azul"}).json()["achados"][str(lista[GRUPO]["id"])]
    assert pm["id"] == ag["id"] and pm["previa"].startswith("🖼 ") and "portão" in pm["previa"]


def test_api_busca_conversas_pelo_conteudo(api_ufdr):  # noqa: F811
    """A lista lateral busca pelo conteúdo: acerto por conversa com trecho e contagem; 1 letra vai em ``ignorados``."""
    c, _ = api_ufdr
    r = c.get("/api/conversas/busca", params={"q": "entregar amanha"})
    assert r.status_code == 200
    d = r.json()
    assert d["ignorados"] == [] and d["achados"]
    a = next(iter(d["achados"].values()))
    assert a["n"] >= 1 and a["id"] and "entregar" in a["previa"].lower()
    # termo de 1 letra é descartado e avisado; sozinho não acha nada; sem busca, vazio
    d = c.get("/api/conversas/busca", params={"q": "entregar x"}).json()
    assert d["ignorados"] == ["x"] and d["achados"]
    assert c.get("/api/conversas/busca", params={"q": "x"}).json() == {"achados": {}, "ignorados": ["x"]}
    assert c.get("/api/conversas/busca").json() == {"achados": {}, "ignorados": []}
    # NÃO exclui; e a rota não é confundida com /conversas/{id}
    assert c.get("/api/conversas/busca", params={"q": "entregar NÃO amanhã"}).json()["achados"] == {}


def test_privadas_em_ordem_fixa():
    """O mapa remetente → conversa privada sai na mesma ordem a cada execução (o pacote é reproduzível)."""
    import sqlite3

    from kinsight.export.leitor.consulta import _privadas

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE conversas (id INTEGER PRIMARY KEY, numero TEXT, conta_id INTEGER, tipo TEXT);"
        "CREATE TABLE audios (conversa_id INTEGER, tipo TEXT);"
    )
    numeros = [f"552799999000{i}" for i in range(6)]
    for i, n in enumerate(reversed(numeros), 1):
        conn.execute("INSERT INTO conversas VALUES (?, ?, 1, 'individual')", (i, n))
        conn.execute("INSERT INTO audios VALUES (?, 'texto')", (i,))
    grupo = {"conta_id": 1}
    out = _privadas(conn, grupo, {f"{n}@s.whatsapp.net" for n in numeros})
    assert list(out) == sorted(out) and len(out) == 6


def test_comentario_do_analista(api_ufdr):  # noqa: F811
    c, conn = api_ufdr
    ind = next(x for x in c.get("/api/leitor/conversas").json()["itens"] if x["jid"] == f"{CONTATO}@s.whatsapp.net")
    itens = {i.get("msg_uid"): i for i in c.get(f"/api/leitor/conversas/{ind['id']}").json()["itens"]}
    alvo = itens["KEYTXT1"]["id"]
    assert "coment" not in itens["KEYTXT1"]
    assert c.put(f"/api/audios/{alvo}/revisao", json={"nota": "Primeira versão"}).status_code == 200
    assert c.put(f"/api/audios/{alvo}/revisao", json={"nota": "Combina o pagamento"}).status_code == 200
    itens = {i.get("msg_uid"): i for i in c.get(f"/api/leitor/conversas/{ind['id']}").json()["itens"]}
    com = itens["KEYTXT1"]["coment"]
    assert com["texto"] == "Combina o pagamento" and com["por"] and com["em"]
    trilha = [
        json.loads(r[0])
        for r in conn.execute(
            "SELECT detalhes FROM auditoria WHERE acao = 'revisar' AND alvo = ? ORDER BY id", (str(alvo),)
        )
    ]
    assert trilha[-1] == {"nota": "Combina o pagamento", "nota_anterior": "Primeira versão"}
    assert trilha[0]["nota_anterior"] is None
    img = itens["KEYIMG"]["anexos"][0]
    assert "md5" in img or "sha256" in img


def test_leitor_com_analise(ufdr_sintetizado):  # noqa: F811
    conn, _ = ufdr_sintetizado
    lista = lt.lista(conn)
    alvo = next(c for c in lista if c["analisados"])
    assert alvo["altas"] + alvo["medias"] >= 1 and (alvo["fatos"] or alvo["dossie"])
    d = lt.conversa(conn, alvo["id"])
    analisados = [i for i in d["itens"] if "ia" in i]
    assert analisados and all({"rel", "cats", "trechos", "modelo"} <= set(i["ia"]) for i in analisados)
    assert d["fatos"] and d["dossie"]["sintese"]
    # Triagem do analista muda a relevância que vale na lista.
    item = max(analisados, key=lambda i: i["ia"]["rel"])
    antes = next(c for c in lt.lista(conn) if c["id"] == alvo["id"])
    conn.execute("UPDATE llm_itens SET triagem = 'descartado' WHERE audio_id = ?", (item["id"],))
    conn.execute("INSERT OR REPLACE INTO revisoes(audio_id, relevancia, verificado) VALUES (?, 0, 1)", (item["id"],))
    depois = next(c for c in lt.lista(conn) if c["id"] == alvo["id"])
    assert depois["altas"] + depois["medias"] == antes["altas"] + antes["medias"] - 1


# ─── Pacote ──────────────────────────────────────────────────────────────────


def test_pacote_ufdr(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    pv = lt.previa(conn, [])
    assert pv["padrao"] and pv["conversas"] == len(lt.conversas_padrao(conn)) and pv["arquivos"] >= 1
    r = lt.gerar(conn, cc, tmp_path, usuario="analista")
    pasta = Path(r["pasta"])
    assert r["conversas"] == pv["conversas"] and r["copias_divergentes"] == 0
    html = (pasta / "index.html").read_text(encoding="utf-8")
    assert "window.LEITOR = " in html and "<style>" in html and 'src="/leitor' not in html
    dados = json.loads(re.search(r"window\.LEITOR = (.*?);</script>", html, re.S).group(1).replace("<\\/", "</"))
    assert dados["modo"] == "pacote" and len(dados["lista"]) == r["conversas"]
    itens = [i for c in dados["conversas"].values() for i in c["itens"]]
    copiados = [a["arquivo"] for i in itens for a in i.get("anexos", []) if a.get("arquivo")]
    assert copiados and all((pasta / a).is_file() for a in copiados)
    fotos = [f for c in dados["conversas"].values() for f in c["fotos"].values()]
    assert fotos and all((pasta / f"fotos/{f}.jpg").is_file() for f in fotos)
    for linha in (pasta / "SHA256SUMS").read_text().splitlines():
        h, nome = linha.split("  ", 1)
        assert sha256_arquivo(pasta / nome) == h
    man = json.loads((pasta / "manifesto.json").read_text())
    assert man["tipo"] == "leitor_kinsight" and man["conteudo"]["fotos_perfil"] == len(set(fotos))
    assert man["versao_kinsight"] == VERSAO_COMPLETA
    assert sha256_arquivo(pasta / "manifesto.json") == r["manifesto_sha256"]
    aud = conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'leitor_pacote'").fetchone()[0]
    assert r["manifesto_sha256"] in aud
    assert lt.listar(tmp_path)[0]["nome"] == pasta.name
    z = lt.zipar(lt.pasta_pacote(tmp_path, pasta.name), tmp_path / "p.zip")
    with zipfile.ZipFile(z) as zf:
        assert f"{pasta.name}/index.html" in zf.namelist()
    for ruim in ("../x", "relatorio-1", "leitor-nao-existe"):
        try:
            lt.pasta_pacote(tmp_path, ruim)
            raise AssertionError(ruim)
        except KeyError:
            pass


def _csp(html: str) -> dict[str, list[str]]:
    m = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html)
    assert m, "pacote sem CSP"
    return {d.split()[0]: d.split()[1:] for d in m.group(1).split("; ")}


def test_pacote_csp(ufdr_sintetizado, tmp_path):  # noqa: F811
    """Fora do kinsight não há o cabeçalho do servidor: a página traz a CSP, e só rodam os scripts dela."""
    conn, cc = ufdr_sintetizado
    html = (Path(lt.gerar(conn, cc, tmp_path, usuario="a")["pasta"]) / "index.html").read_text(encoding="utf-8")
    csp = _csp(html)
    assert html.index("Content-Security-Policy") < html.index("<style>") < html.index("<script")
    assert csp["default-src"] == ["'none'"] and csp["base-uri"] == ["'none'"] and csp["form-action"] == ["'none'"]
    assert "'unsafe-inline'" not in csp["script-src"] and "<script src" not in html
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert len(scripts) == 2 == html.count("<script")
    hashes = ["'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in scripts]
    assert csp["script-src"] == hashes
    for d in ("img-src", "media-src", "connect-src"):  # só o próprio pacote (HTTP ou disco), nada na rede
        assert not any(f.startswith(("http", "*")) or "." in f for f in csp[d]), csp[d]
    # Atributo onclick= e afins não rodam com a CSP por hash: nem na página, nem no HTML que o leitor.js monta.
    assert not re.search(r"\son[a-z]+=", re.sub(r"<(script|style)>.*?</\1>", "", html, flags=re.S))
    assert not re.search(r"\son[a-z]+=", scripts[1])


def test_pacote_texto_que_fecharia_o_script():
    """Mensagem com "</script>" ou "<!--<script>" não fecha nem desvia o script dos dados."""
    texto = "oi </script><script>alert(1)</script> <!--<script> <!--JS--> <!--DADOS-->"
    html = lt.pagina({"modo": "pacote", "texto": texto})
    assert html.count("<script") == 2 and html.count("</script>") == 2
    dados = re.search(r"<script>window\.LEITOR = (.*?);</script>", html, re.S).group(1)
    assert "<" not in dados and json.loads(dados)["texto"] == texto
    assert lt.pagina().count("Content-Security-Policy") == 0  # ao vivo: a CSP vem no cabeçalho do servidor


def test_pacote_sem_arquivos(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    r = lt.gerar(conn, cc, tmp_path, usuario="a", copiar=False)
    pasta = Path(r["pasta"])
    assert not (pasta / "midia").exists() and not (pasta / "fotos").exists()
    assert r["arquivos_copiados"] == 0 and r["fotos_perfil"] == 0


def test_pacote_iped(analisado, tmp_path):  # noqa: F811
    """Caso do IPED (só áudios, sem remetente): mesmo leitor, áudios copiados pelo arquivo do item."""
    conn = analisado
    assert not lt.info(conn, ler_config(conn))["mensagens"]
    r = lt.gerar(conn, ler_config(conn), tmp_path, usuario="a")
    assert r["conversas"] >= 1 and r["arquivos_copiados"] >= 1 and r["copias_divergentes"] == 0
    html = (Path(r["pasta"]) / "index.html").read_text(encoding="utf-8")
    dados = json.loads(re.search(r"window\.LEITOR = (.*?);</script>", html, re.S).group(1).replace("<\\/", "</"))
    audios = [i for c in dados["conversas"].values() for i in c["itens"]]
    assert all(i["tipo"] == "audio" and "de_titular" not in i for i in audios)
    assert any(i.get("arquivo", "").startswith("midia/") for i in audios)


def test_operacao_leitor(cfg, inst, caso, tmp_path):
    conn = abrir_caso(caso)
    try:
        try:
            tarefas.criar(inst, caso, conn, "leitor", {}, usuario="t", origem="cli")
            raise AssertionError("sem análise deveria recusar")
        except ValueError as e:
            assert "analisados" in str(e)
    finally:
        conn.close()


def test_copiar_do_zip_abre_uma_vez_e_zip_ausente_nao_deixa_arquivo(tmp_path, monkeypatch):
    z = tmp_path / "a.zip"
    z.write_bytes(b"xxCONTEUDOyy")
    aberturas = []
    abrir = Origem.abrir
    monkeypatch.setattr(Origem, "abrir", lambda self: aberturas.append(1) or abrir(self))
    ok = _copiar(Origem(zip=str(z), offset=2, tamanho=8), tmp_path / "p", "midia/1", None)
    assert (tmp_path / "p" / ok["arquivo"]).read_bytes() == b"CONTEUDO"
    assert len(aberturas) == 1
    for origem in (Origem(zip=str(tmp_path / "nao.zip"), tamanho=8), Origem()):
        falta = _copiar(origem, tmp_path / "p", "midia/2", None)
        assert falta == {"situacao": "arquivo não localizado", "arquivo": None}
    assert not (tmp_path / "p" / "midia" / "2").exists()
