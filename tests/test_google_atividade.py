"""Retorno do Google (etapa 5): Minha Atividade como itens, avisos contados, exclusões e configurações."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook

from kinsight.anexos_io import referencia
from kinsight.casos import ler_config
from kinsight.export.relatorio import coleta
from kinsight.ingest.google import atividade, exclusoes, inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from tests import google_sintetico as s
from tests.test_google_dados import contar, importar, rodar


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


@pytest.fixture
def importado(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_atividade())
    return importar(cfg, inst, caso, conn, tmp_path / "g")


def itens(conn, onde="1=1"):
    return conn.execute(
        f"SELECT a.*, c.nome AS conversa FROM audios a JOIN conversas c ON c.id = a.conversa_id "
        f"WHERE a.app = 'google_atividade' AND {onde} ORDER BY a.id"
    ).fetchall()


def um(conn, trecho: str):
    (r,) = itens(conn, f"a.texto LIKE '%{trecho}%'")
    return r, json.loads(r["detalhes"])["atividade"]


def parametros(conn, fonte: int) -> dict:
    return json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte,)).fetchone()[0])["atividade"]


def test_texto_conversa_e_detalhes_por_acao(conn, importado):
    r, m = um(conn, "placa ABC1D23")
    assert (r["texto"], r["conversa"]) == ("Pesquisou: placa ABC1D23", "Minha Atividade — Pesquisa")
    assert (r["ts_utc"], r["tipo"], r["de_titular"], m["grupo"]) == ("2025-09-03T02:48:59Z", "texto", 1, "pesquisa")
    r, m = um(conn, "Pág")
    assert (m["url"], m["dominio"], m["grupo"]) == ("https://www.exemplo.com/p?a=1", "exemplo.com", "outra")
    assert r["texto"] == "Visitou: Pág — exemplo.com"
    r, m = um(conn, "Loja")
    assert (m["grupo"], m["detalhes"], r["conversa"]) == (
        "navegacao",
        ["From Google Ads"],
        "Minha Atividade — Anúncios",
    )
    r, m = um(conn, "Assistiu")
    assert (r["texto"], m["canal"]) == ("Assistiu: Vídeo (canal: Canal X)", "Canal X")
    r, m = um(conn, "Usou o app")
    assert (r["conversa"], m["vezes"], m["grupo"]) == ("Minha Atividade — Apps usados", 3, "app")
    r, m = um(conn, "área de Rua A")
    assert m["local"] == {"lat": -20.2254584, "lon": -40.2703133}
    r, m = um(conn, "Rota até")
    assert (r["texto"], m["grupo"]) == ("Rota até: Rua B (de: local atual)", "pesquisa")
    r, _ = um(conn, "Gemini")
    assert r["texto"] == "Perguntou ao Gemini: Como se chama\n\nResposta:\nVejamos\nDepende."
    # só o "Why is this here?" diferente: um item, sem virar "2 vezes"; o link embrulhado é outro bloco
    visitas = itens(conn, "a.texto = 'Visitou: Consulta — tribunal.jus.br'")
    metas = [json.loads(v["detalhes"])["atividade"] for v in visitas]
    assert [(m.get("vezes"), m.get("com_e_sem_porque")) for m in metas] == [(None, None), (None, True)]
    assert not itens(conn, "a.texto LIKE '%notification%' OR a.texto LIKE '%cards%'")


def test_parte_repetida_e_releitura_nao_duplicam(cfg, inst, caso, conn, importado):
    d = importado[s.EMAIL]["dados"]["atividade"]
    assert (d["internos"], d["avisos_google"], d["gravacoes"], d["imagens"], d["recusados"]) == (2, 2, 1, 1, []), d
    assert len(itens(conn, "a.texto LIKE '%só na parte repetida%'")) == 1
    assert len(itens(conn, "a.texto LIKE '%placa ABC1D23%'")) == 1
    antes = contar(conn, "SELECT count(*) FROM audios")
    fonte = importado[s.EMAIL]["fonte_id"]
    d = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["atividade"]
    assert (d["internos"], d["pulados"]) == (0, 2)
    # reler de novo, esquecendo o que já foi lido: os itens se atualizam
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte,)).fetchone()[0])
    par["atividade"]["lidos"] = {}
    conn.execute("UPDATE fontes SET parametros = ? WHERE id = ?", (json.dumps(par), fonte))
    conn.commit()
    d = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["atividade"]
    assert (d["internos"], d["novas"]) == (2, 0)
    assert contar(conn, "SELECT count(*) FROM audios") == antes


def test_gravacao_e_imagem_abrem_do_zip(conn, importado):
    (voz,) = itens(conn, "a.tipo = 'audio'")
    assert (voz["conversa"], voz["ts_utc"]) == ("Minha Atividade — Voice Match", "2025-01-22T19:16:09Z")
    with referencia(conn, voz["id"], "audios").abrir() as f:
        assert f.read() == s.GRAVACAO
    (imagem,) = itens(conn, "a.tipo = 'imagem'")
    assert (imagem["conversa"], imagem["ts_utc"]) == ("Minha Atividade — Gemini (imagens)", None)
    anexo = conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (imagem["id"],)).fetchone()[0]
    with referencia(conn, anexo).abrir() as f:
        assert f.read() == s.IMAGEM_GEMINI


def test_exclusoes_configuracoes_e_avisos_nos_parametros(conn, importado):
    p = parametros(conn, importado[s.EMAIL]["fonte_id"])
    e = p["exclusoes"]
    assert [(a["data"][:10], a["tipo"], a.get("meses")) for a in e["acoes"]] == [
        ("2025-06-20", "periodo", None),
        ("2025-06-20", "registros", None),
        ("2025-08-01", "automatica", 18),
        ("2025-08-05", "automatica", 18),
        ("2025-08-09", "automatica", 18),
    ]
    assert e["acoes"][0]["de"] == "2025-06-19T00:00:00Z"
    assert (e["linhas_brutas"], e["linhas_distintas"]) == (1108, 1101)
    assert [(x["dia"], x["produto"], x["quantas"]) for x in e["lotes"]] == [
        ("2025-06-20", "GOOGLE_SEARCH", 1100),
        ("2025-06-21", "GOOGLE_MAPS", 1),
    ]
    assert [x["linhas"] for x in e["lotes"]] == [1105, 3]
    assert e["massa"] == [
        {
            "dia": "2025-06-20",
            "quantas": 1100,
            "linhas": 1105,
            "de": "2019-01-01T00:00:00Z",
            "ate": "2019-01-01T00:18:19Z",
        }
    ]
    assert [(c["nome"], c["estado"]) for c in p["configuracoes"]] == [("Atividade do Gemini guardada na conta", "On")]
    assert p["avisos"] == {"Discover": {"2025-08": 1}, "Pesquisa": {"2025-09": 1}}
    assert p["produtos"]["Play Store"] == {"itens": 1, "registros": 3}


def test_sem_demais_dados_ou_sem_atividade_nada_e_lido(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_atividade())
    r = importar(cfg, inst, caso, conn, tmp_path / "g", demais="depois")
    assert r[s.EMAIL]["dados"]["atividade"]["internos"] == 0
    assert not itens(conn)
    d = rodar(cfg, inst, caso, conn, "ler_dados_google", atividade=False)["fontes"][0]["dados"]
    assert "atividade" not in d


def test_ler_dados_rele_leitura_de_versao_antiga(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_atividade())
    fonte = importar(cfg, inst, caso, conn, tmp_path / "g")[s.EMAIL]["fonte_id"]
    antes = contar(conn, "SELECT count(*) FROM audios")
    conn.execute("UPDATE fontes SET parametros = json_remove(parametros, '$.atividade.versao') WHERE id = ?", (fonte,))
    conn.commit()
    (d,) = [x["dados"] for x in rodar(cfg, inst, caso, conn, "ler_dados_google")["fontes"] if x["fonte_id"] == fonte]
    assert d["atividade"]["internos"] > 0 and d["atividade"]["novas"] == 0
    assert contar(conn, "SELECT count(*) FROM audios") == antes
    assert parametros(conn, fonte)["versao"] == 2


def test_aviso_e_acao_se_distinguem():
    def grupo(produto: str, linha: str) -> str:
        return atividade._classificar(produto, linha, [])[0]

    for linha in ("12 notifications", "1 card in your feed", "Displayed an ad", "Received a notification"):
        assert grupo("Search", linha) == "aviso", linha
    assert grupo("Chrome", "Used Chrome") == "app"
    assert grupo("Search", "Dismissed an ad") == "outra"
    assert exclusoes.classificar([]) == []


def test_triagem_filtros_cartao_e_linha_do_tempo(api, cfg, conn, importado):
    from kinsight.pipeline.blocos import planejar
    from kinsight.processamento import situacao

    fora = situacao(conn, cfg)["classificacao"]
    dentro = situacao(conn, cfg, atividade=True)["classificacao"]
    assert fora["atividade_fora"] > 0
    assert dentro["classificaveis"] == fora["classificaveis"] + fora["atividade_fora"]

    def no_plano(**kw) -> set[int]:
        return {i.audio_id for c in planejar(conn, **kw).conversas for b in c.blocos for i in b}

    padrao, tudo = no_plano(), no_plano(incluir_atividade=True)
    app = um(conn, "Usou o app")[0]["id"]
    assert app not in padrao and app in tudo


def test_cartao_filtros_e_linha_do_tempo_pela_api(api, cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_atividade())
    pedido = {"operacao": "importar_google", "parametros": {"pasta": str(tmp_path / "g")}}
    previa = api.post("/api/operacoes/previa", json=pedido)
    assert previa.status_code == 200, previa.text
    assert previa.json()["atividade"]["contas"] == 1
    fonte = importar(cfg, inst, caso, conn, tmp_path / "g")[s.EMAIL]["fonte_id"]

    g = next(f for f in api.get("/api/fontes").json() if f["id"] == fonte)["google"]
    a = g["atividade"]
    assert (a["avisos"], a["gravacoes"], a["imagens"], g["a_ler"]) == (2, 1, 1, False)
    assert a["automatica"]["meses"] == 18 and a["periodos"]["vezes"] == 1 and a["massa"][0]["quantas"] == 1100
    assert api.get("/api/meta").json()["atividades_google"] == contar(
        conn, "SELECT count(*) FROM audios WHERE app = 'google_atividade'"
    )
    assert api.get("/api/audios", params={"atividade": "pesquisa", "fontes": fonte}).json()["total"] == 4
    assert api.get("/api/audios", params={"lugar_consultado": True, "fontes": fonte}).json()["total"] == 2
    prontos = api.get("/api/audios/filtros-prontos").text
    assert "pesquisas-google" in prontos and "lugares-consultados" in prontos
    tempo = api.get("/api/stats/painel/tempo").json()
    assert [(x["dia"], x["quantas"]) for x in tempo["exclusoes_massa"]] == [("2025-06-20", 1100)]


def test_relatorio_planilha_e_integridade(api, cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_atividade())
    importar(cfg, inst, caso, conn, tmp_path / "g")
    (g,) = [x for x in api.get("/api/stats/painel/custodia").json()["google"] if x["atividade"]]
    assert (g["zips_atividade"], g["atividade"]["apagadas"], g["outros_recusados"]) == (2, 1101, [])

    d = coleta.coletar(conn, ler_config(conn), caso=caso.nome)
    (um_,) = [x for x in d.google if x["atividade"]]
    assert um_["lugares"] == 2
    pasta = Path(rodar(cfg, inst, caso, conn, "relatorio")["pasta"])
    tabelas = Document(str(pasta / "relatorio.docx")).tables
    texto = "\n".join(c.text for t in tabelas for r in t.rows for c in r.cells)
    assert "EXCLUSÃO EM MASSA" in texto
    assert "1100 registros distintos (1105 linhas no arquivo do Google) de atividades apagadas em 20/06/2025" in texto
    assert "não a localização do aparelho" in texto
    linhas = list(load_workbook(pasta / "relatorio.xlsx")["Exclusões Google"].values)
    assert len(linhas) == 1 + 2 + 5


def test_so_o_porque_nao_distingue_registros():
    def ident(**kw) -> str:
        (a,) = atividade.blocos("Chrome", s.pagina(s.bloco("Chrome", ["Used Chrome"], **kw)))
        return a.ident

    assert ident() == ident(porque=True)
    assert ident() != ident(detalhe="From Google Ads")
    assert ident(detalhe="From Google Ads") == ident(detalhe="From Google Ads", porque=True)
