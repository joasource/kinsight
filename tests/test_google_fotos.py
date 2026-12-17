"""Retorno do Google (etapa 6): fotos e vídeos com a ficha, Live Photo, exclusões, acessos e releitura."""

from __future__ import annotations

import hashlib
import json

import pytest

from kinsight import tarefas
from kinsight.anexos_io import referencia
from kinsight.db import transaction
from kinsight.ingest.google import fotos, grupos, inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from tests import google_sintetico as s
from tests.test_google_dados import contar, importar, rodar


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


@pytest.fixture
def importado(cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_fotos())
    return importar(cfg, inst, caso, conn, tmp_path / "g")


def itens(conn) -> dict:
    return {
        r["nome"]: r | {"d": json.loads(r["detalhes"]), "g": json.loads(r["detalhes"])["google_fotos"]}
        for r in map(dict, conn.execute("SELECT * FROM audios WHERE app = 'google_fotos' ORDER BY id"))
    }


def retrato(conn) -> list:
    return [
        tuple(r)
        for r in conn.execute(
            "SELECT a.id, a.nome, a.deleted, a.ts_utc, a.detalhes, x.seq, x.sha256, x.vinculo FROM audios a "
            "JOIN anexos x ON x.audio_id = a.id WHERE a.app = 'google_fotos' ORDER BY a.id, x.seq"
        )
    ]


def test_itens_com_ficha_de_outra_parte_e_live(conn, importado):
    d = importado[s.EMAIL]["dados"]["fotos"]
    assert (d["internos"], d["midias"], d["videos_live"], d["excluidas"], d["sem_ficha"]) == (2, 6, 1, 1, 1), d
    assert d["recusados"] == [] and d["avisos"] == [], d
    por = itens(conn)
    gps = por["IMG_0001.jpg"]  # ficha na outra parte, e com o JSON consertado
    assert (gps["tipo"], gps["ts_utc"], gps["ts_fonte"]) == ("imagem", "2024-03-12T15:30:00Z", "data_original")
    assert gps["g"]["local"] == {"lat": -20.3, "lon": -40.29} and gps["g"]["consertada"]
    assert gps["g"]["envio"]["ip"] == s.IP_FOTOS and gps["g"]["camera"]["modelo"] == "SM-X000"
    assert gps["sha256"] == hashlib.sha256(s.FOTO_GPS).hexdigest().upper()

    aparelho = por["IMG_0002.jpg"]
    assert aparelho["ts_fonte"] == "data_aparelho" and aparelho["d"]["data_aproximada"]
    assert aparelho["g"]["fuso_do_ip"] and aparelho["g"]["copia"] and aparelho["g"]["albuns"] == ["Viagem (111)"]
    assert len(aparelho["d"]["origem"]) == 2

    live = por["IMG_0003.heic"]
    assert "local" not in live["g"] and live["g"]["ponto_sugerido"][0]["nome"] == "Ponte Sintética"
    anexos = conn.execute("SELECT * FROM anexos WHERE audio_id = ? ORDER BY seq", (live["id"],)).fetchall()
    assert [(x["seq"], x["tipo"], x["vinculo"]) for x in anexos] == [(1, "imagem", "pasta"), (2, "video", "live")]
    with referencia(conn, anexos[1]["id"]).abrir() as f:
        assert f.read() == s.VIDEO_LIVE

    assert por["VID_0004.mp4"]["tipo"] == "video" and "local" not in por["VID_0004.mp4"]["g"]  # 0,0 não é local
    excluida = por["IMG_0005.jpg"]
    assert excluida["deleted"] == 1 and excluida["estado_origem"] == "Excluída no Google Fotos pelo próprio Google"
    assert excluida["g"]["expurgo"] == "2025-10-26T10:00:00Z"
    sem = por["semficha.png"]
    assert sem["g"]["sem_ficha"] and sem["ts_utc"] is None and sem["ts_fonte"] == "desconhecida"


