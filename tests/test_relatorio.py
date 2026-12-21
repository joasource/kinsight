"""Relatório (Etapa 3d): DOCX, XLSX, cópia dos áudios, SHA256SUMS e manifesto (dados sintéticos)."""

from __future__ import annotations

import json

import pytest
from docx import Document
from openpyxl import load_workbook

from kinsight import sintese as st
from kinsight.casos import ler_config
from kinsight.config import Embeddings
from kinsight.entidades.resolucao import ConsultaIA
from kinsight.export import relatorio as rel
from kinsight.ingest import sha256_arquivo
from kinsight.sintese import dossie, fatos, fios, temas
from kinsight.sintese.base import conversas_com_material, material
from kinsight.versao import VERSAO_COMPLETA
from tests.test_sintese import IAFalsa, analisado  # noqa: F401 — fixture


@pytest.fixture
def sintetizado(analisado):  # noqa: F811
    conn = analisado
    ia = ConsultaIA(conn, IAFalsa(), "sintese_ia")
    for cid in conversas_com_material(conn):
        m = material(conn, cid)
        fatos.extrair(conn, ia, m, "b")
        dossie.gerar(conn, ia, m, "b")
    fios.consolidar(conn)
    temas.agrupar(conn, Embeddings().modelo, ia)
    cc = ler_config(conn).model_copy(
        update={"orgao": "Unidade Exemplo", "procedimento": "IP 0000/2026", "responsavel": "Analista Teste"}
    )
    return conn, cc


def _texto_docx(caminho) -> str:
    """O texto do relatório e dos dois anexos (a partir do caminho do relatorio.docx)."""
    partes = []
    for nome in ("relatorio.docx", "anexo-tecnico.docx", "anexo-provas.docx"):
        arq = caminho.with_name(nome)
        if not arq.is_file():
            continue
        doc = Document(arq)
        partes += [p.text for p in doc.paragraphs]
        for t in doc.tables:
            for row in t.rows:
                partes += [c.text for c in row.cells]
    return "\n".join(partes)


def test_pacote_completo(sintetizado, tmp_path):
    conn, cc = sintetizado
    r = rel.gerar(conn, cc, "Caso Teste", tmp_path, usuario="ana")
    pasta = tmp_path / r["nome"]
    n_fios = conn.execute("SELECT count(*) FROM fios WHERE situacao = 'aberto'").fetchone()[0]
    assert r["dossies"] == 3 and r["fatos"] == 3 and r["fios"] == n_fios and r["copias_divergentes"] == 0
    assert r["audios_citados"] >= 3 and r["audios_nao_localizados"] == 0
    # SHA256SUMS confere com os arquivos (inclui as cópias dos áudios)
    linhas = (pasta / "SHA256SUMS").read_text().splitlines()
    assert len(linhas) == 4 + r["audios_citados"]
    assert sum(ln.endswith(".opus") for ln in linhas) == r["audios_citados"]
    for ln in linhas:
        h, nome = ln.split("  ", 1)
        assert sha256_arquivo(pasta / nome) == h
    man = json.loads((pasta / "manifesto.json").read_text())
    assert man["procedimento"] == "IP 0000/2026" and man["gerado_por"] == "ana" and man["fontes"][0]["sha256"]
    assert man["versao_kinsight"] == VERSAO_COMPLETA  # número + commit: qual código gerou o relatório
    props = Document(pasta / "anexo-tecnico.docx").core_properties
    assert props.version == VERSAO_COMPLETA and VERSAO_COMPLETA in props.comments
    assert all(c["confere"] for c in man["audios_copiados"].values())
    assert r["manifesto_sha256"] == sha256_arquivo(pasta / "manifesto.json")
    assert (
        conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'relatorio'")
        .fetchone()[0]
        .find(r["manifesto_sha256"])
        >= 0
    )

    texto = _texto_docx(pasta / "relatorio.docx")
    for trecho in (
        "RELATÓRIO DE ANÁLISE DE DADOS",
        "Relatório de análise de áudios",
        "Achados",
        "Conclusão",
        "IP 0000/2026",
        "Material e metodologia",
        "Dossiês por conversa",
        "Anexo I — Áudios citados",
        "Anexo II — Cadeia de custódia",
        "(não revisado)",
        "Pagamento combinado",
        "Vou entregar a encomenda amanhã",
        "hash confere com a extração",
        "Anexo IV — Visão geral do material",
        "Volume por tipo de item",
        "Andamento da análise",
    ):
        assert trecho in texto, trecho
    sec = Document(pasta / "relatorio.docx").sections[0]
    for rodape in (sec.footer,):  # crédito do desenvolvedor em todas as páginas, capa inclusive
        assert any("Joaquim Ferreira Silva Neto" in p.text for p in rodape.paragraphs)
    wb = load_workbook(pasta / "relatorio.xlsx")
    assert wb.sheetnames == [
        "Fatos",
        "Linha do tempo",
        "Áudios citados",
        "Pessoas",
        "Dossiês",
        "Fios abertos",
        "Temas",
        "Custódia",
        "Ajustes do admin",
    ]
    assert wb["Áudios citados"].max_row == r["audios_citados"] + 1 and wb["Fatos"]["L2"].value == 1


