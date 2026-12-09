"""Retorno do Google (etapa 4): cartão da fonte e filtro de compartilhados pela API."""

from __future__ import annotations

from pathlib import Path

import pytest

from kinsight.casos import ler_config
from kinsight.export.relatorio import coleta
from kinsight.ingest.google import inventario
from kinsight.ingest.google.hashes_pdf import interpretar
from tests import google_sintetico as s
from tests.test_google_dados import importar


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


def test_cartao_filtro_e_previa(api, cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_drive() | s.internos_backup())
    previa = api.post(
        "/api/operacoes/previa", json={"operacao": "importar_google", "parametros": {"pasta": str(tmp_path / "g")}}
    )
    assert previa.status_code == 200, previa.text
    r = previa.json()
    assert r["drive"]["contas"] == 1 and r["backup"]["contas"] == 1
    fonte = importar(cfg, inst, caso, conn, tmp_path / "g")[s.EMAIL]["fonte_id"]

    g = next(f for f in api.get("/api/fontes").json() if f["id"] == fonte)["google"]
    assert g["drive"]["compartilhados"] >= 1 and g["backup"]["midias"] == 5 and not g["a_ler"]
    n = api.get("/api/meta").json()["arquivos_compartilhados"]
    assert n == g["drive"]["compartilhados"]
    assert api.get("/api/audios", params={"compartilhado": True}).json()["total"] == n
    assert "drive-compartilhados" in api.get("/api/audios/filtros-prontos").text


def test_relatorio_e_custodia(api, cfg, inst, caso, conn, tmp_path):
    s.gerar_dados(tmp_path / "g", s.internos_dados() | s.internos_drive() | s.internos_backup())
    importar(cfg, inst, caso, conn, tmp_path / "g")
    g = next(x for x in api.get("/api/stats/painel/custodia").json()["google"] if x["drive"])
    assert g["zips_backup"] == 2 and g["backup"]["md5_diferente"] == 2 and g["outros_recusados"] == []
    assert g["acoes_drive"] > 0

    d = coleta.coletar(conn, ler_config(conn), caso.slug)
    um = next(x for x in d.google if x["drive"])
    assert um["backup"]["midias"] == 5 and um["acessos"]["acoes_drive"] == g["acoes_drive"]
