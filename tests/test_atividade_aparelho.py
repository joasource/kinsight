"""Atividade do aparelho (v47): leitura dos modelos do UFDR, consulta e API. Só dados sintéticos."""

from __future__ import annotations

from pathlib import Path
from zoneinfo import ZoneInfo

from kinsight import atividade_aparelho as aa
from kinsight.db import now_iso
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr
from kinsight.ingest.ufdr_ingestao.atividade import importar_de_ufdr, linha_do_modelo
from tests.ufdr_sintetico import gerar_ufdr_atividade

SP = ZoneInfo("America/Sao_Paulo")


def _importar(conn, tmp_path: Path) -> tuple[int, Path]:
    ufdr = gerar_ufdr_atividade(tmp_path / "u")
    fid = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (str(ufdr), now_iso())
    ).lastrowid
    ingerir_ufdr(conn, ufdr, fonte_id=fid, pasta_midia=tmp_path / "m", timezone="America/Sao_Paulo", gap_sessao_min=60)
    return fid, ufdr


def test_modelo_sem_tipo_conhecido_nao_vira_linha():
    assert linha_do_modelo({"_tipo": "Chat"}) is None


def test_importacao_grava_atividade_sem_criar_item(conn, tmp_path):
    fid, _ = _importar(conn, tmp_path)
    por_tipo = dict(conn.execute("SELECT tipo, count(*) FROM atividade_aparelho WHERE fonte_id = ? GROUP BY 1", (fid,)))
    # o desligamento repetido (PoweringEvent + DeviceEvent) é um só; o desbloqueio vira "evento"
    assert por_tipo == {"energia": 2, "app": 5, "notificacao": 1, "conexao": 1, "evento": 1, "rede": 2, "wifi": 1}
    assert conn.execute("SELECT count(*) FROM audios WHERE fonte_id = ?", (fid,)).fetchone()[0] == 0
    energia = conn.execute("SELECT acao FROM atividade_aparelho WHERE tipo = 'energia' ORDER BY ts_epoch").fetchall()
    assert [r[0] for r in energia] == ["desligou", "ligou"]
    n = conn.execute("SELECT * FROM atividade_aparelho WHERE tipo = 'notificacao'").fetchone()
    assert n["app"] == "com.exemplo.chat"
    rede = conn.execute("SELECT * FROM atividade_aparelho WHERE rede = 'Movel'").fetchone()
    assert (rede["bytes_rx"], rede["bytes_tx"], rede["modo"]) == (50, 5, "Background")
    assert rede["fim_epoch"] - rede["ts_epoch"] == 7200


def test_reimportar_nao_duplica_e_complemento_troca(conn, tmp_path):
    fid, ufdr = _importar(conn, tmp_path)
    antes = conn.execute("SELECT count(*) FROM atividade_aparelho").fetchone()[0]
    ingerir_ufdr(conn, ufdr, fonte_id=fid, pasta_midia=tmp_path / "m", timezone="America/Sao_Paulo", gap_sessao_min=60)
    assert conn.execute("SELECT count(*) FROM atividade_aparelho").fetchone()[0] == antes
    assert sum(importar_de_ufdr(conn, str(ufdr), fid).values()) == antes
    assert conn.execute("SELECT count(*) FROM atividade_aparelho").fetchone()[0] == antes
    fontes = aa.fontes_com_atividade(conn)
    assert fontes[0]["n"] == antes and fontes[0]["lido_em"]


def test_remover_fonte_leva_a_atividade(conn, tmp_path):
    fid, _ = _importar(conn, tmp_path)
    conn.execute("DELETE FROM fontes WHERE id = ?", (fid,))
    assert conn.execute("SELECT count(*) FROM atividade_aparelho").fetchone()[0] == 0