def test_ajustes_do_administrador(sintetizado, tmp_path):
    from kinsight import controle
    from kinsight.controle.acervo import editar_audio

    conn, cc = sintetizado
    citado = conn.execute("SELECT audio_id FROM fatos ORDER BY id LIMIT 1").fetchone()[0]
    r = editar_audio(
        conn,
        citado,
        {"transcricao": "Texto corrigido pelo admin"},
        tz="America/Sao_Paulo",
        usuario="chefe",
        motivo="erro grosseiro de transcrição",
    )
    rel_ = rel.gerar(conn, cc, "Caso Teste", tmp_path, usuario="ana", copiar=False)
    pasta = tmp_path / rel_["nome"]
    texto = _texto_docx(pasta / "relatorio.docx")
    for trecho in (
        "Anexo III — Ajustes do administrador",
        "Ajustado pelo administrador",
        f"op. #{r['operacao']}",
        "erro grosseiro de transcrição",
        "conversa com dados ajustados pelo administrador",
    ):
        assert trecho in texto, trecho
    man = json.loads((pasta / "manifesto.json").read_text())
    assert [o["id"] for o in man["ajustes_admin"]] == [r["operacao"]]
    ws = load_workbook(pasta / "relatorio.xlsx")["Ajustes do admin"]
    assert ws["A2"].value == r["operacao"] and ws["F2"].value == "erro grosseiro de transcrição"

    # Desfeito, o ajuste deixa de valer: sai da marcação e do anexo.
    controle.desfazer(conn, r["operacao"], usuario="chefe", motivo="volta")
    rel_ = rel.gerar(conn, cc, "Caso Teste", tmp_path / "b", usuario="ana", copiar=False)
    texto = _texto_docx(tmp_path / "b" / rel_["nome"] / "relatorio.docx")
    assert "Nenhum ajuste do administrador" in texto and "Ajustado pelo administrador" not in texto

    # As duas coisas podem ser desligadas.
    editar_audio(conn, citado, {"transcricao": "De novo"}, tz="America/Sao_Paulo", usuario="chefe", motivo="m")
    rel_ = rel.gerar(
        conn, cc, "Caso Teste", tmp_path / "c", usuario="ana", copiar=False, marcar_ajustes=False, anexo_ajustes=False
    )
    pasta = tmp_path / "c" / rel_["nome"]
    texto = _texto_docx(pasta / "relatorio.docx")
    assert "Ajustes do administrador" not in texto and "ajustado pelo administrador" not in texto.lower()
    assert "Anexo III — Visão geral do material" in texto  # sem o anexo de ajustes, a visão geral vira o III
    assert "Ajustes do admin" not in load_workbook(pasta / "relatorio.xlsx").sheetnames
    assert json.loads((pasta / "manifesto.json").read_text())["ajustes_admin"] is None