def test_resumo_exclusoes_e_acessos(conn, importado):
    fonte = importado[s.EMAIL]["fonte_id"]
    r = fotos.resumo(conn, fonte)
    assert (r["midias"], r["fotos"], r["videos"], r["videos_live"], r["excluidas"]) == (6, 5, 1, 1, 1)
    assert (r["com_local"], r["com_ip_envio"], r["incompleto"]) == (1, 5, False)
    assert r["cadastro"] == {"fotos": 105000, "videos": 4500} and r["aparelhos"][0]["id"] == "AAA"
    assert r["exclusoes"] == {"registros": 3, "sem_data": 1, "por_dia": {"2025-10-26": 2}, "massa": []}
    acessos = conn.execute(
        "SELECT ts_utc, tipo_original, ip, item_id FROM acessos_conta WHERE tipo = 'fotos' ORDER BY ts_epoch"
    ).fetchall()
    assert [(a["ts_utc"][:16], a["tipo_original"]) for a in acessos] == [
        ("2025-05-10T12:00", "Fotos: enviou 4 mídias"),
        ("2025-05-11T08:00", "Fotos: enviou 1 mídia"),
    ]
    assert all(a["item_id"] for a in acessos)


def test_releitura_pula_e_retomada_de_uma_parte_nao_muda_nada(cfg, inst, caso, conn, importado):
    fonte = importado[s.EMAIL]["fonte_id"]
    antes, acessos = retrato(conn), contar(conn, "SELECT count(*) FROM acessos_conta")
    d = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["fotos"]
    assert (d["internos"], d["pulados"], d["midias"]) == (0, 2, 0)
    # como numa tarefa cancelada: só uma das partes anotada; as fichas das duas continuam valendo
    for nome in s.internos_fotos():
        with transaction(conn):
            conn.execute(
                "UPDATE fontes SET parametros = json_remove(parametros, ?) WHERE id = ?",
                (f'$.google_fotos.lidos."{nome}"', fonte),
            )
        d = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["fotos"]
        assert (d["internos"], d["midias"], d["recusados"]) == (1, 0, []), d
        assert retrato(conn) == antes
        assert contar(conn, "SELECT count(*) FROM acessos_conta") == acessos


@pytest.mark.parametrize("falta", [0, 1])
def test_parte_que_falta_e_completada_depois(cfg, inst, caso, conn, tmp_path, falta):
    """Nas duas ordens: sem a ficha ou o vídeo da outra parte, o item entra e é completado quando ela chega."""
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_fotos())
    nome = sorted(s.internos_fotos())[falta]
    fonte = importar(cfg, inst, caso, conn, tmp_path / "g", fotos="depois")[s.EMAIL]["fonte_id"]
    assert not itens(conn)
    importar(cfg, inst, caso, conn, tmp_path / "g")
    completo = {n: (i["sha256"], i["g"]) for n, i in itens(conn).items()}
    with transaction(conn):
        conn.execute("DELETE FROM acessos_conta WHERE tipo = 'fotos'")
        conn.execute("DELETE FROM audios WHERE app = 'google_fotos'")
        conn.execute("UPDATE fontes SET parametros = json_remove(parametros, '$.google_fotos') WHERE id = ?", (fonte,))
        sha = conn.execute("SELECT sha512 FROM fonte_arquivos WHERE zip_nome = ?", (nome,)).fetchone()[0]
        conn.execute("UPDATE fonte_arquivos SET sha512 = NULL WHERE zip_nome = ?", (nome,))
    d = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["fotos"]
    assert d["internos"] == 1 and fotos.resumo(conn, fonte)["incompleto"]
    # nada mudou: não relê à toa
    d = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["fotos"]
    assert d["internos"] == 0
    with transaction(conn):
        conn.execute("UPDATE fonte_arquivos SET sha512 = ? WHERE zip_nome = ?", (sha, nome))
    d = rodar(cfg, inst, caso, conn, "ler_dados_google", fonte_id=fonte)["fontes"][0]["dados"]["fotos"]
    assert d["internos"] == 2 and not fotos.resumo(conn, fonte)["incompleto"]
    depois = itens(conn)
    assert {n: i["sha256"] for n, i in depois.items()} == {n: v[0] for n, v in completo.items()}
    for n, i in depois.items():
        assert i["g"] == completo[n][1], n
    assert contar(conn, "SELECT count(*) FROM anexos WHERE vinculo = 'live'") == 1


# ─── grupos: depois, completar e mover ───────────────────────────────────────


def _grupos(conn, fonte_id):
    return {g["grupo"]: g for g in grupos.resumo(conn, fonte_id)}


