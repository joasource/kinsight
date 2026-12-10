"""Certidão de recebimento do retorno de dados cadastrais do Google (etapa 3): o texto (contagens, singular e plural,
divergência, campos ausentes, fuso), a rota com auditoria e a seção do relatório (DOCX, anexo técnico e planilha)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook

from kinsight import tarefas
from kinsight.export import google_cadastral as gc
from tests.google_sintetico import (
    APARELHO,
    CAD_ANDROID_DUPLO,
    CAD_EMAIL,
    CAD_REDUZIDA,
    CAD_SEM_CONTA,
    IMEI_B,
    IMEI_SEM,
    gerar_oficios,
)
from tests.test_google_cadastral import carta_de_texto, rodar  # noqa: F401  (a fixture vale aqui também)

HOJE = date(2026, 12, 26)
CASOS = json.loads((Path(__file__).parents[1] / "web/src/lib/certidao.casos.json").read_text(encoding="utf-8"))


@pytest.fixture
def importar(cfg, inst, caso, conn, tmp_path):
    def _importar(**kw) -> dict[str, int]:
        gerar_oficios(tmp_path, **kw)
        rodar(cfg, inst, caso, conn, pasta=str(tmp_path))
        return {r["ref_interna"]: r["id"] for r in conn.execute("SELECT id, ref_interna FROM retornos_google")}

    return _importar


def _texto(conn, **kw) -> str:
    return gc.gerar(conn, caso="Caso sintético", hoje=HOJE, **kw).texto()


# ─── números e datas ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("n", "fem", "esperado"),
    [
        (0, False, "zero"),
        (1, False, "um"),
        (1, True, "uma"),
        (2, True, "duas"),
        (12, True, "doze"),
        (21, True, "vinte e uma"),
        (100, False, "cem"),
        (101, False, "cento e um"),
        (200, True, "duzentas"),
        (342, True, "trezentas e quarenta e duas"),
        (1000, False, "mil"),
        (1001, False, "mil e um"),
        (1200, False, "mil e duzentos"),
        (1234, False, "mil duzentos e trinta e quatro"),
        (2034, True, "duas mil e trinta e quatro"),
        (1_000_001, False, "um milhão e um"),
        (2_200_000, False, "dois milhões e duzentos mil"),
    ],
)
def test_extenso(n, fem, esperado):
    assert gc.extenso(n, fem) == esperado


def test_contagem_e_data_por_extenso():
    assert gc.cont(1, "conta", "contas", True) == "1 (uma) conta"
    assert gc.cont(1532, "arquivo", "arquivos") == "1.532 (mil quinhentos e trinta e dois) arquivos"
    assert gc.data_extenso(date(2026, 3, 9)) == "09 de março de 2026"
    assert gc.lista_e(["a", "b", "c"]) == "a, b e c"


@pytest.mark.parametrize("caso_", CASOS, ids=lambda c: c["linha"][:40] or "vazia")
def test_estilo_da_linha_igual_ao_da_interface(caso_):
    e = gc.estilo_da_linha(caso_["linha"])
    assert (e["estilo"], e["recuo"], e["negrito"]) == (caso_["estilo"], caso_["recuo"], caso_["negrito"])


# ─── texto ───────────────────────────────────────────────────────────────────


def test_certidao_de_todos_os_oficios(conn, importar):
    importar()
    t = _texto(conn)
    assert t.startswith(
        gc.TITULO + "\n\nProcedimento: [PROCEDIMENTO]\nReferência citada pelo Google: Autos n. 000/2026"
    )
    assert "que em 25/12/2026 foram recebidos, por meio da plataforma LERS" in t  # padrão: a data da carta
    assert "aos seguintes ofícios:\n\n  1. Ofício OF-001-2026 — Ref. Interna Google 100000001 — consulta por IMEI" in t
    assert "  3. Ofício OF-003-2026 — Ref. Interna Google 100000003 — consulta por IMEI — carta de 25/12/2026." in t
    assert "dos 9 (nove) arquivos produzidos foi calculado e comparado com os informados" in t
    assert "de cada carta, sendo todos coincidentes (relação no Anexo I);" in t
    # contas: só as do cadastro, com o que há de cada uma; a reduzida sem recuperação nem nome
    assert "dados cadastrais de 2 (duas) contas Google (datas em UTC):" in t
    reduzida = next(x for x in t.splitlines() if x.startswith(f"  - {CAD_REDUZIDA}"))
    assert "recuperação" not in reduzida and "em nome de" not in reduzida
    assert "conta excluída em 14/10/2025" in reduzida and "último acesso em 01/10/2025 08:00" in reduzida
    assert "SMS de recuperação +5527900000001;" in t  # sem o "[BR]" do Google
    # aparelhos: Android IDs distintos (o dual SIM conta uma vez), a partir dos IMEIs e da conta
    assert "os pedidos alcançaram 2 (dois) aparelhos Android (por Android ID), a partir de 3 (três) IMEIs e " in t
    assert "1 (uma) conta, todos com a indicação do Google de inexistência de registros" in t
    assert f"  - Android ID {CAD_ANDROID_DUPLO}: IMEI {IMEI_B} e IMEI " in t
    # sem registro: o IMEI pedido em dois ofícios conta uma vez, mas aparece nos dois no Anexo II
    assert "para 3 (três) identificadores (2 IMEIs e 1 conta), relacionados no Anexo II;" in t
    anexo = t.split("ANEXO II")[1]
    assert anexo.count(IMEI_SEM) == 2 and f"conta {CAD_SEM_CONTA}" in anexo
    assert "f) PRESERVAÇÃO: " in t and "no caso “Caso sintético” da ferramenta kinsight (versão " in t
    assert "[Cidade], 26 de dezembro de 2026.\n\n[NOME]\n[CARGO] — Matrícula [Nº]\n[LOTAÇÃO]" in t
    # Anexo I: um hash por zip interno, a custódia da carta, do anexo e do externo
    assert t.count(" — confere") == 9 and "Arquivos de custódia (SHA-256)" in t


def test_oficio_so_de_imei_nao_fala_de_conta_e_reordena_as_alineas(conn, importar):
    ids = importar()
    t = _texto(conn, ids=[ids["100000001"]])
    assert "ao seguinte ofício:" in t and "CONTAS" not in t
    # o IMEI A chega ao aparelho da conta do ofício 2, mas o cadastro dela não veio neste ofício
    assert "dados cadastrais de" not in t
    assert (
        "c) APARELHOS: os pedidos alcançaram 2 (dois) aparelhos Android (por Android ID), a partir de 3 (três) IMEIs,"
        in t
    )
    assert "d) SEM REGISTRO: " in t and "para 2 (dois) IMEIs, relacionados no Anexo II;" in t
    assert "e) PRESERVAÇÃO" in t and "\nf) " not in t
    assert "da carta, sendo todos coincidentes" in t


def test_um_arquivo_no_singular(conn, importar):
    ids = importar()
    t = _texto(conn, ids=[ids["100000003"]])
    assert "do 1 (um) arquivo produzido foi calculado e comparado com o informado pela Google LLC" in t
    assert "da carta, sendo coincidente (relação no Anexo I)" in t
    assert "o pedido alcançou 1 (um) aparelho Android (por Android ID), a partir de 1 (um) IMEI, com a indicação" in t
    assert "para 1 (um) IMEI, relacionado no Anexo II;" in t


def test_divergencia_e_oficio_sem_carta(conn, importar):
    nome = f"{IMEI_B}.{CAD_ANDROID_DUPLO}.{APARELHO}_001.zip"
    importar(errados={nome}, sem_carta="repetido")
    t = _texto(conn)
    assert (
        "com o seguinte resultado: 7 (sete) coincidentes; divergência em 1 (um) arquivo "
        f"({nome}); 1 (um) arquivo sem o valor de hash na carta (relação no Anexo I);"
    ) in t
    assert " — DIVERGE da carta\n    na carta:\n    " in t and " — sem valor na carta" in t
    assert "— sem carta na pasta." in t


def test_periodo_no_fuso_escolhido(conn, importar):
    ids = importar()
    utc = _texto(conn, ids=[ids["100000003"]])
    assert "o período de 01/01/2021 03:00:00 a 01/01/2026 02:59:59 (UTC)" in utc
    br = _texto(conn, ids=[ids["100000003"]], fuso="America/Sao_Paulo")
    assert "o período de 01/01/2021 a 31/12/2025 (horário de Brasília)" in br
    varios = _texto(conn, fuso="America/Sao_Paulo")
    assert "os seguintes períodos (horário de Brasília):\n  - Ofício OF-001-2026: de 01/06/2019 a 31/12/2025;" in varios
    assert "(datas em horário de Brasília)" in varios and "06/08/2025 06:00" in varios  # 09:00 UTC


def test_quem_certifica_recebimento_e_meio(conn, importar):
    importar()
    t = _texto(
        conn,
        recebimento=date(2026, 12, 27),
        meio="mensagem eletrônica",
        certificante={"nome": "Analista Sintético", "cargo": "Analista", "matricula": "123", "cidade": "Vitória"},
        procedimento="PIC 000/2026",
    )
    assert "Procedimento: PIC 000/2026" in t
    assert "que em 27/12/2026 foram recebidos, por meio da mensagem eletrônica" in t
    assert "Vitória, 26 de dezembro de 2026.\n\nAnalista Sintético\nAnalista — Matrícula 123\n[LOTAÇÃO]" in t


def test_oficio_inexistente_e_caso_sem_retorno(conn, importar):
    with pytest.raises(KeyError):
        gc.gerar(conn, caso="x")
    importar()
    with pytest.raises(KeyError):
        gc.gerar(conn, caso="x", ids=[999])


# ─── rota ────────────────────────────────────────────────────────────────────


def test_rota_da_certidao_audita(api, conn, importar):
    ids = importar()
    r = api.post(
        "/api/google/retornos/certidao",
        json={"retornos": [ids["100000002"]], "fuso": "America/Sao_Paulo", "certificante": {"nome": "Fulana"}},
    )
    assert r.status_code == 200, r.text
    d = r.json()
    rotulo = "OF-002-2026 - Google 100000002"
    assert d["oficios"] == [{"id": ids["100000002"], "ref_interna": "100000002", "rotulo": rotulo}]
    assert d["fuso"] == "horário de Brasília" and "\nFulana\n" in d["texto"]
    a = conn.execute("SELECT * FROM auditoria WHERE acao = 'certidao_google'").fetchall()
    assert len(a) == 1 and a[0]["alvo"] == "100000002" and json.loads(a[0]["detalhes"])["fuso"] == "America/Sao_Paulo"

    assert api.post("/api/google/retornos/certidao", json={"retornos": [999]}).status_code == 404
    assert api.post("/api/google/retornos/certidao", json={"fuso": "Lua/Base"}).status_code == 422


# ─── relatório ───────────────────────────────────────────────────────────────


def _relatorio(cfg, inst, caso, conn, params: dict) -> Path:
    t = tarefas.criar(inst, caso, conn, "relatorio", params, usuario="teste", origem="cli")
    t = tarefas.executar(cfg, t["id"])
    assert t["estado"] == "concluida", t
    return Path(t["resultado"]["pasta"])


def _paragrafos(caminho: Path) -> str:
    return "\n".join(p.text for p in Document(str(caminho)).paragraphs)


@pytest.mark.parametrize("so_marcadores", [False, True])
def test_secao_no_relatorio_anexo_tecnico_e_planilha(cfg, inst, caso, conn, importar, so_marcadores):
    importar()
    params: dict = {}
    if so_marcadores:
        conn.execute("INSERT INTO marcadores(nome, cor) VALUES ('vazio', '#ff0000')")
        conn.commit()
        params = {"marcadores": ["vazio"], "so_marcadores": True}
    pasta = _relatorio(cfg, inst, caso, conn, params)
    principal = _paragrafos(pasta / "relatorio.docx")
    assert "Dados cadastrais fornecidos pelo Google" in principal
    assert "Em 25/12/2026 foram recebidos, por meio da plataforma LERS" in principal and "Certifico" not in principal
    assert "(relação no anexo técnico, “Dados cadastrais do Google”)" in principal
    assert "relacionados no anexo técnico, “Dados cadastrais do Google”" in principal
    assert "(UTC)" in principal and "[NOME]" not in principal
    # o cadastro não se repete no quadro de conta do Material examinado (a fonte continua na lista das fontes)
    doc = Document(str(pasta / "relatorio.docx"))
    quadros = "\n".join(c.text for t in doc.tables for ln in t.rows for c in ln.cells)
    assert "Conta Google" not in quadros and f"Google — {CAD_EMAIL}" in quadros
    tecnico = _paragrafos(pasta / "anexo-tecnico.docx")
    assert "Dados cadastrais do Google" in tecnico and tecnico.count(" — confere") == 9
    assert "Identificadores pedidos sem registro" in tecnico
    linhas = list(load_workbook(pasta / "relatorio.xlsx")["Dados cadastrais Google"].values)
    assert "inicio_utc" in linhas[0] and len(linhas) == 14  # cabeçalho + 13 consultas
    assert any(x[linhas[0].index("conferencia")] == "confere" for x in linhas[1:])