def test_so_revisado(sintetizado, tmp_path):
    conn, cc = sintetizado
    fid = conn.execute("SELECT id FROM fatos ORDER BY id LIMIT 1").fetchone()[0]
    st.decidir_fato(conn, fid, "confirmado", None, usuario="ana")
    cid = conn.execute("SELECT conversa_id FROM fatos WHERE id = ?", (fid,)).fetchone()[0]
    st.revisar_dossie(conn, cid, True, "conferido", usuario="ana")
    r = rel.gerar(conn, cc, "Caso Teste", tmp_path, usuario="ana", so_revisado=True, copiar=False)
    assert (r["dossies"], r["fatos"], r["fios"]) == (1, 1, 0)
    pasta = tmp_path / r["nome"]
    assert not (pasta / "audios").exists()
    texto = _texto_docx(pasta / "relatorio.docx")
    assert "revisado por ana" in texto and "conferido" in texto and "dossiê não revisado" not in texto


def test_escopo_por_conversa(sintetizado, tmp_path):
    conn, cc = sintetizado
    cid = conversas_com_material(conn)[0]
    r = rel.gerar(conn, cc, "Caso Teste", tmp_path, usuario="ana", conversas=[cid], copiar=False)
    assert r["dossies"] == 1 and r["fatos"] == 1 and r["temas"] == 0


def test_arquivo_recusa_fora_da_pasta(sintetizado, tmp_path):
    conn, cc = sintetizado
    nome = rel.gerar(conn, cc, "Caso Teste", tmp_path, usuario="ana", copiar=False)["nome"]
    (tmp_path / "segredo.txt").write_text("x")
    assert rel.arquivo(tmp_path, nome, "relatorio.docx").name == "relatorio.docx"
    for n, a in (
        (nome, "../segredo.txt"),
        ("../x", "segredo.txt"),
        (nome, "inexistente.pdf"),
        ("outro", "relatorio.docx"),
    ):
        with pytest.raises(KeyError):
            rel.arquivo(tmp_path, n, a)
    lista = rel.listar(tmp_path)
    assert lista[0]["nome"] == nome and {a["arquivo"] for a in lista[0]["arquivos"]} >= {
        "relatorio.docx",
        "relatorio.xlsx",
        "SHA256SUMS",
        "manifesto.json",
    }


def test_relatorio_como_tarefa_e_download(cfg, inst, caso, sintetizado):
    from fastapi.testclient import TestClient

    from kinsight import tarefas
    from kinsight.auth import criar_usuario
    from kinsight.tarefas import operacoes

    conn, _ = sintetizado
    op = operacoes.GerarRelatorio()
    prev = op.prever(op.Params(so_revisado=False), conn, ler_config(conn))
    assert prev["dossies"] == 3 and prev["audios_citados"] >= 3 and prev["sem_arquivo"] == 0
    r = tarefas.executar(
        cfg, tarefas.criar(inst, caso, conn, "relatorio", {"so_revisado": False}, usuario="t", origem="cli")["id"]
    )
    assert r["estado"] == "concluida", r["erro"]
    nome = r["resultado"]["nome"]

    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    from kinsight.api.app import create_app

    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        assert (
            c.post(
                "/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"}
            ).status_code
            == 200
        )
        capa = {"orgao": "Unidade X", "procedimento": "IP 1/2026", "responsavel": "Fulana"}
        r = c.put("/api/caso/config", json=capa, headers={"X-Kinsight": "1"})
        assert r.status_code == 200 and all(r.json()["config"][k] == v for k, v in capa.items())
        itens = c.get("/api/sintese/relatorios").json()["itens"]
        assert itens[0]["nome"] == nome
        d = c.get(f"/api/sintese/relatorios/{nome}/relatorio.docx")
        assert d.status_code == 200 and d.content[:2] == b"PK"
        assert c.get(f"/api/sintese/relatorios/{nome}/..%2F..%2Fcaso.db").status_code == 404
        assert c.get("/api/sintese/relatorios/x/relatorio.docx").status_code == 404
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'baixar_relatorio'").fetchone()[0] == 1