def test_consultas(conn, tmp_path):
    fid, _ = _importar(conn, tmp_path)
    r = aa.resumo(conn, SP)
    assert (r["aberturas"], r["energia"], r["janelas_rede"], r["redes_wifi"]) == (5, 2, 2, 1)
    assert (r["inicio"], r["fim"], r["ultimo_desligamento"]) == ("2024-05-06", "2024-05-07", "2024-05-06")
    # 10h UTC = 07h em São Paulo; 23h UTC = 20h; 2024-05-06 foi segunda
    grade = aa.mapa(conn, SP)
    assert grade[0][7] == 3 and grade[0][20] == 1 and grade[1][20] == 1 and sum(map(sum, grade)) == 5
    lista = aa.apps(conn, SP)
    assert lista[0] == {"app": "com.exemplo.chat", "aberturas": 4, "bytes_rx": 1000, "bytes_tx": 200}
    assert [x["app"] for x in lista] == ["com.exemplo.chat", "com.exemplo.mapa"]
    assert [(x["rede"], x["roaming"]) for x in aa.rede(conn, SP)] == [("RedeCasa", False), ("Movel", True)]
    lac = aa.lacunas(conn, SP)
    assert lac[0]["horas"] > 20 and lac[0]["janelas_rede"] == 0
    assert not any(g["apos_desligamento"] for g in lac)  # 12h→14h é curta; só aparece com limite menor
    curta = aa.lacunas(conn, SP, minimo_h=2)
    assert [g for g in curta if g["apos_desligamento"]] == [
        {
            "inicio": "2024-05-06 09:00:00",
            "fim": "2024-05-06 11:00:00",
            "horas": 2.0,
            "apos_desligamento": True,
            "janelas_rede": 0,
        }
    ]
    assert aa.lacunas(conn, SP, minimo_h=48) == []
    assert aa.painel(conn, SP, fonte=fid)["redes_wifi"] == [{"rede": "RedeCasa", "seguranca": "WPA_PSK"}]


def test_linha_do_tempo_filtros_e_fonte_fora(conn, tmp_path):
    fid, _ = _importar(conn, tmp_path)
    tudo = aa.listar(conn, SP)
    assert (
        tudo["total"] == 10 and tudo["eventos"][0]["dia"] == "2024-05-07" and tudo["eventos"][0]["hora"] == "20:30:00"
    )
    assert {g["grupo"]: g["n"] for g in tudo["grupos"]} == {
        "energia": 2,
        "app": 5,
        "notificacao": 1,
        "conexao": 1,
        "evento": 1,
    }
    assert aa.listar(conn, SP, grupo="energia")["total"] == 2
    assert aa.listar(conn, SP, app="com.exemplo.mapa")["total"] == 1
    assert aa.listar(conn, SP, q="Fone")["total"] == 1
    assert aa.listar(conn, SP, de="2024-05-07")["total"] == 1
    assert aa.listar(conn, SP, q="100%")["total"] == 0  # % e _ não são curingas
    conn.execute("UPDATE fontes SET fora_em = ? WHERE id = ?", (now_iso(), fid))
    assert aa.listar(conn, SP)["total"] == 0 and aa.resumo(conn, SP)["aberturas"] == 0


def test_api(api, conn, tmp_path):
    _importar(conn, tmp_path)
    p = api.get("/api/atividade-aparelho").json()
    assert p["resumo"]["aberturas"] == 5 and p["fontes"][0]["n"] == 13 and len(p["mapa"]) == 7
    e = api.get("/api/atividade-aparelho/eventos", params={"grupo": "app", "limite": 2}).json()
    assert e["total"] == 5 and len(e["eventos"]) == 2 and e["pagina"] == 0
    assert api.get("/api/atividade-aparelho", params={"de": "2024-05-07"}).json()["resumo"]["aberturas"] == 1
    assert api.get("/api/atividade-aparelho", params={"de": "ontem"}).status_code == 422


def test_lacunas_por_aparelho(conn, tmp_path):
    fid, _ = _importar(conn, tmp_path)
    outra = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', 'outra-sintetica', 'x')"
    ).lastrowid
    colunas = [r[1] for r in conn.execute("PRAGMA table_info(atividade_aparelho)") if r[1] not in ("id", "fonte_id")]
    conn.execute(
        f"INSERT INTO atividade_aparelho(fonte_id, {', '.join(colunas)}) "
        f"SELECT ?, {', '.join(colunas)} FROM atividade_aparelho WHERE fonte_id = ?",
        (outra, fid),
    )
    so_uma = aa.lacunas(conn, SP, fonte=fid)
    juntas = aa.lacunas(conn, SP)
    assert {g["fonte_id"] for g in juntas} == {fid, outra}
    assert [g["horas"] for g in juntas if g["fonte_id"] == fid] == [g["horas"] for g in so_uma]


def test_data_que_nao_existe_e_recusada(api):
    for rota in ("/api/atividade-aparelho", "/api/atividade", "/api/fotos-acervo", "/api/calendario/eventos"):
        assert api.get(rota, params={"de": "2024-02-31"}).status_code == 422, rota
