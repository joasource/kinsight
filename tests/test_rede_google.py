"""Dados cadastrais do Google, etapa 4b: a camada ``google`` da Rede de vínculos (conta Google e aparelho Android dos
retornos, ligados entre si e a quem já está na rede). Dados sintéticos: o telefone de recuperação das duas contas é o
do titular do UFDR sintético, o IMEI A consultado nos ofícios é o do aparelho extraído e chega ao aparelho da conta
fulano; o aparelho de dois chips (IMEIs B e C) não chega a conta nem a UFDR."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from kinsight import rede as rd
from kinsight.db import now_iso
from kinsight.export import grafo_graphml
from kinsight.export.portatil.rede import _limitar
from kinsight.ingest.google import inventario
from kinsight.ingest.google.hashes_pdf import interpretar_carta
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr
from kinsight.query import Filtros
from kinsight.rede import ia as ri
from kinsight.rede import saidas as rs
from kinsight.rede.i2 import linhas_i2
from tests.google_sintetico import (
    CAD_ANDROID,
    CAD_ANDROID_DUPLO,
    CAD_EMAIL,
    CAD_GAIA,
    CAD_GAIA_REDUZIDA,
    CAD_REDUZIDA,
    IMEI_A,
    gerar_oficios,
)
from tests.test_google_cruzamentos import TEL, UFDR, _fonte_google, _pasta, _ufdr, rodar
from tests.ufdr_sintetico import TITULAR as TEL_TITULAR
from tests.ufdr_sintetico import gerar_ufdr

TZ = "America/Sao_Paulo"
FULANO, CICLANO, APARELHO = f"gc:{CAD_GAIA}", f"gc:{CAD_GAIA_REDUZIDA}", f"ad:{CAD_ANDROID}"
TITULAR = f"t:{TEL}"


@pytest.fixture(autouse=True)
def carta_de_texto(monkeypatch):
    """A carta sintética é o próprio texto do ``pdftotext -raw``: o pdftotext fica de fora."""
    monkeypatch.setattr(inventario, "ler_carta", lambda c: interpretar_carta(Path(c).read_text(encoding="utf-8")))


@pytest.fixture
def cruzado(cfg, inst, caso, conn, tmp_path):
    """UFDR do titular (IMEI A) + os três ofícios, com a conta reduzida recuperada pelo telefone do titular e pelo
    e-mail da outra conta."""
    ufdr = _ufdr(conn, tmp_path)
    gerar_oficios(tmp_path / "oficios", recuperacao_cruzada=True)
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "oficios"))
    return {"ufdr": ufdr, "fulano": _fonte_google(conn, CAD_EMAIL), "ciclano": _fonte_google(conn, CAD_REDUZIDA)}


def _google(g: dict) -> tuple[dict[str, dict], dict[tuple[str, str], list[str]]]:
    """Os nós do Google e, por par de nós, os textos dos motivos da ligação."""
    nos = {n["id"]: n for n in g["nos"] if n["tipo"] in rd.TIPOS_GOOGLE}
    arestas = {
        (e["source"], e["target"]): [m["texto"] for m in e["google"]] for e in g["arestas"] if e["camada"] == "google"
    }
    return nos, arestas


def test_contas_e_aparelho_ligados_ao_titular(cruzado, conn):
    nos, arestas = _google(rd.rede(conn, TZ))
    # o aparelho de dois chips não chega a conta nem a UFDR: ilha só de Google, fica fora (está em Retornos)
    assert set(nos) == {FULANO, CICLANO, APARELHO} and f"ad:{CAD_ANDROID_DUPLO}" not in nos
    assert arestas == {
        (APARELHO, FULANO): [
            f"IMEI {IMEI_A} consultado no ofício {_pasta('imei')} (sem registros), aparelho da conta Google "
            f"{CAD_EMAIL}",
            f"IMEI {IMEI_A} consultado no ofício {_pasta('repetido')} (sem registros), aparelho da conta Google "
            f"{CAD_EMAIL}",
            f"aparelho (Android ID {CAD_ANDROID}) no retorno da conta Google {CAD_EMAIL}",
        ],
        (APARELHO, TITULAR): [f"IMEI {IMEI_A} é do aparelho extraído em {UFDR} (Modelo Sintético)"],
        (FULANO, CICLANO): [f"e-mail de recuperação da conta Google {CAD_REDUZIDA} é a conta Google {CAD_EMAIL}"],
        (FULANO, TITULAR): [f"telefone de recuperação da conta Google {CAD_EMAIL}"],
        (CICLANO, TITULAR): [f"telefone de recuperação da conta Google {CAD_REDUZIDA}"],
    }
    assert {k: v for k, v in nos[FULANO].items() if k in ("tipo", "label", "email", "id_google", "fontes")} == {
        "tipo": "conta_google",
        "label": CAD_EMAIL,
        "email": CAD_EMAIL,
        "id_google": CAD_GAIA,
        "fontes": [cruzado["fulano"]],
    }
    ap = nos[APARELHO]
    assert ap["label"] == f"Android …{CAD_ANDROID[-4:]}" and ap["android_id"] == CAD_ANDROID
    assert ap["imeis"] == [IMEI_A] and ap["oficios"] == [_pasta("imei"), _pasta("repetido")]
    assert ap["fontes"] == [cruzado["fulano"]] and not ap["titular"]
    # sem itens de prova: cada ligação conta os motivos
    g = rd.rede(conn, TZ)
    e = next(x for x in g["arestas"] if x["camada"] == "google" and {x["source"], x["target"]} == {APARELHO, TITULAR})
    assert e["n"] == 1 and e["origem"] == "observado" and e["google"][0]["fonte_id"] == cruzado["ufdr"]
    assert all("google" not in x for x in g["arestas"] if x["camada"] != "google")
    assert rd.itens_do_vinculo(conn, TZ, None, APARELHO, TITULAR, "google") == {"total": 0, "itens": []}


def test_deterministico(cruzado, conn):
    a = rd._calcular_saida(rd._construir(conn, TZ, None, 3), 3)
    b = rd._calcular_saida(rd._construir(conn, TZ, None, 3), 3)
    assert json.dumps(a, sort_keys=False) == json.dumps(b, sort_keys=False)


def test_metricas_das_pessoas_nao_mudam_com_o_google(cfg, inst, caso, conn, tmp_path):
    """Comunidade, intermediação e estabilidade só olham as conversas: a conta e o aparelho do Google (soltos naquele
    grafo) não podem mudar a escala de ninguém."""
    _ufdr(conn, tmp_path)
    campos = ("grau", "itens", "ligacoes", "intermediacao", "comunidade", "estabilidade")
    antes = {n["id"]: {k: n[k] for k in campos} for n in rd.rede(conn, TZ)["nos"]}
    assert any(v["intermediacao"] for v in antes.values())  # senão o teste não mede nada
    gerar_oficios(tmp_path / "oficios", recuperacao_cruzada=True)
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "oficios"))
    g = rd.rede(conn, TZ)
    assert {n["id"] for n in g["nos"] if n["tipo"] in rd.TIPOS_GOOGLE}
    depois = {n["id"]: {k: n[k] for k in campos} for n in g["nos"] if n["tipo"] not in rd.TIPOS_GOOGLE}
    assert depois == antes
    assert (
        g["comunidades"]
        == rd.refazer({**g, "arestas": [e for e in g["arestas"] if e["camada"] != "google"]})["comunidades"]
    )


def test_filtro_de_fontes_e_fonte_fora(cruzado, conn):
    # só o UFDR: as contas ficam fora; o aparelho vem da consulta por IMEI (ofício, não fonte) e fica pelo IMEI
    nos, arestas = _google(rd.rede(conn, TZ, Filtros(fontes=[cruzado["ufdr"]])))
    assert set(nos) == {APARELHO} and set(arestas) == {(APARELHO, TITULAR)}
    # só a fonte Google: sem conversa, nada na rede a que se ligar
    assert _google(rd.rede(conn, TZ, Filtros(fontes=[cruzado["fulano"]])))[0] == {}
    # as duas contas fora do caso: idem ao filtro
    conn.execute("UPDATE fontes SET fora_em = ? WHERE tipo = 'google_telematico'", (now_iso(),))
    conn.commit()
    nos, arestas = _google(rd.rede(conn, TZ))
    assert set(nos) == {APARELHO} and set(arestas) == {(APARELHO, TITULAR)}
    # o UFDR fora: o titular sai da rede e o Google junto (só ilhas)
    conn.execute("UPDATE fontes SET fora_em = ? WHERE id = ?", (now_iso(), cruzado["ufdr"]))
    conn.commit()
    assert _google(rd.rede(conn, TZ))[0] == {}


def test_pessoa_confirmada_pelo_email_e_aparelho_juntado(cruzado, conn):
    agora = now_iso()
    eid = conn.execute(
        "INSERT INTO entidades(tipo, nome, origem, estado, criado_em, atualizado_em) "
        "VALUES ('pessoa', 'Beltrano', 'analista', 'ativa', ?, ?)",
        (agora, agora),
    ).lastrowid
    for tipo, valor in (("telefone", re.sub(r"\D", "", TEL_TITULAR)), ("email", "beltrano@exemplo.net")):
        conn.execute(
            "INSERT INTO entidade_ids(entidade_id, tipo, valor, valor_norm, origem, estado) "
            "VALUES (?, ?, ?, ?, 'analista', 'confirmado')",
            (eid, tipo, valor, valor),
        )
    conn.commit()
    _, arestas = _google(rd.rede(conn, TZ))
    pessoa = f"e:{eid}"
    assert arestas[(pessoa, FULANO)] == [
        f"e-mail de recuperação da conta Google {CAD_EMAIL}, e-mail confirmado de Beltrano",
        f"telefone de recuperação da conta Google {CAD_EMAIL}",
    ]
    assert (APARELHO, pessoa) in arestas  # o IMEI chega ao titular, que agora é a pessoa confirmada


def test_imei_com_as_contas_do_aparelho_juntadas_ou_separadas(cruzado, conn):
    """Aparelho com dois chips (o segundo nas ligações): juntadas as contas, o IMEI liga ao titular do aparelho;
    separadas, não há um titular só e o IMEI não liga a ninguém (a conta continua pelo telefone de recuperação)."""
    conn.execute("UPDATE contas SET numero = 'tel:5527922222222' WHERE id = 3")
    conn.commit()
    assert rd.aparelhos_separaveis(conn) == [cruzado["ufdr"]]
    nos, arestas = _google(rd.rede(conn, TZ, juntar=[cruzado["ufdr"]]))
    juntado = f"a:{cruzado['ufdr']}"
    assert (juntado, APARELHO) in arestas and (juntado, FULANO) in arestas
    nos, arestas = _google(rd.rede(conn, TZ))
    assert not [p for p in arestas if APARELHO in p and FULANO not in p]
    assert (FULANO, TITULAR) in arestas and APARELHO in nos  # pela conta, que toca o titular


def test_titular_das_conversas_do_proprio_retorno(conn, tmp_path):
    """Retorno telemático com as conversas do WhatsApp do titular (backup): a conta liga ao titular delas, sem
    juntar."""
    par = {"email": "dono@exemplo.com", "gaia": "999", "modalidade": "telematica"}
    fid = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, parametros, importado_em) "
        "VALUES ('google_telematico', 'g', ?, ?, ?)",
        (str(tmp_path), json.dumps(par), now_iso()),
    ).lastrowid
    ingerir_ufdr(
        conn, gerar_ufdr(tmp_path / "u"), fonte_id=fid, pasta_midia=tmp_path / "m", timezone=TZ, gap_sessao_min=60
    )
    conn.commit()
    nos, arestas = _google(rd.rede(conn, TZ))
    assert set(nos) == {"gc:999"} and nos["gc:999"]["label"] == "dono@exemplo.com"
    assert arestas == {("gc:999", TITULAR): ["titular das conversas do retorno da conta Google dono@exemplo.com"]}


def test_desligada_por_padrao_e_fora_de_comunidade_caminho_e_ia(cruzado, conn):
    assert "google" in rd.CAMADAS and "google" not in rs.CAMADAS_PADRAO
    assert "google" not in rd.CAMADAS_COMUNIDADE + rd.CAMADAS_CAMINHO and "google" not in rd.CAMADAS_IA
    g = rd.rede(conn, TZ)
    padrao = rs.recortar(g)
    assert not [n for n in padrao["nos"] if n["tipo"] in rd.TIPOS_GOOGLE]
    ligada = rs.recortar(g, [*rs.CAMADAS_PADRAO, "google"])
    assert {n["id"] for n in ligada["nos"] if n["tipo"] in rd.TIPOS_GOOGLE} == {FULANO, CICLANO, APARELHO}
    assert all(n["comunidade"] is None and n["intermediacao"] == 0 for n in g["nos"] if n["tipo"] in rd.TIPOS_GOOGLE)
    # o caminho nunca passa pela conta nem pelo aparelho, nem pedindo a camada
    c = rd.caminhos(conn, TZ, None, APARELHO, TITULAR, ["google", "direta"])
    assert c["caminhos"] == []
    r = rd._montar(conn, TZ, None, 3)
    for no in (FULANO, APARELHO):
        with pytest.raises(ri.SemMaterial):
            ri.material_papel(conn, r, no)


def test_saidas_figura_planilhas_i2_e_relatorio(cruzado, conn):
    g = rs.recortar(rd.rede(conn, TZ), [*rs.CAMADAS_PADRAO, "google"])
    png, info = rs.figura_png(g)
    assert png[:4] == b"\x89PNG" and info["rotulados"] >= 3
    rotulo = {n["id"]: n["label"] for n in g["nos"]}
    linha = next(
        x
        for x in rs._linhas_csv(g, rotulo)
        if x["camada"] == "Conta e aparelho do Google" and x["no_a"] == APARELHO and x["no_b"] == TITULAR
    )
    assert linha["detalhe"] == f"IMEI {IMEI_A} é do aparelho extraído em {UFDR} (Modelo Sintético)"
    tipos = {x["E1_Tipo"] for x in linhas_i2(g)} | {x["E2_Tipo"] for x in linhas_i2(g) if "E2_Tipo" in x}
    assert {"Conta Google", "Aparelho Android (Google)"} <= tipos
    xml = grafo_graphml(g).decode()
    assert CAD_EMAIL in xml and IMEI_A in xml and "consultado no ofício" not in xml  # os motivos ficam no CSV


def test_portatil_nao_leva_a_camada(cruzado, conn):
    g = rd.rede(conn, TZ)
    tudo = SimpleNamespace(tem=lambda _camada: True)
    p = _limitar(g, tudo, parcial=False)
    assert not [e for e in p["arestas"] if e["camada"] == "google"]
    assert not [n for n in p["nos"] if n["tipo"] in rd.TIPOS_GOOGLE]


def test_api_rede_e_caminho(api, cruzado, conn):
    r = api.get("/api/rede")
    assert r.status_code == 200, r.text  # contrato estrito: campos novos no modelo
    g = r.json()
    assert {n["id"] for n in g["nos"] if n["tipo"] in rd.TIPOS_GOOGLE} == {FULANO, CICLANO, APARELHO}
    c = api.get("/api/rede/caminho", params={"a": FULANO, "b": TITULAR, "camadas": "google,direta"})
    assert c.status_code == 200, c.text
    assert c.json()["caminhos"] == []
    v = api.get("/api/rede/vinculo", params={"a": APARELHO, "b": TITULAR, "camada": "google"})
    assert v.status_code == 200 and v.json() == {"total": 0, "itens": []}