def test_fotos_depois_completar_para_as_duas_contas_e_mover(cfg, inst, caso, conn, tmp_path):
    pasta = tmp_path / "g"
    s.gerar_entrega_fotos(pasta)
    por = importar(cfg, inst, caso, conn, pasta, fotos="depois")
    um, outro = por[s.EMAIL]["fonte_id"], por[s.OUTRO]["fonte_id"]
    assert _grupos(conn, um)["fotos"]["estado"] == "depois" and _grupos(conn, outro)["fotos"]["estado"] == "depois"
    assert not itens(conn)
    manifesto = conn.execute("SELECT sha256 FROM fontes WHERE id = ?", (um,)).fetchone()[0]

    op = tarefas.operacao("importar_grupo_google")
    previa = op.prever(op.Params(fonte_id=um, grupo="fotos"), conn, None)
    op.Previa.model_validate(previa)
    assert previa["valido"] and len(previa["zips"]) == 2  # o misto já tem SHA-256, mas a parte das Fotos falta

    r = rodar(cfg, inst, caso, conn, "importar_grupo_google", fonte_id=um, grupo="fotos")
    assert r["estado"] == "importado" and r["zips"] == 2 and not r["divergentes"], r
    assert _grupos(conn, outro)["fotos"]["estado"] == "importado"
    assert contar(conn, "SELECT count(*) FROM audios WHERE app = 'google_fotos'") == 7
    assert contar(conn, "SELECT count(*) FROM fontes") == 2
    assert conn.execute("SELECT sha256 FROM fontes WHERE id = ?", (um,)).fetchone()[0] != manifesto
    assert contar(conn, "SELECT count(*) FROM auditoria WHERE acao = 'importar_grupo_google'") == 1

    destino = tmp_path / "ssd"
    destino.mkdir()
    previa = tarefas.operacao("mover_grupo")
    p = previa.prever(previa.Params(fonte_id=um, grupo="fotos", destino=str(destino)), conn, None)
    so_fotos = f"{s.PROTOCOLO}-2.zip"
    assert p["valido"] and [z["nome"] for z in p["zips"]] == [so_fotos], p  # o misto fica
    m = rodar(
        cfg, inst, caso, conn, "mover_grupo", fonte_id=um, grupo="fotos", destino=str(destino), apagar_origem=True
    )
    assert (m["zips"], m["apagados"]) == (1, 1) and (destino / so_fotos).is_file() and not (pasta / so_fotos).exists()
    assert contar(conn, "SELECT count(*) FROM fonte_arquivos WHERE zip_caminho = ?", str(pasta / so_fotos)) == 0
    assert _grupos(conn, outro)["fotos"]["indisponiveis"] == 0 and _grupos(conn, um)["fotos"]["pasta"] == str(destino)
    anexos = conn.execute(
        "SELECT x.id, x.sha256 FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE a.app = 'google_fotos'"
    ).fetchall()
    for a in anexos:  # todos continuam abrindo, na pasta nova ou na antiga
        with referencia(conn, a["id"]).abrir() as f:
            assert hashlib.sha256(f.read()).hexdigest().upper() == a["sha256"]
    with pytest.raises(ValueError, match="só os zips que têm apenas Fotos"):
        previa.prever(previa.Params(fonte_id=um, grupo="backup", destino=str(destino)), conn, None)


def test_nada_roda_sozinho_nas_fotos(cfg, conn, importado):
    from kinsight.midia import exibicao, selecionar
    from kinsight.processamento import ETAPAS_MIDIA, conversas_das_fontes, itens_da_etapa, situacao
    from kinsight.rostos.deteccao import fila

    do_google = "SELECT x.id FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE a.app = 'google_fotos'"
    todos = {r[0] for r in conn.execute(do_google)}
    live = {r[0] for r in conn.execute(do_google + " AND x.vinculo = 'live'")}
    escolhidos = [r[0] for r in conn.execute("SELECT id FROM audios WHERE app = 'google_fotos'")]
    conversa = conn.execute("SELECT conversa_id FROM audios WHERE app = 'google_fotos' LIMIT 1").fetchone()[0]

    def ids(**kw):
        return {x["id"] for x in selecionar(conn, **kw)} & todos

    assert not ids() and not exibicao.a_preparar(conn) and not {i.anexo_id for i in fila(conn)} & todos
    assert exibicao.a_preparar(conn, nuvem=True)  # a pedido (antes de um Caso portátil), entram
    for kw in ({"google_fotos": True}, {"itens": escolhidos}, {"conversas": [conversa]}):
        assert ids(**kw) == todos - live, kw
        assert {i.anexo_id for i in fila(conn, **kw)} & todos == todos - live, kw
    assert ids(anexos=list(live)) == live

    s = situacao(conn, cfg, por_fonte=False, ids=True)
    assert s["google_fotos"] == len(escolhidos) and not set(s["descricao"]["ids"]) & set(escolhidos)
    com = situacao(conn, cfg, por_fonte=False, ids=True, google_fotos=True)
    assert sum(com[e]["pendentes"] for e in ETAPAS_MIDIA) > sum(s[e]["pendentes"] for e in ETAPAS_MIDIA)
    assert not set(itens_da_etapa(conn, cfg, ["midia"])[0]) & set(escolhidos)
    # "Refazer tudo" numa fonte passa as conversas dela à análise: a do Google Fotos só vai se pedida
    fonte = conn.execute("SELECT fonte_id FROM audios WHERE app = 'google_fotos' LIMIT 1").fetchone()[0]
    assert conversa in conversas_das_fontes(conn, [fonte])
    assert conversa not in conversas_das_fontes(conn, [fonte], google_fotos=False)