def test_instantes_utc_no_fuso_do_caso(sintetizado, tmp_path):
    """Operações gravadas em UTC (…Z) saem no fuso do caso; horários das mensagens (já locais) não mudam."""
    conn, cc = sintetizado
    conn.execute(
        "INSERT INTO execucoes(tipo, iniciado_em, finalizado_em, estado, usuario) "
        "VALUES ('teste_fuso', '2026-01-02T15:00:00Z', '2026-01-02T15:30:00Z', 'ok', 'ana')"
    )
    conn.commit()
    cc = cc.model_copy(update={"timezone": "America/Sao_Paulo"})
    r = rel.gerar(conn, cc, "Caso", tmp_path, usuario="ana")
    texto = _texto_docx(tmp_path / r["nome"] / "relatorio.docx")
    assert "02/01/2026 12:00" in texto and "02/01/2026 12:30" in texto
    assert "02/01/2026 15:00" not in texto
    assert "Datas e horas no fuso do caso (America/Sao_Paulo)" in texto
    # a planilha também (o cabeçalho diz o fuso); a coluna "…_utc" e os horários locais ficam como estão
    from openpyxl import load_workbook

    wb = load_workbook(tmp_path / r["nome"] / "relatorio.xlsx")
    ws = wb["Custódia"]
    cab = [c.value for c in ws[1]]
    col = cab.index("quando (America/Sao_Paulo)")
    valores = [row[col] for row in ws.iter_rows(min_row=2, values_only=True)]
    assert "2026-01-02 12:00:00" in valores and not any(isinstance(v, str) and v.endswith("Z") for v in valores)
    ws = wb["Áudios citados"] if "Áudios citados" in wb.sheetnames else wb["Itens citados"]
    cab = [c.value for c in ws[1]]
    assert not any(str(c).endswith("(America/Sao_Paulo)") for c in cab if str(c).startswith("data_hora"))


def test_relatorio_principal_curto_com_os_campos_do_caso(sintetizado, tmp_path):
    conn, cc = sintetizado
    cc = cc.model_copy(
        update={"autos": "000-AUTOS", "introducao": "Objeto próprio.", "conclusao": "Fecho do analista."}
    )
    r = rel.gerar(conn, cc, "Caso Teste", tmp_path, usuario="ana", copiar=False)
    doc = Document(tmp_path / r["nome"] / "relatorio.docx")
    texto = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for x in t.rows for c in x.cells])
    for trecho in ("000-AUTOS", "Objeto próprio.", "Fecho do analista.", "Vou entregar a encomenda amanhã", "item #"):
        assert trecho in texto, trecho
    for fora in ("Cadeia de custódia", "SHA-256 da fonte", "Linha do tempo", "Afirmação sem apoio"):
        assert fora not in texto, fora


def test_relatorio_pasta_destino(cfg, inst, caso, sintetizado, tmp_path, monkeypatch):
    from pathlib import Path

    from kinsight import tarefas
    from kinsight.export.relatorio import listar

    conn, _ = sintetizado
    # Caminho relativo recusado.
    with pytest.raises(ValueError, match="absoluto"):
        tarefas.criar(inst, caso, conn, "relatorio", {"pasta_destino": "relativa/rel"}, usuario="ana", origem="web")

    # Pasta sem permissão recusada antes de enfileirar.
    bloqueada = tmp_path / "bloqueada"
    bloqueada.mkdir()
    monkeypatch.setattr("kinsight.casos.os.access", lambda path, mode: Path(path) != bloqueada)
    with pytest.raises(ValueError, match="permissão"):
        tarefas.criar(inst, caso, conn, "relatorio", {"pasta_destino": str(bloqueada)}, usuario="ana", origem="web")
    monkeypatch.undo()

    # Pasta inexistente: criada automaticamente, arquivos gravados nela e fora da lista padrão.
    destino = tmp_path / "nova" / "relatorios"
    t = tarefas.criar(inst, caso, conn, "relatorio", {"pasta_destino": str(destino)}, usuario="ana", origem="web")
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    pasta = Path(r["resultado"]["pasta"])
    assert pasta.parent == destino and (pasta / "relatorio.docx").is_file() and (pasta / "SHA256SUMS").is_file()
    assert listar(caso.dir_exports) == []

    # Duas gerações no mesmo segundo na mesma pasta: desempate -2 sem colisão.
    p1 = rel.gerar(conn, sintetizado[1], "Caso Teste", destino, usuario="ana", copiar=False)
    p2 = rel.gerar(conn, sintetizado[1], "Caso Teste", destino, usuario="ana", copiar=False)
    assert p1["nome"] != p2["nome"]
    assert (destino / p1["nome"] / "relatorio.docx").is_file()
    assert (destino / p2["nome"] / "relatorio.docx").is_file()