def test_filtro_do_lugar_reconhecido(api, conn, importado):
    def total(**p) -> int:
        return api.get("/api/audios", params=p).json()["total"]

    def pronto() -> int | None:
        prontos = api.get("/api/audios/filtros-prontos").json()["filtros"]
        return next((x["n"] for x in prontos if x["id"] == "lugar-reconhecido"), None)

    def faceta(campo, **p) -> dict:
        r = api.get("/api/audios/facetas", params={"campos": campo, **p}).json()
        return {c["valor"]: c["n"] for c in r["campos"][campo]}

    todos = total()
    assert faceta("lugar_reconhecido") == {"Ponte Sintética": 1} and pronto() == 1
    assert total(com_lugar_reconhecido=True) == 1 and total(com_lugar_reconhecido=False) == todos - 1

    # Há nomes com vírgula, que separa os valores na URL: o valor da contagem volta como filtro sem se partir.
    conn.execute(
        "UPDATE audios SET detalhes = json_set(detalhes, '$.google_fotos.ponto_sugerido', json(?)) "
        "WHERE nome = 'IMG_0003.heic'",
        (json.dumps([{"nome": "Parque, Ala Norte", "pontuacao": 0.9}, {"nome": "Mirante", "pontuacao": 0.2}]),),
    )
    conn.commit()
    valores = faceta("lugar_reconhecido")
    assert valores == {"Parque%2C Ala Norte": 1, "Mirante": 1}
    assert total(lugar_reconhecido="Parque%2C Ala Norte") == 1
    assert total(lugar_reconhecido="Parque%2C Ala Norte,Mirante") == 1  # o mesmo item conta uma vez
    assert total(lugar_reconhecido="Parque") == 0
    assert faceta("com_lugar_reconhecido") == {"true": 1, "false": todos - 1}
    nao = {"f": {"lugar_reconhecido": "Parque%2C Ala Norte"}, "n": 1}
    assert total(combinado=json.dumps(nao)) == todos - 1


def test_relatorio_planilha_e_integridade(api, cfg, inst, caso, conn, importado):
    from pathlib import Path

    from docx import Document
    from openpyxl import load_workbook

    pasta = Path(rodar(cfg, inst, caso, conn, "relatorio")["pasta"])
    tabelas = Document(str(pasta / "relatorio.docx")).tables
    texto = "\n".join(c.text for t in tabelas for r in t.rows for c in r.cells)
    assert "pela data de envio ao Google" in texto and "Live Photo" in texto
    assert "1 mídia com um lugar reconhecido" in texto and "não a localização" in texto
    abas = load_workbook(pasta / "relatorio.xlsx")["Exclusões Google"].values
    assert any("Google Fotos" in linha for linha in abas)
    (g,) = [x for x in api.get("/api/stats/painel/custodia").json()["google"] if x["fotos"]]
    assert g["zips_fotos"] == 2


@pytest.mark.parametrize("onde", ["_juntar_parte", "_Gravacao.parte"])
def test_zip_com_dado_invalido_e_recusado_sem_derrubar_a_importacao(cfg, inst, caso, conn, tmp_path, monkeypatch, onde):
    """Nas duas passadas (a das fichas e a da gravação)."""

    def ruim(*a, **k):
        raise ValueError("posição negativa")

    alvo, nome = (fotos._Gravacao, "parte") if "." in onde else (fotos, onde)
    monkeypatch.setattr(alvo, nome, ruim)
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_fotos())
    d = importar(cfg, inst, caso, conn, tmp_path / "g")[s.EMAIL]["dados"]["fotos"]
    assert d["recusados"] and all("posição negativa" in x for x in d["recusados"]), d
